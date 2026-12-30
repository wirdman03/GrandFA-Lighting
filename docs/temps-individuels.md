# Fade et Delay sur la barre d’encodeurs

Dans la surface de conduite, active les encodeurs à l’écran dans **Configure Display**. Sélectionne les projecteurs et donne d’abord une valeur à l’attribut. **Fade** et **Delay** font passer les roues dans les temps individuels du programmeur. Les deux temps sont communs aux couches absolue et relative du même attribut. Les valeurs du programmeur et le Grand Master restent indépendants. **Absolute** ou **Relative** ramène les roues aux niveaux.

## Sur la surface

1. Choisis une fonction puis **Fade** (vert) ou **Delay** (orange). Chaque roue indique le temps du premier appareil de la sélection en secondes. Un tiret correspond à un temps non renseigné. L’affichage se vide si la lecture est périmée.
2. Touche l’attribut. Le pavé attend des secondes avec au plus trois décimales. La virgule et le point du clavier sont acceptés. Pour saisir 250 ms, indique `0.25`. Pour un départ échelonné, saisis `0.25`, **Thru**, `1.75`, **Please**. Sur quatre positions équidistantes, cela donne 250, 750, 1 250 et 1 750 ms. L’ordre suit les rangs de la grille, y compris ses intervalles et ses superpositions.
3. Pour déplacer un temps, fais glisser la roue horizontalement vers la droite ou verticalement vers le haut pour augmenter. La variation est de 10 ms par pixel, 1 ms avec Maj ou sur la couronne. L’aperçu est local jusqu’au relâchement. Les raccourcis du Dimmer règlent seulement le temps courant. Une opération acceptée s’annule en une fois.
4. **Off** suivi de **Please** retire le temps individuel courant. **0** impose à la place une coupe ou un départ immédiat. Avec **Clear** sur le pavé, tu effaces seulement le champ. Échap abandonne la saisie. Les touches **T**, **O**, Tab et Entrée correspondent à Thru, Off, au changement de champ et à Please.
5. **Link Timing** parcourt **Single**, **Feature** et **AtFilter**. La liaison est indépendante de **Link Values**. Pour les familles disponibles (couleur additive ou soustractive, Pan/Tilt ou leurs vitesses), en mode strict chaque composante prise en charge doit avoir une valeur active. Le moteur refuse l’ensemble si une composante nécessaire manque. Un attribut isolé est traité seul.

La saisie est bornée à 4 294 967,295 secondes. Le mode Blind a son propre programmeur. Les temps restent associés aux valeurs inactives après **Clear Active**. On peut les retirer mais il faut réactiver la valeur pour saisir une nouvelle durée. **Store** reprend les temps actifs. Sans temps individuel, une nouvelle donnée hérite du temps de sa partie ou de sa cue. Sur **Update** et **Only**, l’absence de nouvelle durée conserve celle déjà enregistrée sur la donnée existante.

## Filtrer les temps

Maintiens **Link Timing** ou fais glisser le doigt depuis la touche. Dans cette fenêtre, les touches 1, 2 et 3 choisissent Single, Feature et AtFilter. Les options sont locales à la barre. **Please** revient aux roues. **A** règle **Active Only** et **M** règle **MultiStep Only**.

- **AtFilter** utilise les attributs choisis dans **At Filter…** puis **Préparer**. Par exemple, désactive tout, ajoute Dimmer et Pan, prépare le filtre puis choisis AtFilter. Tourner le Dimmer règle alors les temps de ces deux attributs. Le filtre préparé reste disponible pour la prochaine copie **At Fixture**. Après consommation de ce filtre ponctuel, vérifie de nouveau sa portée. Sans filtre préparé, les 52 attributs sont cochés. Le moteur limite les changements aux attributs pris en charge.
- **Active Only** ignore les valeurs inactives et les attributs vides. Le réglage initial de Lanterne l’active pour AtFilter, le désactive pour les deux autres modes et conserve les réglages séparément. Si le filtre préparé impose déjà les valeurs actives, il faut changer le filtre pour lever cette contrainte.
- **MultiStep Only** exige un motif actif à deux pas ou plus en absolu ou en relatif. Un oscillateur continu n’a pas de pas. La durée s’applique à l’attribut, sans modifier les temps internes du motif. Les attributs ignorés ne resserrent pas la grille. Le moteur refuse une opération sans cible.
- Si le pavé s’ouvre avant la réponse du moteur, tu peux déjà saisir tes chiffres. **Please** s’active à réception. Il faut confirmer explicitement. Aucune validation n’est mise en attente. Un glissement sans valeur de départ vérifiée ne produit aucune écriture.

## Relire les attributs

Dans **Fixture Sheet** ou **Dimmer**, les couches **P.Fade** et **P.Delay** affichent les temps du programmeur en millisecondes, y compris en Blind et en l’absence de cue. **Fade** et **Delay** dans ces feuilles restent les temps de la cue. Le vert marque le fondu, l’orange le délai et le bleu pâle les temps inactifs. Survole la case pour lire les détails. Le zéro explicite est affiché et le tiret représente une durée absente.

Sur un petit panneau, la touche de page parcourt les colonnes de chaque banque avant de charger la suivante. La feuille peut ainsi lire les 52 attributs en huit banques. **Prog Only** tient compte des colonnes secondaires. Les bancs de vérification sont `tests/surface_ptime.rs` et `tests/surface_ptime.py`.

## Vérifier la même opération

La lecture passive `PTIMEVIEW` est liée à la révision, au premier appareil, au nombre d’appareils, au mode Blind, à la banque et au moteur. Elle ne partage aucune valeur numérique avec `ENCVIEW`. La modification passe par `PROGEDIT` et porte la révision du début du geste. Si la sélection ou la cible change, rouvre le pavé. Les essais reproductibles sont dans `tests/program_timing.rs` et `tests/surface_timing.py`. Le premier suit aussi les octets restitués, la sauvegarde et le retour en arrière.

Le [manuel Encoder Toolbar](https://help.malighting.com/grandMA3/2.5/HTML/ws_eb_encoder_toolbar.html) décrit les couches et les liaisons de la référence. Cette version couvre les temps de valeurs du programmeur. Le temps individuel se distingue de la durée de chaque pas. Les noms de couches P.Fade et P.Delay et le comportement du brouillon en attente sont des choix de Lanterne. La barre historique à cinq roues garde ses raccourcis d’édition de cue.
