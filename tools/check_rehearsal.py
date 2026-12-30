"""Répétition locale volontaire, sur un spectacle jetable et deux moteurs du paquet."""
import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import zlib

ROOT = Path(__file__).resolve().parents[1]
# Source, desktop launchers and the diagnostic window all load the same
# trusted modules. Resolve them before creating any background worker.
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "ui")]
try:
    import check_desktop as checks
    if os.name == "nt":
        import supervisor_windows as transport
    else:
        import supervisor as transport
finally:
    del sys.path[:2]


# No outside command, user file, hardware discovery, port option or peer.
CUES = ("PATCH 1 1 1 DIM16",
        "SELECT 1", "SET DIM 43981", "STORE 1:1 0", "CLEAR",
        "SELECT 1", "SET DIM 4660", "STORE 2:1 0", "CLEAR",
        "SELECT 1", "SET DIM 258", "STORE 3:1 0", "CLEAR",
        "MODE 1 HTP", "MODE 2 HTP", "MODE 3 LTP")
EDITS = ("PRIORITY 2 150", "MODE 2 LTP", "PRIORITY 3 150")
PAIRS = ((1, 43981, 100, "HTP"), (2, 4660, 150, "HTP"), (3, 258, 150, "LTP"))
FRAME = re.compile(r"FRAME ([0-9]{1,18}) 1 ([0-9a-f]{1024})")
LOCAL = re.compile(r"OK LOCALID ([1-9][0-9]{0,9}) ([1-9][0-9]{0,38})")


def require(condition, detail):
    if not condition:
        raise checks.Blocked(detail)


def journal(commands):
    body = "".join(command+"\n" for command in commands).encode("ascii")
    body += f"END {len(commands)}\n".encode("ascii")
    crc = zlib.crc32(b"LANTERNE 1\n" + body)
    return f"LANTERNE 2 CRC32 {crc:08X}\n".encode("ascii") + body


def compare(path, expected):
    require(path.is_file() and not path.is_symlink() and path.stat().st_nlink == 1,
            "Le journal temporaire est absent ou lié.")
    with path.open("rb") as source:
        require(source.read(len(expected)+1) == expected, "Le journal ne correspond pas aux éditions.")


@contextmanager
def owned(transport, engine, directory):
    # Keep the Popen handle for the entire exercise, including the intentional
    # disconnect. An unavailable lock, pipe or directory is a hard failure.
    try:
        key = transport.endpoint(directory)
    except (OSError, ValueError) as exc:
        raise checks.Blocked("Dossier non identifié. Choisir un volume local pour les fichiers temporaires.") from exc
    try:
        child = transport.launch(engine, directory, key, rehearsal=True)
    except (OSError, ValueError) as exc:
        raise checks.Blocked("Impossible de lancer le moteur. Vérifier les droits du programme.") from exc
    require(child is not None, "Le moteur de répétition n’a pas pu réserver son dossier.")
    finished = False
    try:
        yield child, key
        code = child.wait(timeout=4)
        require(code == 0, f"Le moteur de répétition a quitté avec le code {code}.")
        finished = True
    finally:
        # A broken guard must neither skip reaping our child nor hide the
        # original failure. No other process is addressed by this check.
        broken = False
        if child.stdin is not None:
            try:
                child.stdin.close()
            except (OSError, ValueError):
                broken = True
        if child.poll() is None:
            try:
                child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=4)
        if finished and broken:
            raise checks.Blocked("La liaison de répétition ne s’est pas fermée normalement.")


@contextmanager
def attach(transport, engine, directory, child, key, previous=None):
    # An attach-only request. At startup wait for this child's own endpoint to
    # appear. Never create a second engine when reattaching after a disconnect.
    end = time.monotonic() + 5
    while True:
        code = child.poll()
        require(code is None, f"Le moteur s’est arrêté avant le rattachement (code {code}).")
        try:
            link = transport.Connection(engine, directory, expected_pid=child.pid, expected_key=key)
            break
        except (FileNotFoundError, BlockingIOError) as exc:
            if previous is not None:
                raise checks.Blocked("Rattachement impossible. La liaison du moteur est indisponible.") from exc
            if time.monotonic() >= end:
                raise checks.Blocked("La liaison locale du moteur reste indisponible après 5 s.") from exc
            time.sleep(.025)
        except TimeoutError:
            raise
        except (OSError, ValueError) as exc:
            raise checks.Blocked("Liaison locale refusée. Vérifier le compte, le moteur et le dossier.") from exc
    try:
        require(link.pid == child.pid and link.key == key and child.poll() is None,
                "La liaison ne correspond pas au moteur de répétition.")
        desk = Desk(link)
        match = LOCAL.fullmatch(desk.ask("LOCALID"))
        require(match and int(match[1]) == child.pid and int(match[2]) < 2**128,
                "Le moteur de répétition n’a pas confirmé son identité.")
        desk.birth = int(match[2])
        if previous is not None:
            require(desk.birth == previous.birth, "Le moteur a changé entre les deux liaisons.")
            desk.stamp = previous.stamp
        yield desk
    finally:
        link.detach()


class Desk:
    def __init__(self, link):
        self.link = link
        self.stamp = -1
        self.birth = None

    def read(self, end):
        require(time.monotonic() < end, "Le moteur n’a pas répondu dans le délai prévu.")
        line = self.link.stdout.readline(8192, deadline=end)
        require(line and line.endswith("\n") and len(line) < 8192 and time.monotonic() <= end,
                "Réponse moteur interrompue, trop longue ou hors délai.")
        return line[:-1]

    def write(self, command):
        self.link.stdin.write(command + "\n")
        self.link.stdin.flush()

    def ask(self, command, *, end=None, retry=None):
        self.write(command)
        if end is None:
            end = time.monotonic() + 4
        while True:
            answer = self.read(end)
            if not answer.startswith("FRAME "):
                if answer == retry:
                    return None
                require(answer.startswith("OK "), "Le moteur a refusé une étape de la répétition.")
                return answer
            self._sample(answer)

    def confirm(self, command, expected=None):
        require(self.ask(command) == "OK " + (expected or command),
                "L’accusé de réception ne correspond pas à la commande.")

    def _sample(self, line):
        match = FRAME.fullmatch(line)
        require(match and int(match[1]) > self.stamp,
                "Témoin DMX incomplet, répété ou revenu en arrière.")
        self.stamp = int(match[1])
        return bytes.fromhex(match[2])

    def witness(self, level, end=None):
        expected = level.to_bytes(2, "big") + bytes(510)
        if end is None:
            end = time.monotonic() + 3
        agreed = 0
        while agreed < 2:
            values = self._sample(self.read(end))
            require(not any(values[2:]), "Un canal hors du patch est actif.")
            agreed = agreed+1 if values == expected else 0

    def trace(self, index):
        seq, value, priority, mode = PAIRS[index-1]
        self.confirm("TRACE 1 DIM", f"TRACE 1 DIM owner=SEQ:{seq} value={value} base={value} "
                     f"priority={priority} mode={mode} release=false adjust=0 adjust_owner=NONE "
                     "adjust_release=false trim=0")
        self.witness(value)

    def playback(self, active):
        live = "Some(1)" if active else "None"
        states = " ".join(f"S{seq} cues=[1] live={live} priority={priority} fader=65535 mode={mode}"
                          for seq, priority, mode in ((1, 100, "HTP"), (2, 150, "LTP"), (3, 150, "LTP")))
        self.confirm("STATUS", "page=1 patch=1 sélection=[] programmer=0 master=65535 blind=false relative=0 "
                     + states + f" revision={21 if active else 1} autosave=off")

    def packets(self):
        status = self.ask("STATS")
        found = re.match(r"OK STATS packets=([0-9]+) lost=0 ui_drops=0 ", status)
        require(found and " queue_lost=0 udp_lost=0 " in status,
                "Compteurs de la boucle locale absents ou perte pendant l’essai.")
        return int(found[1])

    def offline(self, revision):
        self.confirm("NET STATUS 11", f"NET STATUS #11 revision={revision} cid=- slots=-")
        self.confirm("SOCKET STATUS 12", f"SOCKET STATUS #12 revision={revision} slots=-")
        self.confirm("MIDI STATUS 16", "MIDI STATUS #16 master=- inputs=- outputs=-")
        self.confirm("USB STATUS", "USB STATUS mode=NONE armed=false source=0 universe=0 fault=- "
                     "sent=0 dropped=0 blocked=0 received=0 applied=0 ignored=0 invalid=0")
        for cmd, state in (("MTCOUT STATUS 13", "MTCOUT STATUS #13 state=OFF generation=0 port=-"),
                           ("MCLOCK STATUS 14", "MCLOCK STATUS #14 port=- lease=- generation=0 state=OFF"),
                           ("LTC STATUS 15", "LTC STATUS #15 state=CLOSED"),
                           ("MM STATUS", "MM STATUS cue=- opacity=- triggers=0 held=0 osc_count=0")):
            require(self.ask(cmd).startswith("OK " + state + " "), "État de sortie initial inattendu.")


class SimulatedUSB:
    """Une paire de témoins en mémoire du premier moteur, y compris au rattachement."""
    def __init__(self):
        self.tag = 16
        self.generation = self.sent = self.dropped = 0
        self.mode = "NONE"

    def _request(self, desk, command, revision, end=None):
        self.tag += 1
        device = self.mode if self.mode != "NONE" else "-"
        prefix = (f"OK USBLINK #{self.tag} generation={self.generation} revision={revision} "
                  f"device={device} ports=- USB ")
        # The RAW worker can be publishing the sample at the very instant
        # the read arrives. Only its explicit busy response permits a retry.
        retry = (f"ERR USBLINK #{self.tag} échantillon en cours, relire"
                 if self.mode == "LABRAW" and command.startswith("SAMPLE ") else None)
        reply = desk.ask(f"USBLINK {self.tag} {command}", end=end, retry=retry)
        if reply is None:
            return None
        require(reply.startswith(prefix), "Réponse USB simulée périmée ou liaison inattendue.")
        return reply[len(prefix):]

    def status(self, desk, revision, command="STATUS", *, active=False, end=None):
        if command != "STATUS":
            self.generation += 1
        body = self._request(desk, command, revision, end)
        number = r"(0|[1-9][0-9]{0,19})"
        match = re.fullmatch(
            f"STATUS mode={self.mode} armed={str(active).lower()} source=0 universe={int(active)} "
            f"fault=- sent={number} dropped={number} blocked=0 received=0 applied=0 ignored=0 invalid=0", body)
        require(match, "État USB simulé incorrect ou incomplet.")
        sent, dropped = map(int, match.groups())
        # Open DMX coalesces render frames in its single-slot queue.
        require(self.sent <= sent < 2**64 and self.dropped <= dropped < 2**64
                and (self.mode == "LABRAW" or not dropped)
                and (active or command == "OFF" or (sent, dropped) == (self.sent, self.dropped)),
                "Compteurs USB incohérents ou envoi après désarmement.")
        self.sent, self.dropped = sent, dropped

    def start(self, desk, raw=False):
        self.status(desk, 16)
        self.mode = "LABRAW" if raw else "LAB"
        self.status(desk, 16, f"LAB {self.generation}" + (" RAW" if raw else ""))
        direction = "RAW" if raw else "OUT"
        self.status(desk, 16, f"ARM {self.generation} 16 {direction} 1", active=True)

    def measure(self, desk, revision, value):
        end = time.monotonic() + 3
        self.status(desk, revision, active=True, end=end)
        floor = self.sent
        # Pass even a frame already in the worker when the level changed.
        while True:
            desk.witness(value, end)
            self.status(desk, revision, active=True, end=end)
            if self.sent < floor + 2:
                continue
            body = self._request(desk, f"SAMPLE {self.generation}", revision, end)
            if body is not None:
                break
        slots = "00" + value.to_bytes(2, "big").hex().upper() + "00"*510
        packet = "7E060102" + slots + "E7" if self.mode == "LAB" else slots
        sample = re.fullmatch(r"SAMPLE universe=1 sent=([1-9][0-9]{0,19}) packet=([0-9A-F]+)", body)
        profile = "USB Pro" if self.mode == "LAB" else "Open DMX"
        require(sample and self.sent <= int(sample[1]) < 2**64 and sample[2] == packet,
                f"Trame {profile} simulée incomplète, incorrecte ou périmée.")
        self.sent = int(sample[1])

    def rejoined(self, desk):
        # Editor::disconnect retires USB, then RELEASE invalidates it again.
        self.generation += 2
        self.status(desk, 21)

    def close(self, desk, revision, value):
        self.status(desk, revision, "OFF")
        desk.witness(value)
        self.status(desk, revision)
        self.mode = "NONE"
        self.sent = self.dropped = 0
        self.status(desk, revision, f"CLOSE {self.generation}")


def htp(desk):
    usb = SimulatedUSB()
    usb.start(desk)
    usb.measure(desk, 16, 0)
    desk.confirm("GO 1:1")
    desk.confirm("GO 2:1")
    desk.trace(1)
    usb.measure(desk, 16, 43981)
    usb.close(desk, 16, 43981)
    usb.start(desk, raw=True)
    usb.measure(desk, 16, 43981)
    desk.confirm(EDITS[0])
    desk.trace(2)
    usb.measure(desk, 17, 4660)
    usb.close(desk, 17, 4660)
    return usb


def run(transport, engine, directory, passed):
    current, backup = directory/"show.journal", directory/"show.journal.bak"
    first, last = journal(CUES), journal(CUES + EDITS)
    with owned(transport, engine, directory) as (child, key):
        with attach(transport, engine, directory, child, key) as desk:
            desk.offline(0)
            passed("Liaison", "Moteur temporaire identifié. Sorties externes inactives.")
            for command in CUES:
                desk.confirm(command)
            desk.confirm("SAVE", "SAVE revision=16")
            compare(current, first)
            usb = htp(desk)
            compare(current, first)
            require(not os.path.lexists(backup), "Le journal a changé avant la deuxième sauvegarde.")
            passed("HTP", "43 981 puis 4 660 à priorité 150. USB simulé · Pro 518 o, Open DMX 513 o.")
            desk.confirm("UNDO", "UNDO revision=18")
            desk.trace(1)
            desk.confirm("REDO", "REDO revision=19")
            desk.trace(2)
            passed("Historique", "Annulation et rétablissement confirmés sur les 512 canaux.")
            desk.confirm(EDITS[1])
            desk.confirm("GO 3:1")
            desk.confirm(EDITS[2])
            desk.trace(3)
            desk.playback(True)
            passed("LTP", "Trois séquences actives. À priorité égale, la dernière prend la main à 258.")
            desk.confirm("SAVE", "SAVE revision=21")
            compare(current, last)
            compare(backup, first)
            passed("Sauvegarde", "Deux journaux vérifiés commande par commande.")
            usb.status(desk, 21)
            before = desk.packets()
        time.sleep(.25)
        with attach(transport, engine, directory, child, key, desk) as resumed:
            require(resumed.packets() > before, "Le compteur de trames n’a pas progressé.")
            usb.rejoined(resumed)
            resumed.playback(True)
            resumed.trace(3)
            resumed.write("QUIT")
    passed("Reconnexion", "Même moteur, lectures maintenues et niveau 258 après le détachement.")
    with owned(transport, engine, directory) as (child, key):
        with attach(transport, engine, directory, child, key) as fresh:
            fresh.confirm("LOAD", "LOAD lecture arrêtée revision=1")
            fresh.offline(1)
            fresh.playback(False)
            fresh.witness(0)
            fresh.confirm("GO 3:1")
            fresh.trace(3)
            fresh.write("QUIT")
    compare(current, last)
    compare(backup, first)


def _executable(engine):
    unavailable = "Moteur du poste absent ou incompatible."
    try:
        path = Path(engine).resolve(strict=True)
        require(path.is_file() and os.access(path, os.X_OK) and checks.native_image(path, sys.platform),
                unavailable)
    except (OSError, ValueError, RuntimeError) as exc:
        raise checks.Blocked(unavailable) from exc
    return path


def verify(engine, scratch=None, progress=None):
    records = []

    def passed(name, detail):
        records.append(checks.result(name, "ok", detail))
        if progress is not None:
            progress((name, detail))

    try:
        engine = _executable(engine)
        with tempfile.TemporaryDirectory(prefix="Lanterne répétition ", dir=scratch) as folder:
            directory = Path(folder).resolve(strict=True)
            try:
                run(transport, engine, directory, passed)
            except TimeoutError:
                raise
            except (OSError, ValueError, ImportError) as exc:
                raise checks.Blocked("Conduite interrompue. Vérifier la liaison locale et les droits du dossier.") from exc
        passed("Réouverture", "Arrêt des lectures, 512 canaux à zéro puis 258 au GO. Journaux conservés.")
    except checks.Blocked as error:
        failure = str(error)
    except (TimeoutError, subprocess.TimeoutExpired):
        failure = "Le moteur n’a pas répondu dans le délai prévu."
    except (OSError, ValueError):
        failure = "Dossier temporaire indisponible. Vérifier l’espace libre et les droits."
    else:
        failure = None
    if failure:
        records.append(checks.result("Répétition", "bloquant", failure))
    return {"pret": failure is None, "parcours": "conduite-1", "plateforme": sys.platform,
            "controles": records}


def main(engine=None, argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--json", action="store_true", help="reçu structuré sans chemin de poste")
    mode.add_argument("--window", action="store_true", help="afficher le résultat dans une fenêtre")
    if engine is None:
        parser.add_argument("--engine", type=Path, default=checks.default_engine(ROOT, os.name),
                            help="exécutable Lanterne de confiance")
    args = parser.parse_args(argv)
    path = args.engine if engine is None else engine
    if args.window:
        import tkinter as tk
        sys.path.insert(0, str(ROOT / "ui"))
        try:
            import rehearsal
        finally:
            del sys.path[0]
        root = tk.Tk()
        root.withdraw()
        try:
            return 0 if rehearsal.show(root, path, verify) else 1
        finally:
            root.destroy()
    report = verify(path)
    if args.json:
        return checks.display(report, True)
    for item in report["controles"]:
        print(f"[{item['etat'].upper()}] {item['controle']} · {item['detail']}")
    print("Répétition réussie." if report["pret"] else "Répétition non validée.")
    return 0 if report["pret"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
