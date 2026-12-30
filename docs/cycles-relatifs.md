# Faire varier un attribut autour de sa base

Un cycle relatif produit un décalage signé à chaque trame. Par exemple, un mouvement de PAN entre −4 000 et +4 000 suit la position en cours. Une autre séquence peut faire évoluer le centre de ce mouvement. La correction utilise la [couche enregistrable ADJUST](relatif.md) et laisse en place la programmation absolue.

## Deux séquences indépendantes

Cet exemple part d’un spectacle vide. La première séquence fixe le centre du mouvement puis le déplace. La seconde ne contient que le cycle.

~~~text
PATCH 1 1 1 DIM=1+2,PAN=3+4
SELECT 1
SET PAN 32000
STORE 1:1 0
SET PAN 48000
STORE 1:2 2000
CLEAR
PATTERN 8 REL -4000:0:500:SINE 4000:0:500:SINE
SELECT 1
CYCLE PAN 8 0 0 FREE REL
STORE 2:1 0
CLEAR
GO 1:1
GO 2:1
TRACE 1 PAN
~~~

Tant que la première cue fixe la base à 32 000, le mouvement passe par 28 000 à son départ, 32 000 après 250 ms et 36 000 après 500 ms. Envoyer `GO 1:2` pour déplacer le centre jusqu’à 48 000 en deux secondes. La séquence 2 continue son cycle sans redémarrer.

Envoyer ensuite `STOP 2 1000`. Cette commande prélève le décalage de l’instant et le ramène en une seconde vers la correction qui reprendrait la main, ou zéro en son absence. La base reste vivante durant cette libération.

| Temps depuis le départ de la séquence 2 | Commande | Base PAN | Correction | PAN final |
| --- | --- | ---: | ---: | ---: |
| 0 ms | `GO 2:1` | 32 000 | −4 000 | 28 000 |
| 500 ms | `GO 1:2` | 32 000 | +4 000 | 36 000 |
| 1 000 ms | | 36 000 | −4 000 | 32 000 |
| 1 500 ms | `STOP 2 1000` | 40 000 | +4 000 | 44 000 |
| 2 000 ms | | 44 000 | +2 000 | 46 000 |
| 2 500 ms | | 48 000 | 0 | 48 000 |

## Définir un motif et l’appliquer

~~~text
PATTERN numéro REL décalage:maintien:fondu[:courbe] …
CYCLE attribut numéro phase écart horloge REL
~~~

Le mot `REL` est obligatoire aux deux emplacements. Les numéros de motif vont de 1 à 65 535 et sont communs aux deux types. Un numéro défini comme relatif reste relatif. Pour transformer une forme absolue en variation autour d’un centre, réserver un autre numéro et convertir les pas en décalages.

- Entre 2 et 64 pas, chacun de −65 535 à +65 535. Les durées sont des entiers en millisecondes. La somme du maintien et du fondu est positive pour chaque pas. Le tour complet est limité à 4 294 967 295 ms.
- Le maintien conserve la correction du pas. Le fondu la relie au pas suivant. Le dernier pas rejoint le premier. Un fondu nul provoque une coupure. Les [courbes des cycles](cycles-ui.md) sont `LIN` par défaut, `IN`, `OUT`, `EASE` et `SINE`. L’interpolation arrondit au code le plus proche et les demis s’éloignent de zéro.
- La phase de départ va de 0 à 359°. L’écart du moteur va de 0 à 65 535°. Il est réduit à un tour lors du calcul. La phase affectée vaut `(phase + rang × écart) modulo 360`. Les rangs suivent la [distribution de la grille](grille.md). Les appareils d’un même rang démarrent ensemble.
- La sélection doit être non vide et tous ses projecteurs doivent posséder l’attribut. Une incompatibilité laisse les valeurs et les horloges intactes.

Le motif est partagé. Changer ses pas ou sa durée actualise toutes ses utilisations, y compris les lectures en cours, à partir du temps déjà écoulé. **Même en aveugle, changer la définition globale peut modifier la sortie.** Seule l’affectation à la sélection par `CYCLE` reste propre au programmeur choisi.

## Choisir le temps de référence

| Horloge | Origine et comportement |
| --- | --- |
| `FREE` | En direct, la commande `CYCLE` démarre l’attribut. En lecture, l’origine est le départ de l’attribut après son délai, y compris pour une cible suivie au GO. Un nouveau GO de cette séquence démarre une nouvelle phase. L’horloge du cycle absolu est indépendante. |
| `TC` | La position du [timecode](timecode.md) détermine le point du cycle. Une recherche, une pause, une lecture arrière et le maintien sur perte de référence sont suivis. `TC STOP` ramène le temps à zéro. La phase initiale reste appliquée. |
| `SYNC1` à `SYNC16` | Les motifs relatifs et absolus partagent les horloges de groupe. `SPEED 3 150` fait avancer le groupe 3 à 150 %. La plage va de 0 à 1 600 %. Un réglage à zéro gèle la phase et la reprise conserve le temps accumulé au centième de milliseconde. |

Le délai et le fondu de cue restent indépendants de la période. Pendant le fondu, la cible est recalculée à chaque trame. Une cue dont le décalage passe par zéro conserve la priorité de sa couche. Les temps par attribut et par partie s’appliquent aussi aux cycles relatifs. `FOLLOW` attend la fin des transitions prescrites. À 40 Hz, des pas de moins de 25 ms peuvent passer entièrement entre deux images.

## Fusion et arrêt

Les couches absolue et relative choisissent chacune leur propriétaire. Les séquences ordinaires en concurrence sur la même correction utilisent le dernier GO à la priorité la plus haute. Un DIM en HTP peut donc choisir une autre séquence pour la base. Les modes SWAP, SUPER, Soft LTP, les faders et les masters suivent les [règles du mélangeur](conduite.md). Le gain de séquence réduit l’amplitude de la correction DIM en gardant son signe.

Le moteur additionne la correction à la base retenue et limite le résultat à 0…65 535. Chaque addition est limitée séparément. Ainsi 62 000 + 10 000 donne 65 535. La correction temporaire `REL DIM -55` donne ensuite 65 480, avant les masters et la calibration.

- Une correction ordinaire de séquence agit sur la base des séquences ou sur la valeur de repos. Un absolu du programmeur, une impulsion ou une entrée déléguée peuvent masquer cette combinaison.
- Une correction du programmeur direct remplace normalement la correction de séquence et s’applique après le choix de la base, y compris une entrée déléguée. Le mode SUPER garde ses règles de priorité.
- `ADJUST PAN OFF` retire le cycle relatif du programmeur. `ADJUST PAN 0` écrit une correction neutre qui masque une correction héritée. `RESET PAN` retire uniquement l’absolu. `CLEAR` vide les deux couches du programmeur actif.
- `STOP séquence` libère immédiatement la lecture. Avec une durée, seul le décalage sortant est figé. La correction qui revient au premier plan continue à évoluer. `STOP ALL` ne vide pas le programmeur.
- `FLASH` et `SOLO` exigent un DIM absolu dans la cue et appliquent sa propre correction DIM. Pour `FREE`, la phase part avec l’impulsion.

## Lire et confirmer depuis le pupitre

`STEPS 8` renvoie la définition avec le marqueur `REL` avant le premier pas si le motif est relatif. `PATTERNVIEW 8 12` interroge le même motif avec le tag 12, la taille de la sélection, les seize vitesses et la révision. Le marqueur suit alors les vitesses. Le champ est absent pour les anciens motifs absolus et les numéros libres.

~~~text
OK STEPS 8 REL -4000:0:500:SINE 4000:0:500:SINE
OK PATTERNVIEW #12 id=8 exists=1 selection=1 speeds=100,100,100,100,100,100,100,100,100,100,100,100,100,100,100,100 REL -4000:0:500:SINE 4000:0:500:SINE revision=4
~~~

Pour créer et appliquer un motif en une seule édition après avoir lu la révision 3, avec l’attribut PAN disponible sur toute la sélection, envoyer par exemple cette ligne.

~~~text
PATTERNEDIT 3 BATCH PATTERN 8 REL -4000:0:500:SINE 4000:0:500:SINE ; CYCLE PAN 8 0 0 TC REL
~~~

Une réponse `OK BATCH … revision=4` confirme les deux opérations. En cas de `ERR PATTERNEDIT …`, relire avant de soumettre une autre édition. La commande vérifie la révision et l’identité du motif. Si la seconde instruction échoue, la première reste sans effet. Pour ne changer que les pas, utiliser `PATTERNEDIT révision PATTERN numéro REL …`. La limite du corps d’édition est de 4 096 octets.

`PROGRAMMER` et `DETAILS séquence:cue` gardent leurs cinq colonnes et leurs pages de 128 lignes. Un cycle relatif s’écrit `CYCLEnuméro:phase:horloge` dans la quatrième colonne. La phase est l’angle affecté au projecteur après distribution. Elle reste fixe tandis que le temps avance. Par exemple, `1@PAN@32000@CYCLE8:0:TC@-` désigne un PAN de base à 32 000, modulé par le motif 8. Le champ absolu des cycles historiques reste `CYCLEnuméro`. Comme toute valeur dynamique, un cycle ne peut pas être capturé comme niveau fixe par `REFPLAN` avec `TAKE`.

`TRACE 1 PAN` donne la valeur finale et les deux propriétaires avec `owner` et `adjust_owner`. `adjust` donne la correction courante avant la limitation de la somme. `adjust_release` signale une libération. `trim` indique la correction temporaire `REL`. Le champ `base` décrit le mélange absolu des séquences avant les éventuelles surcharges du programmeur ou d’une entrée. `MIXVIEW 1 PAN 0 19` permet aussi d’examiner les candidats de chaque séquence.

## Mémorisation et reprise

`STORE` accepte une cue entièrement relative. `UPDATE` traite les deux couches indépendamment. `ONLY` conserve le contenu suivi de la cue suivante. `BLOCK` et `COPYCUE … BLOCK` conservent la référence au motif et la phase affectée. Modifier une cue en cours change son prochain lancement. Modifier la définition du motif lié agit immédiatement sur la lecture en cours.

Les journaux historiques v1 et v2 gardent leur sens. Aucune conversion n’est nécessaire. Une ancienne version qui ne connaît pas les nouvelles commandes ne peut pas relire un spectacle qui les contient. Un lot confirmé forme une seule étape d’annulation. Le fichier conserve les pas, la phase affectée, l’horloge et la vitesse des groupes. Les origines de temps réelles et les lectures en cours restent locales.

Lors d’une reprise à chaud, les horloges partagées conservent la position accumulée. Les cycles directs `FREE` inchangés conservent leur origine indépendamment sur chaque couche. Une affectation restaurée différente repart à la reprise. Une lecture dont le motif lié disparaît ou devient incompatible lors d’une annulation est abandonnée. Le rétablissement ne déclenche aucun GO automatique. Un chargement à froid redémarre les horloges locales à la reprise du rendu.

## Vérifications internes

~~~sh
cargo test --offline --locked --lib pattern::tests
cargo test --release --offline --locked --test relative_cycles --test cycles --test pattern --test relative --test priority
~~~

Les essais de cycles relatifs lisent des trames simulées de 16 bits et les réponses de diagnostic à des instants imposés. Ils couvrent notamment les cinq courbes, les extrêmes temporels, les changements de propriétaire, les entrées synthétiques, le relâchement, la pagination, le rejet des lots incohérents et la relecture des journaux. Il s’agit de contrôles du moteur sans sortie physique.
