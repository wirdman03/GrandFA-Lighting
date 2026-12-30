# Régler la vitesse d’un mouvement dans le programmeur

`PSPEED` règle le nombre de battements par minute sur chaque affectation.
`PSMASTER` choisit l’horloge d’un cycle. Les deux commandes utilisent la
sélection courante du programmeur direct ou aveugle. Elles conservent la
référence au motif, la phase, les niveaux, les temps individuels et les
cues déjà enregistrées.

## Exemple

Un motif de quatre pas est déjà affecté à PAN et TILT. La sélection compte
huit appareils, le premier porte le numéro 6. À 120 BPM, chaque tour dure
deux secondes avant une éventuelle modulation par l’horloge.

```text
PROGEDIT 81 PSPEED ABS PAN 120.00 FEATURE
OK PSPEED ABS PAN 120 FEATURE
PROGEDIT 82 PSMASTER ABS PAN SYNC3 FEATURE
OK PSMASTER ABS PAN SYNC3 FEATURE
PSPEEDVIEW 7 83 6 8 ABS PAN TILT
OK PSPEEDVIEW #7 83 6 8 0 ABS PAN@3000@4@120@SYNC3@100@C8@1 TILT@3000@4@120@SYNC3@100@C9@1
```

## Édition

```text
PROGEDIT révision PSPEED ABS|REL attribut BPM [THRU BPM] [FEATURE|FILTER liste] [ACTIVE] [MULTI]
PROGEDIT révision PSPEED ABS|REL attribut OFF [FEATURE|FILTER liste] [ACTIVE] [MULTI]
PROGEDIT révision PSMASTER ABS|REL attribut FREE|TC|SYNC1..16 [FEATURE|FILTER liste] [ACTIVE] [MULTI]
```

- De 0.01 à 60000 BPM inclus, sans signe ni exposant, deux décimales au
  maximum après le point. Le retour et le journal omettent les zéros finaux
  de la fraction. `OFF` rétablit le rythme natif du motif ou de l’onde.
- Une onde `PHASER` compte deux pas. Un motif `CYCLE` en compte de 2 à 64.
  Le nombre de battements par tour suit le nombre de pas par défaut. La
  [mesure](mesure-programmeur.md) peut imposer de 1 à 64 battements.
  La durée d’un tour en millisecondes vaut 60 000 fois la mesure divisée
  par les BPM. Les durées de maintien et de fondu conservent leurs
  proportions. Les courbes et la largeur d’onde restent identiques.
- `THRU` répartit les centièmes de BPM sur les rangs de la grille. L’arrondi
  se fait au centième le plus proche, les demis vers le haut. Les filtres
  ne resserrent pas les rangs. Un rang unique reçoit la valeur de départ.
- Les liaisons suivent les [règles de la phase](phase-programmeur.md).
  L’attribut source doit exister sur tous les appareils. Les valeurs fixes,
  presets et cases vides sont ignorés. Les entrées inactives conservent leur
  état. `ACTIVE` exige une valeur active de la couche visée. `MULTI` exige
  un motif actif et exclut les ondes. `PSMASTER` vise uniquement les motifs.
- Le moteur refuse toute l’opération si la révision est périmée ou si
  aucune cible n’est admissible.
  La commande intérieure tient en 512 octets. Chaque geste réussi produit
  une seule entrée dans le journal et une seule révision. Les commandes
  intérieures brutes sont réservées à la relecture du journal.

## Continuité et rappel

En direct sur une horloge `FREE`, un changement de BPM conserve la position
exacte à l’instant du geste. La correction de position reste dans l’écoute
du programmeur. Elle ne change ni la phase de départ ni la position de la
cue. `STORE` capture les réglages actifs. Un chargement à froid démarre
les mouvements avec leurs réglages enregistrés, sans relancer les cues.
L’annulation et le rétablissement restaurent les affectations selon les
règles ordinaires de reprise des mouvements modifiés.

`SYNC1` à `SYNC16` reprennent la position du groupe et son facteur de vitesse.
`PSMASTER` ne modifie jamais ce facteur. `TC` suit le timecode. Un changement
de source ou de BPM sur une horloge partagée peut repositionner le mouvement.
Le retour à `FREE` prend l’instant du geste ou l’origine commune du programmeur
si sa synchronisation est active. Pour une paire PAN/TILT explicitement
coordonnée, un axe qui revient en mode libre rejoint le partenaire déjà libre.

Une vitesse spécifique n’entre pas dans les paramètres historiques de
`CYCLE`. Dans ce cas la lecture `PATTERNVIEW … MOTION` répond `MIXED` pour
éviter un rappel incomplet. La liaison XY reste en mémoire. `PSPEED … OFF`
rend possible le rappel ordinaire si les autres critères sont satisfaits.
L’affectation d’un nouveau `CYCLE` ou `PHASER` repart au rythme natif.

## Lecture des encodeurs

```text
PSPEEDVIEW ticket révision premier nombre ABS|REL attribut [attribut …]
OK PSPEEDVIEW #ticket révision premier nombre aveugle ABS|REL cellule …
```

Les limites et gardes de `PPHASEVIEW` s’appliquent. La requête tient en
128 octets et vise un à cinq attributs distincts du premier appareil.
Le ticket est un entier non nul sur 64 bits. Le lecteur vérifie également
l’identité du processus avant d’afficher le résultat. Une erreur renvoie
`ERR PSPEEDVIEW #ticket motif`, avec `#0` pour un ticket invalide ou une
requête trop longue.

Chaque cellule suit `attribut@périodeNativeMs@pas@bpm@horloge@taux@nature@activité`.
Un tiret à la place des BPM indique le rythme natif. Le taux vaut 100 pour
`FREE`, de 0 à 1600 pour un groupe et `-` pour `TC`.

| Exemple | Lecture |
| --- | --- |
| `DIM@1000@2@-@FREE@100@H@1` | Onde active au rythme natif |
| `PAN@5000@4@120.5@SYNC2@50@C7@2` | Motif 7 inactif, 120,5 BPM avant le facteur de 50 % |
| `G@-@-@-@-@-@S@1` | Valeur statique active |
| `B@-@-@-@-@-@-@0` | Case vide |
| `W@-` | Attribut absent du profil |

Les feuilles `SURFLAYER SPEED` et `SPEEDREL` gardent leur format et
présentent la période programmée arrondie à la milliseconde avant application
du facteur partagé. Le rendu utilise la fraction entière exacte. Dans
`COOKPROOF`, seules les signatures H et X avec vitesse spécifique reçoivent
le suffixe `:B` suivi du nombre entier de centièmes de BPM. Le suffixe
`:M` vient en dernier en cas de mesure explicite, même au tempo natif. Les signatures
des anciens spectacles restent inchangées.

## Sur le pupitre

1. Sélectionner les projecteurs avec un mouvement déjà programmé. Toucher **Phaser Overall**, choisir **Absolute** ou **Relative**, puis **Speed**. La valeur est celle du premier appareil. **Link Phaser** et **At Filter** fixent la portée du prochain réglage.
2. Tourner un encodeur pour modifier la vitesse par BPM, utiliser le réglage fin pour les centièmes. Le bouton **Readout** à gauche de l’encodeur change l’unité de saisie entre BPM, Hz et secondes par battement. Un appui court sur l’encodeur ouvre la saisie sans rien modifier. Une valeur en Hz ou en secondes est convertie une fois au centième de BPM le plus proche, les égalités vers le haut. Les extrémités sont vérifiées avant l’arrondi. Les cellules arrondissent l’affichage, et le pavé réouvre la précision utile. La feuille conserve son unité propre. En BPM, saisir par exemple **60.5 Thru 180.5**, puis **Please**. **Off** dans Speed retire la vitesse spécifique et retrouve celle du motif.
3. Toucher **Speed Master**, puis l’encodeur d’un cycle pour choisir une source. Une seconde pression sur la couche déjà sélectionnée ouvre aussi le premier encodeur disponible. Choisir **Free**, **TC** ou un groupe puis valider avec **Please**. Le clavier accepte F, T et les numéros 1 à 16. Les groupes Lanterne sont des multiplicateurs locaux. Aucun signal musical externe ne les pilote automatiquement. Une onde simple H reste libre.
4. Sur la feuille Fixture, choisir **Speed** ou **SpeedRel**. Le bouton **Readout** de cette feuille alterne BPM, Hz, Seconds, Master et Cycle sans modifier le spectacle. Les trois premières lectures sont locales, avant le multiplicateur. **Master** identifie la source. **Cycle** donne la durée d’un tour au taux actuel, indique Stop à taux nul et TC lorsque le mouvement suit la position du timecode. Survoler une case pour lire ces informations ensemble.
5. **Values and Timings** rend la barre aux niveaux. **Editor…** ouvre l’éditeur des motifs.

À 120 BPM, un battement dure 0,5 s et le rythme vaut 2 Hz. Quatre pas à raison d’un battement par pas donnent un tour de 2 s. Un multiplicateur de 50 % allonge le tour à 4 s, sans modifier les 120 BPM. Le [guide des phasers](https://help.malighting.com/grandMA3/2.5/HTML/phaser.html) décrit les unités de la référence. Les calculs, les cibles et les liaisons ci-dessus sont ceux de Lanterne.

### Précision de la feuille
