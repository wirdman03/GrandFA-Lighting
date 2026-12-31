"""Construire les deux formats Linux depuis un instantané local déjà compilé."""
import argparse
import ast
import gzip
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import struct
import tarfile
import tomllib
from typing import NamedTuple


MIB = 1024 * 1024
TARGETS = {
    "amd64": (62, "/lib64/ld-linux-x86-64.so.2"),
    "arm64": (183, "/lib/ld-linux-aarch64.so.1"),
}
DEFAULT_MAINTAINER = "Lanterne <root@localhost>"
# Also read as a literal by release_lot. A new snapshot must outrank the
# former +git builds even when their hashes started with a letter.
SNAPSHOT_PREFIX = "snapshot"
# Only the files named here ever enter a package. Do not walk a source tree,
# even if the caller says it has been exported from a signed revision.
UI = """
surface_preset_pools surface_pool_grid surface_cie surface_book gel_library surface_fixture_types user_fixtures fixture_review surface_phaser_store surface_preset_layout surface_preset_strip surface_frames surface_pool_actions fixture_files effect_catalog effect_motion surface_effects fixture_catalog fixture_ofl_import fixture_ofl_projection fixture_ofl_update show_recent
mcp_server mcp_link mcp_desk mcp_panel mcp_sequences rdm_devices rdm
local_files show_settings show_copy show_copy_ui action_editor action_variants action_series action_series_dialog action_diff appearance calibration calibration_batch cluster cluster_rate collaboration console reattach cues loadcue sequence_rate desk_view surface_steps surface_widths surface_speed surface_phase surface_time_link surface_timing mvr_symbols surface_encoder_feed surface_encoders surface_grid_setup surface_align surface_numeric_pad surface_cue_number surface_renumber surface_renumber_panel cue_lists show_catalog show_launch backup_view brand desk_welcome surface_autocreate surface_labels surface_group_creator surface_preset_creator surface_swatches surface_mapper surface_patch surface_recipes surface_timeline surface_displays surface_arrange surface_multiview surface_windows surface_content surface_dmx surface_selection selection_tools surface_dimmer surface_quickeys surface_extension surface_layout surface_spread surface_display_state surface_display surface_assign surface_assign_data surface_handles surface_operator surface_playback_controls surface_masters surface_audition surface_filter surface_menu surface_network surface_guard surface_clock surface_color surface_sequence surface surface_executor surface_keys surface_layer_view surface_number surface_panels surface_screen surface_sheet surface_sheet_settings surface_layers surface_macros surface_stage surface_phaser surface_paint desk_keys surface_individual surface_presets surface_programmer surface_playbacks surface_views surface_data surface_commands surface_typing surface_recent surface_fast surface_time_controls usb_link usb_detection usb_fixture interface_catalog interface_routes interface_picker fixture_library par_example plateau_example build_info fixture_ofl fixture_supplement fixture_maker desk_chrome desk_prompt fixture_qxf fixture_qxf_data fixture_pixels fixture_storm fixture_add fixture_form fixture_edit port_overview render_meter render_status live_save direct_load exchange exchange_out
extensions gdtf_cells gdtf_ranges gdtf_catalog gdtf_compat gdtf_program gdtf_picker gdtf_linked gdtf_links gdtf_projection gdtf_targets gdtf_blocks gridview grid_cells history recovery importer invite latency layouts line_time mapper_bindings
mapper_arguments mapper_cues mapper_plan mapper_contracts mapper_rehearsal mapper_remap mapper_feedback pixel_routes mapper_review mapper_link mapper_metrics mapper_files mapper_midi midi_remap midi_ports mix override_status overrides net_dmx osc_ports oscquery parts playtrack
patchbay patch_bulk patch_profiles pattern motion motion_points tap palettes preset_batch preset_refs profiles programmer query_catalog recipes recipe_batch recipe_dependencies recipe_share remotes routes route_mix
scene3d scene_render scene_masks scene_optics scene_photometry scene_aim mvr_aim mvr_objects av_sync syncbench rehearsal dmx_feed dmx_wall net_ola net_timing net_sync net_sacn_sync net_sacn_send sceneio show stage supervisor team_guest team_host team_models team_series team_transport
tempo mtc_send mtc_report timeline tracking touch touch_win wing wing_guard workspace_displays workspaces
""".split()
GUIDES = """
mcp-protocole fixture-ofl bibliotheque-projecteurs catalogue-actualise fenetres-pupitre rdm-protocole shehds-essais
artsync sacn-sync pupitre-sacn-sync sacn-emission pupitre-sacn-emission bandeau catalogue-gdtf historique-long grands-journaux largeurs longue-conduite departs-longues-sequences ola-usb mapper-rearm osc-compteurs mtc-banc mtc-bascule retards-dmx
oracle-priorites priorites-operateur plages-programmeur rendu usb-windows variantes-macros series-macros series-equipe series-tournee impact-macros endurance
calibration-ui calibration-lots calibration-lots-ui reattribution-midi reattribution-midi-ui palettes catalogue cluster-ui cluster collaboration-ui collaboration conduite
contrats cues_ui temps-conduite conduite-transition repere-follow origine-cues origine-cues-ui cycles-ui trajectoires relecture-trajectoires trajectoire-partielle trajectoires-reprise frappe cycles-relatifs discovery echange-profils extensions fixtures formats
mvr-type-generique mvr-lecture-tierce gdtf-cells gdtf-breaks gdtf-references-breaks gdtf-pixels-multibreak gdtf-tete-pixels gdtf-commun-conditionnel gdtf-modules-conditionnels gdtf-modules-departs-fixes gdtf-modules-departs-attribues gdtf-tetes-repetees gdtf-tetes-departs gdtf-pixels-conditionnels gdtf-commun-departs gdtf-panneaux gdtf-plages gdtf-conditions gdtf-liens gdtf-projection gdtf-cibles gdtf-edition-blocs gdtf-mvr-blocs atelier-blocs blocs-programmeur gdtf-ensemble gdtf-avant-remplacement mvr-visees objets-mvr symboles-mvr video-mvr reperes-video-mvr pointage pointage-mvr banc-av banc-av-local mur-dmx cadence-dmx grille-ui grille-cellules grille-tete grille-repatch grille-mixte grille-departs grille historique-ui historique-conduite choix-reprise interface lecture-surface lecture-playbacks vues-console suppression-vue feuilles-pupitre effets-reference mouvements-position parcours-v1 transports-simulation recettes-timecode-pupitre patch-mapper-pupitre show-creator scene-surface phaser-surface macros-surface couches-surface pas-programmeur filtre-at banques-lecture catalogue-affectations pools-etendus masters-surface profils-pupitre ecran-pupitre encodeurs-ecran temps-individuels phase-programmeur vitesse-programmeur mesure-programmeur pas-ondes transitions-cycles largeurs-cycles pentes-ondes pentes-cycles ecrans-detaches affectations-touches couleur-surface sequence-surface numeros-cues adresses-cues surface commandes-surface clavier-commande reglages-feuille sauts-rapides temps-prog temps-exec sauts-executeurs gestes-programmeur selection-individuelle grille-setup grille-signee presets-surface journal-node layouts liaison-equipe modeles-equipe proposition-modele liaison-noeud noeuds reprise-passerelle retour-noeud election-contenu copies-noeud pause-sequence chargement-cue chargement-cue-ui vitesse-sequence vitesse-ui vitesse-repetition vitesse-repetition-ui tactile latence latence-ui
ltc-audio ltc-ui madmapper osc-arguments mapper-bindings entrees-pixels retour-mapper mapper-plan mapper-milliemes mapper-conduite recouvrements-video mapper-contrats mapper-catalogue-live repetition-video mapper-remap mapper-conflits mapper-link-ui mapper-fichiers mapper-midi-ui confirmation-cues-midi
midi-cues-transport midi-hub midi-native midi-stream mtc-sortie mtc-ui mtc-diagnostic-pilote mtc-retrait-ui mtc-retrait mtc-protocole mtc-interoperabilite mix-ui solo-mix relance-croisee fusion-reprise fusion-croisee net-dmx-ui ports-lecture etat-liaisons cadence-moteur net-dmx
osc-live osc-ports paquet-linux prisme-accueil repetition-locale parties-ui lecture-parties parts patchbay patch-lots remplacement remplacement-ui retour-modes personnalites phaser
ports-midi-ui revocation-midi notes-midi-protegees retrait-midi retrait-cues-midi priorites reperage reperage-ui profils programmeur-ui aveugle-reprise protocoles quorum recettes-ui recettes recettes-lots recette-concurrente recettes-lots-ui recettes-dependances recettes-equipe recettes-effets recettes-profils roues-profils
reconnexion reconnexion-windows references-presets references-ui relatif remote replication reveil
routes-ui routes melange-entrees reprise-sources repli-video sacn-multicast sacn-decouverte presets-lots presets-lots-ui gestes-ecrans ecrans-conduite gestes-sessions focus-gestes scene3d scene-tete optique photometrie optique-mesures stage copie-spectacle reglages-copie enregistrement-conduite recus-apres-coupure recus-deux-coupures recus-stockage stockage-incidents stockage
synchronisation team-guest telecommandes-ui tempo-partage tempo-ui tempo time_inputs
catalogue-osc-conflit equipe-machines focus-evenements fusion-presets grille-grands-plans midi-retrait-alsa
mtc-alsa mtc-transitions ola-ftdi ola-multiligne ola-pixels ola-sacn
passage-main prise-video-operateur recettes-bascule-moteur recettes-conflit-groupe recettes-fondu reprise-artdmx
reprise-machines reprise-sacn reprise-tempo retour-parties series-relecture stockage-attente
temoin-cadence temoin-sortie temp temp-pupitre temps-sources tournee
interfaces-dmx usb-direct usb-melange-pixels visee-butees
timecode timeline-ui pistes-externes reprise-externe usb-dmx usb-pupitre usb-terminal passerelle-ola verification-poste wing workspaces ecrans-natifs
""".split()
EXAMPLES = ("aurore", "horizon", "prisme")
# Only this reproducible, original GDTF may travel with a package.
ARTWORK = {
    "ui/grandfa.png": "a5c6ed3cb179aff463f196ebbcf6502bc003fe65f201c73953e044b48a4a5b81",
    "ui/grandfa-icon.png": "b2683befb12f943fab24d1f420e0ca90e36362d0097b4c5924152edb7d618bbf",
    "ui/grandfa-start.png": "240bdda1ccd2de574dc5d5202b80679a5b88f226ec65668f1a8727b26775f59e",
    "ui/grandfa-start-1184.png": "ca854000f5cfe739751cba8a542f361de6dd710e339741e184b279f1f1d3c9d2",
    "ui/grandfa-start-864.png": "611df2bd0e53e8c366d1733d6146b8543eed3d253bbca75deb6eb57d26e58508",
}
GDTF_EXAMPLES = {"atelier-blocs.gdtf": "e54fca92cf8e849d5fc0c3f7bf171a8e88309700104d499982050b3c2e071fae"}
TOOLS = ("check_desktop", "check_rehearsal", "team_certificates", "node_transport", "nodes")
ACTIONS = {
    "pupitre": ("GrandFA", "Piloter un spectacle lumière"),
    "invite": ("GrandFA invité", "Consulter une conduite et soumettre des propositions"),
    "diagnostic": ("Diagnostic GrandFA", "Vérifier les prérequis du poste"),
    "noeuds": ("Répliques GrandFA", "Préparer les répliques de répétition"),
    "certificats": ("Certificats GrandFA", "Préparer un groupe de travail hors ligne"),
}
BASE = "lib/lanterne"
DOC = "share/doc/lanterne"


class File(NamedTuple):
    body: bytes
    mode: int = 0o644


def read(path, limit=MIB, *, text=True):
    meta = path.lstat()
    if not stat.S_ISREG(meta.st_mode) or not 0 < meta.st_size <= limit:
        raise ValueError(f"Fichier absent, vide, lié ou trop grand · {path.name}")
    with os.fdopen(os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)), "rb") as stream:
        data = stream.read(limit + 1)
    if len(data) != meta.st_size:
        raise ValueError(f"Fichier modifié pendant la lecture · {path.name}")
    if text:
        clean = data.decode("utf-8")
        if not clean.strip() or "\x00" in clean:
            raise ValueError(f"Texte UTF-8 attendu · {path.name}")
    # Guard common accidental inclusions. This is no substitute for reviewing
    # the frozen source, notices and build provenance before distributing.
    if (re.search(rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----", data)
            or re.search(rb"-----BEGIN CERTIFICATE-----[ \t]*[\r\n]", data)
            or any(p in data for p in (b"/Users/", b"/Volumes/", b"/home/"))):
        raise ValueError(f"Clé, certificat ou chemin de travail dans {path.name}")
    return data


def check_module(name, data):
    """Reject missing panels without running or adding files from the export."""
    tree = ast.parse(data.decode(), filename=name, feature_version=(3, 11))
    if name.startswith("ui/"):
        # The launcher picks the local supervisor at runtime. Windows has
        # one additional module and the startup screen is listed separately.
        known = set(UI) | {"startup", "supervisor_windows"}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level:
                targets = {node.module} if node.module else {item.name for item in node.names}
                if node.level != 1 or not targets <= known:
                    raise ValueError(f"Module du pupitre absent de la liste de distribution · {name}")
    if name == "tools/check_desktop.py" and not any(
            isinstance(func, ast.FunctionDef) and func.name == "packaged_main" for func in tree.body):
        raise ValueError("Diagnostic trop ancien, packaged_main requis")


def source_file(source, name):
    path = source / name
    for parent in path.parents:
        if parent == source:
            break
        if not stat.S_ISDIR(parent.lstat().st_mode):
            raise ValueError(f"Dossier de source lié ou invalide · {parent.name}")
    expected = GDTF_EXAMPLES.get(path.name) if name == "examples/" + path.name else None
    if name in ARTWORK:
        data = read(path, limit=2*MIB, text=False)
        if hashlib.sha256(data).hexdigest() != ARTWORK[name]:
            raise ValueError("Illustration GrandFA modifiée")
        return data
    data = read(path, text=not expected)
    if expected and hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Exemple GDTF absent ou modifié")
    if path.suffix == ".py":
        check_module(name, data)
    return data


def elf_dependencies(data, arch):
    """Identify the expected GNU ELF without executing it or invoking ldd."""
    machine, loader = TARGETS[arch]
    if (len(data) < 64 or data[:7] != b"\x7fELF\x02\x01\x01" or data[7] not in (0, 3)):
        raise ValueError("Moteur ELF 64 bits little-endian attendu")
    kind, cpu, ver, entry, offset, _, _, size, width, count = struct.unpack_from("<HHIQQQIHHH", data, 16)
    if (kind not in (2, 3) or cpu != machine or ver != 1 or not entry or size != 64
            or width != 56 or not 1 <= count <= 256 or not 64 <= offset <= len(data) - width*count):
        raise ValueError(f"Architecture ou en-tête du moteur incompatible avec {arch}")
    loads, interps, tables = [], [], []
    for index in range(count):
        segment, flags, pos, address, _, length, memory, _ = struct.unpack_from(
            "<IIQQQQQQ", data, offset + index*width)
        if pos + length > len(data):
            raise ValueError("Segment ELF tronqué")
        if segment == 1:  # PT_LOAD
            if length > memory:
                raise ValueError("Segment ELF incohérent")
            loads.append((address, pos, length, flags))
        elif segment == 2:  # PT_DYNAMIC
            if not 16 <= length <= 65536 or length % 16:
                raise ValueError("Table dynamique ELF incorrecte")
            tables.append(data[pos:pos+length])
        elif segment == 3:  # PT_INTERP
            if length > 256:
                raise ValueError("Interpréteur ELF incorrect")
            interps.append(data[pos:pos+length])
    if interps != [loader.encode() + b"\0"] or len(tables) != 1:
        raise ValueError("Ce moteur doit utiliser le chargeur GNU/Linux de l’architecture choisie")
    if not any(flags & 1 and address <= entry < address + length for address, _, length, flags in loads):
        raise ValueError("Point d’entrée ELF hors du code")
    strings = {}
    needed = []
    for tag, value in struct.iter_unpack("<QQ", tables[0]):
        if tag == 0:
            break
        if tag == 1:
            needed.append(value)
        if tag in (5, 10):  # DT_STRTAB, DT_STRSZ
            if tag in strings:
                raise ValueError("Table de noms ELF ambiguë")
            strings[tag] = value
        if tag in (15, 29):  # RPATH or RUNPATH
            raise ValueError("Chemin de recherche de bibliothèques intégré au moteur")
    else:
        raise ValueError("Table dynamique ELF non terminée")
    if len(strings) != 2 or not 1 <= strings[10] <= 4*MIB or not 1 <= len(needed) <= 32:
        raise ValueError("Table de noms ELF incomplète")
    starts = [pos + strings[5] - address for address, pos, length, _ in loads
              if address <= strings[5] and strings[5] + strings[10] <= address + length]
    if len(starts) != 1:
        raise ValueError("Adresse de la table de noms ELF hors limites")
    table = data[starts[0]:starts[0]+strings[10]]
    allowed = {Path(loader).name, "libgcc_s.so.1", "libc.so.6", "libm.so.6", "libdl.so.2",
               "libpthread.so.0", "librt.so.1"}
    names = []
    for index in needed:
        if index >= len(table) or table.find(b"\0", index, index+128) < 0:
            raise ValueError("Nom de bibliothèque ELF tronqué")
        name = table[index:table.index(b"\0", index)].decode("ascii")
        if name not in allowed or name in names:
            raise ValueError("Bibliothèque ELF inconnue ou répétée")
        names.append(name)
    if "libc.so.6" not in names:
        raise ValueError("Bibliothèque glibc absente")
    versions = re.findall(rb"GLIBC_([0-9]{1,3}(?:\.[0-9]{1,3}){1,2})\0", table)
    if any(tuple(map(int, version.split(b"."))) > (2, 41, 0) for version in versions):
        raise ValueError("Le moteur demande une glibc plus récente que celle de Debian 13")
    if not all(marker in data for marker in (b"LANTERNE 2 CRC32", b"LANTERNE/1", b"PATTERNVIEW")):
        raise ValueError("Le fichier ELF ne contient pas le protocole attendu de Lanterne")
    return sorted(names)


def shell(action):
    # readlink follows a symlink to a launcher, never a Python module in cwd.
    script = """#!/bin/sh
set -eu
umask 077
PATH=/usr/bin:/bin
export PATH
unset PYTHONHOME PYTHONPATH PYTHONSTARTUP TCL_LIBRARY TK_LIBRARY TCLLIBPATH OPENSSL_CONF OPENSSL_MODULES
launcher=$(/usr/bin/readlink -f -- "$0")
exec /usr/bin/python3 -I -B -S -X utf8 "${launcher%/*}/../lib/lanterne/launch.py" ACTION "$@"
"""
    return File(script.replace("ACTION", action).encode(), 0o755)


def desktop(action, system):
    title, description = ACTIONS[action]
    exe = ("/usr/bin/" if system else "") + "lanterne-" + action
    flags = " --window" if action == "diagnostic" else ""
    return File(f"""[Desktop Entry]
Type=Application
Name={title}
Comment={description}
Icon=grandfa
TryExec={exe}
Exec={exe}{flags}
Terminal=false
StartupNotify=false
Categories=AudioVideo;
""".encode())


def manual_pages(epoch):
    # Each entry is a separate, compressed section 1 source. No symlinks
    # or external formatter needed at package creation time.
    manuals = {
        "lanterne": (
            "moteur de conduite lumière",
            r"[\fB\-\-exit\-on\-eof\fR]",
            "Les commandes arrivent sur l’entrée standard.\n"
            "Le dossier courant sert de dossier de spectacle.\n"
            "Envoyer QUIT pour terminer le moteur.\n"
            r"Avec \fB\-\-exit\-on\-eof\fR, la fermeture du flux suffit."),
        "lanterne-pupitre": (
            "ouvrir un spectacle dans le pupitre",
            r"[\fIdossier\fR]",
            "Sans argument, afficher l’accueil.\n"
            "Rouvrir le même dossier pour retrouver la conduite.\n"
            "Le moteur local exige un emplacement accessible en écriture."),
        "lanterne-invite": (
            "ouvrir un poste invité",
            "",
            "Choisir le maître, le port et les trois fichiers du poste.\n"
            "L’invité consulte la conduite et propose des modifications\n"
            "selon les droits attribués par le maître."),
        "lanterne-diagnostic": (
            "contrôler le pupitre et le moteur",
            r"[\fB\-\-json\fR | \fB\-\-window\fR]",
            "Le contrôle utilise un spectacle temporaire et un témoin local.\n"
            r"Choisir \fB\-\-json\fR pour un rapport ou" "\n"
            r"\fB\-\-window\fR pour une fenêtre." "\n"
            ".SH EXIT STATUS\n"
            "0 si prêt, 1 si bloqué, 2 en cas d’arguments incorrects."),
        "lanterne-noeuds": (
            "relier trois répliques passives",
            r"\fIaction\fR [\fIarguments\fR ...]",
            "Utiliser creer pour préparer une paire de certificats.\n"
            "Utiliser verifier pour examiner les trois liaisons hors ligne.\n"
            "La commande ecouter ouvre un seul point de réception privé.\n"
            "Les commandes pupitre et terminal préparent la passerelle.\n"
            "Confirmer le groupe avant tout partage du journal complet.\n"
            r"Chaque action accepte \fB\-\-help\fR."),
        "lanterne-certificats": (
            "préparer les certificats",
            r"\fIdossier\fR \fB\-\-adresse\fR \fIIPv4\fR" "\n" r"\fB\-\-postes\fR "
            r"\fInuméro\fR ... [\fB\-\-jours\fR \fIdurée\fR]",
            "Choisir un dossier neuf, un support privé et une IPv4 locale.\n"
            "Prévoir entre 1 et 16 postes et une durée de 1 à 30 jours.\n"
            "Par défaut, les identités sont valables sept jours.\n"
            "La commande OpenSSL est nécessaire.\n"
            "Remettre à chaque titulaire le seul sous-dossier de son poste."),
    }
    for name, (title, usage, detail) in manuals.items():
        escaped = name.replace("-", r"\-")
        synopsis = f".B {escaped}\n" + (usage + "\n" if usage else "")
        source = (f'.TH "{name.upper()}" "1" "2026-12-27" "Lanterne"\n'
                  f".SH NAME\n{escaped} \\- {title}\n"
                  f".SH SYNOPSIS\n{synopsis}"
                  f".SH DESCRIPTION\n{detail}\n"
                  ".SH FILES\n"
                  "Les guides du paquet Debian figurent sous\n"
                  ".IR /usr/share/doc/lanterne/docs .\n"
                  "Dans le dossier portable, consulter\n"
                  ".IR share/doc/lanterne/docs .\n")
        buf = BytesIO()
        with gzip.GzipFile(filename="", fileobj=buf, mode="wb", compresslevel=9, mtime=epoch) as stream:
            stream.write(source.encode())
        yield f"share/man/man1/{name}.1.gz", File(buf.getvalue())


def checksum(data):
    return hashlib.sha256(data).hexdigest()


def inventory(entries):
    return "".join(f"{checksum(entries[name].body)}  {name}\n" for name in sorted(entries)).encode()


def trial_metadata(number):
    """Include the optional operator-facing trial number on all platforms."""
    if number is None:
        return {}
    if type(number) is not int or not 1 <= number <= 999:
        raise ValueError("Numéro d’essai attendu entre 1 et 999")
    return {"trial": number}


def contents(source, engine, notices, *, arch, revision, version, epoch, trial=None):
    libs = elf_dependencies(engine, arch)
    license_text = source_file(source, "LICENSE")
    if not license_text.startswith(b"MIT License") or b"Lanterne" not in license_text:
        raise ValueError("Licence MIT de Lanterne attendue")
    copyright_text = (license_text.rstrip() + b"\n\n"
                      + b"Art-Net\xe2\x84\xa2 Designed by and Copyright Artistic Licence Engineering Ltd\n\n"
                      + notices)
    info = dict(architecture=arch, version=version, revision=revision,
                source_date_epoch=epoch, engine_sha256=checksum(engine), needed=libs, **trial_metadata(trial))
    files = {
        "bin/lanterne": File(engine, 0o755),
        f"{BASE}/launch.py": File(source_file(source, "platform/linux/launch.py")),
        "share/icons/hicolor/scalable/apps/lanterne.svg": File(source_file(source, "platform/linux/lanterne.svg")),
        f"{DOC}/copyright": File(copyright_text),
        f"{DOC}/LICENSE": File(license_text),
        f"{DOC}/NOTICES.txt": File(notices),
        f"{DOC}/build.json": File((json.dumps(info, sort_keys=True, indent=2) + "\n").encode()),
    }
    for name in ARTWORK:
        files[f"{BASE}/{name}"] = File(source_file(source, name))
    files["share/pixmaps/grandfa.png"] = files[f"{BASE}/ui/grandfa-icon.png"]
    files.update(manual_pages(epoch))
    for action in ACTIONS:
        files[f"bin/lanterne-{action}"] = shell(action)
    for directory, modules in (("ui", UI), ("tools", TOOLS)):
        for module in modules:
            name = f"{directory}/{module}.py"
            files[f"{BASE}/{name}"] = File(source_file(source, name))
    if b"--docs" in files[f"{BASE}/ui/console.py"].body:
        files[f"{BASE}/ui/startup.py"] = File(source_file(source, "ui/startup.py"))
        files[f"{DOC}/docs/accueil.md"] = File(source_file(source, "docs/accueil.md"))
    for directory, names, ext in (("docs", GUIDES, "md"), ("examples", EXAMPLES, "txt")):
        for item in names:
            name = f"{directory}/{item}.{ext}"
            files[f"{DOC}/{name}"] = File(source_file(source, name))
    for item in GDTF_EXAMPLES:
        name = f"examples/{item}"
        files[f"{DOC}/{name}"] = File(source_file(source, name))
    files[f"{DOC}/README.md"] = File(f"""# GrandFA {version} · Linux {arch}

Ouvrir le pupitre avec la commande `lanterne-pupitre`. Le lancement sans argument propose de choisir un dossier de spectacle. Depuis le dossier décompressé, utiliser `./bin/lanterne-pupitre`.

- [Premiers pas sur Linux](docs/paquet-linux.md)
- [Guide du pupitre](docs/interface.md)
- [Travail en équipe](docs/liaison-equipe.md)
- [Exemples de conduites](examples/)
- [Licence MIT](LICENSE) et [notices des composants](NOTICES.txt)

Les liens vers les essais et les sources dans les guides concernent la révision `{revision}` du dépôt.
""".encode())
    return files


def payload(contents, system):
    files = contents.copy()
    for action, name in (("pupitre", "lanterne"), ("invite", "lanterne-invite"),
                         ("diagnostic", "lanterne-diagnostic")):
        files[f"share/applications/{name}.desktop"] = desktop(action, system)
    files[f"{DOC}/SHA256SUMS"] = File(inventory(files))
    return files


def directories(entries):
    return {str(parent) for name in entries for parent in PurePosixPath(name).parents if parent.parts}


def tar_gz(entries, epoch, *, deb=False):
    buffer = BytesIO()
    with gzip.GzipFile(filename="", fileobj=buffer, mode="wb", compresslevel=9, mtime=epoch) as stream:
        with tarfile.open(mode="w", fileobj=stream, format=tarfile.USTAR_FORMAT) as archive:
            for name in sorted(directories(entries) | entries.keys()):
                part = entries.get(name)
                member = tarfile.TarInfo(("./" if deb else "") + name)
                member.mtime = epoch
                member.uid = member.gid = 0
                member.uname = member.gname = "root"
                if part is None:
                    member.type = tarfile.DIRTYPE
                    member.mode = 0o755
                    archive.addfile(member)
                else:
                    member.mode = part.mode
                    member.size = len(part.body)
                    archive.addfile(member, BytesIO(part.body))
    return buffer.getvalue()


def ar_member(name, blob, epoch):
    header = f"{name:<16}{epoch:<12}{0:<6}{0:<6}{'100644':<8}{len(blob):<10}`\n".encode("ascii")
    if len(header) != 60:
        raise ValueError("En-tête Debian hors limites")
    return header + blob + (b"\n" if len(blob) % 2 else b"")


def debian(files, arch, version, maintainer, epoch):
    # deb(5). Members are plain short ar names, in mandatory order.
    entries = {"usr/" + path: part for path, part in files.items()}
    kib = len(directories(entries)) + sum((len(f.body)+1023)//1024 for f in entries.values())
    control = f"""Package: lanterne
Version: {version}
Section: utils
Priority: optional
Architecture: {arch}
Maintainer: {maintainer}
Installed-Size: {kib}
Depends: libc6 (>= 2.41), libgcc-s1, python3 (>= 3.11), python3-tk
Suggests: libasound2t64, openssl
Description: pupitre de conduite lumière et moteur DMX
 Programmation de projecteurs, séquences, temps et effets.
 Le pupitre local et le poste invité se lancent à la demande.
"""
    # Compatibility with dpkg --verify. Independent SHA-256 inventories below.
    legacy = "".join(f"{hashlib.md5(entries[name].body, usedforsecurity=False).hexdigest()}  {name}\n"
                     for name in sorted(entries))
    meta = {"control": File(control.encode()), "md5sums": File(legacy.encode())}
    return b"".join((b"!<arch>\n", ar_member("debian-binary", b"2.0\n", epoch),
                     ar_member("control.tar.gz", tar_gz(meta, epoch, deb=True), epoch),
                     ar_member("data.tar.gz", tar_gz(entries, epoch, deb=True), epoch)))


def save(output, products):
    output.mkdir(parents=True, exist_ok=True)
    if not stat.S_ISDIR(output.lstat().st_mode):
        raise ValueError("Le dossier de sortie doit être un répertoire sans lien")
    todo = []
    for name, body in products.items():
        path = output / name
        try:
            meta = path.lstat()
        except FileNotFoundError:
            todo.append((path, body))
            continue
        if (not stat.S_ISREG(meta.st_mode) or meta.st_size != len(body)
                or path.read_bytes() != body):
            raise ValueError(f"Produit différent déjà présent · {name}")
    # The checksum list is the final item. Never replace an earlier package.
    for path, body in todo:
        with path.open("xb", buffering=0) as stream:
            try:
                if stream.write(body) != len(body):
                    raise OSError("Écriture partielle du paquet")
                os.fsync(stream.fileno())
            except OSError:
                # Compare while still open. exFAT can change the inode of a
                # new file on close. Never unlink a concurrent replacement.
                try:
                    if os.path.samestat(path.lstat(), os.fstat(stream.fileno())):
                        path.unlink()
                except OSError:
                    pass
                raise
    return tuple(output / name for name in products)


def package(*, source, engine, notices, output, arch, revision, version=None, epoch=0,
            maintainer=DEFAULT_MAINTAINER, trial=None):
    source, engine, notices, output = map(Path, (source, engine, notices, output))
    if not stat.S_ISDIR(source.lstat().st_mode):
        raise ValueError("Fournir le dossier extrait d’une révision Git")
    if not re.fullmatch(r"(?:[0-9a-f]{7,40}|[0-9a-f]{64})", revision):
        raise ValueError("Révision Git hexadécimale minuscule attendue")
    if arch not in TARGETS:
        raise ValueError("Architecture attendue amd64 ou arm64")
    if type(epoch) is not int or not 0 <= epoch <= 0xffffffff:
        raise ValueError("Date de construction hors limites")
    if (not maintainer.isprintable() or len(maintainer) > 160
            or not re.fullmatch(r"[^<>]+ <[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+>", maintainer)):
        raise ValueError("Responsable attendu au format Nom <adresse>")
    project = tomllib.loads(source_file(source, "Cargo.toml").decode()).get("package", {})
    if (not isinstance(project, dict) or project.get("name") != "lanterne"
            or project.get("license") != "MIT" or not isinstance(project.get("version"), str)):
        raise ValueError("Définition Cargo de Lanterne sous licence MIT attendue")
    if version is None:
        version = project["version"] + f"+{SNAPSHOT_PREFIX}{epoch}.git{revision[:12]}"
    if len(version) > 64 or not re.fullmatch(r"[0-9][A-Za-z0-9.+~]*(?:-[A-Za-z0-9+.~]+)?", version):
        raise ValueError("Version de paquet Debian incorrecte")
    stem = f"lanterne_{version}_{arch}"
    files = contents(source, read(engine, 64*MIB, text=False), read(notices, 16*MIB),
                     arch=arch, revision=revision, version=version, epoch=epoch, trial=trial)
    portable = {f"{stem}/{name}": item for name, item in payload(files, False).items()}
    products = {
        stem + ".tar.gz": tar_gz(portable, epoch),
        stem + ".deb": debian(payload(files, True), arch, version, maintainer, epoch),
    }
    products[stem + ".sha256"] = inventory({name: File(data) for name, data in products.items()})
    return save(output, products)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source", type=Path, required=True, help="racine extraite par git archive")
    parser.add_argument("--engine", type=Path, required=True, help="moteur GNU/Linux release de cette révision")
    parser.add_argument("--arch", choices=tuple(TARGETS), required=True)
    parser.add_argument("--revision", required=True, help="identifiant hexadécimal de la révision")
    parser.add_argument("--notices", type=Path, required=True, help="notices UTF-8 des composants fournis")
    parser.add_argument("--output", type=Path, required=True, help="dossier de destination")
    parser.add_argument("--trial", type=int, help="numéro de l’essai local")
    parser.add_argument("--version", help="version Debian explicite, par défaut version Cargo + snapshot daté + révision")
    parser.add_argument("--epoch", type=int, default=os.environ.get("SOURCE_DATE_EPOCH", "0"),
                        help="date Unix en secondes, par défaut SOURCE_DATE_EPOCH ou 0")
    parser.add_argument("--maintainer", default=DEFAULT_MAINTAINER, help="responsable du paquet local")
    args = parser.parse_args(argv)
    try:
        for product in package(**vars(args)):
            print(product)
    except (OSError, ValueError, SyntaxError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
