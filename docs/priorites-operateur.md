# Prendre la main au programmeur pendant une restitution

Lors d’une première saisie avec [Prog Time](temps-prog.md), une correction **SUPER** seule continue d’agir sur l’absolu du programmeur. La prise de main doit conserver le niveau de départ. **TRACE** peut donc changer de propriétaire sans changer d’octet.

## Repérer le creux corrigé

Le banc en mémoire prépare cet exemple dans un spectacle vide. Le gradateur utilise l’adresse 509 pour son octet fin et la 512 pour son octet fort dans l’univers 19.

```text
PATCH 1 19 509 DIM=4+1
SELECT 1
SET DIM 30000
ADJUST DIM -5000
STORE 41:1 0
CLEAR
SELECT 1
ADJUST DIM 10000
STORE 8:1 0
CLEAR
MODE 8 SUPER
GO 41:1
GO 8:1
SELECT 1
TRACE 1 DIM
```

La séquence 41 propose une base de 30 000 et une correction de −5 000. La 8 prend seulement la correction et impose +10 000. À la sortie, **40 000** correspondent aux octets hexadécimaux `40` en 509 et `9C` en 512.

Activer **Prog Time**, puis saisir `SET DIM 50000`. Avec une durée d’une seconde, lire la colonne du milieu après 500 ms. Pour reproduire exactement les seuils du banc, son horloge simulée fixe le fondu à 8 ms.

| État | Au SET | À mi-course | Fin du fondu |
|---|---:|---:|---:|
| Ancien calcul | 35 000 | 47 500 | 60 000 |
| Calcul corrigé | 40 000 | 50 000 | 60 000 |

L’ancien calcul prenait 25 000 comme origine de la saisie, en réintroduisant les −5 000 masqués. L’origine reste désormais à 30 000 et la correction de la 8 s’ajoute une seule fois. Sur la première image, `owner` passe de `SEQ:41` à `PROGRAMMER`, tandis que `adjust_owner=SEQ:8` et `value=40000` restent stables.

Après le fondu, `STOP 8` ramène le niveau à 50 000. La trace affiche de nouveau la correction ordinaire de la 41, masquée par l’absolu du programmeur. `RESET DIM` lui rend la main et rétablit 25 000.

## Saisir pendant le retrait de SUPER

Reprendre le même exemple depuis les deux GO. À 100 ms, lancer `STOP 8 8`. Quatre millisecondes plus tard, le retrait est à mi-course entre 40 000 et 25 000. Un SET à cet instant doit reprendre **32 500**. L’ancien calcul tombait à 30 000.

Pendant ce retrait, le nouvel absolu intervient aux deux extrémités du fondu. Dans cet exemple, commencer à 27 500 donne la moyenne de 37 500 et 27 500, soit 32 500. Si une borne DMX est atteinte, plusieurs origines peuvent donner le même résultat. La prise conserve au plus près la base avant correction. La recherche se fait à la saisie et comporte au plus 16 étapes de dichotomie.

Une base SUPER distincte en cours de restitution conserve son propre fondu. Deux couches SUPER retirées ensemble depuis une même séquence utilisent un seul fondu corrigé. Une correction en délai n’intervient qu’au moment où elle devient active. Les [priorités de lecture](priorites.md), les temps, les cues et leur journal conservent leurs règles.

## Vérifier les seuils sans matériel

```sh
cargo test --offline --locked -j2 --test priority_operator -- --test-threads=1
```

Le banc utilise les commandes et horloges de Lanterne en mémoire. Les niveaux attendus proviennent de calculs sur des fractions entières et de tables de décision indépendantes. Chaque contrôle compare les 512 octets de l’univers et lit le propriétaire dans `TRACE`. Le test ne déduit aucune origine d’un simple niveau DMX.

| Scénario | Contrôles de trame |
|---|---:|
| Saisie avant, à l’expiration ou juste après FLASH ou SOLO, puis retrait des deux couches dans les deux ordres | 17 712 |
| Maintien à la limite de l’impulsion, retrait avant, à l’expiration ou après le repérage | 13 608 |
| Prise sur une correction SUPER seule, levée, remise à zéro | 12 |
| Douze couples de niveaux et de corrections aux deux bornes, onze instants de prise autour du STOP | 3 036 |
| Retraits indépendants, retrait apparié et base SUPER encore présente | 9 |
| Première correction SUPER en délai puis coupure pendant la saisie | 36 |
| **Total** | **34 413** |

Dans les deux premières séries, la 41 joue en HTP ou LTP. La 7 joue en Soft LTP au rang 99, 100 ou 101 avec six poids, dont zéro et un seul code. Deux `NEXT` rappellent les cues 4.125 puis 8.25 après la 2.5. La première conserve l’absolu par suivi et change la correction. La suivante change l’absolu et suit la correction. Le test vérifie les origines par `TRACKVIEW`, les pistes lancées et les calques `LIVEABS`, `LIVEREL` et `DMX`. Un second gradateur en 8 bits est exempté du seul grand master. Les inhibiteurs et la correction finale `REL` restent mesurés.

La série de [maintien et repérage](reperage.md) vérifie qu’un ordre fondé sur la génération expirée est refusé. Sous le maintien, les saisies et les rappels progressent. À la libération, le niveau correspond au mélange de cet instant.

Pour le retrait signé, le banc énumère les 65 536 origines possibles aux instants du fondu. Ce calcul exhaustif est réservé au test. Les contrôles ne mesurent ni la cadence réelle, ni la latence du pupitre, ni le comportement d’une installation physique.
