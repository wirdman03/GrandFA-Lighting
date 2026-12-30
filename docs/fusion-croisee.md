# Reprendre une correction SUPER quand la vidéo rend la main

Une correction de séquence SUPER s’ajoute après le mélange vidéo. Si sa
séquence est arrêtée en fondu et repart en LTP pendant ce retrait, la nouvelle
correction agit avant les entrées. Au GO, le [raccord de la correction](relance-croisee.md)
vise le même niveau avant REL, PARK, grand master et calibration.
Le calcul doit tenir compte du poids que les entrées laissent à la lecture,
même sans fondu de STOP de la base. Si le code est inaccessible, la destination
est bornée à l’intervalle disponible. Les entrées continuent leur montée
ou leur retour pendant le délai puis le fondu de la cue.

## Exemple chiffré

La séquence 1 tient le gradateur à 20 000. La 3 ajoute 2 000 et la 8 en
SUPER ajoute −6 000 à la place de la 3. Une valeur Art-Net à 40 000 arrive
à 0 ms, se maintient 100 ms puis rend la main en 1 000 ms. À 100 ms,
arrêter la 8 sur 1 000 ms. À 600 ms, la vidéo et le retour de la 8 sont
tous deux à mi-course.

- Pendant le retrait, le point de départ de la 8 vaut 30 000 − 6 000 et
  la cible courante vaut (22 000 + 40 000) / 2. La sortie vaut 27 500.
- Pour repartir en LTP à cet instant, la 8 doit ramener la base à 15 000
  avant l’entrée, soit une correction de −5 000.
- Un maintien PARK peut masquer le raccord sans devenir l’origine du GO.
  Son retrait laisse voir la valeur calculée à cet instant.

Le même raccord vaut pour une base SUPER qui repart en LTP tandis que
l’entrée rend la main. Une base à 42 000 en retrait vers 31 000 vaut
36 500 à mi-course. Une fois redevenue ordinaire, elle doit atteindre
31 000 avant la correction de +2 000 et le mélange à mi-poids avec
40 000. Pour une paire de la même séquence ou deux retraits séparés,
la base et la correction conservent leurs votes et leurs délais distincts.

## Cas où la correction impose la limite

À 600 ms, les codes avant correction couvrent l’intervalle de 0 à 65 535.
Après l’entrée à mi-poids, le minimum ressort à 20 000 sans correction
et à 21 000 avec la correction indépendante de +2 000. Si la 7 part
de 10 000, le niveau à retrouver vaut 20 500. Il serait accessible sans
cette correction. La [fiche de lecture](lecture-parties.md) doit indiquer
`limit=20500:21000`. Avec un départ à 8 000, le niveau à retrouver vaut
19 500. L’entrée seule interdirait déjà ce raccord. Dans ce cas, la fiche
ne doit pas l’attribuer à la correction indépendante.

## Contrôles à temps imposé

Le banc de fusion croisée calcule les niveaux
avec ses propres arrondis et vérifie les 512 octets de l’univers 7,
les propriétaires et les indicateurs de retrait de `TRACE`. La valeur de
contrôle AB CD occupe les canaux 31 et 32. Le gradateur utilise 512 et 509.

- Au passage de la 8 en LTP, utiliser un trim REL de +500 et un PARK
  à 50 000. Sous le PARK, le niveau vaut 28 000 au GO. Libérer le PARK
  à 650 ms, déplacer le fader à 750 ms puis changer les priorités des 2 et 3.
  Le banc suit chaque milliseconde de 550 à 1 101 ms inclus.
- Reprendre les quatre situations du tableau, une base sous correction
  SUPER encore active et une correction pendant le retrait de la base.
  Chaque scène passe en LTP puis dans un essai distinct en Soft LTP avec
  fader à 49 152.
- Ajouter une deuxième entrée Art-Net à 26 000 de rang 90 devant la
  première de rang 80. Les entrées rendent la main sur 800 et 1 000 ms.
  Pour les six situations à neuf dates, le banc parcourt les 65 536 codes
  possibles et retient le plus petit écart à la valeur avant GO. Il compare
  ce résultat aux trois modes LTP, HTP et SWAP, soit 162 redéparts.
  Cette recherche exhaustive reste dans le banc. Le moteur utilise la
  [recherche bornée](passage-main.md) au GO.

~~~sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --locked --offline -j1 --test mix_crossings --test relance_croisee --test passage_main --test playing_track -- --test-threads=1
cargo clippy --locked --offline -j1 --test mix_crossings -- -D warnings
~~~
