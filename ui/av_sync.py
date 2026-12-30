"""Offline measurement of Lanterne's actual OSC and DMX-over-IP outputs.

Every endpoint is an ephemeral socket on 127.0.0.1. There is no destination
setting, project input, user-supplied command or external media path. A
separate engine and a disposable directory are used even in the desktop.
"""
from contextlib import ExitStack
import csv
import os
from dataclasses import dataclass
from pathlib import Path
import queue
import socket
import subprocess
import tempfile
import threading
import time

HOST = "127.0.0.1"
CID = "F4FFEA6F4EEC46E6939D56EA72D439DE"
CUE = b"/cues/selected/cues/start_by_number\0,i\0\0"
MARK = 0x8000
LEAD = 300
LIMIT = 4096
P95_US = 50_000
MAX_US = 100_000


class Cancelled(Exception):
    pass


class MeasurementError(Exception):
    pass


@dataclass(frozen=True)
class Settings:
    protocol: str = "ARTNET"
    count: int = 60
    period: int = 250

    def __post_init__(self):
        if self.protocol not in ("ARTNET", "SACN"):
            raise ValueError("Art-Net ou sACN attendu.")
        if type(self.count) is not int or not 2 <= self.count <= LIMIT:
            raise ValueError("Nombre de repères hors limites.")
        if type(self.period) is not int or not 100 <= self.period <= 1000:
            raise ValueError("Espacement hors limites.")
        if self.count*self.period > 3_600_000:
            raise ValueError("Une heure au maximum.")

    @property
    def length_ms(self):
        return LEAD+(self.count-1)*self.period


def _us(ns):
    return ns//1000 if ns >= 0 else -((-ns)//1000)


def median(values):
    if not values:
        return None
    seq = sorted(values)
    mid = len(seq)//2
    if len(seq) % 2:
        return seq[mid]
    total = seq[mid-1]+seq[mid]
    return total//2 if total >= 0 else -((-total)//2)


@dataclass(frozen=True)
class Sample:
    number: int
    at_ms: int
    video_ns: int | None
    light_ns: int | None

    @property
    def delta(self):
        if self.video_ns is None or self.light_ns is None:
            return None
        return _us(self.video_ns-self.light_ns)


@dataclass(frozen=True)
class Timing:
    submitted: int
    taken: int
    busy: int
    replaced: int
    blocked: int
    stale: int
    max_age_us: int
    skipped: int

    @staticmethod
    def read(data, prior):
        try:
            raw = data["outputs"].split("@")
            if data["revision"] != "3" or raw[:2] != ["1", "3"] or len(raw) != 9:
                raise ValueError()
            values = [int(n) for n in raw[2:]]+[int(data["skipped"])-int(prior)]
            if not all(0 <= v < 2**64 for v in values):
                raise ValueError()
            return Timing(*values)
        except (KeyError, ValueError) as exc:
            raise MeasurementError("Relevé de cadence DMX illisible.") from exc

    def incidents(self):
        return [(k, v) for k,v in (("acces_simultane",self.busy), ("image_remplacee", self.replaced),
                ("udp_indisponible", self.blocked), ("image_perimee", self.stale),
                ("passage_ignore", self.skipped)) if v]


@dataclass(frozen=True)
class RenderWindow:
    """Differences of monotone counters. A retained setup maximum is not a sample."""
    ticks: int
    after_wait: int
    after_command: int
    after_frame: int
    new_peak_us: int | None
    peak_phase: int | None
    peak_at_us: int | None
    peak_wait_late_us: int | None

    @property
    def missed(self):
        return self.after_wait + self.after_command + self.after_frame

    @staticmethod
    def read(before, after):
        counters = ("ticks", "skipped_after_wait", "skipped_after_command", "skipped_after_frame")
        fields = counters + ("missed", "max_late_us", "worst_phase", "worst_at_us", "worst_wait_late_us")
        try:
            def snapshot(data):
                values = {}
                for key in fields:
                    raw = data[key]
                    number = int(raw)
                    if str(number) != str(raw) or not 0 <= number < 2**64:
                        raise ValueError()
                    values[key] = number
                if (sum(values[k] for k in counters[1:]) != values["missed"]
                        or values["worst_phase"] > 2
                        or (values["worst_phase"] != 0 and values["worst_wait_late_us"])
                        or (values["missed"] and values["max_late_us"] < 25_000)):
                    raise ValueError()
                return values
            first, last = snapshot(before), snapshot(after)
            delta = [last[k]-first[k] for k in counters]
            if not delta[0] or min(delta) < 0 or last["max_late_us"] < first["max_late_us"]:
                raise ValueError()
            if last["max_late_us"] == first["max_late_us"]:
                if any(last[k] != first[k] for k in fields[-3:]):
                    raise ValueError()
                return RenderWindow(*delta, None, None, None, None)
            if last["worst_at_us"] < first["worst_at_us"]:
                raise ValueError()
            return RenderWindow(*delta, last["max_late_us"], last["worst_phase"],
                                last["worst_at_us"], last["worst_wait_late_us"]
                                if last["worst_phase"] == 0 else None)
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise MeasurementError("Comptage des périodes de rendu incohérent.") from exc


@dataclass(frozen=True)
class Report:
    settings: Settings
    rows: tuple[Sample, ...]
    faults: tuple[tuple[str, int], ...]
    frames: int
    measured_ms: int
    timing: Timing | None = None
    render: RenderWindow | None = None

    @property
    def offsets(self):
        return [value for r in self.rows if (value := r.delta) is not None]

    @property
    def matched(self):
        return len(self.offsets)

    @property
    def center(self):
        return median(self.offsets)

    @property
    def bounds(self):
        seq = sorted(map(abs, self.offsets))
        if not seq:
            return None, None
        return seq[(95*len(seq)+99)//100-1], seq[-1]

    @property
    def shift(self):
        seq = self.offsets
        # Compare equal-size edges. Interpreting sparse or short runs as a
        # trend would conceal holes and magnify individual receive delays.
        if len(seq) < 20 or len(seq) != self.settings.count:
            return None
        n = len(seq)//10
        return median(seq[-n:])-median(seq[:n])

    @property
    def passed(self):
        p95, maximum = self.bounds
        return (self.matched == self.settings.count and not self.faults
                and (self.render is None or self.render.missed == 0)
                and p95 is not None and p95 < P95_US and maximum < MAX_US)

    def write(self, path):
        # One operator action, never replace an existing result or a symlink.
        with Path(path).open("x", encoding="utf-8", newline="") as f:
            out = csv.writer(f, delimiter=";")
            out.writerow(("format", "protocole", "repere", "position_ms", "osc_ns", "dmx_ns",
                          "osc_moins_dmx_us", "banc_valide", "incidents", "images_deposees",
                          "images_prises", "age_max_us", "trames_lumiere"))
            extra = ((self.timing.submitted, self.timing.taken, self.timing.max_age_us) if self.timing
                     else (None, None, None))
            faults = " ".join(f"{k}={n}" for k, n in self.faults)
            if self.render and self.render.missed:
                # Keep CSV v1. These are subdivisions of moteur_missed.
                faults = (faults + f" moteur_missed_wait={self.render.after_wait}"
                          f" moteur_missed_command={self.render.after_command}"
                          f" moteur_missed_frame={self.render.after_frame}").strip()
            ok = int(self.passed)
            for r in self.rows:
                out.writerow((1, self.settings.protocol, r.number, r.at_ms,
                              r.video_ns, r.light_ns, r.delta, ok, faults, *extra, self.frames))


@dataclass(frozen=True)
class Progress:
    stage: str
    done: int
    total: int
    video: int = 0
    light: int = 0
    matched: int = 0
    latest_us: int | None = None


def _cancel(event):
    if event.is_set():
        raise Cancelled()


def _read_video(data):
    if len(data) != len(CUE)+4 or not data.startswith(CUE):
        raise ValueError("OSC")
    return int.from_bytes(data[-4:], "big")


def _read_dmx(data, protocol):
    if protocol == "ARTNET":
        if (len(data) != 530 or data[:12] != b"Art-Net\0\0\x50\0\x0e"
                or not data[12] or data[13:18] != b"\0\0\0\x02\0"):
            raise ValueError("ArtDmx")
        sequence, start = data[12], 18
    else:
        if (len(data) != 638 or data[:16] != b"\0\x10\0\0ASC-E1.17\0\0\0"
                or data[16:22] != b"\x72\x6e\0\0\0\x04" or data[22:38] != bytes.fromhex(CID)
                or data[38:44] != b"\x72\x58\0\0\0\x02" or data[44:52] != b"Lanterne"
                or any(data[52:108]) or data[108:111] != b"\x64\0\0"
                or data[112:126] != b"\0\0\x01\x72\x0b\x02\xa1\0\0\0\x01\x02\x01\0"):
            raise ValueError("sACN")
        sequence, start = data[111], 126
    if any(data[start+2:]):
        raise ValueError("Canaux inattendus")
    value = int.from_bytes(data[start:start+2], "big")
    if value and value <= MARK:
        raise ValueError("Marqueur DMX invalide")
    return sequence, value-MARK if value else 0


class Capture:
    """One writer per socket. Only the receive time and marker survive."""
    def __init__(self, cfg, video, peer=None):
        self.cfg, self.video, self.peer = cfg, video, peer
        self.frames = self.last = 0
        self.seq = None
        self.seen = {}
        self.faults = {}
        self.ready = threading.Event()
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.thread = None
        self.error = False

    def fault(self, label):
        self.faults[label] = self.faults.get(label, 0)+1

    def observe(self, data, peer, ns):
        if peer[0] != HOST or self.peer is not None and peer != self.peer:
            self.fault("source")
            return
        try:
            if self.video:
                number = _read_video(data)
            else:
                seq, number = _read_dmx(data, self.cfg.protocol)
        except ValueError:
            self.fault("format")
            return
        if not self.video:
            if self.seq is not None:
                following = (self.seq+1) % 256
                if self.cfg.protocol == "ARTNET":
                    following = following or 1
                if following != seq:
                    self.fault("sequence")
            self.seq = seq
            self.frames += 1
            if number == 0 and self.last == 0:
                self.ready.set()
                return
            if number == self.last:
                return  # consecutive frames at an unchanged level
        if not 1 <= number <= self.cfg.count:
            self.fault("hors_plage")
            return
        if self.peer is None:
            self.peer = peer
        if number in self.seen:
            self.fault("doublon")
            return
        if number <= self.last:
            self.fault("ordre")
        self.last = max(self.last, number)
        self.seen[number] = ns

    def listen(self, sock):
        sock.settimeout(.08)

        def read():
            try:
                while not self.stop.is_set():
                    try:
                        payload, origin = sock.recvfrom(2048)
                    except socket.timeout:
                        continue
                    # The timestamp precedes parsing or waiting for the reader lock.
                    stamp = time.monotonic_ns()
                    with self.lock:
                        self.observe(payload, origin, stamp)
            except Exception:
                self.error = True
            finally:
                self.stop.set()

        self.thread = threading.Thread(target=read, name="lanterne-reception-"+("osc" if self.video else "dmx"))
        self.thread.start()

    def finish(self):
        self.stop.set()
        if self.thread is not None:
            self.thread.join(timeout=1)
            if self.thread.is_alive():
                raise MeasurementError("Le récepteur n’a pas pu être arrêté.")

    def snapshot(self):
        with self.lock:
            return self.seen.copy()


def result(cfg, start, stop, video, light, other=(), timing=None, render=None):
    def field(group, number):
        return group.seen[number]-start if number in group.seen else None
    rows = tuple(Sample(n, LEAD+(n-1)*cfg.period, field(video, n), field(light, n))
                 for n in range(1, cfg.count+1))
    details = list(other)
    if timing:
        details.extend(timing.incidents())
    for tag, stream in (("osc", video), ("dmx", light)):
        details.extend((tag+"_"+k, v) for k, v in sorted(stream.faults.items()))
        if stream.error:
            details.append((tag+"_lecture", 1))
        if len(stream.seen) != cfg.count:
            details.append((tag+"_absent", cfg.count-len(stream.seen)))
        if any(t < start or t > stop for t in stream.seen.values()):
            details.append((tag+"_horloge", 1))
    return Report(cfg, rows, tuple(details), light.frames, (stop-start)//1_000_000, timing, render)


def _open_socket(stack):
    sock = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
    sock.bind((HOST, 0))
    return sock


class _Engine:
    def __init__(self, exe, folder, cancel, trace=None):
        self.cancel = cancel
        self.replies = queue.SimpleQueue()
        self.proc = subprocess.Popen(
            [str(exe), "--exit-on-eof"], cwd=folder, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=trace if trace is not None else subprocess.DEVNULL, text=True,
            env=dict(os.environ, LANTERNE_LAB_DMX_TRACE="1") if trace is not None else None,
            encoding="utf-8", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

        def read():
            try:
                for line in self.proc.stdout:
                    if not line.startswith("FRAME "):
                        self.replies.put(line.strip())
            finally:
                self.replies.put(None)

        self.reader = threading.Thread(target=read, name="lanterne-mesure")
        try:
            self.reader.start()
        except BaseException:
            self.proc.kill()
            self.proc.wait()
            self.proc.stdin.close()
            self.proc.stdout.close()
            raise

    def send(self, cmd):
        _cancel(self.cancel)
        try:
            self.proc.stdin.write(cmd+"\n")
            self.proc.stdin.flush()
        except OSError as exc:
            raise MeasurementError("Le moteur de mesure s’est arrêté.") from exc
        until = time.monotonic()+5
        while time.monotonic() < until:
            _cancel(self.cancel)
            try:
                line = self.replies.get(timeout=.05)
            except queue.Empty:
                continue
            if not line:
                raise MeasurementError("Le moteur de mesure ne répond plus.")
            if not line.startswith("OK "):
                raise MeasurementError(f"{cmd.split()[0]} refusé. {line[:120]}")
            return dict(s.split("=", 1) for s in line.split() if "=" in s)
        raise MeasurementError("Aucune réponse au bout de cinq secondes.")

    def close(self):
        # Closing our pipe requests shutdown even during setup or cancellation.
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
            raise MeasurementError("Arrêt forcé du moteur de mesure.")
        finally:
            self.reader.join(timeout=1)
            self.proc.stdout.close()
        if self.proc.returncode:
            raise MeasurementError("Le moteur de mesure s’est arrêté en erreur.")


def render_trial(before, after):
    """An opt-in is not evidence. Require successful observations during the run."""
    try:
        for row in (before, after):
            if tuple(str(row.get("rr_"+k)) for k in ("requested", "active", "error", "restore")) != ("1", "1", "0", "0"):
                return False
            if not 0 <= int(row["rr_cpu_us"]) <= 50000:
                return False
        return (1 <= int(before["rr_checks"]) < int(after["rr_checks"])
                and 0 < int(after["rr_cpu_us"]) >= int(before["rr_cpu_us"]))
    except (KeyError, TypeError, ValueError):
        return False


def _faults(cfg, before, after, osc, dmx):
    try:
        errors = []
        if (os.getenv("LANTERNE_LAB_RR37") == "render" or os.getenv("LANTERNE_LAB_DMX_RR37") == "1"):
            if not render_trial(before, after):
                errors.append(("moteur_ordonnancement", 1))
        for key in ("missed", "lost", "ui_drops"):
            delta = int(after[key])-int(before[key])
            if delta:
                errors.append(("moteur_"+key, delta))
        if (osc["state"] != "ARMED" or osc["linked"] != "1"
                or int(osc["sent"]) != cfg.count):
            errors.append(("osc_emission", 1))
        for key in ("dropped", "errors"):
            if int(osc[key]):
                errors.append(("osc_"+key, int(osc[key])))
        row = dmx["slots"].split("@")
        if (len(row) != 24 or row[:3] != ["1", "OUT", cfg.protocol]
                or row[10] != "ARMED" or row[23] != "-" or int(row[13]) < cfg.count):
            errors.append(("dmx_emission", 1))
        for i, name in ((19, "pertes"), (20, "rejets"), (21, "erreurs")):
            if int(row[i]):
                errors.append(("dmx_"+name, int(row[i])))
        return errors
    except (KeyError, IndexError, ValueError) as exc:
        raise MeasurementError("Version incompatible du moteur de mesure.") from exc


def _remove_folder(folder):
    # On Windows the process can signal termination just before its private
    # working directory stops returning ERROR_SHARING_VIOLATION. Only retry
    # rmdir, after closing the child. Never delete files in an unexpected tree.
    for pause in (.01, .02, .04, .08, .16, .32, None):
        try:
            folder.rmdir()
            return
        except PermissionError as exc:
            if getattr(exc, "winerror", None) != 32 or pause is None:
                raise
            time.sleep(pause)


def run(engine, settings=Settings(), notify=None, cancel=None, *, trace=None):
    """Block a worker, never Tk. Each run owns its process and all sockets."""
    if not isinstance(settings, Settings):
        raise ValueError("Paramètres de mesure invalides.")
    cfg = settings
    cancel = cancel if cancel is not None else threading.Event()
    _cancel(cancel)
    exe = Path(engine).resolve(strict=True)
    with ExitStack() as stack:
        folder = Path(tempfile.mkdtemp(prefix="lanterne-av-"))
        stack.callback(_remove_folder, folder)
        child = _Engine(exe, folder, cancel, trace)
        stack.callback(child.close)
        send = child.send
        if notify:
            notify(Progress("Préparation", 0, cfg.count))
        send("PATCH 1 1 1 DIM16")
        send("SELECT 1")
        update = time.monotonic()
        for n in range(1, cfg.count+1):
            send(f"SET DIM {MARK+n}")
            send(f"STORE 1:{n} 0")
            send(f"LINK 1:{n} MM {n}")
            send(f"TC ADD {LEAD+(n-1)*cfg.period} 1:{n}")
            if notify and time.monotonic() >= update+.2:
                notify(Progress("Préparation", n, cfg.count))
                update = time.monotonic()
        send("CLEAR")
        osc_sock, dmx_sock, guard = (_open_socket(stack) for _ in range(3))
        video = Capture(cfg, True)
        light = Capture(cfg, False, peer=guard.getsockname())
        video.listen(osc_sock)
        stack.callback(video.finish)
        light.listen(dmx_sock)
        stack.callback(light.finish)
        send(f"NET CID 0 {CID}")
        priority = "100" if cfg.protocol == "SACN" else "-"
        send(f"NET CONFIG 1 1 OUT {cfg.protocol} {HOST}/24:{guard.getsockname()[1]} "
             f"{HOST}:{dmx_sock.getsockname()[1]} 1 1 - {priority}")
        send(f"BRIDGE TARGET 0 {HOST} {osc_sock.getsockname()[1]}")
        send("BRIDGE ARM 1")
        send("BRIDGE LINK 2 ON")
        guard.close()
        send("NET ARM 2 1")
        until = time.monotonic()+3
        while not light.ready.wait(.05):
            _cancel(cancel)
            if light.error or time.monotonic() >= until:
                raise MeasurementError("Trame noire initiale manquante ou illisible.")
        previous = send("NET TIMING 41").get("skipped", "-")
        before = send("STATS")
        start = time.monotonic_ns()
        send("TC PLAY")
        end = cfg.length_ms+500
        while True:
            _cancel(cancel)
            elapsed = (time.monotonic_ns()-start)//1_000_000
            if elapsed >= end:
                break
            if video.error or light.error or child.proc.poll() is not None:
                raise MeasurementError("Réception interrompue.")
            if notify:
                v, d = video.snapshot(), light.snapshot()
                both = v.keys() & d.keys()
                k = max(both, default=None)
                latest = None if k is None else _us(v[k]-d[k])
                notify(Progress("Mesure", elapsed, end, len(v), len(d), len(both), latest))
            cancel.wait(min(.2, (end-elapsed)/1000))
        video.stop.set()
        light.stop.set()
        video.finish()
        light.finish()
        stop = time.monotonic_ns()
        after = send("STATS")
        osc = send("BRIDGE STATUS 42")
        dmx = send("NET STATUS 43")
        timing = Timing.read(send("NET TIMING 44"), previous)
        send("BRIDGE OFF")
        send("NET OFF 3 1")
        send("TC STOP")
        faults = _faults(cfg, before, after, osc, dmx)
        _cancel(cancel)
        return result(cfg, start, stop, video, light, faults, timing,
                      RenderWindow.read(before, after))
