# Passer la main pendant un fondu de STOP

Un STOP progressif rend la main au mélange inférieur, recalculé à chaque image. Le niveau absolu et la correction signée peuvent revenir à deux séquences différentes. Pour identifier les deux propriétaires, lire `TRACE 1 DIM` puis `MIXVIEW 1 DIM 0 17`. Un changement de propriétaire au GO peut conserver exactement le même niveau.

## Quatre décisions de conduite

- **Arrêter une lecture masquée.** Il existe une restitution par attribut et par couche. Si la séquence 7 rend la main en SUPER, arrêter la 3 masquée en dessous ne remplace pas le fondu de la 7. La 3 cesse de participer à la destination. Si la lecture suivante a la même valeur, cette intervention laisse la sortie inchangée. Si la destination change, son poids dans le fondu s’applique immédiatement.
- **Lancer une lecture de rang inférieur.** Elle rejoint la destination du fondu en cours. Partir de la valeur déjà mélangée compterait deux fois le même fondu. En LTP et SUPER, un GO qui remporte le vote prend la main dès son entrée effective, y compris à égalité de classe et de rang. La classe SUPER reste supérieure au LTP, même avec les rangs 0 contre 255.
- **Lancer un absolu SUPER pendant le retour d’une correction SUPER indépendante.** La nouvelle base masque la correction ordinaire. Elle reprend la part de cette correction qui était déjà visible. La correction SUPER sortante garde son échéance et son propriétaire. Si les deux couches SUPER proviennent de la même séquence arrêtée ensemble, leur restitution commune reste un seul fondu entre niveaux corrigés.
- **Changer de mode après le STOP.** La restitution conserve la classe qu’elle avait à l’arrêt. Au nouveau GO de cette même séquence, les contributions encore présentes dans la cible conservent leur niveau de départ pendant leur délai, même en passant de LTP à SUPER ou inversement. Les nouveaux votes suivent immédiatement les [priorités](priorites.md) du mode choisi. Une autre lecture peut donc devenir propriétaire. À l’échéance exacte du STOP, les anciennes contributions ont expiré.

Les délais et les fondus du GO suivent l’horloge de la nouvelle lecture. Le STOP suit le temps écoulé au moteur. Une lecture inférieure, son fader ou son master de groupe peuvent continuer à évoluer. Les règles des [pistes Soft LTP](conduite-transition.md) s’appliquent aux contributions pondérées. Un changement de rang, un fader nul ou un niveau devenu inaccessible après saturation peut modifier la sortie.

### Cas où le niveau précédent devient inaccessible

Une correction de +12 000 écartée par l’absolu SUPER redevient active au passage en LTP. Si la sortie précédente était de 6 800, il faudrait une base de −5 200 pour conserver cette sortie. La plus petite base disponible est zéro. Avec la correction, le départ se fait donc à 12 000. À l’inverse, avec une correction de −18 000, la somme ne peut dépasser 47 535. Les niveaux sont calculés avant le grand master et la calibration. La [fiche de lecture](lecture-parties.md) signale la limite rencontrée au GO.

## Voir une prise de main au milieu du retour

Sur un spectacle vide, sans sortie armée, préparer une base à 20 000, une correction ordinaire de +10 000, puis une correction SUPER de −6 000.

~~~text
PATCH 1 7 509 DIM=4+1,PAN=3+2
SELECT 1
SET DIM 20000
STORE 1 0
SET DIM 41000
STORE 7:1 800
RESET DIM
ADJUST DIM 10000
STORE 2:1 0
ADJUST DIM -6000
STORE 8:1 0
CLEAR
MODE 1 LTP
MODE 2 LTP
MODE 7 SUPER
MODE 8 SUPER
GO 1
GO 2:1
GO 8:1
STOP 8 1000
~~~

À 500 ms du STOP, lancer `GO 7:1`. Le tableau donne les observations à temps imposé. Sur une console, quelques millisecondes entre les frappes modifient les valeurs.

| Date après le STOP | Lecture | Base | Correction | Niveau |
|---:|---|---:|---:|---:|
| 0 ms | 1 et retrait de 8 | 20 000 | −6 000 | 14 000 |
| 500 ms juste avant le GO | 1 et retrait de 8 vers 2 | 20 000 | +2 000 | 22 000 |
| 500 ms au GO | 7 et retrait de 8 vers zéro | 25 000 | −3 000 | 22 000 |
| 900 ms | 7 et retrait de 8 vers zéro | 33 000 | −600 | 32 400 |
| 1 000 ms | 7 seule | 35 000 | 0 | 35 000 |
| 1 300 ms | 7 seule | 41 000 | 0 | 41 000 |

À 22 000, le canal 509 vaut 240 et le canal 512 vaut 85. La correction change de destination à la prise de main. Son ancien propriétaire 8 reste indiqué par `adjust_owner` jusqu’à 999 ms inclus. Dans les cas saturés, une différence entre deux valeurs déjà bornées ne restitue pas l’excédent perdu. Le moteur conserve la base réelle quand elle permet le raccord. Sinon il cherche le code de base le plus proche donnant la sortie attendue, avant trim REL, maintien, grand master et calibration. Une addition et une interpolation saturées sont monotones. Le calcul au GO utilise un déplacement direct puis au plus 16 divisions de l’intervalle si nécessaire. Il ne parcourt pas les 65 536 codes à chaque image.

`TRACE` décrit les votes et le résultat. Pendant un retour commun SUPER, `base` peut déjà inclure la correction de départ. En cas de saturation ou d’arrondis séparés, additionner systématiquement `base` et `adjust` ne suffit pas pour reconstituer `value`.

## Contrôles à temps imposé

Les écarts initiaux ont été reproduits sur les scènes du banc. Les temps sont comptés depuis le premier STOP de chaque scène.

| Intervention | Instant | Ancienne valeur DIM | Valeur attendue et obtenue |
|---|---:|---:|---:|
| Arrêter la base masquée pendant la restitution SUPER | 200 ms | 15 000 | 39 000 |
| Arrêter la correction masquée pendant la restitution SUPER | 200 ms | 31 000 | 38 200 |
| GO de base de rang 90 sous un retour de rang 110 | 500 ms | 43 500 | 36 000 |
| GO absolu seul pendant le retour signé de la 8 | 500 ms | 17 000 | 22 000 |
| MODE puis GO de base avec délai de 200 ms | 500 ms | 15 000 | 26 000 |
| MODE puis GO signé avec ce délai | 500 ms | 33 000 | 36 500 |

Le banc calcule les arrondis séparément du moteur. Il compare les 512 octets de l’univers 7, les deux propriétaires et les indicateurs de restitution. Le gradateur occupe 512 et 509, le panoramique 511 et 510. Les essais suivent les fondus à la milliseconde, déplacent le fader et le master, croisent 54 doubles interruptions et examinent les 65 536 bases possibles à 42 points de raccord. Ils couvrent aussi un changement de mode annulé puis rétabli, un GO refusé, un nouveau rang concurrent et un STOP arrivé à échéance.

~~~sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --locked --offline -j1 --test passage_main -- --test-threads=1
cargo test --locked --offline -j1 --test priority --test merge_oracle --test multi --test relative --test fusion_reprise --test conduite_transition --test solo_mix -- --test-threads=1
cargo test --locked --offline -j1 --lib engine::releases:: -- --test-threads=1
cargo clippy --locked --offline -j1 --test passage_main -- -D warnings
~~~

Les onze premiers essais et les 57 contrôles associés ont réussi sur données synthétiques. Le douzième essai compare les sorties de 2 160 reprises. Dans 2 153 cas l’écart ne dépasse pas un code sur 65 535. Dans les sept autres, le moteur atteint la borne imposée par la correction indépendante. Ces vérifications portent sur le calcul des niveaux et leurs propriétaires. Elles ne mesurent ni l’ordonnancement du rendu, ni le délai de remise à un appareil.
