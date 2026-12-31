"""Vérifier le poste Lanterne depuis une copie de travail, sans ouvrir de spectacle."""
import argparse
import importlib
import importlib.util
import json
import os
from pathlib import Path
import queue
import re
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import zlib

ROOT = Path(__file__).resolve().parents[1]
PAGES = (
    "surface_preset_pools surface_pool_grid surface_cie surface_book gel_library surface_fixture_types user_fixtures fixture_review surface_phaser_store surface_preset_layout surface_preset_strip surface_frames surface_pool_actions fixture_files effect_catalog effect_motion surface_effects fixture_catalog fixture_ofl_import fixture_ofl_projection fixture_ofl_update show_recent "
    "usb_detection usb_fixture interface_catalog interface_routes interface_picker fixture_library par_example plateau_example build_info fixture_ofl fixture_supplement fixture_maker desk_chrome desk_prompt fixture_qxf fixture_qxf_data fixture_pixels fixture_storm fixture_edit fixture_form fixture_add "
    "mcp_link mcp_server mcp_panel mcp_desk mcp_sequences rdm_devices rdm "
    "console reattach desk_view surface_steps surface_widths surface_speed surface_phase surface_time_link surface_timing mvr_symbols surface_encoder_feed surface_encoders surface_grid_setup surface_align surface_numeric_pad surface_cue_number surface_renumber surface_renumber_panel cue_lists show_catalog show_launch backup_view brand desk_welcome surface_autocreate surface_labels surface_group_creator surface_preset_creator surface_swatches surface_mapper surface_patch surface_recipes surface_timeline surface_displays surface_arrange surface_multiview surface_windows surface_content surface_dmx selection_tools surface_selection surface_dimmer surface_quickeys surface_extension surface_layout surface_spread surface_display_state surface_display surface_assign surface_assign_data surface_handles surface_operator surface_playback_controls surface_masters surface_audition surface_filter surface_menu surface_network surface_guard surface_clock surface_color surface_sequence surface surface_executor surface_keys surface_layer_view surface_number surface_panels surface_screen surface_sheet surface_sheet_settings surface_layers surface_macros surface_stage surface_phaser surface_paint desk_keys surface_individual surface_presets surface_programmer surface_playbacks surface_views surface_data surface_commands surface_typing surface_recent surface_fast surface_time_controls usb_link port_overview render_meter render_status live_save direct_load appearance startup local_files show_settings show_copy show_copy_ui av_sync syncbench rehearsal dmx_feed dmx_wall net_ola net_timing net_sync net_sacn_sync net_sacn_send profiles sceneio exchange exchange_out gdtf_cells gdtf_ranges gdtf_catalog gdtf_compat gdtf_program gdtf_picker gdtf_linked gdtf_links gdtf_projection gdtf_targets gdtf_blocks importer workspace_displays workspaces "
    "stage scene3d scene_render scene_masks scene_optics scene_photometry scene_aim mvr_aim mvr_objects show timeline latency pattern motion motion_points tap oscquery query_catalog mapper_link mapper_metrics mapper_files mapper_bindings mapper_arguments mapper_cues mapper_plan mapper_contracts mapper_rehearsal mapper_remap mapper_feedback pixel_routes mapper_review mapper_midi midi_remap midi_ports tempo mtc_send mtc_report net_dmx osc_ports line_time layouts action_editor action_variants action_series action_series_dialog action_diff extensions history recovery "
    "calibration calibration_batch cluster cluster_rate collaboration team_transport team_host team_guest team_models team_series invite cues loadcue sequence_rate tracking gridview grid_cells mix override_status overrides parts playtrack patchbay patch_bulk patch_profiles programmer palettes preset_refs preset_batch recipes recipe_batch recipe_dependencies recipe_share remotes routes route_mix touch touch_win wing wing_guard"
).split()
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class Blocked(Exception):
    """Diagnostic présentable sans divulguer un chemin ni le contenu du moteur."""


def result(name, state, detail):
    return {"controle": name, "etat": state, "detail": detail}


def default_engine(root, system):
    return root / "target" / "release" / ("lanterne.exe" if system == "nt" else "lanterne")


def _cache_directory(ui):
    """With -B, a missing local cache should stay absent throughout the probe."""
    if sys.pycache_prefix is not None:
        return True  # An external prefix needs individual path checks.
    try:
        mode = (ui / "__pycache__").lstat().st_mode
    except FileNotFoundError:
        return False
    if not stat.S_ISDIR(mode):
        raise Blocked("Dossier de cache du pupitre lié ou invalide.")
    return True


# Fixed codes only. Progress can explain a timeout, never validate a probe.
_STEPS = {
    "tk": "ouverture de Tk",
    "sources": "contrôle des sources",
    "imports": "chargement des modules",
    "desk": "construction du pupitre",
    "entry": "essai de saisie",
    "close": "fermeture de Tk",
}


def _progress(step):
    if sys.stderr is not None:
        try:
            print(f"LANTERNE-TK {step}", file=sys.stderr, flush=True)
        except (OSError, ValueError):
            pass


def _expired(raw):
    message = "Le test isolé du pupitre a dépassé 12 s."
    if isinstance(raw, bytes) and len(raw) <= 4096:
        # Ignore platform noise and an incomplete tail, e.g. if killed mid-write.
        lines = raw.replace(b"\r\n", b"\n").split(b"\n")[:-1]
        received = [line for line in lines if line.startswith(b"LANTERNE-TK ")]
        expected = [f"LANTERNE-TK {s}".encode("ascii") for s in _STEPS]
        if received and received == expected[:len(received)]:
            name = tuple(_STEPS.values())[len(received)-1]
            return Blocked(f"{message} Dernière étape signalée — {name}.")
    return Blocked(f"{message} Vérifier Python et Tk.")


def _silent(step):
    pass


def load_pages(progress=_silent):
    progress("sources")
    ui = ROOT / "ui"
    pages = PAGES + (["supervisor_windows"] if os.name == "nt" else ["supervisor"])
    if not ui.is_dir() or ui.resolve() != ui or len(set(pages)) != len(pages):
        raise Blocked("Dossier du pupitre absent, lié ou inventaire incohérent.")
    sys.path.insert(0, str(ui))
    # Vérifier toutes les origines avant le premier import, y compris celles
    # que console charge indirectement. -B interdit l’écriture, pas la lecture
    # d’un ancien .pyc de même date et de même taille que la nouvelle source.
    page = "console"
    try:
        # On unmodified packages the cache directory is absent. Avoid
        # issuing three redundant stat calls per missing bytecode file.
        check_cache = _cache_directory(ui) or not sys.dont_write_bytecode
        for page in pages:
            source = ui / (page + ".py")
            spec = importlib.util.find_spec(page)
            if (not stat.S_ISREG(source.lstat().st_mode) or not spec or not spec.has_location
                    or Path(spec.origin) != source):
                raise Blocked(f"Source manquante ou conflit au chargement de ui/{page}.py.")
            if not check_cache:
                continue
            cache = Path(spec.cached) if spec.cached else None
            if cache and (cache.is_symlink() or cache.parent.is_symlink()):
                raise Blocked(f"Cache lié au chargement de ui/{page}.py.")
            if cache and cache.is_file():
                code = compile(source.read_bytes(), str(source), "exec", dont_inherit=True)
                if spec.loader.get_code(page) != code:
                    raise Blocked(f"Le cache de ui/{page}.py ne correspond pas à sa source.")
        progress("imports")
        for page in pages:
            module = importlib.import_module(page)
            if Path(module.__file__) != ui / (page + ".py"):
                raise Blocked(f"Conflit de nom au chargement de ui/{page}.py.")
        if not check_cache and _cache_directory(ui):
            raise Blocked("Le cache du pupitre a changé pendant le diagnostic. Relancer le contrôle.")
    except (ImportError, SyntaxError, OSError, AttributeError, TypeError, ValueError, EOFError):
        raise Blocked(f"Chargement impossible de ui/{page}.py ou de ses dépendances.") from None
    return sys.modules["console"], set(pages)


def desktop(progress=_silent):
    """Exécuté dans un interpréteur isolé avec le dossier fictif pour seul spectacle."""
    progress("tk")
    try:
        import tkinter as tk
        from tkinter import ttk
    except (ImportError, OSError):
        raise Blocked("Tkinter ou ttk manque dans ce Python. Prévoir Tk 8.6 ou plus récent.") from None
    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError:
        raise Blocked("Tk ne démarre pas. Vérifier les bibliothèques Tcl/Tk et la session graphique.") from None
    try:
        version = root.tk.call("package", "provide", "Tk")
        if int(root.tk.call("package", "vcompare", version, "8.6")) < 0:
            raise Blocked(f"Tk {version} détecté. Prévoir Tk 8.6 ou plus récent.")
        console, expected = load_pages(progress)
        progress("desk")
        callbacks = []
        root.report_callback_exception = lambda *_: callbacks.append(True)
        console.Desk(root, Path.cwd())
        progress("entry")
        entry = ttk.Entry(root)
        entry.insert(0, "Éclairage")
        root.update_idletasks()
        if callbacks or root.state() != "withdrawn" or entry.get() != "Éclairage":
            raise Blocked("Échec de création du pupitre masqué ou de la saisie en français.")
        # Une dépendance importée indirectement depuis l’extraction peut
        # manquer à l’inventaire commun, donc être absente du paquet livré.
        ui = ROOT / "ui"
        loaded = {name for name, module in sys.modules.copy().items()
                  if isinstance(path := getattr(module, "__file__", None), str)
                  and Path(path).is_relative_to(ui)}
        if loaded != expected:
            raise Blocked("Inventaire incohérent des modules chargés dans ui/. Vérifier la version du pupitre.")
        width, height = root.minsize()
        items = [result("pupitre", "ok", f"Tk {version}, pupitre masqué et {len(loaded)} modules chargés.")]
        if root.winfo_screenwidth() < width or root.winfo_screenheight() < height:
            items.append(result("affichage", "attention",
                                f"Le pupitre demande au moins {width} × {height} points sur ce poste."))
        return items
    except tk.TclError:
        raise Blocked("Un composant du pupitre est incompatible avec ce Tk.") from None
    finally:
        progress("close")
        root.destroy()


def tk_child():
    try:
        if sys.platform == "darwin" and getattr(sys, "_lanterne_bundle", False):
            import signal
            if signal.getsignal(signal.SIGPIPE) != signal.SIG_IGN:
                raise Blocked("Une déconnexion risque de fermer le pupitre. Vérifier le lanceur Mac.")
        items = desktop(_progress)
    except Blocked as exc:
        items = [result("pupitre", "bloquant", str(exc))]
    print(json.dumps(items, ensure_ascii=True))


def child_results(raw):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError
        return obj

    invalid = "Résultat incomplet ou incohérent du pupitre isolé. Vérifier son installation."
    try:
        if len(raw) > 8192:
            raise ValueError
        rows = json.loads(raw, object_pairs_hook=unique)
    except (TypeError, ValueError, RecursionError):
        raise Blocked(invalid) from None
    if (not isinstance(rows, list) or len(rows) not in (1, 2)
            or any(not isinstance(row, dict) or set(row) != {"controle", "etat", "detail"}
                   or not isinstance(row["detail"], str) or not row["detail"].strip()
                   or not row["detail"].isprintable() for row in rows)):
        raise Blocked(invalid)
    first = rows[0]
    if first["controle"] != "pupitre" or first["etat"] not in ("ok", "bloquant"):
        raise Blocked(invalid)
    if first["etat"] == "ok":
        version = re.fullmatch(
            r"Tk ([0-9]{1,4})\.([0-9]{1,4})(?:\.[0-9]+)*(?:[ab][0-9]+)?, "
            rf"pupitre masqué et {len(PAGES)+1} modules chargés\.", first["detail"])
        if not version or (int(version[1]), int(version[2])) < (8, 6):
            raise Blocked(invalid)
    if len(rows) == 2 and (first["etat"] != "ok" or rows[1]["controle"] != "affichage"
                           or rows[1]["etat"] != "attention"):
        raise Blocked(invalid)
    return rows


def probe_desktop(folder):
    # Isoler un éventuel arrêt natif de Tk. -I empêche aussi la lecture des
    # profils personnels Python/Tk du compte pendant la construction du pupitre.
    command = [sys.executable, "-I", "-S", "-B", "-X", "utf8", "-c",
               "import runpy,sys; runpy.run_path(sys.argv[1])['tk_child']()", str(Path(__file__).resolve())]
    if getattr(sys, "_lanterne_bundle", False):
        # The macOS app embeds CPython. Its entry point accepts no -c or
        # external script and knows only this dedicated internal operation.
        command = [sys.executable, "--diagnostic-child"]
    deadline = time.monotonic() + 12
    try:
        run = subprocess.run(command, cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, timeout=12, check=True, creationflags=NO_WINDOW)
        if time.monotonic() >= deadline:
            raise _expired(run.stderr)
        return child_results(run.stdout)
    except subprocess.TimeoutExpired as exc:
        raise _expired(exc.stderr) from exc
    except subprocess.CalledProcessError as exc:
        # Display only the exit code. A command or its output can contain paths.
        raise Blocked(f"Le test du pupitre a quitté avec le code {exc.returncode}. Vérifier Python et Tk.") from exc
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise Blocked("Impossible de lancer le test du pupitre. Vérifier les droits du programme.") from exc


def transport(system, runtime=Path("/tmp")):
    if system == "nt":
        return result("liaison", "attention",
                      "Canaux nommés Windows. Le détachement et la reprise exigent un volume local compatible. "
                      "La reprise de session doit être qualifiée sur ce poste.")
    if system != "posix":
        raise Blocked("Système de bureau non pris en charge par cette vérification.")
    try:
        import fcntl
        if not hasattr(fcntl, "flock") or not hasattr(socket, "AF_UNIX"):
            raise Blocked("La liaison locale nécessite flock et AF_UNIX.")
        private = runtime / f"lanterne-{os.getuid()}"
        try:
            meta = private.lstat()
        except FileNotFoundError:
            if not runtime.is_dir() or not os.access(runtime, os.W_OK | os.X_OK):
                raise Blocked("Impossible de créer le dossier privé du superviseur dans /tmp.") from None
        else:
            if (not stat.S_ISDIR(meta.st_mode) or meta.st_uid != os.getuid()
                    or stat.S_IMODE(meta.st_mode) != 0o700):
                raise Blocked("Le dossier de session du superviseur doit appartenir au compte et être privé (0700).")
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM):
            pass
    except (ImportError, AttributeError, OSError) as exc:
        raise Blocked("Prérequis indisponibles pour le superviseur Unix local.") from exc
    return result("liaison", "ok", "Prérequis du superviseur Unix présents. Aucune session créée.")


# Le témoin DMX est asynchrone. Ne passer à CLEAR puis LOAD qu’après les
# 512 octets attendus de chaque état, sous une seule échéance de six secondes.
EMPTY = "page=1 patch=0 sélection=[] programmer=0 master=65535"
LOADED = "page=1 patch=1 sélection=[1] programmer=1 master=65535"
PATTERN = "PATTERNVIEW #37 id=1 exists=0 selection=1 speeds="
ORDERS = (
    ("STATUS", EMPTY + " blind=false relative=0  revision=0 autosave=off"),
    ("PATCH 1 1 1 DIM16", "PATCH 1 1 1 DIM16"), ("SELECT 1", "SELECT 1"),
    ("SET DIM 4660", "SET DIM 4660"), ("SAVE", "SAVE revision=3"),
    ("SET DIM 258", "SET DIM 258"), ("SAVE", "SAVE revision=4"),
    ("CLEAR", "CLEAR"), ("LOAD", "LOAD lecture arrêtée revision=6"),
    ("STATUS", LOADED + " blind=false relative=0  revision=6 autosave=off"),
    ("PATTERNVIEW 1 37", PATTERN + ",".join(["100"] * 16) + " revision=6"),
)
LEVEL = "0102" + "00" * 510
FRAME = re.compile(r"FRAME (0|[1-9][0-9]{0,19}) 1 ([0-9A-Fa-f]{1024})")
INVALID = object()


def read_engine(stream, replies):
    # Une file bornée fonctionne aussi avec les tubes anonymes Windows.
    with stream:
        while True:
            try:
                raw = stream.readline(4097)
                line = INVALID if raw else None
                if raw.endswith(b"\n") and len(raw) <= 4096:
                    text = raw[:-1].removesuffix(b"\r")
                    if b"\r" not in text:
                        line = text.decode("utf-8")
            except (UnicodeError, OSError):
                line = INVALID
            try:
                replies.put_nowait(line)
            except queue.Full:
                return
            if line is None or line is INVALID:
                return


def read_frame(response):
    frame = FRAME.fullmatch(response) if isinstance(response, str) else None
    if not frame or int(frame[1]) > 2**64 - 1:
        raise Blocked("Trame DMX locale incomplète ou illisible.")
    return int(frame[1]), frame[2]


def check_replies(replies, seconds=6, *, send=None):
    end = time.monotonic() + seconds
    n, latest = 0, -1
    # La relecture seule accepte les transcriptions compactes du banc.
    # Un moteur lancé par ce diagnostic doit produire le format complet.
    compact = {}
    stages = ((7, LEVEL), (8, "00" * 512), (len(ORDERS), LEVEL)) if send else ((len(ORDERS), LEVEL),)
    for stop, target in stages:
        if send:
            send("".join(command + "\n" for command, _ in ORDERS[n:stop]).encode("ascii"))
        unexpected = False
        while True:
            waiting = n == stop
            stage = "trame DMX locale" if waiting else ORDERS[n][0].split()[0]
            try:
                remaining = end - time.monotonic()
                if remaining <= 0:
                    raise queue.Empty
                response = replies.get(timeout=remaining)
                if time.monotonic() >= end:
                    raise queue.Empty
            except queue.Empty:
                if unexpected:
                    raise Blocked("La trame DMX locale ne restitue pas le gradateur attendu.") from None
                raise Blocked(f"Réponse absente pendant le contrôle « {stage} ». Vérifier la boucle UDP locale.") from None
            if not isinstance(response, str):
                raise Blocked(f"Moteur interrompu ou réponse UTF-8 illisible pendant « {stage} ».")
            if response.startswith("FRAME "):
                stamp, levels = read_frame(response)
                matches = waiting and stamp > latest and levels == target
                latest = max(stamp, latest)
                if matches:
                    break
                unexpected = waiting
                continue
            if waiting:
                raise Blocked("Réponse inattendue avant la trame DMX locale.")
            if not send and n == 0 and response == "OK " + EMPTY:
                compact = {0: EMPTY, 9: LOADED, 10: PATTERN + "100 revision=6"}
            if response != "OK " + compact.get(n, ORDERS[n][1]):
                if stage in ("SAVE", "LOAD") and response.startswith("ERR "):
                    raise Blocked(f"Échec de {stage} dans le dossier fictif. Vérifier le support et les droits d’écriture.")
                if stage == "STATUS" and n:
                    raise Blocked("Le pupitre ne retrouve pas l’état enregistré après le rechargement.")
                raise Blocked(f"Réponse incompatible pendant « {stage} ». Vérifier la version du moteur.")
            n += 1


def stop_engine(child):
    sent = False
    if child.poll() is None:
        try:
            child.stdin.write(b"QUIT\n")
            child.stdin.flush()
            sent = True
        except OSError:
            pass
    try:
        code = child.wait(timeout=3)
        # Une sortie spontanée à zéro ne confirme pas le traitement de QUIT.
        return None if not sent and code == 0 else code
    except subprocess.TimeoutExpired:
        child.kill()
        try:
            child.wait(timeout=3)
        except subprocess.TimeoutExpired:
            raise Blocked("Arrêt du moteur d’essai impossible à confirmer.") from None
        raise Blocked("Le moteur d’essai ne répond pas à QUIT. Son arrêt a été forcé.") from None
    finally:
        try:
            child.stdin.close()
        except OSError:
            pass


def native_image(path, platform):
    """Limiter le contrôle aux images natives, sans lancer d'interpréteur de scripts."""
    with path.open("rb") as stream:
        magic = stream.read(4)
    if platform == "win32":
        return path.suffix.lower() == ".exe" and magic.startswith(b"MZ")
    if platform == "darwin":
        return magic.hex() in {"cffaedfe", "feedfacf", "cafebabe", "cafebabf", "bebafeca", "bfbafeca"}
    return magic == b"\x7fELF"


def check_shutdown(code, reader, replies):
    if code is None:
        raise Blocked("Le moteur d’essai s’est arrêté avant l’envoi de QUIT.")
    if code != 0:
        raise Blocked(f"Arrêt du moteur avec le code {code}.")
    # QUIT ne renvoie pas de reçu. Seules des trames en vol peuvent encore
    # précéder la fin du flux. Une erreur tardive doit bloquer le diagnostic.
    if reader.is_alive():
        raise Blocked("Fermeture de la liaison du moteur non confirmée.")
    while True:
        try:
            tail = replies.get_nowait()
        except queue.Empty:
            raise Blocked("Fin de réponse du moteur absente.") from None
        if tail is None:
            break
        if not isinstance(tail, str) or not tail.startswith("FRAME ") or read_frame(tail)[1] != LEVEL:
            raise Blocked("Réponse inattendue après le contrôle de la trame DMX.")


def check_journals(folder):
    prefix = b"PATCH 1 1 1 DIM16\nSELECT 1\nSET DIM 4660\n"
    for name, tail in (("show.journal", b"SET DIM 258\nEND 4\n"), ("show.journal.bak", b"END 3\n")):
        path = folder / name
        body = prefix + tail
        checksum = zlib.crc32(b"LANTERNE 1\n" + body)
        expected = f"LANTERNE 2 CRC32 {checksum:08X}\n".encode("ascii") + body
        if path.is_symlink() or not path.is_file() or path.stat().st_size != len(expected):
            raise Blocked("Journal fictif ou copie de secours absent ou incorrect.")
        if path.read_bytes() != expected:
            raise Blocked("La sauvegarde et sa copie de secours ne correspondent pas à l’essai.")


def probe_engine(path, folder):
    if not path.is_file():
        raise Blocked("Moteur absent. Vérifier le fichier indiqué ou extraire de nouveau le paquet complet.")
    path = path.resolve(strict=True)
    if not os.access(path, os.X_OK):
        raise Blocked("Le moteur ne peut pas être exécuté. Vérifier les droits du fichier et du volume.")
    if not native_image(path, sys.platform):
        raise Blocked("Le format du moteur ne correspond pas à ce système de bureau.")
    try:
        child = subprocess.Popen([str(path)], cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    except OSError as exc:
        raise Blocked("Démarrage du moteur impossible. Vérifier système, architecture et droits.") from exc
    replies = queue.Queue(maxsize=96)
    reader = threading.Thread(target=read_engine, args=(child.stdout, replies), daemon=True)

    def send(batch):
        child.stdin.write(batch)
        child.stdin.flush()

    try:
        reader.start()
        check_replies(replies, send=send)
    except OSError:
        raise Blocked("Le moteur a fermé la liaison avant la fin de la vérification.") from None
    finally:
        try:
            code = stop_engine(child)
        finally:
            if reader.ident is not None:
                reader.join(timeout=1)
    check_shutdown(code, reader, replies)
    check_journals(folder)
    return result("moteur", "ok",
                  "Liaison UTF-8, trame DMX 512, deux sauvegardes, copie de secours, rechargement et arrêt.")


def verify(engine, scratch, version=sys.version_info):
    results = []
    supported = version[:2] >= (3, 10)
    results.append(result("python", "ok" if supported else "bloquant",
                          f"Python {version[0]}.{version[1]}." if supported else "Python 3.10 ou plus récent requis."))
    try:
        results.append(transport(os.name))
    except Blocked as exc:
        results.append(result("liaison", "bloquant", str(exc)))
    try:
        scratch.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="poste-", dir=scratch) as work:
            folder = Path(work)
            if supported:
                try:
                    results.extend(probe_desktop(folder))
                except Blocked as exc:
                    results.append(result("pupitre", "bloquant", str(exc)))
            try:
                results.append(probe_engine(engine, folder))
            except Blocked as exc:
                results.append(result("moteur", "bloquant", str(exc)))
            except (OSError, RuntimeError):
                results.append(result("moteur", "bloquant", "Vérifier l’accès au binaire et aux fichiers d’essai."))
    except OSError:
        results.append(result("stockage", "bloquant",
                              "Vérifier les droits de création et de retrait dans le dossier temporaire de diagnostic."))
    return {"pret": all(item["etat"] != "bloquant" for item in results), "controles": results}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, default=default_engine(ROOT, os.name),
                        help="chemin du moteur Lanterne de confiance à exécuter")
    parser.add_argument("--json", action="store_true", help="diagnostic structuré")
    args = parser.parse_args(argv)
    report = verify(args.engine, ROOT / ".tmp")
    return display(report, args.json)


def display(report, structured=False, window=False, *, parent=None):
    lines = [f"[{item['etat'].upper()}] {item['controle']} · {item['detail']}"
             for item in report["controles"]]
    conclusion = ("Poste prêt pour les essais locaux." if report["pret"]
                  else "Poste à corriger avant le lancement.")
    if window:
        try:
            import tkinter as tk
            from tkinter import messagebox
        except (ImportError, OSError):
            window = False
        if window:
            try:
                root = parent if parent is not None else tk.Tk()
                if parent is None:
                    root.withdraw()
                try:
                    show = messagebox.showinfo if report["pret"] else messagebox.showerror
                    show("GrandFA · Diagnostic du poste", conclusion+"\n\n"+"\n\n".join(lines), parent=root)
                finally:
                    if parent is None:
                        root.destroy()
            except tk.TclError:
                window = False
    if not window and sys.stdout is not None:
        if structured:
            print(json.dumps(report, ensure_ascii=True))
        else:
            print(*lines, conclusion, sep="\n")
    return 0 if report["pret"] else 1


def packaged_main(engine, argv=None, *, parent=None):
    """Verify a bundled engine without storing anything in the installation."""
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--json", action="store_true", help="diagnostic structuré")
    mode.add_argument("--window", action="store_true", help="résultats dans une fenêtre")
    args = parser.parse_args(argv)
    try:
        with tempfile.TemporaryDirectory(prefix="lanterne-diagnostic-") as scratch:
            report = verify(Path(engine), Path(scratch))
    except OSError:
        report = {"pret": False, "controles": [
            result("stockage", "bloquant", "Espace de diagnostic temporaire indisponible.")]}
    return display(report, args.json, args.window, parent=parent)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    raise SystemExit(main())
