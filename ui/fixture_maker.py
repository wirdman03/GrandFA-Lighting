"""Implantations GrandFA tirées des tables techniques des fabricants.

Les modes sont limités aux affectations relues. Les auxiliaires conservent
leur valeur DMX brute. L'enregistrement d'un profil n'envoie aucun niveau.
"""
REFERENCES = {
    "NXL-SHAPES": "https://www.nexus-lights.com/images/downloads/Nexus-Shapes_DMX-Channel-Index_Rev20260410_1_copy_3.pdf",
    "NXL-DETAIL": "https://www.nexus-lights.com/images/downloads/Nexus-Lights_DMX-Channel-Details_Rev20260219.pdf",
    "AM-FC": "https://docs.aputure.com/hubfs/Knowledge%20Base/amaran/F21-F22/All%20Files/F21C-F22C-DMX-Profile-Specification-V1.0-.pdf",
    "AM-FX": "https://docs.aputure.com/hubfs/Knowledge%20Base/amaran/F21-F22/All%20Files/F21X-F22X-Pro-DMX-Profile-Specification-V1.0-.pdf",
    "AM-TC": "https://docs.aputure.com/hubfs/Knowledge%20Base/amaran/T4c%20and%20T2c/All%20Files/T2C-T4C-DMX-Profile-Specification-V1.0-.pdf",
    "AP-600C": "https://docs.aputure.com/hubfs/Knowledge%20Base/Aputure/LS%20600c%20Pro%20II/Documents/LS600c%20Pro%20%26%20LS600c%20Pro%20II%20DMX%20Profile%20Specification%20V1.6.pdf",
    "AP-600D": "https://docs.aputure.com/hubfs/Knowledge%20Base/Aputure/LS%20600d/All%20files/LS-600d-DMX-Profile-Specification-V1.0-.pdf",
    "AP-1200D": "https://docs.aputure.com/hubfs/Knowledge%20Base/Aputure/LS%201200d%20Pro/All%20Files/LS1200D-Pro-DMX-Profile-Specification-V1.0-.pdf",
    "AP-600DP": "https://docs.aputure.com/hubfs/Knowledge%20Base/Aputure/LS%20600d%20Pro/All%20Files/LS-600d-Pro-DMX-Profile-Specification-V1.0-.pdf",
    "AP-300D2": "https://docs.aputure.com/hubfs/Knowledge%20Base/Aputure/LS%20300d%20II/All%20files/LS-600d-Pro-LS-300d-II-common-DMX-Profile-Specification-V1.0.pdf"
}

GM = "AUX1 corrige la teinte vert / magenta."
HUE = "AUX1 teinte, AUX2 saturation."
GEL = "AUX1 marque du filtre, AUX2 série, AUX3 référence. Valeurs brutes."
HSI = "AUX1 vert / magenta, AUX2 mélange CCT et HSI, AUX3 teinte, AUX4 saturation."
RGB = GM + " AUX2 mélange le blanc et le RGB."
XY = "AUX1 coordonnée x, AUX2 coordonnée y."
SOURCE = "COLOR sélectionne la source. AUX1 et AUX2 corrigent x et y."
FX = "L’éclair et l’explosion partagent le dernier canal. AUX2 choisit l’effet, AUX3 sa fréquence et AUX4 le déclenchement."
MIXED = "AUX1 sélectionne l’éclairage fixe de 0 à 127 ou les effets de 128 à 255. " + FX
EFFECT = "Effets uniquement, clignotement possible dès la montée du gradateur. AUX1 effet, AUX2 fréquence, AUX3 déclenchement commun."
MIX_8 = "DIM=1,AUX1=2,AUX2=3,AUX3=4,AUX4=5"
MIX_16 = "DIM=1+2,AUX1=3,AUX2=4,AUX3=5,AUX4=6"
EF_8 = "DIM=1,AUX1=2,AUX2=3,AUX3=4"
EF_16 = "DIM=1+2,AUX1=3,AUX2=4,AUX3=5"

# Le canal de déclenchement change de fonction avec l'effet, il ne faut
# pas réserver deux adresses. La clé comprend la carte AVANT correction.
# Une mise à jour OFL différente ou une fiche personnelle reste intacte.
CORRECTIONS = {
    ("LS 600D", "Effect 8-bit", MIX_8):
        (EF_8, EFFECT, "AP-600D"),
    ("LS 600D", "Lighting & Effect 8-bit", MIX_8+",AUX5=6"):
        (MIX_8, MIXED, "AP-600D"),
    ("LS 600D Pro", "Lighting & Effect 8-bit", MIX_8+",AUX5=6"):
        (MIX_8, MIXED, "AP-600DP"),
    ("LS 1200D Pro", "Effect 8-bit", MIX_8):
        (EF_8, EFFECT, "AP-1200D"),
    ("LS 1200D Pro", "Lighting & Effect 8-bit", MIX_8+",AUX5=6"):
        (MIX_8, MIXED, "AP-1200D"),
    ("LS 1200D Pro", "Effect 16-bit", MIX_16):
        (EF_16, EFFECT, "AP-1200D"),
    ("LS 1200D Pro", "Lighting & Effect 16-bit", MIX_16+",AUX5=7"):
        (MIX_16, MIXED, "AP-1200D"),
}


AMARAN = (
    ("1 · CCT & RGB 8 bit", "DIM=1,CCT=2,AUX1=3,AUX2=4,R=5,G=6,B=7,STROBE=10", RGB),
    ("2 · CCT 8 bit", "DIM=1,CCT=2,AUX1=3,STROBE=6", GM),
    ("3 · CCT & HSI 8 bit", "DIM=1,CCT=2,AUX1=3,AUX2=4,AUX3=5,AUX4=6,STROBE=9", HSI),
    ("4 · RGB 8 bit", "DIM=1,R=2,G=3,B=4,STROBE=7", "Mélange RGB direct."),
    ("5 · HSI 8 bit", "DIM=1,AUX1=2,AUX2=3,STROBE=6", HUE),
    ("6 · GEL 8 bit", "DIM=1,CCT=2,AUX1=3,AUX2=4,AUX3=5,STROBE=8", GEL),
)

LS600C = (
    ("1 · CCT & RGB 8 bit", "DIM=1,CCT=2,AUX1=3,AUX2=4,R=5,G=6,B=7,STROBE=8", RGB),
    ("2 · CCT 8 bit", "DIM=1,CCT=2,AUX1=3,STROBE=4", GM),
    ("3 · CCT & HSI 8 bit", "DIM=1,CCT=2,AUX1=3,AUX2=4,AUX3=5,AUX4=6,AUX5=7,STROBE=8",
     HSI+" AUX5 blanc de base HSI."),
    ("4 · RGB 8 bit", "DIM=1,R=2,G=3,B=4,STROBE=5", "Mélange RGB direct."),
    ("5 · HSI 8 bit", "DIM=1,AUX1=2,AUX2=3,CCT=4,STROBE=5", HUE),
    ("6 · GEL 8 bit", "DIM=1,CCT=2,AUX1=3,AUX2=4,AUX3=5,STROBE=6", GEL),
    ("7 · xy 8 bit", "DIM=1,AUX1=2,AUX2=3,STROBE=4", XY),
    ("8 · Source 8 bit", "DIM=1,COLOR=2,AUX1=3,AUX2=4,STROBE=5", SOURCE),
    ("12 · CCT & RGB 16 bit", "DIM=1+2,CCT=3+4,AUX1=5+6,AUX2=7+8,R=9+10,G=11+12,B=13+14,STROBE=15", RGB),
    ("13 · CCT 16 bit", "DIM=1+2,CCT=3+4,AUX1=5+6,STROBE=7", GM),
    ("14 · CCT & HSI 16 bit", "DIM=1+2,CCT=3+4,AUX1=5+6,AUX2=7+8,AUX3=9+10,AUX4=11+12,AUX5=13+14,STROBE=15",
     HSI+" AUX5 blanc de base HSI."),
    ("15 · RGB 16 bit", "DIM=1+2,R=3+4,G=5+6,B=7+8,STROBE=9", "Mélange RGB direct."),
    ("16 · HSI 16 bit", "DIM=1+2,AUX1=3+4,AUX2=5+6,CCT=7+8,STROBE=9", HUE),
    ("17 · GEL 16 bit", "DIM=1+2,CCT=3,AUX1=4,AUX2=5,AUX3=6,STROBE=7", GEL),
    ("18 · xy 16 bit", "DIM=1+2,AUX1=3+4,AUX2=5+6,STROBE=7", XY),
    ("19 · Source 16 bit", "DIM=1+2,COLOR=3,AUX1=4,AUX2=5,STROBE=6", SOURCE),
)


NEXUS = (
    ("M1 · Compressed", "R=1,G=2,B=3", "Mélange RGB en haute puissance."),
    ("M2 · Simple", "DIM=1,SHUTTER=2,R=3,G=4,B=5", "Obturateur fermé à zéro."),
    ("M3 · Normal", "DIM=1,SHUTTER=2,R=3,G=4,B=5,CCT=6,AUX1=7,AUX2=8",
     "AUX1 magenta / vert, AUX2 qualité couleur CQC."),
    ("M4 · Patterns", "DIM=1,SHUTTER=2,R=3,G=4,B=5,CCT=6,AUX1=7,AUX2=8,"
     "AUX3=9,AUX4=10,AUX5=11,AUX6=12,AUX7=13,AUX8=14,AUX9=15,AUX10=16,AUX11=17",
     "AUX1 magenta / vert, AUX2 CQC. Motif sur AUX3 à 11 dans l’ordre intensité, obturateur, "
     "sélection, mode, pas, position / vitesse, rouge, vert, bleu."),
    ("M5 · Effect", "DIM=1,SHUTTER=2,SPEED=3,AUX1=4,AUX2=5,AUX3=6,AUX4=7,R=8,G=9,B=10,"
     "AUX5=11,AUX6=12,AUX7=13,AUX8=14,AUX9=15,AUX10=16,AUX11=17,AUX12=18,AUX13=19,AUX14=20,"
     "AUX15=21,AUX16=22",
     "SPEED vitesse de l’effet. AUX1 à 4 groupe, type, variante, taille. RGB et AUX5/6 pour "
     "l’effet 1. AUX7 à 11 et AUX12 à 16 pour les effets 2 et 3, chacun en RGB, tenue, fondu."),
)

# L'index du 10.04.2026 est contradictoire aux canaux 23 à 25 de M7 Line.
# Seuls les blocs dont toutes les positions concordent sont proposés.
STRIPS = tuple(
    ("Nexus Lights", model, name, "R=1,G=2,B=3",
     f"{count+1} FID · Gradateur et obturateur au premier FID, puis {count} cellules RGB. "
     "Prévoir la passerelle DMX de la gamme.", "Nexus Lights", "NXL-SHAPES", count,
     "DIM=1,SHUTTER=2")
    for model, name, count in (("Nexus Square", "M6 · Segment Square · 16 cellules", 16),
                               ("Nexus Circle", "M8 · Segment Ring · 5 cellules", 5)))


def family(brand, names, ref, context, rows):
    for model in names:
        for mode, token, note in rows:
            yield brand, model, mode, token, context + " · " + note, brand, ref


MODES = (
    *family("Nexus Lights", ("Nexus Line", "Nexus Circle", "Nexus Square"), "NXL-SHAPES",
            "Nexus Shapes · Index 10.04.2026 · Passerelle DMX requise", NEXUS),
    *family("amaran", ("F21c", "F22c"), "AM-FC", "V1.1 · Deux réservés avant STROBE", AMARAN),
    *family("amaran", ("T2c", "T4c"), "AM-TC", "V1.4 · Deux réservés avant STROBE", AMARAN),
    *family("amaran", ("F21x", "F22x"), "AM-FX", "V1.1",
            (("1 · CCT 8 bit", "DIM=1,CCT=2", "Blanc de 2 500 à 7 500 K."),)),
    *family("Aputure", ("LS 600c Pro", "LS 600c Pro II"), "AP-600C", "Table DMX v1.6", LS600C),
    *family("Aputure", ("LS 300d II",), "AP-300D2", "V1.0",
            (("Lighting & Effect 8-bit", MIX_8, MIXED),)),
)


# Tables et notices publiques de Luxibel, identifiants internes stables.
REFERENCES.update({
    "LX52": "https://www.luxibel.com/wp-content/uploads/2025/07/dmx-chart-aurora.pdf",
    "LX53": "https://www.luxibel.com/wp-content/uploads/2025/07/dmx-chart-aurora-blast.pdf",
    "LX84": "https://www.luxibel.com/wp-content/uploads/2024/02/dmx-chart-xpa-400c.pdf",
    "LX85": "https://www.luxibel.com/wp-content/uploads/2024/02/dmx-chart-xfr-140c.pdf",
    "LX86": "https://www.luxibel.com/wp-content/uploads/2024/02/dmx-chart-b-par360z.pdf",
    "LX87": "https://www.luxibel.com/wp-content/uploads/2024/02/dmx-chart-b-par180rgbw.pdf",
    "LX88": "https://www.luxibel.com/wp-content/uploads/2024/02/dmx-chart-b-par105rgbw.pdf",
    "LX89": "https://www.luxibel.com/wp-content/uploads/2024/02/dmx-chart-b-panel360tw.pdf",
    "LX90": "https://www.luxibel.com/wp-content/uploads/2024/02/dmx-chart-b-panel360tw-110v.pdf",
    "LX91": "https://www.luxibel.com/wp-content/uploads/2024/02/dmx-chart-b-panel240cw.pdf",
    "LX92": "https://www.luxibel.com/wp-content/uploads/2024/02/dmx-chart-b-panel180tw.pdf",
    "LX93": "https://www.luxibel.com/wp-content/uploads/2024/02/dmx-chart-b-panel180tw-110v.pdf",
    "LX94": "https://www.luxibel.com/wp-content/uploads/2024/02/dmx-chart-b-expo500tw.pdf",
    "LX95": "https://www.luxibel.com/wp-content/uploads/2024/02/dmx-chart-b-expo350m.pdf",
    "LX96": "https://www.luxibel.com/wp-content/uploads/2024/02/dmx-chart-b-expo100mww.pdf",
    "LX97": "https://www.luxibel.com/wp-content/uploads/2024/02/dmx-chart-b-blinded.pdf",
    "LX98": "https://www.luxibel.com/wp-content/uploads/2024/02/dmx-chart-b-par180rgbw-v2.pdf",
    "LX99": "https://www.luxibel.com/wp-content/uploads/2024/02/dmx-chart-b-par105rgbw-v2.pdf",
    "LX100": "https://www.luxibel.com/wp-content/uploads/2024/02/dmx-chart-b-blast.pdf",
    "LX101": "https://www.luxibel.com/wp-content/uploads/2024/02/dmx-chart-b-blast-pro.pdf",
    "LX104": "https://www.luxibel.com/wp-content/uploads/2024/01/manual-b-panel360tw.pdf",
    "LX31": "https://www.luxibel.com/wp-content/uploads/2024/02/dmx-chart-b-par180rgbw-v2-ip66.pdf",
    "LX32": "https://www.luxibel.com/wp-content/uploads/2024/02/dmx-chart-b-narrow.pdf",
    "LX33": "https://www.luxibel.com/wp-content/uploads/2024/02/dmx-chart-b-p9.pdf"
})

_LX_RGBW = "R=1,G=2,B=3,W=4"
_LX_MASTER = "DIM=1,R=2,G=3,B=4,W=5,STROBE=6"
_LX_PAR = (
    ("4 CH", _LX_RGBW, "Blanc indépendant."),
    ("6 CH", _LX_MASTER, "Gradateur général au premier canal."),
    ("8 CH", _LX_MASTER+",AUX1=7,COLOR=8", "AUX1 courbe du gradateur. COLOR macros."),
)
_LX_V2 = _LX_PAR + (
    ("9 CH", _LX_MASTER+",AUX1=7,COLOR=8,AUX2=9", "AUX1 courbe du gradateur, AUX2 chenillard."),
)
_LX_15 = ("15 CH", "DIM=1+2,R=3+4,G=5+6,B=7+8,W=9+10,STROBE=11,AUX1=12,COLOR=13,AUX2=14,CONTROL=15",
          "AUX1 courbe du gradateur, AUX2 chenillard. CONTROL réinitialisation, laisser à zéro.")
_LX_PANEL = (
    ("3 CH", "DIM=1+2,CCT=3", "Blanc variable, gradateur 16 bits."),
    ("6 CH", "DIM=1+2,CCT=3,STROBE=4,AUX1=5,AUX2=6", "AUX1 fréquence LED, AUX2 courbe du gradateur."),
)
_LX_STD = (("2 CH", "DIM=1,STROBE=2", "Deuxième canal stroboscope, vérifier la version."),) + _LX_PANEL
_LX_US = (("2 CH", "DIM=1,CCT=2", "Version 110 V. Le deuxième canal règle le blanc."),) + _LX_PANEL
_LX_PROJECTOR = (
    ("1 CH", "DIM=1", "Gradateur direct."),
    ("4 CH", "DIM=1+2,FAN=3,AUX1=4", "AUX1 fréquence LED."),
    ("5 CH", "DIM=1+2,STROBE=3,FAN=4,AUX1=5", "AUX1 fréquence LED."),
)
_LX_NARROW = (
    ("10 CH", "PAN=1,TILT=2,SPEED=3,DIM=4,STROBE=5,COLOR=6,GOBO=7,FOCUS=8,PRISM=9,PRISMROT=10",
     "Mouvement 8 bits et roue de gobos fixes."),
    ("12 CH", "PAN=1,TILT=2,SPEED=3,DIM=4,STROBE=5,COLOR=6,GOBO=7,GOBO2=8,GOBOROT=9,FOCUS=10,PRISM=11,PRISMROT=12",
     "GOBO2 roue tournante. GOBOROT commande cette deuxième roue."),
    ("14 CH", "PAN=1+2,TILT=3+4,SPEED=5,DIM=6,STROBE=7,COLOR=8,GOBO=9,FOCUS=10,PRISM=11,PRISMROT=12,AUX1=13,CONTROL=14",
     "AUX1 programme automatique ou sonore, CONTROL réinitialisation. Laisser ces deux canaux à zéro."),
    ("16 CH", "PAN=1+2,TILT=3+4,SPEED=5,DIM=6,STROBE=7,COLOR=8,GOBO=9,GOBO2=10,GOBOROT=11,FOCUS=12,"
     "PRISM=13,PRISMROT=14,AUX1=15,CONTROL=16",
     "GOBO2 roue tournante. AUX1 automatique ou son, CONTROL réinitialisation. Laisser à zéro."),
)
_LX_ZOOM = (
    ("5 CH", _LX_RGBW+",ZOOM=5", "Zoom au dernier canal."),
    ("8 CH", "DIM=1,R=2,G=3,B=4,W=5,CCT=6,STROBE=7,ZOOM=8", "Blanc variable et zoom."),
    ("12 CH", "DIM=1,R=2,G=3,B=4,W=5,CCT=6,COLOR=7,STROBE=8,ZOOM=9,AUX1=10,AUX2=11,FAN=12",
     "AUX1 courbe du gradateur, AUX2 fréquence LED."),
    ("17 CH", "DIM=1+2,R=3+4,G=5+6,B=7+8,W=9+10,CCT=11,COLOR=12,STROBE=13,ZOOM=14,AUX1=15,AUX2=16,FAN=17",
     "AUX1 courbe du gradateur, AUX2 fréquence LED."),
)
_LX_XFR = "DIM=1+2,STROBE=3,FAN=4,AUX1=5,R=6,G=7,B=8,LIME=9,CCT=10,AUX2=11"
_LX_XFR_NOTE = "AUX1 fréquence LED, AUX2 teinte."
_LX_CYAN_NOTE = "AUX1 fondu du gradateur, AUX2 émetteur cyan. CONTROL réglages, laisser à zéro."
_LX_BLAST = "DIM=1,STROBE=2,AUX1=3,R=4,G=5,B=6,W=7,COLOR=8,COLOR2=9,SPEED=10"

_LUXIBEL = (
    ("B PAR180RGBW", "LX87", _LX_PAR),
    ("B PAR105RGBW", "LX88", _LX_PAR),
    ("B PAR180RGBW V2", "LX98", _LX_V2),
    ("B PAR180RGBW V2 IP66", "LX31", _LX_V2),
    ("B PAR105RGBW V2", "LX99", _LX_V2+(_LX_15,)),
    ("B PAR360Z", "LX86", _LX_ZOOM),
    ("B NARROW", "LX32", _LX_NARROW),
    ("B P9", "LX33", (("2 CH", "DIM=1,COLOR=2", "COLOR sélectionne une macro de couleur."), _LX_PAR[0])),
    ("B EXPO350M", "LX95", _LX_PROJECTOR),
    ("B EXPO100MWW", "LX96", _LX_PROJECTOR),
    ("B EXPO500TW", "LX94", (
        ("3 CH", "DIM=1,CCT=2,ZOOM=3", "Blanc variable et zoom."),
        ("4 CH", "DIM=1+2,CCT=3,ZOOM=4", "Blanc variable et zoom."),
        ("7 CH", "DIM=1+2,CCT=3,ZOOM=4,STROBE=5,FAN=6,AUX1=7", "AUX1 fréquence LED."))),
    ("B PANEL180TW", "LX92", _LX_STD + (
        ("8 CH", "DIM=1+2,CCT=3,STROBE=4,AUX1=5,AUX2=6,AUX3=7,AUX4=8",
         "AUX1 fréquence, AUX2 courbe, AUX3 blanc froid et AUX4 blanc chaud, sous le gradateur général."),)),
    ("B PANEL180TW 110 V", "LX93", _LX_US),
    ("B PANEL360TW", "LX89", _LX_STD),
    ("B PANEL360TW 110 V", "LX90", _LX_US),
    ("B PANEL240CW", "LX91", (
        ("1 CH", "DIM=1", "Gradateur sur un octet."),
        ("2 CH", "DIM=1,STROBE=2", "Gradateur et stroboscope."),
        ("3 CH", "DIM=2+1,STROBE=3", "Octet fin en premier, ordre inversé dans la table."))),
    ("B BLINDED", "LX97", _LX_PROJECTOR[:1]),
    ("XFR-140C", "LX85", _LX_PROJECTOR + (
        ("11 CH", _LX_XFR, _LX_XFR_NOTE),
        ("12 CH", _LX_XFR+",COLOR=12", _LX_XFR_NOTE+" COLOR filtres."),
        ("16 CH", "DIM=1+2,STROBE=3,FAN=4,AUX1=5,R=6+7,G=8+9,B=10+11,LIME=12+13,CCT=14,AUX2=15,COLOR=16",
         _LX_XFR_NOTE+" COLOR filtres."))),
    ("XPA-400C", "LX84", _LX_PROJECTOR[:2]+(
        ("5 CH", "DIM=1+2,SHUTTER=3,FAN=4,AUX1=5", "AUX1 fréquence LED."),
        ("6 CH", "DIM=1+2,SHUTTER=3,AUX1=4,CCT=5,CONTROL=6", "AUX1 teinte, CONTROL réglages."),
        ("13 CH", "DIM=1+2,AUX1=3,SHUTTER=4,R=5,G=6,B=7,W=8,LIME=9,AUX2=10,AUX3=11,CCT=12,CONTROL=13",
         _LX_CYAN_NOTE+" AUX3 teinte."),
        ("18 CH", "DIM=1+2,AUX1=3,SHUTTER=4,R=5+6,G=7+8,B=9+10,W=11+12,LIME=13+14,AUX2=15+16,COLOR=17,CONTROL=18",
         _LX_CYAN_NOTE+" COLOR filtres."))),
    ("AURORA", "LX52", (
        ("7 CH Jumper", "ZOOM=1,DIM=2,TILT=3,STROBE=4,COLOR=5,AUX1=6,SPEED=7",
         "AUX1 macro. SPEED vitesse de la macro."),
        ("13 CH Full Mix", "ZOOM=1,DIM=2,TILT=3,STROBE=4,R=5,G=6,B=7,W=8,AUX1=9,CCT=10,COLOR=11,AUX2=12,SPEED=13",
         "AUX1 teinte. COLOR filtres. AUX2 macro. SPEED vitesse de la macro."))),
    ("B BLAST", "LX100", (
        ("5 CH", "DIM=1,STROBE=2,COLOR=3,COLOR2=4,SPEED=5", "COLOR macro blanc, COLOR2 macro RGB. Vitesse commune."),
        ("10 CH", _LX_BLAST, "STROBE blanc, AUX1 stroboscope RGB. COLOR macro blanc, COLOR2 macro RGB."))),
)
MODES += tuple(item for model, ref, rows in _LUXIBEL
               for item in family("Luxibel", (model,), ref, "Table Luxibel", rows))
STRIPS += (
    ("Luxibel", "B P9", "16 CH · 4 cellules", _LX_RGBW, "Quatre FID RGBW contigus.",
     "Luxibel", "LX33", 4, ""),
    ("Luxibel", "B P9", "21 CH · 4 cellules", _LX_RGBW,
     "Premier FID gradateur, stroboscope, macro, courbe et réglages. Puis 4 FID RGBW.",
     "Luxibel", "LX33", 4, "DIM=1,STROBE=2,COLOR=3,AUX1=4,CONTROL=5"),
    ("Luxibel", "B BLINDED", "2 CH · 2 cellules", "DIM=1", "FID gauche puis FID droit.",
     "Luxibel", "LX97", 2, ""),
)


# Les deux C6 portent des choix de menu distincts. La table générique B4
# n'identifie pas le huitième canal de certains modèles, on ne le complète pas.
REFERENCES.update({
    "LC-B4": "https://www.lcpro.de/wp-content/uploads/2025/08/Show.CYC-B4_Bedienungsanleitung.pdf#page=6",
    "LC-C6": "https://www.lcpro.de/wp-content/uploads/2025/08/Bedienungsanleitung-Show.LED-C6.pdf#page=28",
    "LC-C6MK2": "https://www.lcpro.de/wp-content/uploads/2025/09/Show.LED-C6MK2_Bedienungsanleitung.pdf#page=5",
})

_LC_C6_FULL = ("9 CH", "DIM=1,R=2,G=3,B=4,W=5,A=6,UV=7,STROBE=8,COLOR=9",
               "Six émetteurs dont UV. COLOR sélectionne les macros.")
MODES += (
    *family("LCPRO", ("Show.LED B4", "Show.LED B4 Wired", "Show.LED B4 MAX",
                      "Show.LED B4 MAX Wired", "Show.CYC B4", "Show.CYC B4 Wired"),
            "LC-B4", "Show.X B4 V1.6", (
                ("4 CH", "R=1,G=2,B=3,LIME=4", "RGB et lime. Gradateur virtuel."),
                ("7 CH", "DIM=1,R=2,G=3,B=4,LIME=5,STROBE=6,COLOR=7",
                 "RGB et lime. COLOR sélectionne les macros."))),
    *family("LCPRO", ("Show.LED C6",), "LC-C6", "Logiciel 1.1 · mode fixe", (_LC_C6_FULL,)),
    *family("LCPRO", ("Show.LED C6 MK2", "Show.LED C6 MK2 Wired"),
            "LC-C6MK2", "Notice 1.1", (
                ("6 CH", "R=1,G=2,B=3,W=4,A=5,UV=6", "Émetteurs directs dont UV. Gradateur virtuel."),
                _LC_C6_FULL)),
)


REFERENCES["NW-PL60C"] = "https://usdb.oss-us-west-1.aliyuncs.com/neewer_support/instruction/PL60C%20%E6%91%84%E5%BD%B1%E7%81%AFDMX%E5%88%97%E8%A1%A8-en.pdf#page=1"
# La sélection est une valeur du premier canal et non un menu de taille
# variable. Toujours réserver les huit positions, y compris celles des FX.
MODES += (
    *family("Neewer", ("PL60C",), "NW-PL60C", "Table PL60C", (
        ("8 CH · CCT, HSI, FX, Gel, RGBCW, xy",
         "CONTROL=1,DIM=2,AUX1=3,AUX2=4,AUX3=5,AUX4=6,AUX5=7,AUX6=8",
         "Sélection brute sur CONTROL. Changer au noir, sans fondu sur le sélecteur. "
         "0–31 blanc (AUX1 température, AUX2 vert/magenta), 32–63 HSI (teinte, saturation), "
         "64–95 effets avec flash possible (AUX1 choix, AUX2 à AUX6 paramètres), "
         "96–127 filtres (nuancier, référence), 128–159 RGBCW (AUX1 à AUX5 rouge, vert, bleu, "
         "blanc froid et blanc chaud), 160–191 xy (AUX1 x, AUX2 y). 192–255 non documentés."),)),
)


# Notices DMX Ape Labs. Le mode historique de l'ApeStick inverse deux paires
# de canaux par rapport aux autres modèles, y compris au logiciel 5.
_APE = {
    "Maxi": "maxi", "Mini": "mini", "LightCan": "lightcan", "ApeCoin": "apecoin",
    "Neon Tube": "neon-tube", "Flood 15 IP": "flood15", "Neon Stripe Controller": "stripe",
    "Neon Stripe PIX Controller": "stripe-pix", "ApeStick": "apestick",
    "Neon Tube PIX": "neon-tube-pix", "Vegas": "vegas", "Marvel": "marvel",
}
REFERENCES.update({"APE-" + path: "https://apelabs.com/en/manual/" + path + "/dmx.html"
                   for path in _APE.values()})
_APE_4 = "R=1,G=2,B=3,W=4"
_APE_7 = _APE_4 + ",DIM=5,STROBE=6,AUX1=7"
_APE_7_NOTE = ("Blanc chaud. STROBE à 0 pour l’arrêt. AUX1 commande le micro intégré "
               "à partir de 125. Vitesse et micro à laisser à zéro pour une couleur fixe.")


def ape_modes(model):
    if model not in ("LightCan", "Marvel"):
        yield "4 CH RGBW", _APE_4, "Blanc chaud. Gradateur virtuel."
    note = "Logiciel 5.0 et ultérieur. " if model == "ApeStick" else ""
    yield "7 CH Ape Labs", _APE_7, note + _APE_7_NOTE
    if model == "ApeStick":
        yield "8 CH RBGW 16 bit", "R=1+2,B=3+4,G=5+6,W=7+8", "Sur ce modèle le bleu précède le vert à 16 bits."
        yield "3 CH programmes", "DIM=1,AUX1=2,SPEED=3", "Jusqu’au logiciel 4.9. AUX1 sélectionne le programme."
    elif model == "Vegas":
        yield "8 CH alphanumérique", _APE_7 + ",AUX2=8", _APE_7_NOTE + " AUX2 sélectionne le symbole."
    elif model in ("Maxi", "Mini", "ApeCoin", "Neon Tube", "Flood 15 IP", "Neon Stripe Controller"):
        yield "8 CH RGBW 16 bit", "R=1+2,G=3+4,B=5+6,W=7+8", "Blanc chaud. Octet fort avant octet fin."


MODES += tuple(row for model, path in _APE.items()
               for row in family("Ape Labs", (model,), "APE-"+path, "Table DMX Ape Labs", ape_modes(model)))

STRIPS += tuple(
    ("Ape Labs", model, f"{count*4} CH RGBW · {count} cellules", _APE_4,
     "Un FID par cellule RGB et blanc chaud. Gradateur virtuel.", "Ape Labs", "APE-"+_APE[model], count, "")
    for model, counts in (("Neon Tube PIX", (8, 16, 32)), ("Neon Stripe PIX Controller", (8, 16)),
                          ("Vegas", (25,)), ("Marvel", (9,))) for count in counts)

# Scinder les blancs permet au grand master de traiter aussi le blanc neutre.
STRIPS += (
    ("Ape Labs", "Marvel", "6 CH RGBWWL · 2 blancs", "W=1",
     "RGB, blanc chaud, blanc neutre puis lime, répartis sur 4 FID.", "Ape Labs", "APE-marvel",
     2, "R=1,G=2,B=3", "LIME=1"),
    ("Ape Labs", "Marvel", "12 CH RGBWWL 16 bit · 2 blancs", "W=1+2",
     "RGB, blanc chaud, blanc neutre puis lime. Un octet fort et un fin par source.",
     "Ape Labs", "APE-marvel", 2, "R=1+2,G=3+4,B=5+6", "LIME=1+2"),
    ("Ape Labs", "Marvel", "54 CH RGBWWL · 9 cellules", _APE_4,
     "Dans chaque cellule, le FID A pilote le RGB et le blanc chaud, le B le blanc neutre et le lime.",
     "Ape Labs", "APE-marvel", 9, "", "", "W=1,LIME=2"),
)


# Tables des notices SHEHDS, copies des PDF du fabricant. Les intitulés de
# menu sont spécifiques à chaque révision et ne servent pas à identifier
# d'autres PAR, même d'une puissance identique.
REFERENCES.update({
    "SH-W7": "https://manuals.plus/m/235fa4bac47d8ac46a12aec91b4ec52979cddf28058f221b569d1ecc19784116.pdf#page=12",
    "SH-W18": "https://manuals.plus/m/cb03327a4bfde080dd4d8c9c743cfc005bda8eb954ed82d33e1f6c01c9949a8c.pdf#page=11",
    "SH-B180": "https://manuals.plus/m/ee613a4db8e3613f4bdbbf81fdaaf77430775ae281913410238023716b0122f6.pdf#page=10",
    "SH-F44": "https://manuals.plus/m/d0a6c52eff7b57ce0fbd26c3b4b648aeea3a5bb928f550d9b79e236ea78deed1_optim.pdf#page=9",
    "SH-COB": "https://manuals.plus/m/0fc2c88135ffce565d0b3d2eb9d1b163cd97802b7b508adeefdfa33b0b1b22d1.pdf#page=10",
})
_SH_FLAT = "R=1,G=2,B=3,W=4,A=5,UV=6"
_SH_MASTER = "DIM=1,R=2,G=3,B=4,W=5,A=6,UV=7,STROBE=8,AUX1=9,AUX2=10"
_SH_COB = "COB Par 200W Cool & Warm White"
_SH_FLOOD = "Waterproof Floodlight 44x10W RGBW"
MODES += (
    *family("Shehds", ("Waterproof LED Par 7x18W RGBWA+UV",), "SH-W7",
            "Notice IP65 p. 12", (
        ("6 CH · d001", _SH_FLAT, "Six composantes indépendantes, blanc avant ambre."),
        ("10 CH · A001", _SH_MASTER, "AUX1 macros et mode son. AUX2 vitesse de macro. "
         "Vérifier la position sans macro sur cette révision."))),
    *family("Shehds", ("Waterproof LED Par 18x18W RGBWA+UV",), "SH-W18",
            "Notice Waterproof p. 9 et 11", (
        ("6 CH · B001", _SH_FLAT, "Six composantes indépendantes, blanc avant ambre."),
        ("10 CH · A001", _SH_MASTER, "AUX1 sans effet de 0 à 50 puis macros et mode son. AUX2 vitesse de macro."))),
    *family("Shehds", ("180W Beam Moving Head",), "SH-B180",
            "Lyre à LED blanche 150 W, prisme 18 facettes. Notice p. 10 et 11", (
        ("15 CH", "PAN=1+2,TILT=3+4,SPEED=5,DIM=6,STROBE=7,COLOR=8,GOBO=9,PRISM=10,"
         "PRISMROT=11,AUX1=12,FROST=13,FOCUS=14,CONTROL=15",
         "AUX1 prisme multicolore. CONTROL réinitialise la tête à partir de 250. Laisser ce canal à zéro."),)),
    *family("Shehds", (_SH_FLOOD,), "SH-F44", "Notice RGBW 4 en 1 p. 9", (
        ("4 CH", "R=1,G=2,B=3,W=4", "Quatre composantes indépendantes."),
        ("10 CH", "DIM=1,STROBE=2,R=3,G=4,B=5,W=6,CTO=7,COLOR=8,AUX1=9,AUX2=10",
         "AUX1 effet de poursuite, AUX2 vitesse. Les macros sont sur COLOR."))),
    *family("Shehds", (_SH_COB,), "SH-COB", "Notice 2 / 6 canaux p. 10 et 11", (
        ("6 CH · Nod1", "DIM=1,AUX1=2,AUX2=3,STROBE=4,AUX3=5,AUX4=6",
         "AUX1 blanc chaud, AUX2 blanc froid, AUX3 macro ou son, AUX4 vitesse."),
        ("6 CH · Nod2", "DIM=1,STROBE=2,AUX3=3,AUX4=4,AUX1=5,AUX2=6",
         "AUX1 blanc chaud, AUX2 blanc froid, AUX3 macro, AUX4 vitesse. Vérifier Nod2 dans le menu."))),
)
STRIPS += (
    ("Shehds", _SH_COB, "2 CH · d001", "W=1",
     "Deux FID. Le premier pilote le blanc chaud et le second le blanc froid.",
     "Shehds", "SH-COB", 2, ""),
    ("Shehds", _SH_FLOOD, "44 CH · 11 blocs RGBW", "R=1,G=2,B=3,W=4",
     "11 FID selon l’ordre des adresses. La table désigne aussi le blanc 28 comme blanc 1. "
     "Vérifier l’emplacement physique de ce blanc avant d’utiliser le plan de scène.",
     "Shehds", "SH-F44", 11, ""),
)


# Infinity. Les canaux d'ouverture et de contrôle sont des références pour
# l'opérateur. Aucun niveau DMX n'est fourni ou appliqué par ces fiches.
REFERENCES.update({
    "INF-200203": "https://assets.highlite.com/media/attachments/MANUAL/200203_MANUAL_GB_V1.pdf#page=25",
    "INF-41520": "https://www.highlite.com/media/attachments/MANUAL/41520_MANUAL_GB_V1.pdf#page=24",
    "INF-41521": "https://assets.highlite.com/media/attachments/MANUAL/41521_MANUAL_GB_V4.pdf#page=20",
})
_INF_TF = ("200203 V1 · SHUTTER fermé de 0 à 5, stroboscope de 6 à 249, ouvert de 250 à 255. "
           "AUX1 règle la transition de la roue de couleurs. Laisser CONTROL à zéro.")
_INF_PRO = "DIM=1+2,SHUTTER=3,CCT=4,"
_INF_END = ",COLOR=8,AUX1=9,ZOOM=10,CONTROL=11"
_INF_IW = ("SHUTTER ouvert de 245 à 255. Les valeurs intermédiaires peuvent déclencher "
           "des flashes. Garder le programme automatique à zéro pour le pilotage manuel.")
MODES += (
    *family("Infinity", ("TF-260C7 Fresnel",), "INF-200203", "200203 V1", (
        ("1 CH · Basic", "DIM=1", "Gradateur seul."),)),
    # Le tableau imprimé « 6 CH » ne précise que cinq adresses.
    *family("Infinity", ("TF-260C7 Fresnel",), "INF-200203", _INF_TF, (
        ("7 CH · Tungsten", "DIM=1+2,SHUTTER=3,COLOR=4,AUX1=5,ZOOM=6,CONTROL=7",
         "Roue de couleurs sur le canal 4."),
        ("11 CH · RGB Pro", _INF_PRO + "R=5,G=6,B=7" + _INF_END, "Mélange additif."),
        ("11 CH · CMY Pro", _INF_PRO + "C=5,M=6,Y=7" + _INF_END, "Mélange soustractif."),
        ("11 CH · HSI Pro", _INF_PRO + "AUX2=5+6,AUX3=7" + _INF_END,
         "AUX2 teinte sur 16 bits, AUX3 saturation."),
        ("21 CH · RAW", "DIM=1+2,SHUTTER=3,R=4+5,A=6+7,LIME=8+9,G=10+11,AUX2=12+13,"
         "B=14+15,AUX3=16+17,COLOR=18,AUX1=19,ZOOM=20,CONTROL=21",
         "AUX2 cyan additif, AUX3 bleu profond."))),
    *family("Infinity", ("iW-715",), "INF-41520", "41520 V1 · " + _INF_IW, (
        ("7 CH · Basic", "PAN=1,TILT=2,SPEED=3,COLOR=4,DIM=5,SHUTTER=6,AUX1=7",
         "AUX1 programmes internes."),
        ("14 CH · Advanced", "PAN=1+3,TILT=2+4,SPEED=5,R=6,G=7,B=8,W=9,COLOR=10,"
         "DIM=11,SHUTTER=12,CONTROL=13,AUX1=14",
         "AUX1 programmes internes. Maintenir CONTROL à zéro."))),
)
STRIPS += (
    ("Infinity", "iW-720 RDM", "29-channel · 4 cellules", "R=1,G=2,B=3,W=4",
     "41521 V4 · " + _INF_IW + " AUX1 effets LED, AUX2 vitesse, AUX3 programme automatique. "
     "Les quatre groupes RGBW sont encadrés par les mouvements et les commandes communes.",
     "Infinity", "INF-41521", 4, "PAN=1+3,TILT=2+4,SPEED=5",
     "COLOR=1,AUX1=2,AUX2=3,DIM=4,SHUTTER=5,ZOOM=6,CONTROL=7,AUX3=8"),
)


# Notice OSRAM KREIOS PAR, chap. 3.4, pages imprimées 26 à 31.
# Le Y des 162 W est un émetteur de compensation du vert, pas le filtre CMY.
# Sans DIM dans ARC.2, un AUX brut échapperait au gradateur virtuel. On exclut
# cette seule variante des 162 W tant que la composante n'est pas représentable.
REFERENCES["OS-KREIOS"] = "https://led-centrum.de/images/pdf/Montageanleitung_Kreios.pdf#page=14"
_KREIOS_STAGE = ("COLOR sélectionne une couleur. CONTROL ouvre les programmes et le mode son. "
                 "Les trois derniers canaux règlent la vitesse du programme, la courbe puis "
                 "l’identifiant. En programme utilisateur, R et G règlent temps et fondu.")
_KREIOS_Y = "AUX1 est la compensation verte marquée Y. "
_KREIOS_COMMON = (
    ("ARC.1 · 3 CH", "R=1,G=2,B=3", "Mélange RGB, gradateur virtuel."),
    ("AR1.d · 4 CH", "DIM=1,R=2,G=3,B=4", "Gradateur et mélange RGB."),
    ("HSV · 3 CH", "AUX1=1,AUX2=2,DIM=3", "AUX1 teinte, AUX2 saturation, DIM valeur."),
)
MODES += (
    *family("Osram", ("KREIOS PAR 108 W",), "OS-KREIOS", "KREIOS PAR · § 3.4",
            (*_KREIOS_COMMON,
             ("AR1.s · 5 CH", "DIM=1,R=2,G=3,B=4,STROBE=5", "Stroboscope inactif de 0 à 10."),
             ("STAG · 10 CH", "DIM=1,R=2,G=3,B=4,COLOR=5,STROBE=6,CONTROL=7,AUX1=8,AUX2=9,AUX3=10",
              _KREIOS_STAGE))),
    *family("Osram", ("KREIOS PAR 144 W", "KREIOS PAR 144 W IP"), "OS-KREIOS", "KREIOS PAR · § 3.4",
            (*_KREIOS_COMMON,
             ("ARC.2 · 4 CH", "R=1,G=2,B=3,W=4", "Mélange RGBW, gradateur virtuel."),
             ("AR2.d · 5 CH", "DIM=1,R=2,G=3,B=4,W=5", "Gradateur et mélange RGBW."),
             ("AR2.s · 6 CH", "DIM=1,R=2,G=3,B=4,W=5,STROBE=6", "Stroboscope inactif de 0 à 10."),
             ("STAG · 11 CH", "DIM=1,R=2,G=3,B=4,W=5,COLOR=6,STROBE=7,CONTROL=8,AUX1=9,AUX2=10,AUX3=11",
              _KREIOS_STAGE))),
    *family("Osram", ("KREIOS PAR 162 W", "KREIOS PAR 162 W IP"), "OS-KREIOS", "KREIOS PAR · § 3.4",
            (*_KREIOS_COMMON,
             ("AR2.d · 6 CH", "DIM=1,R=2,G=3,B=4,AUX1=5,W=6", _KREIOS_Y.strip()),
             ("AR2.s · 7 CH", "DIM=1,R=2,G=3,B=4,AUX1=5,W=6,STROBE=7",
              _KREIOS_Y + "Stroboscope inactif de 0 à 10."),
             ("STAG · 12 CH", "DIM=1,R=2,G=3,B=4,AUX1=5,W=6,COLOR=7,STROBE=8,CONTROL=9,AUX2=10,AUX3=11,AUX4=12",
              _KREIOS_Y + _KREIOS_STAGE))),
)
