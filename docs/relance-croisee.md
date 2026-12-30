# Reprendre une correction pendant le retour d’une base SUPER

Un redépart de la séquence 8 en LTP pendant le STOP de la 7 pouvait déplacer
de 2 400 codes le gradateur et le panoramique dès le GO, avant leurs délais.
Le banc Rust vérifie le changement de classe
de la **correction signée**. Le [cas inverse](retour-parties.md) porte sur
le retour de la base avec une nouvelle correction retardée.

## Reproduction à 600 ms

Le projecteur 1 de l’univers 7 reçoit la base LTP de la 1 et les corrections
LTP de la 3. Les séquences SUPER 7 et 8 fournissent respectivement une base
et une correction, puis démarrent ensemble leurs retraits de 1 000 et 1 200 ms.
La première cue de la 8 avait un FOLLOW à 150 ms. Le STOP doit l’annuler.
À 600 ms, exécuter `MODE 8 LTP` puis `GO 8:2`.

| Attribut | Base 1 | Correction 3 | Base 7 | Correction 8 | Avant GO | Ancien GO | GO corrigé |
|---|---:|---:|---:|---:|---:|---:|---:|
| DIM | 20 000 | −10 000 | 40 000 | −6 000 | 22 000 | 24 400 | 22 000 |
| PAN | 40 000 | +10 000 | 20 000 | +6 000 | 38 000 | 35 600 | 38 000 |

Sur DIM, la base seule vaut 28 000. L’écart visible de −6 000 devenait
directement la correction LTP. Or la correction ordinaire agit sur la
destination du retrait de la 7. Seuls 60 % de cet écart apparaissaient,
soit −3 600. Il faut ici −10 000 pour retrouver 22 000. Le PAN suit le
même calcul avec le signe opposé. `TRACE 1 DIM` et `TRACE 1 PAN` indiquent
encore la 7 en retrait et la 8 propriétaire de la correction, désormais
sans retrait. Le même raccord est vérifié en Soft LTP à 32 768 sur ce fond.

Le moteur cherche au GO la destination qui restitue le niveau précédent.
Le mélange inférieur et le temps déjà joué par la 7 déterminent l’intervalle
accessible. En début de retrait, même une destination à zéro ou à 65 535
peut laisser un écart. Le raccord se borne alors au niveau accessible le
plus proche. À la première milliseconde d’un STOP, si le temps écoulé vaut
zéro, la destination n’a encore aucun poids. La recherche reprend le calcul
borné du [passage de main](passage-main.md), sans recherche par image ni
redémarrage du fondu. Les règles du vote et les horloges restent inchangées.

## Conduite et preuve

- La 3 se met en pause à 100 ms. Elle reprend au même instant que le GO de
  la 8 à 600 ms. Les deux cues suivantes de la 8 ont un délai de 50 ms sur
  DIM et de 100 ms sur PAN en partie 2. Les fondus durent 100 ms.
- La 3 passe en cue 2 par FOLLOW à 750 ou 900 ms, avec un rang de 90, 100
  ou 110 au moment du départ. La 8 passe en cue 3 par FOLLOW à 900 ms.
  À rang 100, la 3 lancée à 750 ms garde la main jusqu’à 899 ms. À date
  égale, le moteur lance la 3 puis la 8. La 8 gagne alors le dernier vote
  à égalité. Un deuxième appel du pilote à la même date ne lance rien.
- Les six parcours comparent les deux propriétaires, les indicateurs de
  retrait et les 512 octets de chaque image de 0 à 1 201 ms inclus, soit
  7 212 images. Les octets 31 et 32 restent à AB CD. DIM occupe 512 et 509,
  PAN 510 et 511. Tous les autres octets restent nuls.
- Trente reprises supplémentaires en LTP, HTP et SWAP couvrent les bornes
  du raccord de la correction pour dix dates de 0 à 1 000 ms.

Depuis la racine de la copie de test, lancer les commandes suivantes.

~~~sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=1
cargo fmt --check
cargo clippy --offline --locked -j1 --test relance_croisee -- -D warnings
cargo test --offline --locked -j1 --test relance_croisee --test passage_main --test retour_parties --test conduite_transition --test priority --test merge_oracle --test relative --test parts --test multi --test fusion_reprise --test solo_mix --test sequence_hold --test sequence_rate -- --test-threads=1
~~~
