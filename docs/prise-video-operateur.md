# Prendre la main pendant le retour d’une entrée vidéo

Avec [Prog Time](temps-prog.md) actif, une saisie de niveau reprend le
niveau en cours à l’instant du geste. Même si deux sources changent et
qu’une correction SUPER se retire, la première image de la nouvelle
rampe doit conserver **exactement les deux octets**. La provenance peut
changer dès cette première image.

Dans [le détail du mélange](melange-entrees.md), compare la sortie du bus
à la valeur DMX finale. Pendant un `SET`, les sources continuent d’évoluer
et de vieillir. Elles perdent l’indicateur de propriété. La correction
signée SUPER de cet essai reste appliquée au-dessus du programmeur. Sa
valeur dans `TRACE` décrit la piste signée. L’ajouter au niveau du bus ne
suffit pas pour reconstituer la sortie.

Le retrait progressif de SUPER par `STOP 8 30` et la première terminaison
sACN commencent sans saut. Une nouvelle terminaison ne relance pas le
retour. **`RESET DIM` et `ADJUST DIM OFF` libèrent immédiatement leur
couche.** La valeur courante réapparaît, avec un écart possible. Changer
une priorité, envoyer une autre valeur ou déclencher une cue peut aussi
modifier la sortie dès la première image.

## Deux sources et une correction

Le test en mémoire simule un gradateur
16 bits. Les temps ci-dessous partent du premier niveau complet après
réarmement, à 200 ms de l’horloge simulée. Le poids fort sort au canal
512 de l’univers 23 et le poids faible au 509. Un second appareil laisse
les octets `AB CD` aux canaux 2 et 3.

| Temps relatif | Événement |
| --- | --- |
| 0 ms | La séquence 41 vaut 30 000. Dans le premier exemple sa correction vaut −5 000. La séquence 8 en SUPER apporte uniquement +10 000. Art-Net monte en 67 ms et sACN en 43 ms. |
| 7 à 15 ms | À rang local égal, sACN passe de la priorité 110 à 96 puis 100. Art-Net prend la main puis sACN gagne l’égalité. Les montées se poursuivent. |
| 19 ms | La correction SUPER commence son retrait en 30 ms. |
| 23 et 25 ms | La première terminaison sACN fige la montée à 23/43. La seconde avance le compteur. Le dernier niveau reste celui de 15 ms. Le retrait se termine à 49 ms. |
| 29 et 30 ms | Art-Net passe à 9 605. La cue 41:2.5 remplace le niveau par 46 317 et hérite de la correction ordinaire. |
| 34 à 36 ms | Le paquet Art-Net de longueur impaire est rejeté. Le paquet court valide avance seulement le curseur. Son doublon complet reste écarté. |
| 54 à 77 ms | Art-Net perd le maintien à 54/67 de sa montée. Son retrait dure 23 ms, puis la conduite reste seule sous le programmeur. |

### Pourquoi la sortie reste à 31 999

À 25 ms, le poids d’Art-Net vaut 25/67 et celui de sACN 552/1 118,
soit 23/43 × 24/26. Chaque contribution est arrondie au plus proche.
Les deux calculs utiles au retrait de SUPER sont les suivants.

| Départ | Après Art-Net | Après sACN |
| --- | ---: | ---: |
| Base seule 30 000 | 38 847 | 49 238 |
| Base corrigée 25 000 | 35 713 | 47 652 |

Le fondu en est à 6/30 entre 59 238 et 47 652. Le résultat arrondi
vaut 56 921. Pour garder ce résultat, `SET DIM 52001` doit commencer
à 48 921, car il reste 8 000 de correction SUPER sur la valeur manuelle.
Le décalage de +139, le master de 51 341 et l’inhibition de groupe de
46 913 donnent ensuite 31 999, soit `7C FF`. Le gain combiné arrondi
vaut 36 752 sur 65 535. Une prise erronée sur 47 652 donnerait 31 288.

Pour contrôler aussi les cas de saturation, le test examine les 65 536
valeurs possibles du premier niveau pendant le retrait. En cas d’égalité
il préfère la valeur la plus proche du bus sans correction. Il effectue
ce calcul indépendamment du moteur.

### Réarmement derrière le programmeur

Dans une variante, l’opérateur maintient son niveau. Le moteur refuse un
réarmement prématuré, les deux anciens repères et un doublon. Le repère
admis reprend le dernier paquet, à 225 ms, compteur 4, niveau 59 893.
La nouvelle montée de 37 ms commence au premier niveau complet à 51 ms
relatives. SUPER revient à 50 ms puis se retire à partir de 53 ms.

| Geste | Avant | Après | Résultat attendu |
| --- | ---: | ---: | --- |
| `RESET DIM` à 56 ms | 34 287 | 18 970 | La source sACN a changé de niveau à 55 ms. Le mélange courant réapparaît. |
| `SET DIM 7413` à 57 ms | 19 975 | 19 975 | La valeur reste stable à la prise. |
| `RESET DIM` à 63 ms | 16 134 | 22 554 | Les deux sources et SUPER sont en retrait. |
| À 85 ms | | 23 249 | Après les retours, la séquence 41 est propriétaire. |

## Reproduire

```sh
cargo test --locked --offline -j1 --test operator_inputs -- --test-threads=1
```

Les 300 parcours comparent 34 200 instantanés de l’univers complet,
de `TRACE` et de `ROUTEMIX`. La seconde saisie intervient après 7 ms
sur un temps de 24 ms. Elle change la cible ou ajoute l’autre couche.
Un balayage complémentaire contrôle 4 740 prises et interruptions,
y compris aux limites des corrections signées.

Ce banc utilise les entrées publiques du moteur et des temps imposés.
Il ne mesure ni la cadence sous charge vidéo, ni le transport réseau,
ni une sortie physique.
