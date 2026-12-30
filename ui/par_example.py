"""Exemples PAR à 1.010, construits dans un dossier temporaire par un moteur isolé."""
import os
import subprocess
import zlib

if __package__:
    from . import fixture_library
else:
    import fixture_library


# Each supplied example has exactly one model. Never infer a live device's
# model from its address, channel count or the name of a saved show.
RGBW = "18x12W RGBW Par"
FLAT = "LED Flat Par 18x18W"
MODELS = {4: RGBW, 8: RGBW, 6: FLAT, 10: FLAT}
MODES = {4: ("R", "G", "B", "W"),
         8: ("DIM", "R", "G", "B", "W", "STROBE", "AUX1", "SPEED"),
         6: ("R", "G", "B", "W", "A", "UV"),
         10: ("DIM", "R", "G", "B", "W", "A", "UV", "STROBE", "AUX1", "SPEED")}
FOLDERS = {n: (f"SHEHDS PAR {n}CH A010" if model == RGBW
               else f"SHEHDS Flat PAR 18x18W {n}CH DMX 010") for n, model in MODELS.items()}
PERCENTAGES = (0, 5, 10, 15, 20, 25, 35, 50, 75, 100)
FULL = 65535
COLORS = ((FULL, 0, 0), (0, FULL, 0), (0, 0, FULL), (FULL, FULL, 0),
          (0, FULL, FULL), (FULL, 0, FULL), (FULL, FULL, FULL), (FULL, 32768, 0))


def labels(channels):
    yield "GROUP", 1, "Flat 1.010" if MODELS[channels] == FLAT else "PAR A010"
    for n, name in ((1,"Noir"), (3,"Test"), (8,"Demi"), (10,"Plein")):
        yield "PRESET", f"1.{n}", name
    for n, name in enumerate(("Rouge","Vert","Bleu","Jaune","Cyan","Magenta","RGB","Orange","Blanc W"),1):
        yield "PALETTE", n, name
        if n <= len(COLORS):
            yield "COLORPRESET", n, name


def patch(channels):
    if type(channels) is not int or channels not in MODES:
        raise ValueError("Choisis 4 ou 8 canaux pour le 18×12 W, 6 ou 10 pour le Flat 18×18 W.")
    key = ("Shehds", MODELS[channels], f"{channels}-channel")
    models = [m for m in fixture_library.builtins() if m.source == "OFL" and m.fields == key]
    if len(models) != 1 or models[0].channels != MODES[channels]:
        raise ValueError(f"Le profil OFL SHEHDS {channels} canaux est absent, ambigu ou modifié.")
    book = fixture_library.Book()
    book.accept(["next=0", "revision=0"])
    return fixture_library.proposal(book.scan, models[0], "PAR", "1", "1", "A010", 1)


def presets(channels=4):
    yield "SELECT 1"
    yield "STOREGROUP 1"
    for index, percent in enumerate(PERCENTAGES, 1):
        yield f"PRESET {index} DIM {(percent * FULL + 50) // 100}"

    # Rappeler une couleur remplace aussi les émetteurs laissés à zéro.
    attrs = (*"RGBW", "A", "UV") if channels in (6, 10) else tuple("RGBW")
    components = {(attr, FULL): 101 + i for i, attr in enumerate("RGBW")}
    components["G", 32768] = 105
    components.update({(attr, 0): 111 + i for i, attr in enumerate(attrs)})
    for (attr, value), index in components.items():
        yield f"PRESET {index} {attr} {value}"
    palettes = [(*rgb, 0) for rgb in COLORS] + [(0, 0, 0, FULL)]
    for index, rgbw in enumerate(palettes, 1):
        refs = " ".join(f"P{components[key]}" for key in zip(attrs, (*rgbw, 0, 0)))
        yield f"PALETTE {index} {refs}"
    # Le programmeur réouvert reste au noir, même en DIM virtuel.
    yield "USE 1"


def run(engine, directory, commands):
    proc = subprocess.run([engine, "--exit-on-eof"], cwd=directory, timeout=15,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                          input="\n".join([*commands, "QUIT", ""]), capture_output=True,
                          encoding="utf-8", env={k: v for k, v in os.environ.items()
                                                if not k.startswith("LANTERNE_")})
    replies = [line for line in proc.stdout.splitlines() if not line.startswith("FRAME ")]
    if proc.returncode or len(replies) != len(commands):
        raise ValueError("Le moteur n’a pas terminé toutes les opérations demandées.")
    for command, reply in zip(commands, replies):
        if not reply.startswith("OK "):
            raise ValueError(f"Échec de {command.split()[0]} · {reply[:160]}")
    return replies


def build(engine, directory, channels):
    plan = patch(channels)
    # Les gardes du tube ne sont pas réexécutées dans le journal.
    pairs = [(plan.message(1), "PATCHSET " + plan.items)]
    pairs.extend((line, line) for line in presets(channels))
    for index, (red, green, blue) in enumerate(COLORS, 1):
        line = f"COLORPRESET {index} STORE {red} {green} {blue}"
        pairs.append((f"PRESETEDIT {len(pairs)} {100 + index} {line}", line))
    for kind, slot, name in labels(channels):
        line = f"LABEL {kind} {slot} {name.encode('utf-8').hex().upper()}"
        pairs.append((f"PARTEDIT {len(pairs)} {line}", line))
    replies = run(engine, directory, [command for command, _ in pairs] + ["SAVE"])
    if replies[-1] != f"OK SAVE revision={len(pairs)}":
        raise ValueError("Le moteur n’a pas confirmé la sauvegarde du PAR.")

    # Vérifier les ordres effectivement enregistrés, sans publier notre propre sérialisation.
    body = "".join(record + "\n" for _, record in pairs).encode("ascii")
    body += f"END {len(pairs)}\n".encode("ascii")
    crc = zlib.crc32(b"LANTERNE 1\n" + body)
    saved = (directory / "show.journal").read_bytes()
    if saved != f"LANTERNE 2 CRC32 {crc:08X}\n".encode("ascii") + body:
        raise ValueError("Le contenu du spectacle enregistré diffère du programme attendu.")
    _, state, dim, port, output = run(
        engine, directory, ["LOAD", "STATUS", "TRACE 1 DIM", "USB STATUS", "OUTPUT"])
    if "mode=NONE armed=false " not in port or "artnet=local sacn=OFF active=0 sent=0 " not in output:
        raise ValueError("La vérification des sorties fermées a échoué.")
    if not ("patch=1 sélection=[1] programmer=1 " in state and
            "owner=PROGRAMMER value=0 " in dim):
        raise ValueError("Le rappel du PAR à intensité nulle a échoué.")
    return saved
