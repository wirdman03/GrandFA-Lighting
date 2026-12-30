# Reprendre la main après la vidéo

Si une baisse se produit au GO, lire `TRACE 1 DIM` puis `MIXVIEW 1 DIM 0 31`. Vérifier séparément la base, la correction signée et le propriétaire final. `ROUTES 0 4` donne le dernier paquet et son âge. Une entrée peut être propriétaire à poids nul au premier instant de sa montée. Une entrée en retour reste propriétaire jusqu’à la dernière milliseconde du fondu, sauf si une couche supérieure la masque.

## Même cible, aucun creux au GO

Dans un spectacle vierge et sans sortie physique, saisir les lignes suivantes.

```text
PATCH 1 1 509 DIM=4+1
SELECT 1
SET DIM 30000
ADJUST DIM 1000
STORE 43:1 0
SET DIM 60000
ADJUST DIM 2000
STORE 2:1 600
CLEAR
MODE 43 LTP
MODE 2 LTP
SOFT 2 ON
PLAYGROUP 2 2
PLAYMASTER 2 32768
FADER 2 65535
GO 43:1
GO 2:1
TRACE 1 DIM
```

Les deux lectures donnent 30 000 + 1 000. Pendant les 600 ms, le niveau reste à **31 000**, soit 121 à l’adresse 512 et 24 à l’adresse 509. Avant correction, le GO de la seconde lecture donnait 15 000 + 500, puis remontait vers la bonne valeur. Un master de lecture à mi-course atténuait une seconde fois l’origine déjà pondérée.

Pour le premier fondu DIM d’une piste Soft LTP qui reprend une autre lecture, chaque couche part désormais du résultat de son vote précédent. Le master de la nouvelle lecture pondère sa cible. Le moteur interpole vers cette cible puis utilise le fader comme poids de la contribution parmi les lectures de même rang. Un master nul fait donc viser zéro. Un fader Soft nul retire la contribution du vote. L’absence de prédécesseur, le traitement des pistes déjà lancées et les règles de [priorité](priorites.md) conservent leurs calculs.

## Deux lectures, deux touches et une perte ArtDmx

La conduite de test simule la source Art-Net 17 sur les adresses 511 et 512 de l’univers 9. Avec les deux lectures HTP de rang 100, la 43 propose la base gagnante de 34 232 et la 2 fournit la correction de +1 851. Passer la 2 en Soft LTP laisse la base à 34 232 et porte la correction à −231. Passer aussi la 43 en LTP donne une base de 25 801. Monter le rang de la 2 à 160 écarte la 43 et donne 5 155 + 1 851.

Le tableau suit ensuite le retour au rang 100 et les deux lectures LTP, dont la 2 en Soft. Les colonnes indiquent les niveaux de sortie après le trim de +137, les gains et la calibration. Le propriétaire de l’ID 1 porte aussi le suffixe `+REL`.

| État | Propriétaire ID 1 | ID 1 | ID 2 | ID 3 |
|---|---|---:|---:|---:|
| Lectures seules | SEQ:2 | 5 676 | 12 904 | 20 790 |
| Premier paquet à 43 003 | VIDEO:ARTNET:17 | 42 716 | 12 904 | 20 790 |
| Après perte, FLASH 1:2 et SOLO 1:6 | EXEC:2 | 44 708 | 26 378 | 48 965 |
| Reprise à 19 011, montée 239 ms, instant initial | VIDEO:ARTNET:17 | 44 708 | 26 378 | 48 965 |
| Âge 239 à 350 ms | VIDEO:ARTNET:17 | 3 911 | 26 378 | 48 965 |
| Âge 899 ms | VIDEO:ARTNET:17 | 44 694 | 26 378 | 48 965 |
| Âge 900 ms | EXEC:2 | 44 708 | 26 378 | 48 965 |
| FLASH relâché, SOLO maintenu | EXEC:6 | 16 | 69 | 48 965 |
| Nouvelle reprise à 19 011, montée 701 ms, âge 350 ms | VIDEO:ARTNET:17 | 1 351 | 69 | 48 965 |
| Âge 899 ms | VIDEO:ARTNET:17 | 18 | 69 | 48 965 |
| Âge 900 ms | EXEC:6 | 16 | 69 | 48 965 |

Le [SOLO](solo-mix.md) ramène la base des deux voisins à zéro. Les résidus 16 et 69 viennent du trim positif appliqué ensuite. Le troisième appareil bénéficie de l’exemption du grand master et reste inhibé par le groupe 5.

Pour ces paquets isolés, le maintien dure 350 ms et le retour 550 ms. À la perte, la progression de la montée se fige. Avec une montée de 701 ms, la vidéo pèse donc au maximum 350/701. Pendant le retour, cette fraction est multipliée par la part restante des 550 ms, sans arrondir un niveau intermédiaire. La couche inférieure continue d’évoluer. À 900 ms, la route est perdue et un nouveau paquet seul ne suffit plus. [Vérifier le reçu et réarmer explicitement](repli-video.md).

## Rejouer les contrôles

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked -j1 --test fusion_reprise --test solo_mix --test merge_oracle --test video_rise --test priority --test relative -- --test-threads=1
python3 -B tests/fusion_reprise.py --debug
```

Le banc Rust contrôle 20 475 images entières et 53 487 lignes TRACE à temps imposé. Il couvre les délais, les deux polarités, les extrêmes des masters et des faders, des propriétaires distincts, une seconde prise en plein retour, les touches, SUPER, le programmeur et les limites de la montée. Le banc du processus utilise l’exécutable de test ou, sans `--debug`, une version optimisée déjà reconstruite. Il calcule les fractions indépendamment et compare les 512 octets des trames datées par le moteur. Les échanges `MM FRAME` sont limités à deux ports éphémères de 127.0.0.1. Aucun MadMapper externe, câble ou appareil n’est testé.
Le [raccord pendant le retour vidéo](fusion-croisee.md) explique le cas où la correction ou la base quitte la classe SUPER pendant le retrait d’une ou plusieurs entrées.
