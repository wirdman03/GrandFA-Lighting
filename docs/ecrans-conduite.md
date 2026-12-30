# Reprendre la conduite après un changement d’écran

Si un écran disparaît, change de taille ou d’échelle pendant la conduite, **relâche les commandes**, puis vérifie la page, la cible et le niveau affiché. Attends que les vues soient stabilisées avant de reprendre un fader. Les séquences continuent leur lecture. Lanterne n’envoie aucun nouveau départ pour remettre les fenêtres en place.

## Retrouver ses commandes

- **Exécuteurs.** Un FLASH, SOLO ou Temp touché par le changement est relâché avec son identifiant d’appui. Un fader abandonne les positions encore en attente. Pour reprendre la main, rejoins à nouveau le niveau affiché. Réactive les rails si tu les utilises.
- **Plans tactiles.** Une page interrompue revient en édition. Le relâchement d’une touche GO préparée avant l’interruption ne la déclenche plus. Vérifie les affectations avant de revenir en conduite.
- **Édition.** Le glissement en cours est interrompu. Les points PAN/TILT déjà validés dans le brouillon, leur historique local, les champs de saisie, le tracé de la grille, la courbe de calibration avant le geste et un aperçu de la frise restent disponibles. Vérifie la position du pointeur avant de reprendre le travail.
- **Vue toujours hors de portée.** Quitte le plein écran ou le mode agrandi, restaure les outils réduits puis utilise **Espaces → Rassembler sur l’écran principal**. Ce choix explicite réunit aussi les fenêtres filles ouvertes en mode normal, par exemple l’éditeur de points d’une trajectoire. Si un contact est encore actif, relâche-le d’abord.
- **Écran reconnecté.** Rappelle ton espace enregistré pour retrouver les positions d’origine. Un retour d’écran seul laisse les fenêtres à leur place actuelle. Les ajustements automatiques ne réécrivent ni le fichier des espaces, ni les plans tactiles, ni le spectacle.

## Comment le pupitre réagit

Cette règle étend le critère de titre des [gestes et écrans](gestes-ecrans.md). L’observation sur la boucle Tk reste espacée de 300 ms environ. Le premier relevé fiable établit la disposition de référence.

1. À la disparition ou au changement de rectangle d’un écran, les vues qui recouvraient cette zone au moment du constat interrompent leurs gestes, même si le titre reste accessible. Un maintien sur un écran intact reste indépendant. Les positions des fenêtres masquées ou réduites étant incertaines, leurs gestes sont également interrompus.
2. Un changement relatif de plus de 0,1 % de la valeur positive de `tk scaling` depuis la dernière référence interrompt les gestes de toutes les vues concernées. Ce réglage est commun au pupitre. Lanterne le lit sans le modifier et sans multiplier les coordonnées par ce facteur. Une variation de ce seul réglage ne déclenche aucun déplacement automatique.
3. Le placement attend deux relevés fiables identiques de la nouvelle disposition. Une lecture incertaine ou une nouvelle variation d’échelle interrompt la confirmation. Les vues réduites, masquées, agrandies ou en plein écran attendent leur retour en mode normal. Cette attente appartient à la fenêtre d’origine. La fermeture puis la réouverture d’un outil ne transmet pas l’attente au nouvel exemplaire.
4. Si le titre a disparu, le pupitre privilégie l’écran principal. Si le titre reste accessible mais que la surface visible de la fenêtre a diminué, il préfère l’écran qui en recouvre le plus. Il compte une seule fois les zones de recouvrement. Une fenêtre déjà repositionnée entre les relevés garde sa nouvelle place si le titre reste accessible. Une disposition volontaire à cheval sur plusieurs écrans reste inchangée si la surface visible est préservée.
5. Le placement automatique et le rappel d’un espace privilégient les écrans acceptant les dimensions minimales de la fenêtre. Si aucun ne convient, ces minima et la prise sur le titre restent prioritaires. L’action explicite de rassemblement cible toujours le principal. Les fenêtres filles sont retrouvées à partir de leurs parents ouverts, sans nouvel enregistrement dans les espaces.

## Vues F5 et écrans détachés

Lorsqu'un moniteur disparaît, l'observateur suit chaque fenêtre effective. Un Temp relâché après un FOLLOW retire la lecture de ce maintien. Il épargne le Flash d'une autre fenêtre qui n'a pas bougé. Un départ plus récent conserve la main. Quand l'échelle Tk commune change, toutes les fenêtres concernées interrompent leurs appuis. Une fenêtre réouverte ne reprend pas les contacts de celle qui l'a précédée.

Rappeler deux dispositions à la suite, même avec retour à la disposition de départ, retire les gestes de la disposition quittée. Un ancien relâchement de Go+ et une valeur de fader en attente ne sont pas rejoués. Si le rappel n'a changé aucune cible, la conduite conserve ses contacts. Dans la ligne de commande, le texte préparé avant la perte d'écran reste disponible, mais l'ancien appui sur Please ne le valide pas.

Un maintien ou un bouton encore enfoncé peut empêcher le rassemblement manuel des fenêtres. Relâche d'abord les commandes. Le rassemblement inclut les vues détachées libres sans ajouter ces vues au fichier des espaces enregistrés.

### Reprendre un fader après interruption

Dans F5 et dans la banque à huit voies, pose le doigt sur la poignée ou rejoins son niveau **dans le même geste**. Avant la prise, le trait orange suit ta position et la poignée indique le niveau lu. Deux appuis séparés de part et d’autre de la poignée ne la déplacent pas, y compris après un retour d’écran. Sur une molette, le premier mouvement reprend le niveau affiché.

Le pupitre présente au moteur la valeur exacte sur 16 bits. Il attend la confirmation de capture de cette commande avant de transmettre la dernière position du geste. Une position en attente depuis 250 ms, un reçu vieux de 500 ms, une lecture expirée ou un refus de capture interrompent la reprise. Relâche puis reprends le niveau. Un changement de page impose un nouveau dessin avant d’utiliser les touches de la banque, à la souris ou au clavier.

Si un autre exécuteur reprend la même séquence, son reçu de déplacement confirmé retire le geste local. Un déplacement distant confirmé qui ne précise pas la séquence interrompt par prudence les glissements de la banque. Un signal de rattrapage sans prise de niveau ne les retire pas. Un aller-retour externe entre deux relevés peut redonner exactement le niveau de départ. Le moteur garde aussi le numéro de la dernière prise de la séquence. Il refuse l’ancien geste, même si le pupitre n’a vu ni le déplacement ni le retour. Une nouvelle lecture et une nouvelle prise permettent de reprendre la main.

## Ce que l’observation peut manquer

La boucle Tk peut être retardée. Un changement entre deux relevés, un écran remplacé à coordonnées et échelle identiques ou un ordre déjà accepté par le moteur peuvent échapper à cette protection. Elle complète les contrôles de focus, de géométrie et d’identité des gestes. Elle ne garantit pas la livraison d’un relâchement si la liaison au moteur a déjà disparu.

- **macOS / Aqua** lit les rectangles CoreGraphics. Un changement de définition qui conserve les mêmes points du bureau et la même échelle Tk peut rester invisible.
- **Windows** vérifie les rectangles des moniteurs et la cohérence des métriques avec Tk. Les bureaux à DPI mixtes peuvent rendre le relevé incertain. Lanterne conserve le mode DPI existant.
- **Linux / X11** utilise RandR quand le relevé est vérifiable. Sous Xwayland, seules les sorties exposées par X11 sont observables. Pour une vue agrandie, Lanterne tient compte de l’attribut X11 `-zoomed` lorsqu’il est disponible.
- Si l’inventaire natif est indisponible, le rassemblement manuel utilise le bureau logique Tk. L’observation n’en déduit aucun retrait. Les fenêtres système, dialogues natifs et menus ne sont pas repositionnés. Voir [la détection native](ecrans-natifs.md).

### Confirmation d’une affectation pendant le retour du moteur

Quand le moteur annonce une nouvelle révision du spectacle, F5 suspend les confirmations liées à l’ancienne révision, même si les deux vues détaillées affichent encore le même état. Attends le retour des pistes à jour et relis l’affectation avant de valider. Une réponse retardée ne réactive pas l’ancienne confirmation. La révision annoncée seule ne confirme jamais une sauvegarde.

Le cas reproduit pendant le retrait d’un écran passe de la révision 15 à 16 entre la préparation et la confirmation de Temp. L’essai vérifie que la touche reste sur GO, qu’aucun ordre de lecture ou d’affectation ne part et que la lecture des pistes reprend sans délai d’erreur. Une nouvelle liaison repart avec la révision de son propre moteur.

## Reproduction sans écran supplémentaire

Avec le moteur local compilé dans `target/release`, lancer depuis la racine du projet

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp"
for suite in surface_fader_contacts surface_screen_loss surface_screen_recall ecrans_conduite gestes_ecrans workspace_displays focus_gestes focus_sliders workspaces motion_points_ui wing_guard_ui touch_ui layouts_ui gestes_sessions
do
    python3 -B "tests/$suite.py" -v || exit 1
done
```

Le scénario `surface_fader_contacts` vérifie les commandes et les 512 octets après une disparition puis un retour d’écran, deux redimensionnements, un changement d’échelle, un changement de page avant dessin et une reprise concurrente. Les commandes distantes de fader sont injectées dans le moteur privé par son entrée texte. Aucun matériel n’est requis.

Le scénario `ecrans_conduite` utilise des rectangles simulés à gauche et au-dessus du principal, des fenêtres Tk retirées et deux gradateurs 16 bits du moteur privé sur tubes. Il vérifie les trames internes de 512 canaux, les propriétaires, les commandes envoyées et le journal enregistré.

| Cas reproduit | Ancien comportement | Résultat attendu |
| --- | --- | --- |
| Écran ramené de 1 500 × 928 à 1 100 × 640, titre accessible | FLASH restait actif à 65 535 sur l’exécuteur 1 | Un relâchement ciblé, retour de la séquence 1 à 32 768 une fois les maintiens levés |
| Accusé de capture retenu pendant le changement | La valeur 48 000 suivait la capture à 32 768 | Seule la capture est transmise. Les deux premiers octets restent 128 et 0 |
| Appui GO sur le plan avant réduction, relâchement ensuite | Le lien vidéo simulé de la cue était déclenché | Aucun GO ni déclenchement vidéo |
| Éditeur de points sur un écran retiré | Le glissement survivait et l’outil restait hors du placement | Geste abandonné, vue ramenée, saisie et historique conservés |

Ces scénarios qualifient les décisions de l’interface avec des événements synthétiques. Le branchement physique, le tactile réel, la distribution des événements par chaque gestionnaire de fenêtres et les écrans à échelles différentes restent à confirmer sur les postes concernés.
