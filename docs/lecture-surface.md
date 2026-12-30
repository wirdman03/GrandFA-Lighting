# Lire la feuille de conduite en un aller-retour

Les [listes étendues](pools-etendus.md) ajoutent une forme de lecture à 48 emplacements pour les panneaux larges.

Le pupitre demande une fenêtre du patch, des groupes, des presets, des
séquences et des cues. Le moteur prélève les valeurs au même instant.
La sélection et le programmeur appartiennent à l’espace en cours d’édition.
En aveugle, les niveaux des projecteurs restent ceux du direct.

~~~text
SURFACE <tag> <univers> <début_appareils> <base_pools> <séquence> <début_cues>
SURFACE 6 7 0 1 2 0
SURFACE 6 7 0 1 2 0 POOLS 48 RGBW CUES3
~~~

Dans cet exemple la demande 6 vise les premiers appareils de l’univers 7,
les cases numérotées de 1 à 12 et les premières cues de la séquence 2.

| Champ | Valeurs |
|---|---|
| tag | De 1 à 18 446 744 073 709 551 615 |
| univers | De 1 à 32 768 |
| début_appareils, début_cues | Indices de 0 à 65 535 dans les listes triées |
| base_pools, séquence | Numéros de 1 à 65 535 |

Écrire les entiers en décimal sans signe ni zéro initial superflu. Séparer
les champs par un seul espace. Une page dépassant la fin d’une liste reste
vide et conserve l’indice demandé. Le premier appareil est celui dont
l’adresse DMX de départ est la plus basse. Les cues suivent leurs numéros
croissants, y compris lorsque ces numéros sont discontinus.

## Lecture du blanc dédié

La feuille principale demande `RGBW` après l’éventuel `POOLS 48` et avant
l’éventuel `CUES3`. La réponse porte `rgbw=1` juste avant `activity`.
Dans cette forme, les sept premiers attributs gardent leurs indices et
`W` occupe la huitième place, après `ZOOM`. Chaque bloc de `cells` comporte
donc neuf caractères, indicateur de dimmer virtuel inclus. Les valeurs de
`programmer` et de chaque ligne `F` occupent huit mots contigus de quatre
chiffres hexadécimaux majuscules. `----` indique une valeur absente,
`0000` une valeur nulle et `FFFF` le plein feu. Une réponse d’une autre
forme est refusée, même sans projecteur sur la page.

Le bloc de 32 caractères laisse la place aux noms de 80 octets des 16
appareils et des huit cues, aux 48 cases et aux numéros décimaux. Avec
les maxima indépendants des champs, le budget de cette variante est de
8 114 octets, préfixe et fin de ligne compris. Les [couches](couches-surface.md)
restent par pages de sept. La lecture des marqueurs de W s’applique aussi
à sa page de détails. Le format à sept valeurs décrit ci-dessous reste
disponible pour les autres lecteurs.

## Une réponse par demande

Le succès commence par `OK SURFACE #6`. Une erreur commence par
`ERR SURFACE #6` ou `ERR SURFACE #0` si le tag est inexploitable.
Le moteur borne la réponse à moins de 8 192 octets avant le saut de ligne.

Les champs d’en-tête sont ordonnés. La révision est celle du spectacle.
Le compteur et la position de chaque fenêtre permettent de paginer.

~~~text
revision universe start total base sequence cue_start activity cells cue_total active mode priority fader master blind selected first programmer
~~~

- `activity` donne les nombres de couches absolues actives, relatives actives,
  inactives et le prochain geste de [Clear](gestes-programmeur.md), séparés
  par des virgules.
- `cells` donne huit caractères par appareil dans le même ordre que les
  lignes F. Le premier vaut 1 pour un dimmer virtuel, 0 sinon. Les sept
  chiffres hexadécimaux suivants suivent les attributs de la feuille.
  Les bits 1 et 2 signalent une valeur absolue active et inactive, les bits
  4 et 8 font de même pour la couche relative. Un tiret seul signifie que
  la fenêtre est vide.
- `total` compte les appareils du seul univers demandé. `cue_total` compte
  les cues de la séquence visée. La cue active vaut zéro à l’arrêt.
- `mode` vaut HTP, LTP, SWAP ou SUPER. Une séquence absente renvoie
  `mode=-`, une priorité et un fader à zéro. Une séquence conservée après
  la suppression de sa dernière cue garde son mode.
- `blind` vaut 0 ou 1. `selected` compte toute la sélection. `first` est
  l’identifiant du premier appareil sélectionné, même hors page, ou zéro.
- `programmer` donne les valeurs absolues de cet appareil avant la fusion.
  Les références de preset sont résolues. Un effet libre en aveugle est
  lu à son origine. Une correction relative seule ne remplit aucune valeur
  absolue. L’ordre est DIM, PAN, TILT, R, G, B, ZOOM. Le tiret signale une
  valeur absente, la virgule sépare les sept positions.

Viennent ensuite trois séries de lignes condensées dans la même réponse.
Chaque élément occupe un champ séparé par un espace.

| Enregistrement | Contenu |
|---|---|
| `F@id@adresse@mode@rang@valeurs` | Jusqu’à 16 projecteurs. Adresse à partir de 1, mode intégré ou CUSTOM. Le rang dans la sélection commence à 1 et vaut zéro hors sélection. |
| `P@id@groupe@preset@niveau@nombre@active` | 12 numéros consécutifs, limités à 65 535. Nombre de membres du groupe, attribut du preset absolu ou REL:attribut, valeur éventuelle, nombre de cues et numéro actif de la séquence portant cet ID. Une case sans preset porte deux tirets séparés par @. |
| `C@id@nom@délai@fondu@follow@vidéo` | Jusqu’à 8 cues. Nom UTF-8 de 80 octets au plus en hexadécimal majuscule, durées en millisecondes et repère MadMapper de 1 à 65 536. Un tiret indique un nom vide, un FOLLOW absent ou une vidéo absente. Un FOLLOW à zéro reste distinct d’un FOLLOW absent. |

Les sept positions de `F` suivent l’ordre de `programmer`. Elles donnent les
niveaux finaux sur 16 bits après fusion, maintiens, master et calibration,
avant la réduction éventuelle sur un octet DMX. Un gradateur virtuel pondère
les couleurs additives. Un attribut inexistant porte un tiret.

Le [lecteur Python](../ui/surface_data.py) vérifie le tag et les cinq
paramètres envoyés, l’ordre, les bornes et la cohérence des enregistrements.
Il renvoie un instantané immuable ou lève `ValueError`. Après un refus,
la feuille principale retire les valeurs et signale le refus.

## Travail effectué à chaque lecture

Le moteur ne fait avancer ni le timecode ni les FOLLOW. Il laisse en place
les départs lumière et vidéo en attente et ne touche ni à l’historique ni
aux curseurs des autres éditeurs. Les trois fenêtres sont indépendantes.

Le calcul se limite à sept ou huit attributs par appareil
affiché. Son coût dépend des votes concurrents. Le comptage du patch
parcourt au plus 512 appareils. Pour retrouver les rangs, une passe sur
la sélection peut être nécessaire. Le moteur cherche la première cue
depuis l’extrémité la plus proche de la liste, sans copier la feuille entière.

## Vérification privée

~~~sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo build --locked --offline -j1
cargo test --locked --offline -j1 --test surface_data -- --test-threads=1
cargo clippy --locked --offline -j1 --test surface_data --bin lanterne -- -D warnings
python3 tests/surface_data.py -v
~~~

Le banc Rust vérifie les événements en attente,
les mesures à temps imposé, la trame DMX et la pagination aux bornes. Le
banc Python vérifie aussi les messages invalides
et lance le moteur dans un dossier temporaire, sans sortie armée. Il utilise
le binaire de production s’il existe, sinon celui de développement.
