"""Générateur commun au plateau de l’accueil et au paquet d’exercice.

Toutes les opérations du moteur se font dans un dossier de travail isolé.
L’appelant publie le journal relu dans un dossier neuf après les contrôles.
"""
import zlib

if __package__:
    from . import effect_catalog, fixture_library as lib, par_example
else:
    import effect_catalog, fixture_library as lib, par_example

FOLDER = "Plateau 8 PAR et 4 lyres"
JOURNAL = "show.journal"
DIMMERS = ((1, 0, "Noir"), (3, 6554, "10 %"), (5, 32768, "Demi"), (8, 65535, "Plein"))
GROUPS = ((1, "8 PAR"), (2, "4 lyres"))
EFFECTS = (
    ("preset.chase_cut", "LOOP"), ("preset.chase_fade", "LOOP"),
    ("recipe.alt_breath", "ALT"), ("recipe.once_rise", "ONE"),
    ("preset.release.porcelain", "RELEASE"),
)
ATTRS = ("R", "G", "B", "W", "A", "UV")
PALETTES = (
    ("Rouge", (101, 112, 113, 114, 115, 116)),
    ("Vert",  (111, 102, 113, 114, 115, 116)),
    ("Bleu",  (111, 112, 103, 114, 115, 116)),
    ("Rouge 50 % + UV 50 %", (104, 112, 113, 114, 115, 105)),
)


def patch_plan():
    # Le profil livré par Lanterne a été contrôlé par par_example, sans
    # consulter de cache en ligne ni de fiche personnelle.
    seed = par_example.patch(6).rows[0]
    flat, = (m for m in lib.builtins() if m.source == "OFL" and m.token == seed.token
             and m.fields == ("Shehds", par_example.FLAT, "6-channel"))
    heads = [m for m in lib.builtins() if m.fields == ("Generic", "Moving Head", "Wash")]
    if len(heads) != 1 or heads[0].token != "WASH" or heads[0].span != 11:
        raise ValueError("Le profil générique Wash à onze canaux est absent ou modifié.")
    rows = [(flat, f"PAR {i+1}", i+1, 1, 10+6*i) for i in range(8)]
    rows += [(heads[0], f"Lyre {i+1}", 101+i, 1, 110+40*i) for i in range(4)]
    book = lib.Book()
    book.accept(["next=0", "revision=0"])
    return lib.prepare(book.scan, rows)


def labels():
    for slot, name in GROUPS:
        yield f"GROUP {slot}", name
    for slot, _, name in DIMMERS:
        yield f"PRESET 1.{slot}", name
    for slot, (name, _) in enumerate(PALETTES, 1):
        yield f"PALETTE {slot}", name


def encoded(text):
    return text.encode("utf-8").hex().upper()


def program(*, effects=False):
    plan = patch_plan()
    pairs = [(plan.message(1), "PATCHSET " + plan.items)]
    lines = ["SELECT 1 THRU 8", "STOREGROUP 1", "SELECT 101 THRU 104", "STOREGROUP 2"]
    lines += [f"PRESET {slot} DIM {level}" for slot, level, _ in DIMMERS]
    # Réserver les P de couleur hors des premières cases du Dimmer.
    lines += ["PRESET 101 R 65535", "PRESET 102 G 65535", "PRESET 103 B 65535",
              "PRESET 104 R 32768", "PRESET 105 UV 32768"]
    lines += [f"PRESET {i} {attr} 0" for i, attr in enumerate(ATTRS, 111)]
    for slot, (_, refs) in enumerate(PALETTES, 1):
        lines.append(f"PALETTE {slot} " + " ".join(f"P{p}" for p in refs))
    # Le premier toucher d'un chenillard doit suffire. Le DIM virtuel est
    # fermé avant de préparer le rouge, y compris pendant la construction.
    lines += ["GROUP 1", "USE 1", "APPLYPALETTE 1"]
    pairs.extend((line, line) for line in lines)
    for kind, name in labels():
        line = f"LABEL {kind} {encoded(name)}"
        pairs.append((f"PARTEDIT {len(pairs)} {line}", line))
    for slot, key in ((6, "cut"), (7, "fade")):
        plan = effect_catalog.build("preset.chase_" + key, 8, period_ms=1600)
        axis, = plan.axes
        if not plan.linear or plan.mode != "loop" or axis.relative or axis.attr != "DIM":
            raise ValueError("Le chenillard ne correspond plus à un Phaser DIM absolu.")
        steps = " ".join(s.token() for s in axis.steps)
        body = f"{slot} DIM {axis.phase} {axis.spread} FREE {steps} ~{encoded(plan.item.name)}"
        pairs.append((f"POOLSTORE {slot} {len(pairs)} P {body}", "POOLPHASER " + body))
    if effects:
        for n, (key, mode) in enumerate(EFFECTS, 1):
            plan = effect_catalog.build(key, 8, period_ms=1600)
            design = effect_catalog.effect_record(plan)
            if not design.startswith(f"FX1 {mode} "):
                raise ValueError(f"Durée inattendue pour l’effet {n}.")
            body = f"{n} {design} ~{encoded(plan.item.name)}"
            pairs.append((f"POOLSTORE {n+70} {len(pairs)} E {body}", "POOLEFFECT " + body))
    return pairs


def verify(engine, directory, *, effects=False):
    checks = ["LOAD", "STATUS", "USB STATUS", "OUTPUT", "POOLVIEW 11 1 8 MODES"]
    if effects:
        checks.append("POOLVIEW 12 1 8 EFFECTS")
    checks += [f"TRACE {i} DIM" for i in (*range(1, 9), *range(101, 105))]
    checks += ["POOLTOUCH 21 1 G 4 AT", "POOLTOUCH 22 2 P 8 AT"]
    checks += [f"TRACE {i} {attr}" for i in range(1, 9) for attr in ATTRS]
    for slot, revision in ((6, 3), (7, 4)):
        checks += [f"POOLTOUCH {slot} {revision} P {slot} AT",
                   f"SURFLAYER {slot} {revision+1} 1 0 1 0 PHASE 0 CUES3"]
    checks += ["USE 1"]
    answers = dict(zip(checks, par_example.run(engine, directory, checks), strict=True))
    if ("mode=NONE armed=false" not in answers["USB STATUS"]
            or "artnet=local sacn=OFF active=0 sent=0 " not in answers["OUTPUT"]):
        raise ValueError("Les sorties du moteur ne sont pas fermées.")
    if ("patch=12 sélection=[1, 2, 3, 4, 5, 6, 7, 8]" not in answers["STATUS"]
            or any("owner=PROGRAMMER value=0 " not in answers[f"TRACE {i} DIM"] for i in range(1, 9))
            or any("owner=DEFAULT value=0 " not in answers[f"TRACE {i} DIM"] for i in range(101, 105))):
        raise ValueError("Le plateau ne s’ouvre pas au noir avec les huit PAR sélectionnés.")
    if effects:
        records = answers["POOLVIEW 12 1 8 EFFECTS"].split()[6:-1]
        for n, ((key, mode), value) in enumerate(zip(EFFECTS, records, strict=True), 1):
            parts = value.split("@")
            label = encoded(effect_catalog.BY_KEY[key].name)
            if (len(parts) != 4 or parts[:2] != ["E", str(n)] or parts[3] != "8~" + label
                    or not parts[2].startswith(mode + ":") or parts[2].split(":")[-2] != "1600"):
                raise ValueError(f"Effet E.{n} incomplet après réouverture.")
    pool = answers["POOLVIEW 11 1 8 MODES"].split()
    for slot, name in ((6, "Chenillard coupé"), (7, "Chenillard fondu")):
        if f"P@{slot}@DIM@F@2:1600:0:315:FREE@8@0~{encoded(name)}" not in pool:
            raise ValueError(f"La case Dimmer {slot} ne contient pas le chenillard prévu.")
    for i in range(1, 9):
        for attr in ATTRS:
            level = 32768 if attr in ("R", "UV") else 0
            if f" value={level} " not in answers[f"TRACE {i} {attr}"]:
                raise ValueError(f"Rappel G4 incohérent pour le PAR {i} et le canal {attr}.")
    for slot, revision, pattern in ((6, 4, 65535), (7, 5, 65534)):
        layer = answers[f"SURFLAYER {slot} {revision} 1 0 1 0 PHASE 0 CUES3"].split()
        for rank in range(8):
            if f"F@{rank+1}@{10+6*rank}@-@1:C{pattern}:{rank*315%360},-,-,-,-,-,-" not in layer:
                raise ValueError(f"Le chenillard {slot} diffère au rang {rank+1}.")


def build(engine, directory, *, effects=False):
    pairs = program(effects=effects)
    replies = par_example.run(engine, directory, [cmd for cmd, _ in pairs] + ["SAVE"])
    if replies[-1] != f"OK SAVE revision={len(pairs)}":
        raise ValueError("Le moteur n’a pas confirmé la sauvegarde du plateau.")
    body = "".join(record + "\n" for _, record in pairs).encode("ascii")
    body += f"END {len(pairs)}\n".encode("ascii")
    crc = zlib.crc32(b"LANTERNE 1\n" + body)
    data = (directory / JOURNAL).read_bytes()
    if data != f"LANTERNE 2 CRC32 {crc:08X}\n".encode("ascii") + body:
        raise ValueError("Le journal du moteur diffère du plateau prévu.")
    verify(engine, directory, effects=effects)
    if (directory / JOURNAL).read_bytes() != data:
        raise ValueError("La vérification a modifié le journal.")
    return data
