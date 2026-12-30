# Couches de la feuille des projecteurs

Choisir l'univers, la séquence et la page de projecteurs dans `SURFACE`. Relire la couche voulue pour cette même page. Cette lecture se limite aux données du moteur. Elle ne déplace aucune tête de lecture, ne change ni la sélection ni les sorties et n'ajoute rien au journal.

**CueAbs, CueRel, Fade et Delay portent sur la cue choisie explicitement.** Dans le [manuel des couches du programmeur grandMA3 2.5](https://help.malighting.com/grandMA3/2.5/HTML/fixture-sheet-dmx-layer.html), [CueAbsolute](https://help.malighting.com/grandMA3/2.5/HTML/keyword_cueabsolute.html) et [CueRelative](https://help.malighting.com/grandMA3/2.5/HTML/keyword_cuerelative.html) se rapportent à la lecture qui fixe la sortie courante. Lanterne distingue cette lecture avec `LIVEABS` et `LIVEREL`, la programmation enregistrée avec `CUEABS` et `CUEREL`, puis les octets de sortie avec `DMX`. La lecture en cours indique la séquence et la cue de restitution. Elle ne reconstruit pas un numéro de partie ou une cue d'origine depuis des données qui ont pu changer depuis le GO.

## Lecture des valeurs

| Couche | Signification |
| --- | --- |
| `ABSOLUTE` | Programmeur d'édition, de 0 à 65 535. Les presets incluent leur décalage et leur éventuel écrêtage. |
| `RELATIVE` | Correction enregistrable du programmeur, de −65 535 à 65 535. La correction directe `REL` reste séparée. |
| `CUEABS`, `CUEREL` | Même unité. Origine de chaque affectation, avec son numéro de partie, après suivi indépendant des deux couches. |
| `LIVEABS` | Niveau absolu du vote de restitution, de 0 à 65 535. |
| `LIVEREL` | Correction signée du vote de restitution, de −65 535 à 65 535. La source peut différer de celle de LIVEABS. |
| `DMX` | Un ou deux octets par attribut physique et leurs adresses dans l'univers. Aucun octet pour un DIM virtuel. |
| `FADE`, `DELAY` | Millisecondes de la cue de destination, y compris pour les valeurs héritées. Priorité au temps de l'attribut `KEY`, puis de sa partie `PART`, puis de la cue `CUE`. Une affectation absolue ou relative suffit. |
| `GRIDPOS` | Coordonnées entières X, Y, Z de la grille de sélection, à partir de zéro. Sans grille explicite, X vaut le rang moins un et Y et Z valent zéro. Hors sélection, aucune position. |
| `PHASE`, `PHASEREL` | Décalage programmé pour ce projecteur, de 0 à 359 degrés. |
| `SPEED`, `SPEEDREL` | Fréquence programmée en Hz. Période en ms et taux en pourcentage conservés. `FREE` vaut 100 %, `SYNC1` à `SYNC16` utilisent leur taux courant, y compris zéro. Pour `TC`, seule la période nominale est connue, la fréquence instantanée reste indéterminée. |
| `ACCEL`, `DECEL` | [Pentes de l’onde](pentes-ondes.md) par pas, au départ puis à l’arrivée. P pour le mode proportionnel, F pour la pente libre, Off pour la source. Les deux pas se lisent dans la même case ou séparément. |
| `WIDTH`, `WIDTHINFO` | [Largeur des deux pas](pas-ondes.md) du `PHASER`. La feuille utilise `WIDTHINFO` en pourcentage du battement, avec lecture des deux pas ou d’un seul. Le relevé historique `WIDTH` garde la part du premier pas en pourcentage du tour pour une onde sans réglage de largeur. |
| `WIDTHINFO`, `WIDTHINFOREL` | [Largeurs imposées de cycles](largeurs-cycles.md). La feuille montre les pas réglés, y compris les largeurs conservées hors plage et les suspensions. |
| `TRANSITION`, `TRANSITIONREL` | Mode du `PHASER` (`SMOOTH`, `CHASE`), transitions entrantes des deux pas en pourcentage ou interpolation du motif (`LIN`, `IN`, `OUT`, `EASE`, `SINE`, `CUT` pour un saut). `MIXED` indique des pas différents. Un [cycle réglé par pas](transitions-cycles.md) affiche le pourcentage commun, `In Mix` pour des transitions entrantes avec exceptions ou `Keep` pour les réglages conservés en mode sortant. |

Les paramètres de mouvement sans suffixe décrivent la couche absolue du programmeur. Le suffixe `REL` vise les motifs relatifs. `ABSOLUTE` et `RELATIVE` échantillonnent les mouvements au moment de la requête. Dans l'espace aveugle, le temps local d'un effet libre vaut zéro. Une cue affiche le symbole du mouvement, sans inventer une valeur à un instant de restitution inconnu.

Le suivi cherche la dernière affectation jusqu'à la cue incluse, ou seulement cette cue si le suivi est désactivé. Dans une même cue, la valeur manuelle prévaut sur la recette. La recette emploie le résultat figé par `COOK` quand il existe, sinon la dernière ligne applicable au groupe. Les presets liés continuent à suivre leurs mises à jour. Les temps indiquent les réglages de destination, sans appliquer la vitesse de lecture ou prédire la durée restante d'un fondu.

## Lecture courante et octets physiques

Les deux couches LIVE interrogent toutes les séquences en concurrence sur chaque attribut. La séquence de la fenêtre continue de servir de repère dans l'en-tête. La source de chaque case peut être une autre séquence. Le moteur applique ses règles HTP, LTP, Soft LTP, SWAP et SUPER, la priorité, les gains, la vitesse et la pause. Un SUPER absolu actif masque la correction ordinaire. Une lecture retardée qui ne possède encore aucune valeur ne gagne pas le vote. Après STOP avec fondu, la séquence et le numéro de cue au moment du STOP restent associés au niveau en cours de libération. Une fois le fondu terminé, le vote inférieur reprend la main, ou la case se vide.

Le numéro de cue est celui de la lecture, y compris quand son niveau provient du suivi d'une cue plus ancienne. Si la cue 14 de la séquence 9 reprend un niveau de la cue 11, LIVEABS indique 9 et 14. CUEABS demandé sur 9 et 14 indique l'origine 11, avec la partie et la provenance de l'affectation. Une valeur de zéro possédée par une séquence reste visible. Une case LIVE vide signifie qu'aucune séquence ne possède la couche, même si une valeur par défaut existe.

Les votes sont lus avant les superpositions du programmeur, des entrées et des commandes temporaires, puis avant la correction directe et le conditionnement de sortie. Ils tiennent compte du départ réellement mémorisé au GO. En cas de libération SUPER, chaque couche est lue vers son vote inférieur courant. L'addition des deux nombres ne prédit pas toujours les octets émis. Par exemple, un SUPER à 60 000 et +20 000 est écrêté à 65 535. À mi-fondu vers 30 000 et −10 000, les deux couches indiquent 45 000 et +5 000 tandis que la sortie croise les deux niveaux déjà écrêtés et atteint 42 768.

Pour contrôler la sortie, DMX utilise le même encodage que le moteur de trames. Les superpositions actives, les niveaux des parents, le grand master, les courbes et limites, les inversions et les dimmers virtuels des composantes additives sont pris en compte. Une valeur sur un seul canal est quantifiée sur huit bits. Avec un canal fin, les deux octets sont conservés dans l'ordre gros, fin même si le canal fin est placé avant le gros, ou ailleurs dans la personnalité. Pour une paire aux adresses 18 et 16, `128/0` représente 32 768 et associe 128 à l'adresse 18, zéro à l'adresse 16.

Les cases d'une page partagent le même instant de calcul. Deux requêtes successives peuvent échantillonner des instants différents. La couche DMX décrit les octets du moteur au moment de la lecture. Elle ne confirme ni la réception d'une trame sur le réseau ni la réaction d'un projecteur réel.

## Contrat du lecteur Python

`ui/surface_layers.py` est autonome, sans Tk, horloge ni accès aux périphériques. À partir d'un `Snapshot` validé par `ui.surface_data.parse`, créer une requête avec un numéro unique et conserver ses arguments jusqu'au retour.

```python
from ui import surface_layers as layers

line = layers.request(tag, snapshot, "CUEABS", cue=5, page=0)
# Après réception de la ligne OK complète, sans fin de ligne
sheet = layers.parse(reply, tag, snapshot, "CUEABS", cue=5, page=0)
for row in sheet.rows:
    for attr, cell in zip(sheet.attrs, row.values):
        if cell is not None:
            print(row.id, row.address, attr, cell.text, cell.source, cell.origin)
```

- `LAYERS` énumère les 17 couches. `CUE_LAYERS` exige une cue entre 1 et 65 535 dans la séquence de l'instantané. Ailleurs, utiliser 0.
- `LIVE_LAYERS` contient `LIVEABS` et `LIVEREL`. Demander ces deux couches et `DMX` avec `cue=0`. Pour chaque vote résolu, `Cell.sequence` donne le numéro de la séquence, `origin` sa cue de lecture, `source` un libellé comme `SEQ7`, `mode` le mode effectif sur cet attribut, `priority` la priorité de 0 à 255 et `releasing` l'état de libération. `part` et `active` restent vides.
- En DMX, `Cell.source` vaut `DMX`. Les tuples `slots` et `octets` sont de longueur 1 ou 2. Les adresses vont de 1 à 512, les octets de 0 à 255. `value` est l'entier natif sur 8 ou 16 bits, `text` présente les octets en décimal.
- `PAGES` contient huit tuples couvrant les 52 attributs une fois chacun. La page 0 reprend DIM, PAN, TILT, R, G, B et ZOOM. Les suivantes suivent l'ordre des profils. La dernière contient trois attributs.
- `Row.grid` reçoit le triplet de `GRIDPOS`, les autres couches remplissent `Row.values`. Une case vide vaut `None` si la propriété est absente, non programmée ou inapplicable. Une case de valeur zéro reste présente.
- `Cell.text` est prêt à afficher. `value` porte la valeur numérique, le mode de transition ou `None` pour un symbole. `source` précise `FIXED`, `P7`, `PHASER`, `CYCLE4`, l'origine d'un temps ou `LIMIT`. `active` distingue les valeurs actives ou désactivées du programmeur. Les champs `offset`, `period_ms`, `clock` et `rate` complètent les presets et mouvements.
- Pour les couches de cue explicite, `origin` indique la cue d'affectation ou, pour les temps, la cue de destination. `part` vaut 0 hors partie numérotée. `provenance` indique `MANUAL`, `COOKED` ou par exemple `ROW3/8` pour la ligne 3 du groupe 8.

Le demandeur doit abandonner la réponse si la vue, la révision ou la connexion a changé. En cas de `ValueError`, d'erreur moteur ou de révision périmée, supprimer la couche affichée et relire `SURFACE`. La révision couvre les éditions. Le défilement du temps peut faire varier deux échantillons d'une même révision.

## Protocole et limites

```text
SURFLAYER <tag> <revision> <univers> <début> <séquence> <cue> <couche> <page>
SURFLAYER 27 143 3 0 9 5 CUEABS 0
SURFLAYER 28 143 3 0 9 0 LIVEABS 0
SURFLAYER 29 143 3 0 9 0 LIVEREL 0
SURFLAYER 30 143 3 0 9 0 DMX 0
```

Une ligne ASCII de 96 octets au plus, avec entiers canoniques. Le numéro de requête est positif, la révision peut être nulle. Tous deux tiennent sur 64 bits. L'univers va de 1 à 32 768, le début de 0 à 65 535, la séquence de 1 à 65 535 et la page de 0 à 7. Le début est un décalage dans l'ordre des adresses de l'univers.

La réponse tient dans moins de 8 192 octets, préfixe `OK ` compris. Elle rappelle le numéro, la révision, l'univers, le début, le total, la séquence, la cue, la couche, la page, le mode aveugle et les attributs. Chaque ligne de la feuille est un champ `F@id@adresse@position@cases`. Le lecteur vérifie ces identités, l'ordre des appareils, les bornes et la cohérence des indicateurs d'activité de la page 0. Ne jamais fusionner une réponse partielle avec une ancienne page.

Le moteur visite au plus 16 appareils et sept attributs à la fois. Le suivi s'arrête à 64 cues par case, avec un budget partagé de 4 096 lignes de recette et 262 144 membres de groupes par page. Une case non résolue à cette limite affiche `?` avec la source `LIMIT`. La consulter dans la vue détaillée du suivi. Le tiret du protocole indique une absence connue. La lecture ne clone ni la session ni la cue.

Les cases LIVE sont encodées `séquence:cue:mode:priorité:libération:valeur`, avec 0 ou 1 pour la libération. DMX emploie `adresse:octet` ou `adresse:octet:adresse:octet`. Pour les profils connus, le lecteur vérifie les offsets de chaque canal. Une personnalité personnalisée reste anonyme dans SURFACE. Le lecteur vérifie alors les bornes et l'absence de chevauchement dans la page, sans pouvoir reconstituer le plan complet du profil.

La lecture des votes et de DMX est limitée à 256 séquences déclarées, même arrêtées, et à 64 sources d'entrée par attribut DMX. Le budget commun de 8 192 unités par page décompte une unité par échantillon, une pour chaque séquence visitée par vote et une pour chaque source d'entrée à examiner. Les niveaux des parents et dimmers virtuels nécessaires au DMX sont comptés aussi. Si une lecture complète excède la limite, la case affiche `?` (`source="LIMIT"`). Le moteur ne désigne jamais un gagnant sur un sous-ensemble tronqué et ne substitue pas un zéro à un octet inconnu.

## Vérification hors matériel

```sh
cargo test --offline --locked -j1 --test surface_layers
cargo build --offline --locked -j1
python3 -I -S -B -X utf8 tests/surface_layers.py --engine target/debug/lanterne
cargo test --release --offline --locked -j1 --test surface_layers -- --ignored --nocapture
```

Sous Windows, ajouter `.exe` au binaire. Le test sur tubes crée un spectacle temporaire, compare 512 octets sur chacun de deux univers, contrôle les réponses altérées, les révisions, le journal et la réouverture. La dernière commande mesure la construction des pages dans le moteur optimisé, avec un grand patch synthétique de 65 535 appareils puis avec des lectures Soft LTP et des corrections signées sur les sept colonnes. Sur le Mac de développement, 200 lectures de 16 × 7 cases par scénario ont donné les durées suivantes au 95e centile.

| Séquences en lecture | LIVEABS | LIVEREL | DMX |
| --- | --- | --- | --- |
| 3 | 29 µs | 53 µs | 93 µs |
| 32 | 218 µs | 463 µs | 490 µs |

Ces mesures excluent les tubes, le dessin, les périphériques et la cadence de sortie réelle. Elles varient selon la charge de la machine.
