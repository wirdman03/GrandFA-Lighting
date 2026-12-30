# Contrôler les départs lumière et vidéo

Sur l’accueil, choisir **Diagnostic → Synchro lumière et vidéo**. La fenêtre s’ouvre au repos. Elle fonctionne sans spectacle existant, sans serveur MadMapper et sans matériel. Elle ne se rattache jamais à une conduite en cours.

## Lancer puis lire la mesure

1. Sélectionner **Art-Net** ou **sACN**. Le récepteur vidéo reçoit dans les deux cas un ordre OSC de cue. L’interface propose 60 repères à 250 ms d’intervalle pour un premier contrôle de seize secondes environ.
2. Choisir de 2 à 4 096 repères, espacés de 100 à 1 000 ms. Le produit du nombre par l’intervalle ne peut dépasser une heure. Pour observer trente minutes complètes entre le premier et le dernier repère, utiliser **1 801** et **1 000**.
3. Appuyer sur **Lancer la mesure**. Le premier remplissage de la barre correspond à la préparation du spectacle fictif. Le deuxième suit le temps de mesure. Les nombres OSC et DMX recensent les identifiants distincts. Un départ apparié a été retrouvé des deux côtés.
4. **Arrêter** annule la mesure sans produire de bilan. **Retour** et Échap demandent aussi l’arrêt avant de fermer. Lancer une nouvelle mesure remplace le dernier bilan en mémoire.
5. Une fois la mesure terminée, sélectionner un point sur le graphique ou utiliser les flèches, Début et Fin. L’écart signé vaut l’instant de lecture de la commande vidéo **moins** celui de la première trame qui porte le nouveau niveau. Une valeur de −2 ms indique que l’OSC a été lu 2 ms avant le changement DMX. Un trait rouge discontinu marque un départ incomplet.
6. **Exporter le CSV** écrit un nouveau fichier. Un fichier existant est refusé. Les horaires de la colonne de position sont en millisecondes sur la frise théorique. Les deux lectures sont en nanosecondes depuis la demande de lecture de la frise. L’écart est en microsecondes. Une cellule vide indique une absence. Le fichier contient aussi le verdict, les incidents et les compteurs d’images de toute la série, identiques sur chaque ligne.

La médiane signée indique le décalage habituel. Le 95ᵉ centile et le maximum prennent les valeurs absolues. **Fin − début** compare les médianes signées du dernier et du premier dixième, en arrondissant l’effectif de chaque groupe vers le bas. Le calcul exige au moins vingt repères et une série complète. Cette variation peut résulter de la charge de la machine. Elle ne mesure pas la dérive entre deux horloges matérielles.

## Conditions du verdict

Le banc exige toutes les paires dans l’ordre, sans message inattendu, saut de séquence, doublon de repère, perte, rejet, défaut d’émission ou période de rendu manquée pendant la mesure. Le 95ᵉ centile doit rester strictement sous 50 ms et le maximum sous 100 ms. Ces seuils de laboratoire représentent respectivement deux et quatre périodes à 40 Hz. Une anomalie reste visible même si les deux événements de chaque paire ont fini par arriver.

La ligne de résultat indique le nombre de trames lues, la durée et, sur une série réussie, le nombre de lots retransmis au fil réseau et leur âge maximal à la prise en charge. Un lot fournit les niveaux d’un univers. En sACN, après une variation, les répétitions de niveaux identiques sont espacées. Le nombre de lots peut donc dépasser celui des paquets. Les [compteurs de transfert](net-dmx.md) séparent cet effet normal d’un abandon de lot.

## Ce que ce banc mesure

Le moteur démarre dans un répertoire temporaire avec une frise interne, un gradateur 16 bits, une seule séquence sans fondu et une liaison OSC explicite. Les trois ports UDP sont éphémères, limités à la boucle locale IPv4. Chaque cue porte un numéro unique dans son argument OSC et un niveau DMX égal à 32 768 plus ce numéro sur les deux premiers canaux de l’univers 1. La mesure attend une trame noire puis un délai initial de 300 ms et garde 500 ms de marge finale.

Deux fils horodatent les lectures sur la même horloge monotone avant décodage. Le contrôle inclut le temps d’ordonnancement de ces fils. Les séquences, les en-têtes, l’origine, le CID sACN, les canaux inutilisés et le numéro de départ sont contrôlés. Les répétitions consécutives d’un niveau inchangé ne créent aucune nouvelle paire. Le [banc interne de synchronisation](synchronisation.md) complète ce contrôle avec les fondus et les premiers changements d’octets du simulateur.

Cet essai ne mesure pas l’exécution d’une cue dans MadMapper, l’affichage d’une image ou la réponse d’un projecteur. Une compensation de timecode ne doit pas être déduite de ces seules mesures. Le CSV ne contient aucun chemin de spectacle ni adresse réseau.

## Reproduire côté développement

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo build --release --offline --locked
python3 -B tests/av_sync.py
python3 -B tests/av_sync_ui.py
```

## Arrêt du moteur d’essai

Lors d’une annulation, le banc ferme les récepteurs et le moteur d’essai, attend sa fin puis retire uniquement son dossier vide. Une erreur de partage Windows 32 observée sous Wine après la fin du processus donne lieu à six attentes courtes, de 10 à 320 ms, soit 630 ms cumulées au maximum sur le fil du banc. Toute autre erreur ou un verrou persistant est signalé. Aucun dossier inattendu n’est vidé et aucun pilotage n’est rejoué. Les tests `tests/av_sync.py` vérifient les deux instants d’annulation, les refus de suppression et cette limite.
