"""Inventaire statique des points d'ouverture de fenêtres du pupitre.

Un résultat positif prouve le passage par un cadre déclaré dans le code.
La visibilité, les fontes et les interactions nécessitent une revue à l'écran.
Aucun module de l'application, interpréteur graphique, moteur ou pilote importé.
"""
import ast
from collections import Counter
from pathlib import Path
import re

UI = Path(__file__).resolve().parents[1] / "ui"
PAINT = {"fixture_add", "mcp_panel", "usb_link", "net_ola", "rdm"}


def words(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(words(v) if isinstance(v, ast.Constant) else "…" for v in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return words(node.left) + "…"
    return ""


def text(node):
    return re.sub(r"\s+", " ", words(node)).removeprefix("GrandFA / ").strip().strip("/").strip()


def walk(node, context=()):
    scope = (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    if isinstance(node, scope):
        context = context + (node.name,)
    if isinstance(node, ast.ClassDef) and any(ast.unparse(b) == "tk.Toplevel" for b in node.bases):
        yield node, context, "tk.Toplevel"
    if isinstance(node, ast.Call):
        func = node.func
        called = (ast.unparse(func) if isinstance(func, ast.Attribute)
                  and isinstance(func.value, ast.Name) else "")
        if called in ("tk.Tk", "tk.Toplevel", "simpledialog.askstring", "simpledialog.askinteger"):
            yield node, context, called
    for child in ast.iter_child_nodes(node):
        yield from walk(child, context)


def inspect_file(path):
    raw = path.read_text(encoding="utf-8")
    if not any(t in raw for t in ("Toplevel", "tk.Tk(", "simpledialog.")):
        return
    tree = ast.parse(raw, filename=str(path))
    titles = sorted((node.lineno, text(node.args[0])) for node in ast.walk(tree)
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr in ("title", "wm_title") and node.args)
    openings = sorted(walk(tree), key=lambda r: r[0].lineno)
    for i, (node, context, method) in enumerate(openings):
        name = path.stem
        line = node.lineno
        end = next((v.lineno for v, _, kind in openings[i+1:] if kind == "tk.Toplevel"), 10**8)
        title = next((title for num, title in titles if line <= num < end and title), "")
        area = ".".join(t for t in context if t != "__init__")
        category = "Cadre commun"
        if name == "gdtf_linked" and not title:
            title = "Canaux liés"
        if method.startswith("simpledialog."):
            title = text(node.args[0]) or ("Affectation d’exécuteur" if name == "wing" else "")
            category = "Saisie"
            if "desk_prompt as simpledialog" not in raw:
                raise ValueError(f"Saisie sans habillage dans {path.name}:{line}")
        elif method == "tk.Tk":
            if name == "console":
                category, title = "Racine", "Accueil et Diagnostic DMX" if line == min(v.lineno for v, _, c in openings if c == "tk.Tk") else "Réouverture de spectacle"
            elif name == "invite":
                category, title = "Racine", "Poste invité"
            else:
                raise ValueError("Nouvelle racine à examiner "+name)
        elif name == "surface_displays":
            category = "Écran secondaire"
            if "_grandfa_display = True" not in raw:
                raise ValueError("Le cadre secondaire doit rester piloté par la surface")
        elif name in PAINT:
            category = "Bandeau intégré"
            paint = (UI/"fixture_form.py").read_text() if name == "fixture_add" else raw
            if "_grandfa_paint =" not in raw or '"×"' not in paint:
                raise ValueError("Bandeau ou fermeture manquants dans "+name)
        elif name == "workspaces":
            category = "Cadre sur grille"
            if "_grandfa_grid_bar = True" not in raw:
                raise ValueError("Ligne du bandeau non réservée")
        if method == "tk.Toplevel" and isinstance(node, ast.Call):
            if any(kw.arg == "class_" for kw in node.keywords):
                raise ValueError(f"Classe de fenêtre personnalisée dans {path.name}:{line}")
        yield dict(file=path.name, line=line, method=method, context=area,
                   title=title or area or name, category=category)


def inventory():
    checks = {
        "appearance": ("desk_chrome.install(root)",),
        "console": ("appearance.install(root)", "desk_chrome.Frame(root, back=self.switch_surface)"),
        "team_guest": ("appearance.install(root)", "desk_chrome.attach(root)"),
        "desk_prompt": ("chrome.attach(self)", "self.bind(\"<Escape>\", self.cancel)"),
        "desk_chrome": ('bind_class("Toplevel", "<Map>"', 'text="×"', "request_close(w)",
                        "_resize_corner()", "self.drag.apply"),
        "surface_frames": ("frame:move:", "resize:", "frame:close:"),
    }
    for name, tokens in checks.items():
        source = (UI/(name+".py")).read_text(encoding="utf-8")
        for token in tokens:
            if token not in source:
                raise ValueError(f"Contrat à vérifier dans {name}.py pour {token!r}")
    return tuple(r for p in sorted(UI.glob("*.py")) if not p.name.startswith("._") for r in inspect_file(p))


if __name__ == "__main__":
    records = inventory()
    for entry in records:
        print("{file}:{line}   {category}   {title}".format(**entry))
    print(dict(Counter(r["category"] for r in records)))
