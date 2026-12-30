# Reprendre une base SUPER avec une nouvelle correction retardée

Le GO de la séquence 7 reprend sa base en cours de restitution. Pendant le
délai de chaque partie, sa première correction signée attend son entrée.
Une correction SUPER indépendante de la séquence 8 peut donc encore être
propriétaire. Pour suivre ce passage, comparer `TRACE 1 DIM` et `TRACE 1 PAN`,
en particulier `owner`, `adjust_owner` et `adjust_release`.

## Reproduction du creux

Sur une horloge simulée, la couche ordinaire donne 20 000 + 10 000 en DIM.
La 7 fournit la base SUPER de 40 000 et la 8 la correction SUPER de −6 000.
Arrêter les deux en 1 000 ms. Après 500 ms, lancer `GO 7:2` avec une première
correction retardée de 100 ms. Le PAN attend 250 ms dans une autre partie.

Au GO, le moteur calculait une base de 30 000 en anticipant le vote de la
nouvelle correction. L’ancienne correction continuait son retrait vers zéro,
car la nouvelle base SUPER masquait déjà la correction ordinaire. La sortie
chutait de **29 500 à 27 000**. La base reprend désormais les 2 500 codes encore
visibles de la correction ordinaire. Le gradateur reste à **32 500 − 3 000
= 29 500**. Le calcul se fait au GO, avec le même raccord borné que pour une
[reprise absolue seule](passage-main.md).

- À rang égal, la 7 gagne le vote signé à la fin du délai de chaque partie.
  Elle part du reliquat capturé au GO. Si la 8 a changé entre-temps, la prise
  de main peut donc changer la sortie. Dans le premier essai, DIM passe de
  30 094 à 599 ms à 29 500 à 600 ms.
- Si la 8 est de rang supérieur, sa restitution garde son échéance à 1 000 ms.
  La nouvelle correction de la 7 agit sur la destination de ce retour sans
  reprendre une seconde fois la correction ordinaire masquée.
- Une correction explicite de zéro garde un propriétaire. Avec les cibles
  inchangées, DIM reste à 32 500 et PAN à 28 000 dans les deux cas de rang.
  Le contrôle porte sur chaque milliseconde de 500 à 1 401 ms inclus.

## Vérifications

Les trois essais vérifient les 512 octets de
l’univers 1. Le deuxième confronte un fond HTP puis LTP à un fader Soft LTP
et change ensemble le fader et le master de la 7 au GO. Une pause entre
550 et 650 ms suivie d’une reprise à 200 % décale les parties. Le retour de
la 8 continue au temps moteur. Les niveaux et propriétaires sont contrôlés
chaque milliseconde de 500 à 1 300 ms inclus.

~~~sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0
cargo test --offline --locked -j1 --test retour_parties --test passage_main --test priority --test merge_oracle --test multi --test relative --test fusion_reprise --test conduite_transition --test solo_mix --test parts --test cycles --test relative_cycles -- --test-threads=1
cargo test --offline --locked -j1 --lib engine::releases::
cargo fmt --check
cargo clippy --offline --locked -j1 --test retour_parties -- -D warnings
~~~

Les 100 tests d’intégration et les deux tests unitaires ont réussi. Les
essais utilisent les commandes publiques et des trames calculées en mémoire.
Ils ne mesurent ni la périodicité physique de la sortie ni le délai d’un
projecteur. Les [règles de redépart](conduite-transition.md), les ordres de
priorité et les horloges des séquences restent inchangés.
