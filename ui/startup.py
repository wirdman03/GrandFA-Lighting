"""Accueil local de GrandFA. Le lanceur reçoit le dossier choisi, sans chargement automatique."""
from dataclasses import dataclass
from datetime import datetime
import errno
import gc
import hashlib
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import re
import stat
import subprocess
import tempfile
import threading
import tkinter as tk
from tkinter import filedialog, ttk
from typing import NamedTuple
import unicodedata

if __package__:
    from . import desk_chrome, par_example, plateau_example
    from .surface_paint import BAR, SELECT, KEY, YELLOW, FAMILY, MONO
    from .gridview import BG, PANEL, INK, DIM, LIVE, GOLD, ERROR, FIELD, EDGE, desktop_metrics, watch_write
else:
    import desk_chrome, par_example, plateau_example
    from surface_paint import BAR, SELECT, KEY, YELLOW, FAMILY, MONO
    from gridview import BG, PANEL, INK, DIM, LIVE, GOLD, ERROR, FIELD, EDGE, desktop_metrics, watch_write


ACCENT, DEEP, CAP = SELECT, FIELD, "#9999a4"
JOURNALS = (("Spectacle", "show"), ("Automatique", "autosave"), ("Secours", "standby"))
GUIDES = {
    "accueil.md": "Démarrer GrandFA",
    "parcours-v1.md": "État des essais de spectacle",
    "transports-simulation.md": "Distinguer simulation et sorties physiques",
    "mouvements-position.md": "Vérifier les mouvements de Position",
    "prisme-accueil.md": "Premier spectacle avec Prisme",
    "repetition-locale.md": "Tester la conduite, les sauvegardes et la reconnexion",
    "paquet-linux.md": "Installation et lancement sur Linux",
    "conduite.md": "Piloter plusieurs séquences simultanément",
    "priorites.md": "Priorités et fusion HTP/LTP",
    "pause-sequence.md": "Suspendre et reprendre une séquence",
    "temp-pupitre.md": "Temp sur les exécuteurs F5",
    "temp.md": "Temp, activation et retrait d’une séquence",
    "lecture-playbacks.md": "Lire et armer la banque d’exécuteurs",
    "lecture-surface.md": "Page de pupitre et niveaux à la sortie",
    "adresses-cues.md": "Adresses de cue et compatibilité",
    "numeros-cues.md": "Insérer et renuméroter des cues",
    "sequence-surface.md": "Conduite et temps des séquences",
    "couleur-surface.md": "Sélection et mélange des couleurs",
    "surface.md": "Surface de conduite et touches",
    "affectations-touches.md": "Assign et fonctions des exécuteurs",
    "ecrans-detaches.md": "Ouvrir et piloter plusieurs écrans",
    "pentes-cycles.md": "Pentes des cycles",
    "pentes-ondes.md": "Accel et Decel des ondes",
    "largeurs-cycles.md": "Largeurs des cycles liés",
    "transitions-cycles.md": "Transitions des cycles liés",
    "pas-ondes.md": "Largeur et transition des pas",
    "mesure-programmeur.md": "Mesure des phasers",
    "vitesse-programmeur.md": "Vitesse et masters du programmeur",
    "phase-programmeur.md": "Régler la phase",
    "temps-individuels.md": "Temps individuels sur les encodeurs",
    "encodeurs-ecran.md": "Encodeurs, valeurs liées et Align",
    "ecran-pupitre.md": "Configurer l’écran et les barres du pupitre",
    "profils-pupitre.md": "Profils du pupitre et raccourcis",
    "masters-surface.md": "Master Controls et commandes personnalisées",
    "pools-etendus.md": "Relevé de 48 groupes et presets",
    "catalogue-affectations.md": "Catalogue des séquences et des cues",
    "banques-lecture.md": "Fenêtres de lecture et extensions",
    "filtre-at.md": "At Filter et transfert entre projecteurs",
    "pas-programmeur.md": "Single Step et Sync du programmeur",
    "couches-surface.md": "Couches de la feuille de projecteurs",
    "macros-surface.md": "Macros du pupitre et Xkeys",
    "phaser-surface.md": "Éditeur graphique de phasers",
    "scene-surface.md": "Plateau 3D du pupitre",
    "show-creator.md": "Créer des groupes et des presets universels",
    "patch-mapper-pupitre.md": "Adresses DMX et liaisons vidéo par cue",
    "recettes-timecode-pupitre.md": "Recettes et timecode dans les vues de conduite",
    "feuilles-pupitre.md": "Dimmer, DMX, contenu des cues et sélection",
    "suppression-vue.md": "Supprimer un bouton de vue",
    "vues-console.md": "Grille des fenêtres et boutons de vue",
    "interface.md": "Premiers pas au pupitre",
    "bandeau.md": "Suivi des pistes et des sauvegardes",
    "copie-spectacle.md": "Dupliquer un spectacle",
    "reglages-copie.md": "Réglages facultatifs à copier",
    "stockage-attente.md": "Sauvegarde interrompue et retour du pupitre",
    "historique-conduite.md": "Préparer une annulation en conduite",
    "historique-long.md": "Sauvegarder et reprendre un historique long",
    "stockage.md": "Sauvegardes et reprise",
    "enregistrement-conduite.md": "Enregistrer en conduite sans attendre le disque",
    "recus-apres-coupure.md": "Vérifier une sauvegarde après une déconnexion",
    "recus-deux-coupures.md": "Reprendre une vérification après deux interruptions",
    "recus-stockage.md": "Vérifier les points de retour et les reçus tardifs",
    "stockage-incidents.md": "Récupérer après un incident",
    "grands-journaux.md": "Contrôle de grands spectacles",
    "historique-ui.md": "Historique et points de retour",
    "presets-surface.md": "Sélection, enregistrement et rappel de presets",
    "effets-reference.md": "Catalogue, chenillards et rappel des effets",
    "grille-signee.md": "Coordonnées négatives dans la grille de sélection",
    "grille-setup.md": "Déplacer un bloc dans la grille de sélection",
    "selection-individuelle.md": "Parcourir une sélection avec Previous, Next et Set",
    "gestes-programmeur.md": "Sélection, Clear et niveaux du programmeur",
    "temps-exec.md": "Exec Time · temps de restitution",
    "priorites-operateur.md": "Prog Time et corrections SUPER",
    "temps-prog.md": "Prog Time · temps du programmeur",
    "sauts-rapides.md": "Sauts rapides de séquence",
    "sauts-executeurs.md": "Sauts rapides sur exécuteur",
    "reglages-feuille.md": "Réglages de la feuille Fixture",
    "clavier-commande.md": "Clavier et historique",
    "commandes-surface.md": "Syntaxe de programmation au pupitre",
    "reconnexion.md": "Rattacher un pupitre",
    "reconnexion-windows.md": "Reconnexion sous Windows",
    "verification-poste.md": "Diagnostic du poste",
    "banc-av.md": "Synchronisation lumière et vidéo",
    "banc-av-local.md": "Mesures des réveils du rendu",
    "team-guest.md": "Poste invité",
    "collaboration-ui.md": "Travail en équipe",
    "liaison-equipe.md": "Configurer une équipe",
    "patchbay.md": "Plan de patch",
    "personnalites.md": "Personnalités",
    "remplacement-ui.md": "Remplacer des modes par lot",
    "retour-modes.md": "Contrôler le patch après retour sur copie",
    "remplacement.md": "Compatibilité des modes",
    "calibration-ui.md": "Étalonnage",
    "calibration-lots-ui.md": "Copier des corrections entre projecteurs",
    "calibration-lots.md": "Vérification des lots de calibration",
    "formats.md": "Imports et exports GDTF et MVR",
    "mvr-type-generique.md": "Conserver les types génériques au réexport MVR",
    "mvr-lecture-tierce.md": "Vérifier un échange MVR avec deux lecteurs indépendants",
    "gdtf-tetes-departs.md": "Têtes répétées sur plusieurs univers",
    "gdtf-pixels-conditionnels.md": "Conditions propres à chaque pixel",
    "gdtf-tetes-repetees.md": "Têtes avec commandes par module",
    "gdtf-cells.md": "Matrices de pixels",
    "gdtf-breaks.md": "Appareils à plusieurs départs DMX",
    "gdtf-references-breaks.md": "Un pixel par départ DMX",
    "gdtf-pixels-multibreak.md": "Plusieurs pixels par départ DMX",
    "gdtf-commun-departs.md": "Plages communes sur plusieurs départs",
    "gdtf-modules-departs-fixes.md": "Modules de pixels à départs fixes",
    "gdtf-modules-departs-attribues.md": "Attribuer les départs par pixel",
    "gdtf-modules-conditionnels.md": "Pixels sous une tête conditionnelle",
    "gdtf-commun-conditionnel.md": "Fonctions conditionnelles sur une tête commune",
    "gdtf-tete-pixels.md": "Tête et pixels sur plusieurs départs DMX",
    "gdtf-panneaux.md": "Panneaux de pixels avec modules imbriqués",
    "catalogue-gdtf.md": "Catalogue GDTF",
    "gdtf-avant-remplacement.md": "Comparer les fonctions GDTF avant remplacement",
    "gdtf-conditions.md": "Lire une fonction GDTF pilotée par un autre canal",
    "gdtf-projection.md": "Préparer un patch GDTF lié entre blocs",
    "atelier-blocs.md": "Atelier Trio · un sélecteur et trois pixels sans boîtier",
    "gdtf-mvr-blocs.md": "Retrouver les conditions entre blocs après un échange MVR",
    "gdtf-edition-blocs.md": "Ajouter et programmer un appareil GDTF entre blocs",
    "gdtf-cibles.md": "Retrouver les cibles et les valeurs d’un lien GDTF",
    "blocs-programmeur.md": "Régler plusieurs blocs en un geste annulable",
    "gdtf-liens.md": "Examiner les canaux liés dans plusieurs blocs sans toucher au patch",
    "gdtf-ensemble.md": "Programmer tous les canaux liés en une seule édition",
    "plages-programmeur.md": "Plages GDTF dans le programmeur",
    "reperes-video-mvr.md": "Lire les repères et les visées vidéo",
    "video-mvr.md": "Lire les écrans et les vidéoprojecteurs MVR",
    "symboles-mvr.md": "Symboles MVR et décors imbriqués",
    "objets-mvr.md": "Décors, ponts et supports MVR",
    "mvr-visees.md": "Points de visée MVR",
    "pointage-mvr.md": "Vérifier une scène avant import",
    "grille-ui.md": "Grille de sélection",
    "grille-cellules.md": "Placer les cellules en grille",
    "grille-tete.md": "Sélectionner les pixels autour d’une tête commune",
    "grille-repatch.md": "Garder une sélection après réadressage",
    "grille-departs.md": "Placer les départs M3 séparément",
    "grille-mixte.md": "Réunir appareils, têtes et pixels sur une grille",
    "aveugle-reprise.md": "Retrouver le direct après une coupure en aveugle",
    "programmeur-ui.md": "Programmeur",
    "palettes.md": "Palettes de presets",
    "choix-reprise.md": "Comparer les sauvegardes",
    "noeuds.md": "Répétition sur trois récepteurs",
    "reprise-passerelle.md": "Reprendre après la perte de la passerelle",
    "retour-noeud.md": "Retour d’un nœud en cours de répétition",
    "election-contenu.md": "Vérifier chaque copie avant la relève",
    "copies-noeud.md": "Conserver et restaurer les copies locales",
    "recettes-ui.md": "Recettes",
    "recettes-lots-ui.md": "Actualiser plusieurs recettes",
    "recettes-effets.md": "Comparer les effets hérités des recettes",
    "recettes-equipe.md": "Comparer un lot de recettes entre deux postes",
    "recettes-dependances.md": "Chercher les liens entre recettes",
    "recette-concurrente.md": "Contrôler les recettes de plusieurs séquences actives",
    "recettes-lots.md": "Revue des calculs par séquence",
    "roues-profils.md": "Comparer les niveaux et les plages de roue",
    "recettes-profils.md": "Recettes après changement de profil",
    "mtc-bascule.md": "Changement de cadence MTC",
    "retards-dmx.md": "Diagnostic de la cadence DMX",
    "references-ui.md": "Usages de presets",
    "cues_ui.md": "Feuille de séquences",
    "repere-follow.md": "Recaler un repère après un FOLLOW",
    "departs-longues-sequences.md": "Tracking et départs successifs",
    "temps-conduite.md": "Pause, transfert et départs vidéo",
    "conduite-transition.md": "Redémarrer pendant une extinction",
    "chargement-cue-ui.md": "Préparer une cue dans la feuille",
    "chargement-cue.md": "Préparation et déclenchement d’une cue",
    "vitesse-repetition-ui.md": "Vitesse des séquences en répétition",
    "vitesse-repetition.md": "Contrôler les horloges des trois copies",
    "vitesse-ui.md": "Vitesse de lecture par séquence",
    "vitesse-sequence.md": "Horloge de lecture et enchaînements",
    "origine-cues-ui.md": "Suivi des cues",
    "parties-ui.md": "Parties de cue",
    "lecture-parties.md": "Comparer les temps programmés et les valeurs en lecture",
    "mix-ui.md": "Priorités et masters",
    "reperage-ui.md": "Repérage et maintien",
    "cycles-ui.md": "Cycles",
    "largeurs.md": "Durée et largeur des pas",
    "trajectoires.md": "Trajectoires Pan / Tilt",
    "trajectoires-reprise.md": "Rattacher le pupitre pendant deux mouvements",
    "trajectoire-partielle.md": "Trajectoires et édition d’un axe",
    "relecture-trajectoires.md": "Reprendre une paire de trajectoires",
    "wing.md": "Exécuteurs",
    "fusion-croisee.md": "Raccorder les corrections pendant le repli vidéo",
    "relance-croisee.md": "Relancer une correction sur une base SUPER",
    "fusion-reprise.md": "Reprendre la main après la vidéo",
    "solo-mix.md": "Lire le mixage sous SOLO et FLASH",
    "extensions.md": "Macros et extensions",
    "series-macros.md": "Préparer une série de niveaux",
    "series-tournee.md": "Vérifier une série sur trois postes",
    "series-equipe.md": "Relire une série et la comparer à une proposition",
    "variantes-macros.md": "Variantes de macros",
    "impact-macros.md": "Comparer le DMX avant une macro",
    "proposition-modele.md": "Comparer le DMX proposé par un invité",
    "pistes-externes.md": "Suivre deux pistes et leur source de timecode",
    "timeline-ui.md": "Frise de conduite",
    "reprise-externe.md": "Reprendre après une perte de timecode",
    "latence-ui.md": "Compensation du timecode",
    "time_inputs.md": "Entrées de timecode",
    "ltc-ui.md": "Écouter une ligne LTC",
    "scene3d.md": "Scène 3D",
    "ecrans-conduite.md": "Réagir à un changement d’écran pendant la conduite",
    "gestes-ecrans.md": "Commandes simultanées et retrait d’un écran",
    "gestes-sessions.md": "Appuis, faders et changement de liaison",
    "focus-gestes.md": "Annuler un geste au changement de fenêtre",
    "scene-tete.md": "Tête commune et pixels dans la scène",
    "optique.md": "Vérifier les courses optiques",
    "optique-mesures.md": "Vérifier les axes, le zoom et la lumière",
    "photometrie.md": "Estimer l’éclairement au sol",
    "pointage.md": "Pointage dans la scène 3D",
    "ecrans-natifs.md": "Écrans détectés par le système",
    "workspaces.md": "Espaces de travail",
    "layouts.md": "Plans tactiles",
    "etat-liaisons.md": "État des liaisons du pupitre",
    "cadence-moteur.md": "Cadence du moteur et retards de rendu",
    "ports-lecture.md": "Lecture des autorisations de sortie",
    "net-dmx.md": "DMX réseau en unicast IPv4",
    "reprise-artdmx.md": "Reprendre une sortie Art-Net",
    "reprise-sacn.md": "Reprendre une sortie sACN dès la première image",
    "sacn-multicast.md": "sACN multicast IPv4",
    "sacn-decouverte.md": "Annoncer les univers sACN en multicast",
    "discovery.md": "Découverte privée des univers",
    "net-dmx-ui.md": "Art-Net et sACN",
    "artsync.md": "Synchroniser les univers Art-Net",
    "pupitre-sacn-sync.md": "Piloter une entrée sACN synchronisée",
    "sacn-sync.md": "Repères et délais sACN",
    "pupitre-sacn-emission.md": "Émettre des repères sACN",
    "sacn-emission.md": "Lots et protection des sorties sACN",
    "mur-dmx.md": "Mur DMX et écarts",
    "cadence-dmx.md": "Cadence de sortie DMX",
    "routes-ui.md": "Routage des entrées",
    "melange-entrees.md": "Suivre un attribut de l’entrée aux octets DMX",
    "reprise-sources.md": "Reprise des sources concurrentes",
    "repli-video.md": "Reprise progressive des entrées",
    "entrees-pixels.md": "Entrées de pixels",
    "fixture-ofl.md": "Ajouter un projecteur depuis la bibliothèque OFL",
    "bibliotheque-projecteurs.md": "Projecteurs · choix, adresses et import de modes",
    "catalogue-actualise.md": "Actualiser les profils Open Fixture Library",
    "fenetres-pupitre.md": "Déplacer, redimensionner et fermer les fenêtres",
    "shehds-essais.md": "SHEHDS • Flat 18×18 W et PAR 18×12 W, quatre modes",
    "rdm-protocole.md": "Vérifier le boîtier USB Pro et découvrir les appareils RDM",
    "mcp-protocole.md": "Commander GrandFA avec une IA locale par MCP",
    "interfaces-dmx.md": "Boîtiers DMX et pilotes compatibles",
    "usb-pupitre.md": "Choisir un boîtier USB DMX sur le pupitre",
    "usb-direct.md": "Open DMX USB · sortie directe",
    "usb-dmx.md": "Protocole DMX USB Pro",
    "usb-windows.md": "DMX USB Pro · ports COM sous Windows",
    "usb-terminal.md": "Terminal USB sur Mac et Linux",
    "usb-melange-pixels.md": "Fondus de pixels vers une sortie USB Pro simulée",
    "passerelle-ola.md": "Passerelle Art-Net vers OLA",
    "ola-usb.md": "Vérifier la sortie USB Pro avec OLA",
    "ola-ftdi.md": "Open DMX USB · observer la sortie FTDI d’OLA",
    "ola-multiligne.md": "Deux univers OLA, arrêt et reprise",
    "ola-sacn.md": "Reprise sélective des pixels sACN produits par OLA",
    "ola-pixels.md": "Reprise des pixels 16 bits depuis OLA",
    "midi-stream.md": "Flux MIDI et horloge musicale",
    "midi-hub.md": "Gérer les ports MIDI dans le moteur",
    "midi-native.md": "Ports MIDI natifs",
    "midi-cues-transport.md": "Envoi des cues MIDI",
    "midi-retrait-alsa.md": "Changer de récepteur vidéo sur une liaison MIDI virtuelle",
    "mtc-alsa.md": "Contrôler le MTC avec un lecteur ALSA indépendant",
    "mtc-interoperabilite.md": "Correspondance MTC entre deux postes simulés",
    "mtc-sortie.md": "Synchroniser une position vidéo par MIDI Time Code",
    "mtc-protocole.md": "Sortie MTC depuis la conduite",
    "mtc-transitions.md": "Sortie MTC après interruption",
    "mtc-banc.md": "Mesurer le MTC en mémoire",
    "ports-midi-ui.md": "Ports MIDI",
    "notes-midi-protegees.md": "Rattacher chaque note MIDI à son appui",
    "revocation-midi.md": "Fermer la sortie et relâcher les notes manuelles",
    "retrait-cues-midi.md": "Terminer les cues avant de réutiliser une sortie MIDI",
    "retrait-midi.md": "Réaffecter un contrôle MIDI sans reprendre un ancien appui",
    "osc-ports.md": "Ports OSC et ArtTimeCode",
    "telecommandes-ui.md": "Télécommandes",
    "synchronisation.md": "Mesure de la synchronisation lumière et vidéo",
    "catalogue.md": "Catalogue de paramètres OSCQuery",
    "catalogue-osc-conflit.md": "Quand le catalogue vidéo change pendant une relecture",
    "profils.md": "Profils OSCQuery du banc local",
    "prise-video-operateur.md": "Prendre la main pendant le retour d’une entrée vidéo",
    "madmapper.md": "Simulation MadMapper",
    "mapper-fichiers.md": "Comparer deux fichiers OSCQuery hors ligne",
    "mapper-link-ui.md": "Liaison OSC avec MadMapper",
    "osc-arguments.md": "Plusieurs valeurs dans un message OSC",
    "mapper-bindings.md": "Paramètres MadMapper par cue",
    "retour-mapper.md": "Suivi des paramètres OSCQuery",
    "repetition-video.md": "Répétition vidéo à blanc",
    "mapper-contrats.md": "Comparer deux catalogues MadMapper",
    "recouvrements-video.md": "Cibles communes à plusieurs cues",
    "mapper-conduite.md": "Relire la conduite vidéo, OSC et MIDI",
    "mapper-milliemes.md": "MadMapper et cues au millième",
    "mapper-plan.md": "Comparer plusieurs cues MadMapper",
    "mapper-catalogue-live.md": "Changer de catalogue en conduite",
    "mapper-conflits.md": "Repérer les collisions et les arguments refusés",
    "mapper-remap.md": "Corriger un chemin OSC sur plusieurs cues",
    "osc-compteurs.md": "Comprendre les départs OSC rejetés",
    "mapper-rearm.md": "Couper et réarmer les départs OSC",
    "mapper-midi-ui.md": "Cues MIDI pour MadMapper",
    "confirmation-cues-midi.md": "Confirmer une cue MIDI après un changement",
    "reattribution-midi-ui.md": "Réattribuer les messages MIDI du plan",
    "reattribution-midi.md": "Vérification des lots MIDI",
    "tempo.md": "Vitesse de conduite et battements simulés",
    "tempo-partage.md": "Partager le tempo entre lumière et vidéo",
    "frappe.md": "Régler un cycle au tempo frappé",
    "reprise-tempo.md": "Changer de référence pendant un fondu",
    "ltc-audio.md": "Entrée ligne LTC",
    "timecode.md": "Timecode interne et référence simulée",
    "tempo-ui.md": "Tempo MIDI",
    "mtc-ui.md": "Position vidéo par MTC",
    "mtc-diagnostic-pilote.md": "Comprendre une perte de sortie MTC",
    "mtc-retrait-ui.md": "Arrêt MTC et message en cours",
    "mtc-retrait.md": "Retrait et disponibilité de la sortie MTC",
    "cluster.md": "Répétition à trois processus",
    "cluster-ui.md": "Répéter avec trois copies locales",
    "collaboration.md": "Propositions d’édition partagées",
    "contrats.md": "Principes du projet GrandFA",
    "cycles-relatifs.md": "Faire varier un attribut autour de sa base",
    "echange-profils.md": "Échanger les personnalités et le placement des projecteurs",
    "endurance.md": "Essais longs en boucle locale",
    "equipe-machines.md": "Comparer deux propositions reçues de postes distincts",
    "fixtures.md": "Hiérarchie, calibration et inhibition",
    "focus-evenements.md": "Relâcher les touches du pupitre après une interruption",
    "fusion-presets.md": "Changer de preset pendant un fondu",
    "gdtf-plages.md": "Lire les plages DMX et les roues avant le patch",
    "grille.md": "Grille de sélection et coordonnées",
    "grille-grands-plans.md": "Selection Grid sur de grands plans",
    "journal-node.md": "Réplique passive du spectacle",
    "latence.md": "Compensation des positions externes",
    "liaison-noeud.md": "Relier une réplique passive du journal",
    "longue-conduite.md": "Deux heures de conduite simulée",
    "modeles-equipe.md": "Proposer un modèle à un poste maître",
    "oracle-priorites.md": "Contrôle indépendant des priorités et des exécuteurs",
    "origine-cues.md": "Retrouver l’origine des valeurs d’une cue",
    "osc-live.md": "Télécommandes OSC et horloge ArtTimeCode en unicast",
    "parts.md": "Parties de cue, noms et adresses",
    "passage-main.md": "Passer la main pendant un fondu de STOP",
    "patch-lots.md": "Déplacer plusieurs univers de projecteurs",
    "phaser.md": "Modulation à deux pas",
    "presets-lots.md": "Rendre cohérente une série de presets liés",
    "presets-lots-ui.md": "Modifier plusieurs presets ensemble",
    "protocoles.md": "Protocoles de sortie · banc local",
    "quorum.md": "Autorité de sortie à trois voix",
    "recettes.md": "Recettes par cue",
    "recettes-bascule-moteur.md": "Reprendre les recettes après un changement de moteur",
    "recettes-conflit-groupe.md": "Reprendre une revue de recettes quand le groupe change",
    "recettes-fondu.md": "Simuler un fondu avant de fusionner des recettes",
    "references-presets.md": "Retrouver les usages d’un preset",
    "relatif.md": "Programmeur et couches des cues",
    "remote.md": "Télécommandes MIDI et OSC du banc local",
    "rendu.md": "Assemblage des univers et comparaison des sorties",
    "reperage.md": "Repérage et maintien temporaire",
    "replication.md": "Réplique du journal en mémoire",
    "reprise-machines.md": "Perte de la passerelle sur quatre machines de test",
    "retour-parties.md": "Retrouver une base SUPER après une correction",
    "reveil.md": "Réveil et mesure du rendu à 40 Hz",
    "routes.md": "Entrées, renvois et retour à la conduite",
    "series-relecture.md": "Relire une série après remplacement de sa macro",
    "stage.md": "Calcul et limites de l’implantation 3D",
    "tactile.md": "Manier deux faders",
    "temoin-cadence.md": "Comparer le rendu à une horloge témoin",
    "temoin-sortie.md": "Contrôler la remise de chaque trame en mémoire",
    "temps-sources.md": "Reprendre la main pendant un fondu",
    "tournee.md": "Faire voyager un spectacle d’essai entre cinq postes",
    "visee-butees.md": "Vérifier la visée aux butées",
}
MAX_GUIDE = 512*1024
MAX_JOURNAL = 128*1024*1024
INVALID = frozenset('<>:"/\\|?*')
RESERVED = re.compile(r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³])")


# Seuls les noms de GUIDES peuvent servir de chemins. Les mots-clés restent
# des repères de recherche, sans détection de port ni ouverture de fichier.
GUIDE_TERMS = {
    "bibliotheque-projecteurs.md": "library patch fixtures import canaux FID cellules adresse "
                                   "détails F1 QLC QXF GDTF JSON Cameo ZENIT Zenith W300 SHEHDS",
    "catalogue-actualise.md": "OFL actualiser vérifier cache public bibliothèque",
    "fenetres-pupitre.md": "croix déplacer glisser titre agrandir réduire taille bandeau "
                            "fenêtres Preset diagnostic DMX labo Maj F2 feuille séquence",
    "fixture-ofl.md": "patch library fabricant modèle mode insertion insert new fixtures adresse FID",
    "shehds-essais.md": "18x12W RGBW rouge A010 4CH 8CH preset gradateur",
    "rdm-protocole.md": "ENTTEC 70304 firmware contrôleur découverte diagnostic USB Pro",
    "mcp-protocole.md": "intelligence artificielle serveur codex JSON TOML AI Control permissions",
    "usb-direct.md": "ENTTEC 70303 FTDI OpenDMX boîtier F2",
    "usb-dmx.md": "ENTTEC 70304 boîtier",
    "interfaces-dmx.md": "boîtier interface pilote adaptateur USB ENTTEC OLA CLENLED Art-Net sACN bêta",
    "usb-pupitre.md": "ENTTEC boîtier interface F2 connector configuration",
    "usb-terminal.md": "ENTTEC Pro port série macOS Linux",
    "usb-windows.md": "ENTTEC boîtier port série COM",
    "ola-ftdi.md": "ENTTEC OpenDMX",
    "ola-usb.md": "ENTTEC boîtier Pro",
    "reprise-artdmx.md": "ArtNet",
    "net-dmx-ui.md": "ArtNet E1.31 F2",
    "reprise-sacn.md": "E1.31",
    "priorites.md": "priorité fusion HTP LTP playback",
    "historique-conduite.md": "undo redo annuler rétablir",
    "stockage.md": "save backup autosave secours",
    "stockage-attente.md": "save place disque",
    "reconnexion.md": "pupitre détaché",
    "temp-pupitre.md": "maintien touche playback",
    "visee-butees.md": "pan tilt position",
    "prisme-accueil.md": "exemple démo",
}


def guide_words(value):
    normal = unicodedata.normalize("NFKD", value.casefold()).replace("œ", "oe")
    return re.findall(r"[a-z0-9]+", "".join(c for c in normal if not unicodedata.combining(c)))


def guide_index(name):
    mapper = "MadMapper" if "mapper" in name else ""
    return " ".join(guide_words(f"{GUIDES[name]} {name[:-3]} {GUIDE_TERMS.get(name, '')} {mapper}"))


def readable(text):
    return not any(unicodedata.category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp") for c in text)


def valid_name(name):
    """Un seul composant, également utilisable sur un poste Windows."""
    if not name or not name.strip():
        raise ValueError("Indique le nom du nouveau spectacle.")
    if name != name.strip() or name.endswith("."):
        raise ValueError("Retire les espaces aux extrémités et le point final.")
    if INVALID.intersection(name) or not readable(name):
        raise ValueError("Utilise un nom simple, sans séparateur de dossier ni caractère réservé.")
    if RESERVED.fullmatch(name.partition(".")[0].rstrip().upper()):
        raise ValueError("Ce nom est réservé sur Windows. Choisis un autre nom.")
    if len(name.encode("utf-8")) > 255:
        raise ValueError("Nom trop long. Utilise au maximum 255 octets en UTF-8.")
    return name


def absolute(value):
    text = os.fspath(value)
    if not text or not readable(text) or text.startswith(("//", "\\\\")) or not Path(text).is_absolute():
        raise ValueError("Choisis un chemin local absolu et lisible.")
    path = Path(text).resolve(strict=True)
    if not readable(str(path)) or str(path).startswith(("//", "\\\\")):
        raise ValueError("Le chemin réel du dossier doit être local et lisible.")
    return path


@dataclass(frozen=True)
class Directory:
    path: Path
    device: int
    inode: int

    @classmethod
    def inspect(cls, raw):
        path = absolute(raw)
        meta = path.stat()
        if not stat.S_ISDIR(meta.st_mode):
            raise ValueError("Choisis le dossier du spectacle, pas un fichier.")
        return cls(path, meta.st_dev, meta.st_ino)

    def verify(self):
        if self.inspect(self.path) != self:
            raise ValueError("Le dossier a été remplacé. Sélectionne-le de nouveau.")
        return self.path

    def create(self, name):
        target = self.verify()/valid_name(name)
        # Un mkdir exclusif. Aucun temporaire, essai d’écriture ou effacement du nom existant.
        if os.mkdir in os.supports_dir_fd:
            flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
            fd = os.open(self.path, flags)
            try:
                now = os.fstat(fd)
                if (now.st_dev, now.st_ino) != (self.device, self.inode):
                    raise ValueError("Le dossier parent a changé. Sélectionne-le de nouveau.")
                os.mkdir(name, mode=0o700, dir_fd=fd)
            finally:
                os.close(fd)
        else:
            target.mkdir(mode=0o700, parents=False, exist_ok=False)
        self.verify()
        child = self.inspect(target)
        if child.path.parent != self.path or target.is_symlink():
            raise ValueError("Vérifie le dossier créé. Son emplacement a changé.")
        return child.path


def plain(meta):
    return (stat.S_ISREG(meta.st_mode) and meta.st_nlink <= 1
            and not getattr(meta, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def size_text(size):
    if size < 1024:
        return f"{size} o"
    value, suffix = (size/1024, "Kio") if size < 1024**2 else (size/1024**2, "Mio")
    return (f"{value:.1f} "+suffix).replace(".", ",")


class Record(NamedTuple):
    date: str
    size: str
    tone: str
    stamp: tuple | None = None


def record(path):
    """Métadonnées du nom prévu uniquement. Un lien ne donne pas accès à sa cible."""
    try:
        meta = path.lstat()
    except FileNotFoundError:
        return Record("Absent", "", DIM)
    except OSError:
        return Record("Accès impossible", "", GOLD)
    if not plain(meta):
        return Record("Fichier à vérifier", "", GOLD)
    if not meta.st_size:
        return Record("Fichier vide", "", GOLD)
    if meta.st_size > MAX_JOURNAL:
        return Record("Plus de 128 Mio", "", GOLD)
    try:
        when = datetime.fromtimestamp(meta.st_mtime).strftime("%d/%m/%Y  %H:%M")
    except (OverflowError, ValueError, OSError):
        when = "Date indisponible"
    # Même identité que show_copy._identity, issue du lstat qui fournit la ligne.
    stamp = meta.st_dev, meta.st_ino, meta.st_size, meta.st_mtime_ns, meta.st_ctime_ns
    return Record(when, size_text(meta.st_size), INK, stamp)


def inventory(folder):
    path = folder.verify()
    return tuple(record(path/(stem+suffix)) for _, stem in JOURNALS
                 for suffix in (".journal", ".journal.bak"))


def error_message(exc):
    if isinstance(exc, FileExistsError):
        return "Ce nom existe déjà. Choisis un autre nom ou ouvre le dossier existant."
    if isinstance(exc, PermissionError):
        return "Accès refusé. Vérifie les droits du dossier ou choisis un autre emplacement."
    if isinstance(exc, FileNotFoundError):
        return "Le dossier a disparu. Sélectionne de nouveau son emplacement."
    if isinstance(exc, OSError):
        if exc.errno == errno.ENOSPC:
            return "Le volume n’a plus assez de place pour créer ce dossier."
        if exc.errno == errno.EROFS:
            return "Ce volume est en lecture seule. Choisis un emplacement accessible en écriture."
        if exc.errno == errno.ENAMETOOLONG:
            return "Le chemin est trop long pour ce volume. Choisis un nom ou un emplacement plus court."
    if isinstance(exc, ValueError) and not isinstance(exc, UnicodeError):
        return str(exc)
    return "Vérifie le type de dossier, son chemin et la disponibilité du volume."


def read_guide(docs, name):
    if name not in GUIDES:
        raise ValueError("Guide non proposé.")
    path = Path(docs)/name
    info = path.lstat()
    if not plain(info) or not 0 < info.st_size <= MAX_GUIDE:
        raise ValueError("Guide local illisible.")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        opened = os.fstat(stream.fileno())
        if not plain(opened) or not os.path.samestat(info, opened):
            raise ValueError("Le guide a changé.")
        raw = stream.read(MAX_GUIDE+1)
    if len(raw) != info.st_size:
        raise ValueError("Le guide a changé.")
    return raw.decode("utf-8-sig")


# Les exemples livrés sont du texte exécutable par le moteur. Autoriser
# uniquement les 20 lignes de la version revue, avec fins LF ou CRLF.
PLATEAU = "plateau"
PLATEAU_SHA256 = "87af5ceed5587a7e6559f84273508a351686acd7370aa68bbb40d98c833c0d8e"
PRISME_SHA256 = "a7696e094196b51055b689f4136afb323bf73437b13a70c4933600ff23b497d7"


def _small(path, limit=1024):
    meta = path.lstat()
    if not plain(meta) or not 0 < meta.st_size <= limit:
        raise ValueError("Fichier local inattendu.")
    flags = (os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
             | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(os.open(path, flags), "rb") as f:
        now = os.fstat(f.fileno())
        if not plain(now) or not os.path.samestat(meta, now):
            raise ValueError("Le fichier a changé.")
        data = f.read(limit+1)
    if len(data) != meta.st_size:
        raise ValueError("Le fichier a changé.")
    return data


def prisme_source(docs):
    """Ressource du même paquet que les guides, jamais du répertoire courant."""
    try:
        examples = absolute(Path(docs).parent)/"examples"
        meta = examples.lstat()
        if (not stat.S_ISDIR(meta.st_mode)
                or getattr(meta, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError
        commands = _small(examples/"prisme.txt").replace(b"\r\n", b"\n")
    except (ValueError, OSError, RuntimeError):
        raise ValueError("Prisme indisponible. Vérifie examples/prisme.txt à côté du dossier docs.") from None
    if hashlib.sha256(commands).hexdigest() != PRISME_SHA256:
        raise ValueError("Prisme a changé. Utilise l’exemple d’origine livré avec cette version de GrandFA.")
    return commands


def prisme_engine(engine):
    try:
        if engine and (path := absolute(engine)).is_file():
            return path
    except (OSError, ValueError, RuntimeError):
        pass
    raise ValueError("Moteur local introuvable. Vérifie le poste avec Diagnostic.")


def prisme_name(name):
    valid_name(name)
    if name.startswith("._") or name.lower() == "lanterne.journal.lock":
        raise ValueError("Ce nom est réservé au stockage. Choisis un autre nom.")
    return name


def prisme_target(parent, name):
    target = parent.verify()/prisme_name(name)
    try:
        target.lstat()
    except FileNotFoundError:
        return target
    raise FileExistsError


def prepare_prisme(engine, docs, parent, name):
    """Produire le journal hors conduite puis le publier par la copie vérifiée."""
    if __package__:
        from . import show_copy
    else:
        import show_copy
    engine = prisme_engine(engine)
    commands = prisme_source(docs)
    prisme_target(parent, name)
    with tempfile.TemporaryDirectory(prefix="lanterne-prisme-") as directory:
        try:
            run = subprocess.run([engine, "--exit-on-eof"], cwd=directory, input=commands+b"SAVE\nQUIT\n",
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 timeout=15, creationflags=show_copy.FLAGS)
        except (OSError, subprocess.SubprocessError):
            raise ValueError("Le moteur n’a pas terminé la préparation. Vérifie le poste avec Diagnostic.") from None
        replies = [s for s in run.stdout.splitlines() if not s.startswith(b"FRAME ")]
        expected = [b"OK "+s for s in commands.splitlines()] + [b"OK SAVE revision=20"]
        if run.returncode or replies != expected:
            raise ValueError("Le moteur n’a pas confirmé les 20 étapes de Prisme et la sauvegarde.")
        review = show_copy.inspect(engine, Directory.inspect(directory), "show.journal")
        if review.steps != 20 or review.version != 2 or review.payload.splitlines()[1:-1] != commands.splitlines():
            raise ValueError("Le journal préparé ne correspond pas à Prisme.")
        created = show_copy.create(engine, review, parent, name, ())
        try:
            if _small(created.verify()/"show.journal") != review.payload:
                raise ValueError
        except (OSError, ValueError, RuntimeError):
            raise ValueError("Dossier créé, journal non confirmé. Vérifie le dossier avec Ouvrir.") from None
        return created, review.payload


def prepare_par(engine, parent, name, channels):
    """Build only the selected PAR. No reads or writes in the user's show."""
    if type(channels) is not int or channels not in par_example.MODES:
        raise ValueError("Mode du PAR inconnu.")
    return _prepare_generated(engine, parent, name, channels)


def _prepare_generated(engine, parent, name, model):
    """Only publish a local example after a fresh engine has validated its journal."""
    if __package__:
        from . import show_copy
    else:
        import show_copy
    engine = prisme_engine(engine)
    prisme_target(parent, name)
    with tempfile.TemporaryDirectory(prefix="lanterne-essai-") as directory:
        try:
            if model == PLATEAU:
                saved = plateau_example.build(engine, Path(directory), effects=True)
                steps = 44
                if hashlib.sha256(saved).hexdigest() != PLATEAU_SHA256:
                    raise ValueError("Le plateau diffère de l’exemple vérifié. Aucun dossier créé.")
            else:
                saved = par_example.build(engine, Path(directory), model)
                steps = 64 if model in (6, 10) else 62
        except subprocess.SubprocessError:
            raise ValueError("Le moteur n’a pas confirmé l’essai. Vérifie le poste avec Diagnostic.") from None
        review = show_copy.inspect(engine, Directory.inspect(directory), "show.journal")
        if review.steps != steps or review.version != 2 or review.payload != saved:
            raise ValueError("Le journal ne correspond pas à l’essai demandé.")
        created = show_copy.create(engine, review, parent, name, ())
        try:
            if _small(created.verify()/"show.journal", len(saved)) != saved:
                raise ValueError
        except (OSError, ValueError, RuntimeError):
            raise ValueError("Dossier créé, journal non confirmé. Vérifie le dossier dans Spectacles.") from None
        return created, saved


def _prepare_prisme(queue, engine, docs, parent, name, channels):
    try:
        if channels == PLATEAU:
            result = _prepare_generated(engine, parent, name, channels)
        elif channels:
            result = prepare_par(engine, parent, name, channels)
        else:
            result = prepare_prisme(engine, docs, parent, name)
    except Exception as exc:
        queue.put((None, error_message(exc)))
    else:
        queue.put((result, ""))


def font(size, bold=False):
    return FAMILY, -size, "bold" if bold else "normal"


def label(parent, text="", color=DIM, size=15, bold=False, **options):
    return tk.Label(parent, bg=parent["bg"], fg=color, font=font(size, bold), text=text, anchor="w",
                    justify="left", padx=0, pady=0, **options)


def field(parent, variable, readonly=False):
    return tk.Entry(parent, textvariable=variable, font=font(16), width=1, fg=INK, bg=DEEP,
                    readonlybackground=DEEP, insertbackground=YELLOW, selectbackground=YELLOW,
                    selectforeground=DEEP, relief="flat", borderwidth=0, highlightthickness=1,
                    highlightbackground=EDGE, highlightcolor=YELLOW, state="readonly" if readonly else "normal")


def icon(c, name, x, y, color):
    """Pictogrammes dessinés dans un carré de 24 pixels, centrés sur (x, y)."""
    def stroke(*coords):
        c.create_line(*(v+(x if i%2 == 0 else y) for i, v in enumerate(coords)),
                      fill=color, width=2, capstyle="round", joinstyle="round")

    def circle(dx, dy, r):
        c.create_oval(x+dx-r, y+dy-r, x+dx+r, y+dy+r, outline=color, width=2)

    if name == "open":
        stroke(-10, 7, -10, -8, -3, -8, 0, -5, 9, -5, 9, -2)
        stroke(-10, 7, -6, -2, 11, -2, 7, 7, -10, 7)
    elif name == "new":
        stroke(-9, 9, -9, -9, 9, -9, 9, 9, -9, 9)
        stroke(-4, 0, 4, 0)
        stroke(0, -4, 0, 4)
    elif name == "close":
        stroke(-7,-7,7,7)
        stroke(-7,7,7,-7)
    elif name == "copy":
        stroke(-9,5,-9,-9,4,-9,4,-6)
        stroke(-4,9,-4,-4,9,-4,9,9,-4,9)
    elif name == "refresh":
        c.create_arc(x-8,y-8,x+8,y+8,start=35,extent=275,outline=color,width=2,style="arc")
        stroke(6,-10,7,-4,1,-4)
    elif name == "prisme":
        stroke(-10,8,0,-9,10,8,-10,8)
        stroke(-2,2,6,2)
        stroke(1,5,8,5)
    elif name == "guest":
        circle(-3, -5, 4)
        stroke(-10, 8, -9, 4, -6, 2, 0, 2, 3, 4, 4, 8)
        stroke(5, -2, 11, -2)
        stroke(8, -5, 11, -2, 8, 1)
    elif name == "diagnostic":
        stroke(-11, 1, -6, 1, -2, -8, 2, 8, 6, 1, 11, 1)
    elif name == "guide":
        stroke(-10, -8, -4, -8, 0, -6, 4, -8, 10, -8, 10, 7, 4, 7, 0, 9, -4, 7, -10, 7, -10, -8)
        stroke(0, -6, 0, 9)


class Action(tk.Canvas):
    """Une cible tactile avec focus visible et validation au relâchement."""
    def __init__(self, parent, title, command, width=164, symbol=None, subtitle=None, primary=False, stack=False):
        super().__init__(parent, height=72 if stack else 64 if subtitle else 48, width=width, bg=parent["bg"],
                         highlightthickness=0, bd=0, takefocus=1, cursor="hand2")
        self.title, self.command, self.symbol, self.subtitle = title, command, symbol, subtitle
        self.stack = stack
        self.primary, self.enabled, self.active = primary, True, False
        self.focused = self.over = self.down = False
        self.bind("<Configure>", self.paint)
        self.bind("<Enter>", lambda _: self.update_state(over=True))
        self.bind("<Leave>", lambda _: self.update_state(over=False, down=False))
        self.bind("<FocusIn>", lambda _: self.update_state(focused=True))
        self.bind("<FocusOut>", lambda _: self.update_state(focused=False, down=False))
        self.bind("<ButtonPress-1>", self.press)
        self.bind("<ButtonRelease-1>", self.release)
        self.bind("<KeyPress-space>", self.press)
        self.bind("<KeyRelease-space>", self.release)
        self.bind("<Return>", self.invoke)
        self.bind("<KP_Enter>", self.invoke)
        self.paint()

    def update_state(self, **changes):
        if not changes.get("enabled", True) or "title" in changes or "command" in changes:
            self.down = False
        for name, value in changes.items():
            setattr(self, name, value)
        self.configure(cursor="hand2" if self.enabled else "arrow", takefocus=int(self.enabled))
        self.paint()

    def press(self, _event):
        if self.enabled:
            self.focus_set()
            self.update_state(down=True)
        return "break"

    def release(self, event):
        pressed = self.down
        self.update_state(down=False)
        if pressed and (event.keysym == "space" or 0 <= event.x < self.winfo_width()
                        and 0 <= event.y < self.winfo_height()):
            return self.invoke()
        return "break"

    def invoke(self, _event=None):
        if self.enabled and self.winfo_exists():
            self.command()
        return "break"

    def paint(self, _event=None):
        w = self.winfo_width() if self.winfo_width() > 1 else int(self["width"])
        h = self.winfo_height() if self.winfo_height() > 1 else int(self["height"])
        self.delete("all")
        fill, color, edge = KEY, INK, EDGE
        if self.active:
            fill, color, edge = SELECT, YELLOW, "#797987"
        elif self.primary:
            fill, edge = BAR, "#85858f"
        if not self.enabled:
            fill, color, edge = FIELD, "#9595a1", "#313139"
        elif self.down:
            fill, color, edge = YELLOW, BG, YELLOW
        elif self.over:
            fill = "#626271" if self.active else "#444450"
        if self.focused and self.enabled:
            edge = YELLOW
        self.create_polygon(5, 2, w-5, 2, w-2, 5, w-2, h-5, w-5, h-2, 5, h-2,
                            2, h-5, 2, 5, fill=fill, outline=edge, width=2 if self.focused else 1)
        if self.enabled and not self.down:
            self.create_line(5, 3, w-5, 3, fill="#6e6e79" if self.active else "#555560")
            if self.active or self.primary:
                self.create_rectangle(5, 2, w-5, 5, fill=YELLOW, outline="")
        if self.stack:
            icon(self, self.symbol, w/2, h/2-11, color)
            self.create_text(w/2, h/2+15, text=self.title, fill=color, font=font(15, self.active))
        elif self.symbol:
            icon(self, self.symbol, 22, h/2, color)
            self.create_text(41, h/2, anchor="w", text=self.title, fill=color, font=font(14, True))
        elif self.subtitle:
            self.create_text(w/2, h/2-8, text=self.title, fill=color, font=font(15, True))
            self.create_text(w/2, h/2+9, text=self.subtitle, fill=BG if self.down else DIM, font=font(13))
        else:
            self.create_text(w/2, h/2, text=self.title, fill=color, font=font(15, True))


def insert_guide(text, raw):
    """Lecture typographique limitée. Les liens restent des libellés inertes."""
    text.configure(state="normal")
    text.delete("1.0", "end")
    fence = False
    for line in raw.splitlines():
        if line.startswith(("```", "~~~")):
            fence = not fence
        elif fence:
            text.insert("end", line+"\n", "code")
        elif re.match(r"^\|[-: |]+\|$", line):
            continue
        else:
            line = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", line)
            if line.startswith("#"):
                text.insert("end", line.lstrip("# ")+"\n", "heading" if line.startswith("# ") else "sub")
                continue
            if line.startswith("|"):
                line = "    ·    ".join(cell.strip() for cell in line.strip("|").split("|"))
            elif line.startswith("- "):
                line = "•  "+line[2:]
            for piece in re.split(r"(\*\*[^*]+\*\*|`[^`]+`)", line):
                if piece.startswith("**") and piece.endswith("**"):
                    text.insert("end", piece[2:-2], "strong")
                elif piece.startswith("`") and piece.endswith("`"):
                    text.insert("end", piece[1:-1], "code")
                elif piece:
                    text.insert("end", piece)
            text.insert("end", "\n")
    text.configure(state="disabled")
    text.yview_moveto(0)


class Prisme:
    """Préparation volontaire et fiche de conduite intégrées à l’accueil."""

    def __init__(self, home):
        self.home = home
        self.previous = home.mode
        self.parent = self.done = self.timer = None
        self.busy = False
        self.unavailable = ""
        self.queue = SimpleQueue()
        page = home.pages["prisme"]
        self.path = tk.StringVar(page, "Aucun dossier choisi")
        self.channels = 0
        self.names = {0: "Prisme", PLATEAU: plateau_example.FOLDER, **par_example.FOLDERS}
        self.name = tk.StringVar(page, self.names[0])
        self.destination = tk.StringVar(page)
        actions = tk.Frame(page, bg=PANEL)
        actions.pack(side="bottom", fill="x", pady=(6, 0))
        self.back = Action(actions, "Retour", lambda: home.choose_page(self.previous), width=110)
        self.back.pack(side="left")
        self.make = Action(actions, "Créer l’essai", self.prepare, width=207, primary=True)
        self.open = Action(actions, "Ouvrir le pupitre", self.enter, width=199, primary=True)
        self.another = Action(actions, "Autre essai", self.reset, width=143)
        self.info = label(page, "", DIM, 14, True, height=3, width=1, wraplength=510)
        self.info.pack(side="bottom", fill="x")
        self.info.bind("<Configure>", lambda e: self.info.configure(wraplength=max(1, e.width-5)))

        self.form = tk.Frame(page, bg=PANEL)
        templates = tk.Frame(self.form, bg=PANEL)
        templates.pack(fill="x", pady=(0, 6))
        self.templates = {}
        for channels, title, subtitle in (
                (0, "Prisme", "3 séquences"),
                (PLATEAU, "8 PAR", "+ 4 lyres"),
                (10, "Flat 18×18 W", "10 CH"),
                (6, "Flat 18×18 W", "6 CH"),
                (8, "PAR 18×12 W", "8 CH"),
                (4, "PAR 18×12 W", "4 CH")):
            action = Action(templates, title, lambda n=channels: self.choose_model(n),
                            width=128, subtitle=subtitle)
            action.pack(side="left", fill="x", expand=True, padx=1)
            self.templates[channels] = action
        rows = tk.Frame(self.form, bg=PANEL)
        rows.pack(fill="x")
        rows.columnconfigure(1, weight=1)
        for index, title in enumerate(("Dossier parent", "Nouveau dossier", "Emplacement")):
            label(rows, title, INK if index < 2 else DIM, 14, index < 2).grid(
                row=index, column=0, sticky="w", padx=(0, 14))
        self.pick = Action(rows, "Choisir…", self.choose, width=138, symbol="open")
        self.pick.grid(row=0, column=2, padx=(9, 0), pady=2)
        self.location = field(rows, self.path, True)
        self.location.grid(row=0, column=1, sticky="ew", ipady=11)
        self.entry = field(rows, self.name)
        self.entry.grid(row=1, column=1, columnspan=2, sticky="ew", pady=4, ipady=11)
        self.target = field(rows, self.destination, True)
        self.target.grid(row=2, column=1, columnspan=2, sticky="ew", pady=4, ipady=10)
        self.plateau = tk.Canvas(self.form, height=81, width=1, bg=FIELD, bd=0, highlightthickness=0)
        self.plateau.bind("<Configure>", self.preview_plateau)
        self.par_sample = tk.Frame(self.form, bg=FIELD)
        self.sample = tk.Frame(self.form, bg=FIELD)
        # Aperçu statique des quatre affectations du modèle vérifié, jamais une trame de sortie.
        label(self.sample, "Séquence 1\nDégradé RVB", DIM, 14, True).pack(side="left", padx=18)
        for i, color in enumerate(("#ff0000", "#aa0055", "#5500aa", "#0000ff"), 1):
            item = tk.Frame(self.sample, bg=FIELD)
            item.pack(side="left", fill="both", expand=True)
            tile = tk.Canvas(item, width=103, height=81, bg=FIELD, bd=0, highlightthickness=0)
            tile.pack(expand=True)
            tile.create_oval(30, 1, 72, 43, fill=color, outline=EDGE, width=2)
            tile.create_text(51, 55, text=f"Projecteur {i}", fill=INK, font=font(13, True))
            tile.create_text(51, 71, text=f"1.{4*i-3:03}", fill=DIM, font=(MONO, -12))
        watch_write(home.win, self.name, self.changed)

        self.card = tk.Frame(page, bg=PANEL)
        self.saved = field(self.card, self.destination, True)
        self.saved.pack(fill="x", ipady=9, pady=(0, 7))
        self.prisme_steps = (
            ("Charger", "Confirme le chargement du journal d’essai."),
            ("GO · Séq. 1 puis 2", "Dégradé rouge-bleu, puis vague d’intensité."),
            ("GO 3:1", "Saisis cette commande en bas puis Entrée pour ajouter le vert."),
            ("Sauvegarder", "Attends « Enregistré » puis confirme l’arrêt du moteur."),
        )
        self.steps = []
        for i, (title, text) in enumerate(self.prisme_steps, 1):
            line = tk.Frame(self.card, bg=FIELD, padx=10, pady=2)
            line.pack(fill="both", expand=True, pady=2)
            label(line, str(i), YELLOW, 16, True).pack(side="left", padx=(0, 11))
            heading = label(line, title, INK, 14, True, width=18)
            heading.pack(side="left")
            hint = label(line, text, INK, 13, width=1, height=2, wraplength=305)
            self.steps.append((heading, hint))
            hint.pack(side="left", fill="both", expand=True)
            hint.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(1, e.width-2)))

    def note(self, message, color=DIM):
        self.info.configure(text=message, fg=color)

    def choose_model(self, channels):
        h = self.home
        if (h.closed or h.choosing or h.mode != "prisme" or self.done or self.busy
                or channels not in self.templates or channels == self.channels):
            return
        self.names[self.channels] = self.name.get()
        self.channels = channels
        self.name.set(self.names[channels])
        self.show()

    def preview_plateau(self, event):
        """Show the fixture order and group selection, independent of DMX output."""
        c = self.plateau
        c.delete("all")
        w, h = event.width, event.height
        dy = h / 2
        for row, (title, first, count) in enumerate((("8 PAR", 1, 8), ("4 lyres", 101, 4))):
            y = (row+.5)*dy
            color = YELLOW if row == 0 else DIM
            c.create_text(14,y,text=title,anchor="w",fill=color,font=font(14,True))
            step = (w-110)/8
            for i in range(count):
                x = 96+(i+.5)*step
                dx, r = min(step*.45,36), min(17,dy*.41)
                c.create_rectangle(x-dx,y-r,x+dx,y+r,fill=BG,outline=color,width=2 if row == 0 else 1)
                c.create_text(x,y,text=str(first+i),fill=INK,font=font(14,True))

    def preview_par(self):
        # These labels describe the footprint, not real DMX levels.
        for child in self.par_sample.winfo_children():
            child.destroy()
        labels = {"DIM": "Dim", "STROBE": "Strobe", "AUX1": "Effet", "SPEED": "Speed", "A": "Ambre"}
        names = [labels.get(a, a) for a in par_example.MODES[self.channels]]
        colors = {"R": "#ff7373", "G": "#66e480", "B": "#89b4ff", "W": "#ffffff",
                  "Ambre": "#ffbe56", "UV": "#c5a1ff"}
        for address, name in enumerate(names, 10):
            tile = tk.Frame(self.par_sample, bg=FIELD, padx=2, pady=4)
            tile.pack(side="left", fill="both", expand=True)
            label(tile, f"1.{address:03}", DIM, 13).pack(expand=True)
            label(tile, name, colors.get(name, INK), 14, True).pack(expand=True)
        self.par_sample.pack(fill="both", expand=True, pady=(7, 0))

    def saved_card(self):
        h = self.home
        if self.channels == PLATEAU:
            h.title.configure(text="8 PAR et 4 lyres · Essai enregistré")
            h.intro.configure(text="Les huit PAR sont sélectionnés au noir. Laisse les sorties désarmées.")
            steps = (("2 Preset", "Ouvre la banque Effets. La case 1 lance le chenillard coupé."),
                     ("Effets 2", "Touche la case 2 pour passer au fondu. Observe les huit PAR dans 3D."),
                     ("Dimmer 1", "Reviens à Preset. Touche la case 1 Noir de la banque Dimmer."),
                     ("Fenêtres", "Déplace un titre, tire un coin ou ferme avec ×. Store View garde la disposition."))
            self.open.update_state(title="Charger l’essai")
        elif self.channels:
            flat = par_example.MODELS[self.channels] == par_example.FLAT
            group = "Flat 1.010" if flat else "PAR A010"
            levels = ("010 = 26 et 011 = 255" if "DIM" in par_example.MODES[self.channels]
                      else f"010 = 26 et 011 à {self.channels + 9:03} = 0")
            kind = "Flat 18×18" if flat else "PAR 18×12"
            h.title.configure(text=f"{kind} · {self.channels}CH · Essai enregistré")
            h.intro.configure(text="Journal vérifié. Charger l’essai ouvre le pupitre au noir. "
                                   "Laisse les sorties USB et réseau désarmées.")
            steps = (("Preset", f"À droite, touche 2 Preset, puis le groupe {group}."),
                     ("Color", "Dans 4 Color, touche Rouge. L’intensité reste à zéro."),
                     ("Dimmer", "Dans 1 Dimmer, touche Test (10 %). Ouvre Menu → USB DMX → Diagnostic."),
                     ("FID 1", f"Dans Calcul, vérifie {levels}. Reviens à Preset et touche Noir."))
            self.open.update_state(title="Charger l’essai")
        else:
            h.title.configure(text="Prisme · Essai enregistré")
            h.intro.configure(text="Journal vérifié, 20 étapes. Tu chargeras Prisme depuis le pupitre. "
                                   "Pour cet exercice, laisse les sorties désactivées.")
            steps = self.prisme_steps
            self.open.update_state(title="Ouvrir le pupitre")
        for (title, hint), (name, text) in zip(self.steps, steps):
            title.configure(text=name)
            hint.configure(text=text)

    def show(self):
        h = self.home
        for item in (self.make, self.open, self.another, self.form, self.card):
            item.pack_forget()
        if self.done:
            self.saved_card()
            self.destination.set(str(self.done[0].path))
            self.card.pack(fill="both", expand=True)
            self.saved.xview_moveto(1)
            self.another.pack(side="right")
            self.open.pack(side="left", padx=10)
            self.note("Pour reprendre, choisis ce dossier dans Spectacles, puis show.journal et Ouvrir le spectacle. "
                      "Détacher laisse le moteur en marche.", LIVE)
            return
        for channels, action in self.templates.items():
            action.update_state(active=channels == self.channels, enabled=True, down=False)
        if self.channels == PLATEAU:
            h.title.configure(text="Plateau · 8 PAR et 4 lyres")
            h.intro.configure(text="2 Preset   ·   Deux groupes, quatre couleurs et cinq effets. "
                                   "Sélection au noir et sorties désarmées.")
        elif self.channels:
            flat = par_example.MODELS[self.channels] == par_example.FLAT
            model = "LED Flat Par 18×18 W" if flat else "18×12 W RGBW Par"
            emitters = "RGBWA + UV" if flat else "RGBW"
            mode = "physique" if "DIM" in par_example.MODES[self.channels] else "virtuel"
            h.title.configure(text=f"SHEHDS · {self.channels}CH · 1.010")
            h.intro.configure(text=f"{model}   ·   {emitters}   ·   Dimmer {mode}   ·   Au noir, sorties désarmées.")
        else:
            h.title.configure(text="Prisme · Trois séquences")
            h.intro.configure(text="4 projecteurs RVB sur l’univers 1, canaux 1 à 16. Crée un spectacle d’exercice "
                                   "dans un dossier neuf. Aucune lecture ni sortie activée.")
        self.form.pack(fill="both", expand=True)
        self.make.pack(side="right")
        try:
            prisme_engine(h.engine)
            if not self.channels:
                prisme_source(h.docs)
        except ValueError as exc:
            self.unavailable = str(exc)
        else:
            self.unavailable = ""
        self.sample.pack_forget()
        self.par_sample.pack_forget()
        self.plateau.pack_forget()
        if not self.unavailable:
            if self.channels == PLATEAU:
                self.plateau.pack(fill="both", expand=True, pady=(6, 0))
            elif self.channels:
                self.preview_par()
            else:
                self.sample.pack(fill="both", expand=True, pady=(6, 0))
        self.pick.update_state(enabled=not self.unavailable)
        self.entry.configure(state="disabled" if self.unavailable else "normal")
        self.changed()

    def reset(self):
        if not self.home.choosing and self.home.mode == "prisme":
            self.done = None
            self.show()

    def choose(self):
        h = self.home
        if h.closed or h.choosing or h.mode != "prisme" or self.done or self.unavailable:
            return
        h.choosing = True
        try:
            choice = filedialog.askdirectory(parent=h.win, title="Dossier parent de l’essai", mustexist=True)
            if h.closed or not choice:
                return
            self.parent = Directory.inspect(choice)
        except (ValueError, OSError, RuntimeError, tk.TclError) as exc:
            if not h.closed:
                self.parent = None
                self.changed()
                self.note(error_message(exc), ERROR)
            return
        finally:
            h.choosing = False
        self.changed()

    def changed(self, *_):
        if self.home.closed or self.busy or self.done:
            return
        self.path.set(str(self.parent.path) if self.parent else "Aucun dossier choisi")
        self.location.xview_moveto(1 if self.parent else 0)
        self.pick.update_state(title="Changer…" if self.parent else "Choisir…",
                               primary=not self.parent and not self.unavailable)
        self.destination.set("")
        if self.unavailable:
            self.make.update_state(title="Vérifier à nouveau", enabled=True)
            self.note(self.unavailable, ERROR)
            return
        self.make.update_state(title="Créer l’essai", enabled=False)
        try:
            name = prisme_name(self.name.get())
        except ValueError as exc:
            self.note(str(exc), GOLD)
            return
        if not self.parent:
            self.note("Choisis où enregistrer l’essai. Tu pourras le reprendre comme tes autres spectacles.")
            return
        self.destination.set(str(self.parent.path/name))
        self.target.xview_moveto(1)
        self.make.update_state(enabled=True)
        self.note("Le dossier sera créé avec un journal prêt à charger. Aucun dossier existant ne sera remplacé.")

    def prepare(self):
        h = self.home
        if h.closed or h.choosing or h.mode != "prisme" or self.done:
            return
        if self.unavailable:
            self.show()
            return
        if not self.parent:
            return
        name = self.name.get()
        try:
            if str(prisme_target(self.parent, name)) != self.destination.get():
                self.changed()
                return
        except (ValueError, OSError, RuntimeError) as exc:
            self.note(error_message(exc), ERROR)
            return
        h.choosing = self.busy = True
        self.entry.configure(state="disabled")
        for action in (self.pick, self.back, self.make, *self.templates.values()):
            action.update_state(enabled=False, down=False)
        self.note("Préparation et vérification en cours. Garde le dossier en place.", LIVE)
        worker = threading.Thread(target=_prepare_prisme,
                                  args=(self.queue, h.engine, h.docs, self.parent, name, self.channels), daemon=False)
        try:
            worker.start()
        except RuntimeError:
            self.queue.put((None, "Impossible de démarrer la préparation. Réessaie après avoir libéré des ressources."))
        self.timer = h.win.after(30, self.poll)

    def poll(self):
        self.timer = None
        h = self.home
        if h.closed or not self.busy:
            return
        try:
            self.done, problem = self.queue.get_nowait()
        except Empty:
            self.timer = h.win.after(30, self.poll)
            return
        h.choosing = self.busy = False
        self.back.update_state(enabled=True)
        self.show()
        if problem:
            self.note(problem, ERROR)

    def enter(self):
        h = self.home
        if h.closed or h.choosing or h.mode != "prisme" or not self.done:
            return
        folder, payload = self.done
        try:
            prisme_engine(h.engine)
            path = folder.verify()
            if self.channels:
                if __package__:
                    from .show_launch import Opening
                else:
                    from show_launch import Opening
                opening = Opening.choose(folder, 0, preset=self.channels == PLATEAU)
                if _small(path/"show.journal", len(payload)) != payload:
                    raise ValueError
                opening.verify()
            elif _small(path/"show.journal") != payload:
                raise ValueError
        except (OSError, ValueError, RuntimeError):
            self.note("Dossier, journal ou moteur indisponible ou modifié. Vérifie le poste et retrouve "
                      "le dossier avec Ouvrir.", ERROR)
            return
        if self.channels:
            h.finish("load", opening)
        else:
            h.finish("show", path)


class GuideReader:
    """Même catalogue en lecture seule à l’accueil et pendant la conduite."""

    def focus_guide(self, key="guide"):
        entry = self.seek if key == "find" and self.find_button.enabled else self.topic_entry
        entry.focus_set()
        entry.selection_range(0, "end")
        return "break"

    def guide_layout(self, panel):
        self.guide_names = []
        self.guide_text = None
        self.search = tk.StringVar(self.win)
        self.topic = tk.StringVar(self.win)
        watch_write(self.win, self.topic, self.filter_guides)
        filters = tk.Frame(panel, bg=PANEL)
        filters.pack(fill="x", pady=(0, 6))
        label(filters, "Filtrer les guides", YELLOW, 15, True).pack(side="left", padx=(0, 10))
        self.back = Action(filters, "Retour", self.leave_guide, width=100)
        self.back.pack(side="right", padx=(8, 0))
        self.reset_filter = Action(filters, "Tout voir", self.clear_topic, width=102)
        self.reset_filter.pack(side="right")
        self.guide_count = label(filters, "", INK, 15, width=11)
        self.guide_count.configure(anchor="center")
        self.guide_count.pack(side="right", padx=4)
        self.topic_entry = field(filters, self.topic)
        self.topic_entry.pack(fill="x", expand=True, ipady=8)
        for key, direction in (("Up", -1), ("Down", 1)):
            self.topic_entry.bind(f"<{key}>", lambda e, d=direction: self.step_guide(d))
        for key in ("Return", "KP_Enter"):
            self.topic_entry.bind(f"<{key}>", lambda e: self.focus_guide("find"))
        line = tk.Frame(panel, bg=PANEL)
        line.pack(fill="x", pady=(0, 7))
        self.guides = ttk.Combobox(line, state="readonly", height=13, width=1, font=font(15))
        self.guides.pack(side="left", fill="x", expand=True, ipady=7)
        self.guides.bind("<<ComboboxSelected>>", self.open_guide)
        self.prev_guide = Action(line, "Précédent", lambda: self.step_guide(-1), width=102)
        self.next_guide = Action(line, "Suivant", lambda: self.step_guide(1), width=100)
        for action in (self.prev_guide, self.next_guide):
            action.pack(side="left", padx=(8, 0))
        find = tk.Frame(panel, bg=PANEL)
        find.pack(side="bottom", fill="x", pady=(7, 0))
        label(find, "Dans ce guide", INK).pack(side="left", padx=(0, 10))
        self.find_button = Action(find, "Chercher", self.find, width=120)
        self.find_button.pack(side="right", padx=(8, 0))
        self.seek = field(find, self.search)
        self.seek.pack(fill="x", expand=True, ipady=9)
        self.seek.bind("<Return>", self.find)
        self.seek.bind("<KP_Enter>", self.find)
        area = tk.Frame(panel, bg=DEEP)
        area.pack(fill="both", expand=True)
        self.reader = tk.Text(area, wrap="word", bg=DEEP, fg=INK, relief="flat", bd=0, padx=13, pady=12,
                              highlightthickness=0, font=font(15), selectbackground=ACCENT,
                              selectforeground=INK, spacing1=1, spacing3=3, height=5, width=1, state="disabled")
        scrollbar = ttk.Scrollbar(area, orient="vertical", command=self.reader.yview)
        scrollbar.pack(side="right", fill="y")
        self.reader.configure(yscrollcommand=scrollbar.set)
        self.reader.pack(fill="both", expand=True)
        self.reader.tag_configure("heading", foreground=YELLOW, font=font(19, True), spacing3=8)
        self.reader.tag_configure("sub", foreground=YELLOW, font=font(16, True), spacing1=6)
        self.reader.tag_configure("strong", foreground=INK, font=font(15, True))
        self.reader.tag_configure("code", foreground="#ffd497", font=("Courier", -14))
        self.reader.tag_configure("match", foreground=DEEP, background=GOLD)
        self.reader.bind("<Map>", self.paint_guide)

    def show_guides(self, topic=""):
        self.title.configure(text="Guides locaux")
        self.guide_names = []
        self.guide_catalog = {}
        for name in GUIDES:
            try:
                info = (self.docs/name).lstat()
                if plain(info) and 0 < info.st_size <= MAX_GUIDE:
                    self.guide_catalog[name] = guide_index(name)
            except OSError:
                continue
        # Une réouverture tient compte des guides remplacés ou retirés.
        self.topic.set(topic)

    def clear_topic(self):
        self.topic.set("")
        self.topic_entry.focus_set()

    def filter_guides(self, *_):
        if self.closed or self.mode != "guide":
            return
        index = self.guides.current()
        active = self.guide_names[index] if 0 <= index < len(self.guide_names) else None
        query = self.topic.get().strip()
        words = guide_words(query)
        self.guide_names = [
            name for name, keys in self.guide_catalog.items()
            if not query or (words and all(w in keys for w in words))
        ]
        n = len(self.guide_names)
        self.guide_count.configure(text=f"{n} guide" + ("s" if n > 1 else ""), fg=INK if n else GOLD)
        self.reset_filter.update_state(enabled=bool(self.topic.get()))
        self.guides.configure(values=tuple(GUIDES[key] for key in self.guide_names),
                              state="readonly" if n else "disabled")
        can_search = n > 0 or not self.guide_catalog
        self.seek.configure(state="normal" if can_search else "disabled")
        self.find_button.update_state(enabled=can_search)
        if active in self.guide_names:
            self.guides.current(self.guide_names.index(active))
            self.guide_steps()
            return
        if n:
            self.guides.current(0)
        else:
            self.guides.set("")
        self.open_guide()

    def guide_steps(self):
        index = self.guides.current()
        self.prev_guide.update_state(enabled=index > 0)
        self.next_guide.update_state(enabled=0 <= index < len(self.guide_names) - 1)

    def step_guide(self, direction):
        target = self.guides.current() + direction
        if 0 <= target < len(self.guide_names):
            self.guides.current(target)
            self.open_guide()
        return "break"

    def open_guide(self, _event=None):
        self.search.set("")
        self.reader.tag_remove("match", "1.0", "end")
        self.guide_steps()
        index = self.guides.current()
        if not self.guide_names and self.guide_catalog:
            self.intro.configure(text="Aucun guide trouvé. Essaie un autre terme ou choisis Tout voir.", fg=GOLD)
            self.display_guide("## Aucun résultat\nEssaie un nom, un modèle de boîtier ou un raccourci.")
            return
        try:
            if not 0 <= index < len(self.guide_names):
                raise ValueError
            raw = read_guide(self.docs, self.guide_names[index])
        except (OSError, ValueError):
            raw = ("## Ouvrir un spectacle\nChoisis son dossier pour retrouver une session détachée. "
                   "Utilise **Charger** ou **Sauvegardes** dans le pupitre pour lire un fichier.\n"
                   "## Créer un spectacle\nChoisis **Nouveau**, le dossier parent puis un nom libre. "
                   "Le dossier est créé uniquement quand tu valides.\n"
                   "## Revenir\nUtilise **Retour** ou la touche Échap pour continuer.")
            self.intro.configure(text="Guide local indisponible. Voici les indications de démarrage.", fg=GOLD)
        else:
            self.intro.configure(text="Filtre par sujet ou modèle (ENTTEC, 70303, HTP…). ↑ et ↓ changent de guide.", fg=DIM)
        self.display_guide(raw)

    def display_guide(self, raw):
        # En particulier sous Aqua, éviter le calcul de mise en page du texte tant que
        # sa fenêtre n'est pas présentée. Un seul guide reste en attente.
        self.guide_text = raw
        if self.reader.winfo_ismapped():
            self.paint_guide()

    def paint_guide(self, _event=None):
        if self.guide_text is not None and not self.closed and self.mode == "guide":
            insert_guide(self.reader, self.guide_text)
            self.guide_text = None

    def find(self, _event=None):
        if not self.find_button.enabled:
            self.topic_entry.focus_set()
            return "break"
        word = self.search.get().strip()
        marked = self.reader.tag_ranges("match")
        start = str(marked[-1]) if marked else "1.0"
        self.reader.tag_remove("match", "1.0", "end")
        if not word:
            self.seek.focus_set()
            return "break"
        found = self.reader.search(word, start, stopindex="end", nocase=True, exact=True)
        if not found and start != "1.0":
            found = self.reader.search(word, "1.0", stopindex="end", nocase=True, exact=True)
        if found:
            self.reader.tag_add("match", found, f"{found}+{len(word)}c")
            self.reader.see(found)
            self.intro.configure(text="Chercher passe à l’occurrence suivante, puis revient au début du guide.", fg=DIM)
        else:
            self.intro.configure(text="Aucune occurrence dans ce guide.", fg=GOLD)
        return "break"


class GuideWindow(GuideReader):
    """Fenêtre indépendante. Les touches du pupitre restent sur le pupitre."""

    def __init__(self, desk, topic=""):
        self.desk = desk
        self.docs = desk.docs
        self.mode = "guide"
        self.closed = False
        self.win = win = tk.Toplevel(desk.root, bg=BG, padx=6, pady=6)
        win.title("GrandFA   /   Guides locaux")
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        w, h = max(660, min(958, sw-48)), max(414, min(724, sh-96))
        win.geometry(f"{w}x{h}")
        win.minsize(660, 414)
        win.protocol("WM_DELETE_WINDOW", self.leave_guide)
        win.bind("<Escape>", self.leave_guide)
        win.bind("<Destroy>", self.destroyed, add="+")
        win.bind("<F1>", lambda _: self.focus_guide())
        modifier = "Command" if win.tk.call("tk", "windowingsystem") == "aqua" else "Control"
        win.bind(f"<{modifier}-f>", lambda _: self.focus_guide("find"))
        panel = tk.Frame(win, bg=PANEL, padx=12, pady=10)
        panel.pack(fill="both", expand=True)
        self.title = label(panel, "", YELLOW, 21, True)
        self.title.pack(fill="x")
        self.intro = label(panel)
        self.intro.pack(fill="x", pady=(3, 12))
        self.intro.bind("<Configure>", lambda e: self.intro.configure(wraplength=max(1, e.width-2)))
        self.guide_layout(panel)
        self.show_guides(topic)
        self.focus_guide()

    def present(self, topic):
        if topic:
            self.topic.set(topic)
        self.win.deiconify()
        self.win.lift()
        self.focus_guide()

    def leave_guide(self, _event=None):
        if not self.closed:
            self.win.destroy()
        return "break"

    def destroyed(self, event):
        if event.widget is self.win:
            self.closed = True
            self.guide_text = None
            if self.desk.guides is self:
                self.desk.guides = None
            self.desk = None
            self.topic = self.search = None


class Startup(GuideReader):
    def leave_guide(self):
        self.choose_page(self.previous)

    def __init__(self, root, docs, engine=None):
        self.engine = engine
        self.duplicate = self.prisme = self.backup = None
        self.docs = Path(docs)
        self.result = ("cancel", None)
        self.mode = self.previous = "open"
        self.closed = self.choosing = False
        self.folders = {"new": None, "open": None}
        self._journal_choice = None
        desktop_metrics(root)
        self.win = tk.Toplevel(root, bg=BG, padx=5, pady=5)
        self.win.title("GrandFA   /   Accueil")
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        width, height = max(914, min(1280, sw-40)), max(598, min(810, sh-84))
        self.win.geometry(f"{width}x{height}+{max(0, (sw-width)//2)}+{max(0, (sh-height)//2-12)}")
        self.win.minsize(914, 598)
        desk_chrome.bind_close(self.win, self.close)
        self.win.bind("<Escape>", self.escape)
        self.win.bind("<Destroy>", self.destroyed, add="+")
        self.path = tk.StringVar(self.win)
        self.name = tk.StringVar(self.win)
        self.destination = tk.StringVar(self.win)
        self.layout()
        watch_write(self.win, self.name, self.changed)
        self.choose_page("open")

    def layout(self):
        if __package__:
            from . import backup_view
        else:
            import backup_view
        backup_view.setup(self)
        modifier = "Command" if self.win.tk.call("tk", "windowingsystem") == "aqua" else "Control"
        for sequence, key in ((f"<{modifier}-o>", "open"), (f"<{modifier}-n>", "new"),
                              (f"<{modifier}-f>", "find"), ("<F1>", "guide"), ("<F5>", "refresh")):
            self.win.bind(sequence, lambda e, k=key: self.shortcut(k))

    def step(self, key, direction):
        order = tuple(self.nav)
        return self.shortcut(order[(order.index(key)+direction) % len(order)], menu=True)

    def shortcut(self, key, menu=False):
        if self.closed or self.choosing:
            return "break"
        if key == "refresh":
            if self.mode == "open":
                self.backup.refresh()
            return "break"
        mode = "guide" if key == "find" else key
        if self.mode != mode:
            self.choose_page(mode)
        if menu:
            self.nav[mode].focus_set()
        elif mode == "guide":
            self.focus_guide(key)
        elif mode in self.folders:
            self.pick.focus_set()
        return "break"

    def move_mark(self, step):
        index = self.marked if self.marked is not None else (-1 if step > 0 else 6)
        return self.mark(max(0, min(5, index+step)))

    def mark(self, index):
        if (not self.closed and not self.choosing and self.mode == "open"
                and 0 <= index < len(self.snapshot)):
            if not self.backup.accept(self.rows[index][3]["text"]):
                return "break"
            self.marked = index
            self._journal_choice = self.folders["open"], index, self.backup.stamps[index]
            self.saves.focus_set()
            self.paint_rows()
        return "break"

    def paint_rows(self):
        if self.mode == "open" and self.marked is None and self.backup.filtered_out:
            # Masquer une version exige un nouveau choix, même après F5.
            self._journal_choice = self.folders["open"], None, None
        self.backup.ready()
        for i, cells in enumerate(self.rows):
            item = self.snapshot[i] if self.snapshot else None
            selected = i == self.marked
            fill = "#010065" if selected else ("#19191c" if not i%2 else "#1e1e22")
            date, size = self.records[i]
            date.configure(text=item.date if item else "—")
            size.configure(text=item.size if item else "—")
            for col, cell in enumerate(cells):
                ink = INK if item and item.size else DIM
                if selected or col == 0:
                    ink = YELLOW if selected else "#a6a6b2"
                if col == 4 and item and item.tone == GOLD:
                    ink = GOLD
                cell.configure(bg=fill, fg=ink, cursor="hand2" if item else "arrow")
        self.saves.configure(takefocus=int(bool(self.snapshot)))
        if not self.snapshot:
            self.detail.grid_remove()
            return
        self.detail.grid()
        i = self.marked
        if i is None:
            note = "Sélectionne une ligne pour consulter les options de reprise."
        elif self.snapshot[i].size:
            note = (
                "Sauvegarde manuelle. Si le pupitre est déjà actif, son état en mémoire sera conservé.",
                "Version manuelle précédente. Vérifie la date avant de l’ouvrir.",
                "Sauvegarde automatique. Vérifie la date avant de l’ouvrir.",
                "Version automatique précédente. Vérifie la date avant de l’ouvrir.",
                "Copie de secours. Vérifie la date avant de l’ouvrir.",
                "Version de secours précédente. Vérifie la date avant de l’ouvrir.",
            )[i]
        else:
            note = "Cette version est indisponible. Vérifie le dossier ou choisis une autre ligne."
        self.detail.configure(text=note)

    def tool_layout(self, panel):
        self.tool_footer = tk.Frame(panel, bg=PANEL)
        self.steps = []
        for i in range(3):
            line = tk.Frame(panel, bg=FIELD, padx=13, pady=6)
            line.pack(fill="both", expand=True, pady=3)
            label(line, f"0{i+1}", YELLOW, 16, True).pack(side="left", padx=(0, 14))
            item = label(line, "", INK, 15, width=1, height=2, wraplength=465)
            item.pack(fill="both", expand=True)
            item.bind("<Configure>", lambda e, target=item: target.configure(wraplength=max(1, e.width-5)))
            self.steps.append(item)
        self.tool_button = Action(panel, "", self.open_tool, width=218, primary=True)
        self.rehearsal_button = Action(panel, "Tester la conduite", self.open_rehearsal, width=218)
        self.sync_button = Action(panel, "Synchro lumière et vidéo", self.open_sync, width=218)

    def example(self):
        if self.closed or self.choosing or self.mode not in self.folders:
            return
        if self.mode == "open" and self.folders["open"] is not None:
            return
        if not self.prisme:
            self.prisme = Prisme(self)
        self.prisme.previous = self.mode
        self.choose_page("prisme")

    def choose_page(self, mode):
        if self.closed or self.choosing:
            return
        if mode not in self.nav and (mode != "prisme" or self.prisme is None):
            return
        if mode == "guide" and self.mode != "guide":
            self.previous = self.mode
        self.mode = mode
        self.intro.pack_forget()
        if mode not in self.folders:
            self.intro.pack(side="top",fill="x",padx=10,pady=4)
            self.volume.update_state(title="Local",enabled=False)
            self.status.configure(text="Hors ligne")
        self.context.configure(text={"prisme":"Exemple local", "guest":"Équipe", "guide":"Aide hors ligne",
                                     "diagnostic":"Poste local"}.get(mode, "Fichiers locaux"))
        self.intro.configure(fg=DIM)
        for key, item in self.nav.items():
            item.update_state(active=key == mode)
        for item in self.pages.values():
            item.pack_forget()
        if mode in self.folders:
            panel = "show"
            self.show_folder()
        elif mode == "prisme":
            panel = "prisme"
            self.prisme.show()
        elif mode == "guide":
            panel = "guide"
            self.show_guides()
        else:
            panel = "tool"
            self.show_tool()
        self.pages[panel].pack(fill="both", expand=True)
        # Garder le clavier sur une commande sans effet immédiat lors d'un changement de page.
        if panel == "show":
            (self.name_entry if self.mode=="new" else self.pick).focus_set()
        elif panel == "prisme":
            p = self.prisme
            (p.back if p.done or p.unavailable else p.pick).focus_set()
        elif panel == "guide":
            self.topic_entry.focus_set()
        else:
            self.nav[mode].focus_set()

    def show_folder(self):
        view = self.backup
        view.show()
        if self.mode != "open":
            return
        folder = self.folders["open"]
        if self._journal_choice and self._journal_choice[0] != folder:
            self._journal_choice = None
        if not folder or not self.snapshot:
            return

        # Entre le relevé de la date/taille et la préparation de Load, une
        # rotation du journal peut avoir remis un autre fichier sous ce nom.
        changed = {i for i, (row, plan) in enumerate(zip(self.snapshot, view.stamps))
                   if row.size and (not plan or row.stamp != plan.stamp)}
        if changed:
            view.stamps = tuple(None if i in changed else plan for i, plan in enumerate(view.stamps))
            self.snapshot = tuple(Record("À relire", "", GOLD) if i in changed else row
                                  for i, row in enumerate(self.snapshot))
            self.note("Fichiers modifiés pendant la lecture. Utilise F5 pour relire les versions.", GOLD)

        if self._journal_choice:
            _, index, plan = self._journal_choice
            if plan and view.stamps[index] == plan and view.accept(self.rows[index][3]["text"]):
                self.marked = index
            else:
                view.filtered_out = True
                if not changed:
                    self.note("Sélection indisponible ou modifiée. Choisis la version à charger.", GOLD)
        if changed or self._journal_choice:
            self.paint_rows()

    def open_copy(self):
        if self.closed or self.choosing or self.mode != "open" or not self.engine or not self.folders["open"]:
            return
        if __package__:
            from .show_copy_ui import Duplicate
        else:
            from show_copy_ui import Duplicate
        self.choosing = True
        try:
            self.duplicate = Duplicate(self)
            # La présélection n'engage ni lecture, ni vérification, ni copie.
            i = self.marked
            if i is not None and self.snapshot[i].size and self.snapshot[i] == self.duplicate.records[i]:
                self.duplicate.select(i)
        except (OSError, ValueError, RuntimeError, tk.TclError) as exc:
            self.choosing = False
            self.note(error_message(exc), ERROR)

    def note(self, message, color=DIM):
        self.info.configure(text=message, fg=color)

    def reject_folder(self, exc):
        self.folders[self.mode] = None
        self.show_folder()
        self.note(error_message(exc), ERROR)

    def choose_directory(self):
        if self.closed or self.choosing or self.mode not in self.folders:
            return
        title = "Dossier parent du nouveau spectacle" if self.mode == "new" else "Dossier du spectacle GrandFA"
        self.choosing = True
        try:
            choice = filedialog.askdirectory(parent=self.win, title=title, mustexist=True)
            if self.closed or not choice:
                return
            self.folders[self.mode] = Directory.inspect(choice)
            self.show_folder()
            if self.mode == "new":
                self.name_entry.focus_set()
            elif self.snapshot:
                self.saves.focus_set()
        except (ValueError, OSError, RuntimeError, tk.TclError) as exc:
            if not self.closed:
                self.reject_folder(exc)
        finally:
            self.choosing = False

    def changed(self, *_):
        if self.closed or self.mode != "new":
            return
        folder = self.folders["new"]
        try:
            name = valid_name(self.name.get())
        except ValueError as exc:
            self.destination.set("")
            self.start_button.update_state(enabled=False)
            self.note(str(exc), GOLD if self.name.get() else DIM)
            return
        self.destination.set(str(folder.path/name) if folder else "")
        self.target.xview_moveto(1)
        self.start_button.update_state(enabled=folder is not None, down=False)
        if not folder:
            self.note("Choisis le dossier parent pour afficher le chemin complet.")
        else:
            self.note("Le nouveau dossier sera créé à la validation. Aucun dossier existant ne sera remplacé.")

    def submit(self):
        if self.closed or self.choosing or self.mode not in self.folders:
            return
        folder = self.folders[self.mode]
        if folder is None:
            return
        try:
            if self.mode == "new":
                name = valid_name(self.name.get())
                if self.destination.get() != str(folder.path/name):
                    self.changed()
                    return
                result = folder.create(name)
            else:
                result = folder.verify()
                # La commande pour un dossier vide ne doit pas ignorer un
                # spectacle enregistré entre l’affichage et le clic.
                if any(item.date != "Absent" for item in inventory(folder)):
                    self.show_folder()
                    self.note("Choisis la sauvegarde à ouvrir.", GOLD)
                    return
        except FileExistsError as exc:
            self.note(error_message(exc), ERROR)
            self.name_entry.focus_set()
            self.name_entry.selection_range(0, "end")
        except (OSError, ValueError, RuntimeError) as exc:
            try:
                folder.verify()
            except (OSError, ValueError, RuntimeError) as problem:
                self.reject_folder(problem)
            else:
                self.note(error_message(exc), ERROR)
        else:
            self.finish("show", result)

    def show_tool(self):
        buttons = self.tool_button, self.rehearsal_button, self.sync_button
        for button in buttons:
            button.update_state(down=False)
            button.pack_forget()
        if self.mode == "guest":
            self.tool_footer.pack(fill="x", side="bottom", before=self.steps[0].master, pady=(10, 0))
            self.tool_button.configure(bg=PANEL)
            self.tool_button.pack(in_=self.tool_footer, side="right")
            self.title.configure(text="Poste invité")
            self.intro.configure(text="Consulte la feuille de conduite de l’équipe depuis un poste distinct du pupitre maître.")
            self.tool_button.update_state(title="Ouvrir le poste invité")
            tips = ("Demande au maître l’adresse du poste, le port et les fichiers de ton invitation.",
                    "Vérifie le destinataire et tes droits avant de confirmer la connexion.",
                    "La fenêtre s’ouvre sans contact réseau. Seul le maître peut appliquer les propositions.")
        else:
            self.tool_footer.pack_forget()
            for button, item in zip(buttons, self.steps):
                button.configure(bg=FIELD)
                button.pack(in_=item.master, before=item, side="right", padx=(15, 0))
            self.title.configure(text="Diagnostic du poste")
            self.intro.configure(text="Ces trois essais restent sur cet ordinateur. Aucun boîtier ni spectacle existant n’est nécessaire.")
            self.tool_button.update_state(title="Lancer le diagnostic")
            tips = ("Vérifier le pupitre, le moteur et les fichiers de sauvegarde.",
                    "Jouer trois séquences, détacher le pupitre et rouvrir le spectacle temporaire.",
                    "Comparer les départs OSC et DMX sur la boucle locale.")
        for item, text in zip(self.steps, tips):
            item.configure(text=text)

    def open_rehearsal(self):
        if self.mode == "diagnostic" and not self.choosing:
            self.finish("rehearsal")

    def open_sync(self):
        if self.mode == "diagnostic" and not self.choosing:
            self.finish("sync")

    def open_tool(self):
        if self.mode in ("guest", "diagnostic") and not self.choosing:
            self.finish(self.mode)

    def escape(self, _event=None):
        if self.mode == "guide":
            self.choose_page(self.previous)
        elif self.mode == "prisme":
            self.choose_page(self.prisme.previous)
        elif not self.choosing:
            self.close()
        return "break"

    def destroyed(self, event):
        if event.widget == self.win:
            self.closed = True
            # Les boutons retiennent le contrôleur en cycle. Libérer ses
            # variables sur le fil Tk avant que le prochain lecteur ne collecte.
            if self.backup is not None:
                self.backup.release()
            if self.prisme is not None:
                if self.prisme.timer is not None:
                    self.win.after_cancel(self.prisme.timer)
                    self.prisme.timer = None
                self.prisme.path = self.prisme.name = self.prisme.destination = None
            self.path = self.name = self.destination = self.search = self.topic = None
            self.guide_text = None
            self.folders.clear()

    def finish(self, mode, path=None):
        if self.closed:
            return
        if mode == "load" and self.backup.recent.preference is not None:
            # Conserver le choix de confidentialité, sans encore enregistrer de chemin.
            path = self.backup.recent.preference.track(path)
        self.result = (mode, path)
        self.closed = True
        self.win.destroy()

    def close(self):
        if self.prisme and self.prisme.busy:
            return
        if self.duplicate is not None:
            self.duplicate.win.lift()
            return
        self.finish("cancel")


def select(root, docs: Path, engine=None):
    """Attendre uniquement cette fenêtre. La racine appartient au lanceur."""
    if __package__:
        from . import desk_welcome
    else:
        import desk_welcome
    welcome = Startup(root, docs, engine)
    desk_welcome.show(welcome, automatic=True)
    root.wait_window(welcome.win)
    result = welcome.result
    if __package__:
        from . import show_recent
    else:
        import show_recent
    root._grandfa_saves = show_recent.SaveIndex.for_result(welcome.backup.recent.preference, result)
    # Les boutons et le contrôleur se référencent. Rendre leurs références
    # à Tcl ici, tant que la racine appartient encore au fil de l’interface.
    del welcome
    gc.collect()
    return result
