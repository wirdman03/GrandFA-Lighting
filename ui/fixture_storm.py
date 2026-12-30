"""Canaux DMX de la série STORM. Ordre et largeur selon les tables Aputure.

Les réglages de menu, valeurs de démarrage et macros ne sont pas envoyés.
Les tables de la série X et de la série C ont des numéros de profils distincts.
"""

REFERENCES = {
    "AP-ST-C13": "https://docs.aputure.com/hubfs/Knowledge%20Base/Aputure/STORM%2080c/manuals/STORM%201000c%20%26%2080c%20DMX%20Profile%20Specification%20V1.3.pdf",
    "AP-ST-X15": "https://help.aputure.com/hubfs/Knowledge%20Base/Aputure/STORM%201200x/documents/STORM%201200x%20DMX%20Profile%20Specification%20V1.5.pdf",
    "AP-ST-X11": "https://docs.aputure.com/hubfs/Knowledge%20Base/Aputure/STORM%20700x/documents/STORM%20700x%20400x%20DMX%20Profile%20Specification%201.1.pdf",
}

# Une entrée en minuscules est un auxiliaire nommé. Les canaux de contrôle,
# sélection, déclenchement et paramètres FX sont toujours sur un seul octet.
_AUX = {
    "gm": "teinte vert / magenta", "rgb": "transition vers RGB",
    "xy": "transition vers xy", "x": "coordonnée x", "y": "coordonnée y",
    "h": "teinte", "s": "saturation", "marque": "fabricant du filtre",
    "serie": "série de filtres", "gel": "référence du filtre",
    "fx": "transition vers effets", "trigger": "déclenchement",
    "choix": "choix de l’effet", "freq": "fréquence", "var": "variable",
}
_CONTROL = ("STROBE", "CONTROL", "FAN")
_CCT = ("DIM", "CCT", "gm")
_XY = ("DIM", "x", "y")
_MIX = _CCT + ("xy", "x", "y")
_RGB = ("R", "G", "B")
_FULL = _CCT + ("rgb",) + _RGB
_HSIC = _CCT + ("h", "s")
_FX = ("fx", "trigger", "choix")


def _mode(ref, model, version, number, title, fine, base, tail, control):
    mapping = []
    notes = [version]
    cursor = 1
    aux = 0
    if control:
        title += " + Control"
        tail += _CONTROL
    for i, field in enumerate(base + tail):
        pair = fine and i < len(base) and field != "COLOR"
        if field in _AUX or field.startswith("param"):
            aux += 1
            if aux > 16:
                raise ValueError("Trop d'auxiliaires pour ce profil STORM")
            attr = f"AUX{aux}"
            if field in _AUX:
                notes.append(f"{attr} {_AUX[field]}")
            elif field == "param1":
                last = aux + sum(a.startswith("param") for a in tail) - 1
                notes.append(f"{attr} à AUX{last} paramètres de l’effet")
        else:
            attr = field
        assigned = f"{cursor}+{cursor+1}" if pair else str(cursor)
        mapping.append(attr + "=" + assigned)
        cursor += 1 + int(pair)
    if "trigger" in tail:
        notes.append("Effets clignotants possibles. Conserver le déclenchement à zéro au repos.")
    if control:
        notes.append("Laisser CONTROL et STROBE à zéro au repos. FAN commande la ventilation.")
    if "DIM" not in base:
        notes.append("Gradateur virtuel")
    width = cursor - 1
    name = f"P{number:02d} · {title} · {16 if fine else 8} bits · {width} CH"
    return "Aputure", model, name, ",".join(mapping), " · ".join(notes), "Aputure", ref


# Brochages des modèles bicolores. Le profil 6 du 1200x fait 13 canaux.
# Le paramètre Variable du 400x et du 700x déplace les 3 adresses finales.
def x_modes(ref, model, version, variable):
    fx = _FX + ("freq",) + (("var",) if variable else ())
    for first, title, fields, effect, control in (
            (1, "CCT+", _CCT, False, False),
            (3, "CCT+", _CCT, False, True),
            (5, "CCT+ + FX", _CCT, True, True),
            (7, "xy", _XY, False, False),
            (9, "xy", _XY, False, True),
            (11, "xy + FX", _XY, True, True),
            (13, "CCT + xy", _MIX, False, False),
            (15, "CCT + xy", _MIX, False, True),
            (17, "Limited CCT + RGB", _FULL, False, False),
            (19, "Limited CCT + RGB", _FULL, False, True),
            (21, "Limited HSIC+", _HSIC, False, False),
            (23, "Limited HSIC+", _HSIC, False, True),
            (25, "RGB", _RGB, False, False),
            (27, "RGB", _RGB, False, True),
            (29, "RGBA", _RGB + ("A",), False, False),
            (31, "RGBA", _RGB + ("A",), False, True)):
        for fine in (False, True):
            yield _mode(ref, model, version, first+int(fine), title, fine,
                        fields, fx if effect else (), control)


# Table 1000c / 80c, profils 01–32 et 41–72. Les quatre profils RGBACL
# nécessitent un émetteur cyan additif, que C (soustractif) ne remplace pas.
def c_modes(model):
    ref, version = "AP-ST-C13", "STORM C V1.3"
    for control in (False, True):
        offset = 40 if control else 0
        for first, title, fields, effect in (
                (1, "CCT + RGB", _FULL, False),
                (3, "CCT + RGB + FX", _FULL, True),
                (5, "CCT + RGB + xy", _FULL + ("xy", "x", "y"), False),
                (7, "CCT + RGB + xy + FX", _FULL + ("xy", "x", "y"), True),
                (9, "HSI", ("DIM", "h", "s"), False),
                (11, "HSIC+", _HSIC, False),
                (13, "HSIC+ + FX", _HSIC, True),
                (15, "HSIC+ + xy", _HSIC + ("xy", "x", "y"), False),
                (17, "HSIC+ + xy + FX", _HSIC + ("xy", "x", "y"), True),
                (19, "xy", _XY, False),
                (21, "RGB", _RGB, False),
                (23, "iRGB", ("DIM",) + _RGB, False),
                (27, "CCT+", _CCT, False),
                (29, "Source", ("DIM", "COLOR", "x", "y"), False),
                (31, "Legacy Gel", ("DIM",), False)):
            for fine in (False, True):
                if fine and first in (7, 17):
                    # 17 ou 18 auxiliaires distincts, jamais de réduction à 16.
                    continue
                tail = ()
                if effect:
                    tail = _FX + tuple(f"param{i}" for i in range(1, 10 if fine else 8))
                elif first == 31:
                    tail = ("CCT", "marque", "serie", "gel")
                yield _mode(ref, model, version, offset+first+int(fine), title, fine,
                            fields, tail, control)


MODES = tuple(sorted((
    *x_modes("AP-ST-X15", "STORM 1200x", "STORM 1200x V1.5", False),
    *x_modes("AP-ST-X11", "STORM 400x", "STORM 400x V1.1", True),
    *x_modes("AP-ST-X11", "STORM 700x", "STORM 700x V1.1", True),
    *c_modes("STORM 1000c"), *c_modes("STORM 80c"),
)))
