# Contrôle indépendant des priorités et des exécuteurs

L’essai `tests/merge_oracle.rs` vérifie les règles de [priorité](priorites.md), de [fusion des séquences](conduite.md), de [correction relative](relatif.md) et des [exécuteurs](wing.md). Il travaille sur des spectacles originaux en mémoire, avec un temps imposé en millisecondes. On peut le lancer sans interface, matériel, réseau ou bibliothèque tierce.

```sh
cargo test -j2 --offline --locked --test merge_oracle
cargo test -j2 --offline --locked --test priority --test multi --test relative --test wing --test pulse_presets
```

## Calcul attendu

Les commandes publiques créent les scènes et `Engine::frames` fournit les octets à vérifier. Les valeurs de référence viennent de tables de décision écrites pour ces scènes et d’un calcul entier séparé. L’oracle ne consulte aucun vote interne. Il vérifie en plus le propriétaire annoncé par `TRACE` lorsqu’une égalité de niveaux pourrait masquer un mauvais départage.

Sur l’univers 19, la première machine a ses deux octets fins avant les deux octets forts, aux adresses 509 à 512. La seconde occupe 505 et 506. Les 506 autres adresses doivent être nulles. Quatre familles vérifient ainsi 3 674 images complètes.

| Famille | Images | Décision vérifiée |
|---|---:|---|
| HTP, LTP, SWAP, SUPER | 288 | Douze situations de rang et de classe, quatre jeux de faders et masters, six ordres de GO à la même milliseconde. Les séquences 401, 3 et 75 ne suivent pas l’ordre numérique. |
| Trois lecteurs Soft | 2 250 | Trois répartitions de rang, six ordres de départ, cinq positions de fader par lecteur, y compris zéro, 1, 65 534 et le plein. DIM et PAN absolus et signés, repos, master de lecture et grand master. |
| Impulsions simultanées | 1 120 | Huit combinaisons de trois touches sur deux pages, cinq états du programmeur, quatre choix de lecture supérieure et sept instants avant ou au retrait des contacts. Contrôle du SOLO hors cible et de la saisie en aveugle. |
| Reprise des faders | 16 | Deux commandes pour une séquence Soft, franchissement du niveau courant, reprise pendant un FLASH, changement de page et rechargement du journal. |

Le calcul Soft part du repos et ne retient que le rang participant le plus élevé. À chaque passage de main, il calcule la fraction de la différence avec la cible sur 65 535, en arrondissant par comparaison du double du reste de division au dénominateur. Les couches signées gardent leur signe jusqu’à l’addition. Pour les impulsions, les tableaux indiquent directement les valeurs attendues avant correction de sortie et grand master.

## Régression de continuité entre lectures SUPER

Ce scénario minimal permet de lire le niveau absolu sur les adresses 1 et 2 de l’univers 1. Les deux GO prennent le même instant initial.

```text
PATCH 1 1 1 DIM16
SELECT 1
SET DIM 20000
ADJUST DIM 10000
STORE 1 0
SET DIM 45000
ADJUST DIM -5000
STORE 2:1 1000
CLEAR
MODE 1 SUPER
MODE 2 SUPER
GO 1
GO 2:1
```

La première paire fournit 30 000 et la seconde 40 000. Après une seconde, `STOP 2 1000` doit rendre la main à la première. L’instant initial du retour doit conserver la dernière valeur de la seconde lecture.

| Temps écoulé | Départ de la seconde | Retour à la première |
|---|---:|---:|
| 0 ms | 30 000 | 40 000 |
| 250 ms | 32 500 | 37 500 |
| 500 ms | 35 000 | 35 000 |
| 750 ms | 37 500 | 32 500 |
| 1 000 ms | 40 000 | 30 000 |

Trois autres contrôles complètent ce couple. Ils vérifient un absolu SUPER arrivant sur une correction SUPER indépendante, le retour à zéro d’un preset signé après saturation aux deux extrêmes, puis la modification de la valeur inférieure en cours de fondu avant REL et le grand master. Une addition saturée perd l’information du dépassement. Pour retrouver la base il faut en conserver la valeur avant cette addition.

Les essais couvrent les scènes décrites. Ils ne qualifient ni les temps de réveil, ni les gestes physiques, ni les couches opérateur supplémentaires telles que PARK ou HIGHLIGHT.

Sur la copie initiale, la deuxième paire sautait à 40 000 dès le départ et le retour partait à 50 000. Les cinq contrôles de continuité échouaient. La correction sépare le niveau avant correction SUPER, la correction et les autres valeurs qui disparaissent à la prise de main. Au retrait simultané, le moteur relit la destination complète, correction comprise, avant de faire le fondu. Deux cas complémentaires de `tests/priority.rs` vérifient une correction seule devant le programmeur et le redémarrage au milieu du retrait avec un maintien temporaire. Le maintien ne devient jamais l’origine du fondu.

## Seuils de prise et de retrait

La seconde série calcule séparément les valeurs des deux candidats, leur priorité et les arrondis. Elle confronte les 512 octets de chaque trame au résultat du moteur. Les valeurs sur deux octets occupent les adresses 509 et 512 pour le gradateur, 510 et 511 pour le panoramique. À niveau égal, la trame peut rester identique malgré une mauvaise attribution. Le test vérifie donc aussi l’origine dans `TRACE`, les deux couches en lecture et les références aux presets.

| Scénario | Configurations | Trames |
|---|---:|---:|
| HTP et LTP, départs simultanés dans les deux ordres, cinq couples de priorités et disparition de chaque propriétaire | 720 | 9 360 |
| Deux lectures Soft LTP en concurrence avec une base HTP ou LTP à zéro ou au maximum | 144 | 1 584 |
| Nouvelle prise à 7, 8 ou 9 ms lors d’un retrait qui expire à 8 ms | 24 | 504 |
| Chacun des six poids de départ vers chacun des six poids d’arrivée, avec deux modes de base | 72 | 936 |
| **Ensemble** | **960** | **12 384** |

Les six poids sont 0, 1, 32 767, 32 768, 65 534 et 65 535. La vérification inclut les 24 768 réponses `TRACE`, les 24 768 lectures de couches et les 96 réponses `REFS`. À l’échéance exacte d’un retrait, une lecture encore en délai ne vote pas. Après une modification groupée des presets, un nouveau départ puis une annulation, les liens de chaque lecture sont vérifiés séparément.

```sh
cargo test --offline --locked --test merge_thresholds -- --test-threads=1
```

Les horloges sont simulées. Ces tests appliquent les règles documentées de Lanterne. Ils ne mesurent pas le comportement d’une console de référence.
