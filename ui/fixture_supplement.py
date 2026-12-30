"""Personnalités complémentaires, par source et référence technique.

Une ligne décrit un mode de patch sans valeur de sortie ni commande.
Les colonnes sont le fabricant, le modèle, le mode, les canaux, la note,
la provenance et la référence de la source dans REFERENCES.
"""

import unicodedata

if __package__:
    from . import fixture_pixels as pixels, profiles
    from . import fixture_qxf_data as qxf
    from . import fixture_maker as maker
    from . import fixture_storm as storm
else:
    import fixture_pixels as pixels, profiles
    import fixture_qxf_data as qxf
    import fixture_maker as maker
    import fixture_storm as storm

REFERENCES = {
    **pixels.REFERENCES,
    **qxf.REFERENCES,
    **maker.REFERENCES,
    **storm.REFERENCES,
    "CLZW300": "https://portal.adamhall.com/api/downloadcenter/article/download/01a1f340-9eb9-7977-be1f-e149dd697d21#page=198",
    "INT360X": "https://www.chauvetdj.com/wp-content/uploads/2022/10/Intimidator-Spot-360X_UM_Rev2.pdf#page=11",
}

def _cell_modes(*sources):
    """Une implantation déjà couverte n'est pas réimportée d'une autre source.

    Deux modes du fabricant peuvent partager les mêmes adresses et conserver
    des courbes ou des fonctions différentes. Préserver leurs deux noms.
    """
    def normalized(s):
        return "".join(c for c in unicodedata.normalize("NFKD", s.casefold()) if c.isalnum())

    def shape(s):
        return (profiles.span(s), tuple(sorted(profiles.parse(s).items()))) if s else ()

    previous = set()
    for source in sources:
        accepted = set()
        for row in source:
            row = (*row, *("",)*(11-len(row)))
            make, model, name, token, _, _, _, count, common, tail, partner = row
            key = normalized(make), normalized(model)
            plan = key + (count, shape(common), shape(token), shape(partner), shape(tail))
            label = key + (normalized(name),)
            if plan not in previous and label not in previous:
                yield row
                accepted.update((plan, label))
        previous.update(accepted)


STRIPS = tuple(_cell_modes(maker.STRIPS, pixels.STRIPS, qxf.STRIPS))

MODES = (
    ("cameo", "ZENIT W300", "15 CH Full Access 16 bit",
     "DIM=1+2,STROBE=3,R=4+5,G=6+7,B=8+9,W=10+11,COLOR=12,CCT=13,AUX1=14,CONTROL=15",
     "CLZW300 · AUX1 règle la courbe du gradateur. CONTROL modifie les réglages de l’appareil. "
     "Le canal COLOR peut remplacer le mélange RGBW.", "Cameo", "CLZW300"),
    ("cameo", "ZENIT W300", "10 CH Full Access 8 bit",
     "DIM=1,STROBE=2,R=3,G=4,B=5,W=6,COLOR=7,CCT=8,AUX1=9,CONTROL=10",
     "CLZW300 · Courbe du gradateur sur AUX1. Réglages de l’appareil sur CONTROL. "
     "Les macros couleur ont priorité sur RGBW.", "Cameo", "CLZW300"),
    ("cameo", "ZENIT W300", "8 CH RGBW 8 bit",
     "DIM=1,STROBE=2,R=3,G=4,B=5,W=6,COLOR=7,CCT=8",
     "CLZW300 · Gradateur et stroboscope. Les macros couleur ont priorité sur RGBW.",
     "Cameo", "CLZW300"),
    ("cameo", "ZENIT W300", "8 CH RGBW 16 bit",
     "R=1+2,G=3+4,B=5+6,W=7+8",
     "CLZW300 · Deux octets par couleur, sans gradateur général.", "Cameo", "CLZW300"),
    ("cameo", "ZENIT W300", "6 CH RGB 16 bit",
     "R=1+2,G=3+4,B=5+6", "CLZW300 · Deux octets par couleur.", "Cameo", "CLZW300"),
    ("cameo", "ZENIT W300", "4 CH RGBW 8 bit",
     "R=1,G=2,B=3,W=4", "CLZW300 · Blanc indépendant.", "Cameo", "CLZW300"),
    ("cameo", "ZENIT W300", "3 CH RGB 8 bit",
     "R=1,G=2,B=3", "CLZW300 · Mélange de couleurs direct.", "Cameo", "CLZW300"),
    ("cameo", "ZENIT W300", "3 CH Color Macros",
     "DIM=1,STROBE=2,COLOR=3", "CLZW300 · Le canal 3 choisit une macro de couleur.",
     "Cameo", "CLZW300"),
    ("cameo", "ZENIT W300", "2 CH CCT",
     "DIM=1,CCT=2", "CLZW300 · Gradateur et température de blanc.", "Cameo", "CLZW300"),
    ("Chauvet DJ", "Intimidator Spot 360X", "14 CH",
     "PAN=1+2,TILT=3+4,SPEED=5,COLOR=6,GOBO=7,GOBOROT=8,PRISM=9,FOCUS=10,DIM=11,STROBE=12,CONTROL=13,AUX1=14",
     "Notice rév. 2 · Obturateur fermé à zéro. CONTROL inclut la réinitialisation. "
     "AUX1 sélectionne les mouvements automatiques.", "Chauvet DJ", "INT360X"),
) + maker.MODES + storm.MODES + qxf.MODES
