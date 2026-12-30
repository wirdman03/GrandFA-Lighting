# Reprendre deux sources vidéo sur les mêmes attributs

Une ligne réseau peut être armée, livrer des datagrammes au moteur et pourtant ne fournir aucune valeur visible. Pour contrôler la reprise d’un pixel, lire successivement les informations de transport, le droit de sa route et la valeur de sortie.

## Lire les trois niveaux

1. Dans `NET STATUS`, relever le numéro de ligne, la génération de son armement et la révision réseau. Sur les lignes concernées, lire aussi [NET ARTSYNC](artsync.md) ou [NET SACNSYNC](sacn-sync.md). Un changement de génération oblige à reprendre les compteurs depuis leur nouvelle origine. Les deux protocoles ont des repères indépendants.
2. Dans [ROUTES](routes.md), retrouver l’ID, l’attribut, l’univers, les canaux et l’identité de chaque source. Le rang local prime sur la priorité réseau. À rang égal, une entrée sACN de priorité 90 cède devant ArtDmx à 100. À 100, elle le devance par la règle de départage. Une priorité reçue sur un paquet qui omet l’attribut ne change rien à son dernier niveau.
3. Examiner `TRACE id attribut`. Le champ `owner` de la route vaut 1 quand cette source est en tête et que le programmeur absolu, SUPER, PARK, HIGHLIGHT ou LOWLIGHT ne la masquent pas. Un maintien ou un repérage actif laisse les sources évoluer. En le retirant, on retrouve le mélange du moment. Un propriétaire vidéo peut être en début de montée, en retour ou modulé par un gradateur virtuel. Sa valeur brute n’est donc pas toujours la valeur finale.

Les relevés successifs peuvent couvrir des instants différents. Pour interpréter un changement, tenir compte de l’âge du dernier niveau et du mouvement des fondus. La révision du spectacle gouverne le [réarmement progressif](repli-video.md). La révision réseau gouverne la coupure et l’armement des lignes. Aucune ne remplace l’autre.

## Un paquet incomplet conserve le niveau entier

Un attribut fin occupe deux canaux consécutifs en entrée. Les deux octets doivent être présents dans le même paquet. En sortie, le profil peut les inverser ou les séparer. Si le second manque, le moteur garde la précédente paire complète avec sa priorité, son âge et son échéance de maintien. Le paquet court ne démarre aucune montée. Les autres attributs complets peuvent changer indépendamment.

L’ordre des paquets est suivi séparément du dernier niveau complet. Pour ArtDmx, après le premier niveau complet d’une route, un paquet court admis actualise aussi cette référence d’ordre. Ainsi, après le numéro 1, un paquet court à zéro désactive la numérotation et le paquet complet 200 peut reprendre toutes les composantes encore autorisées. Avec un paquet court 100, le paquet 90 est ancien pour toutes ces composantes. Le champ `seq` de ROUTES reste celui du dernier niveau complet, même si le contrôle d’ordre a avancé entre-temps. Pour sACN, une terminaison admise modifie le compteur et la date de paquet sans remplacer le niveau.

Le transport et chaque route contrôlent séparément leurs propres paquets. Les compteurs ArtDmx ordonnés progressent de 1 à 255 avec retour à 1. Une avance de 1 à 127 est admise. Après quatre secondes sans paquet admis, le prochain compteur établit une nouvelle référence. En sACN, zéro est un numéro ordinaire et la référence expire après 2 500 ms. Dans les deux cas, un maintien déjà terminé exige toujours un réarmement. Le réarmement d’une route ne remet pas à zéro la séquence du transport. Une trame retenue puis abandonnée avant la remise n’actualise aucune route.

## Scénario à temps imposé

Le test utilise les canaux d’entrée 511 et 512. PAN ressort avec son poids fort au canal 512 et son poids faible au 509. Les deux routes de rang 80 ont un maintien de 80 ms et un retour de 20 ms. La conduite de référence vaut zéro.

| Temps | Événement et résultat attendu |
| --- | --- |
| 0 ms | Réception des deux sources initiales. |
| 99 à 100 ms | Les deux retours se terminent. Un paquet antérieur au réarmement reste exclu même si la remise a lieu après. |
| 110 ms | Les paquets courts laissent les deux routes armées sans niveau. |
| 120 ms | Premier niveau complet. ArtDmx monte vers 40 000 en 100 ms et sACN vers 60 000 en 200 ms. La priorité sACN vaut 110. |
| 145 puis 155 ms | La priorité sACN descend à 90 puis remonte à 100. Chaque changement réordonne les contributions sans redémarrer la montée. |
| 160 à 180 ms | Une terminaison sACN fige la montée à 20 % puis ramène sa contribution à zéro. La seconde terminaison à 166 ms ne repousse pas l’échéance. |
| 200 à 220 ms | ArtDmx, désormais seul, perd son maintien à 80 % de montée et revient à zéro. |

La même chronologie est vérifiée sans repères, puis avec les deux types de repère. Un essai distinct modifie le rang local pendant la montée. Remplacer une route retire son ancien échantillon. Annuler cette édition ne ressuscite aucune ancienne montée de cette route. L’autre source conserve son horloge.

## Reproduire les contrôles

```sh
cargo test --locked --offline -j2 --test mix_input --test video_rise --test routes --test pixel_routes --test overrides
cargo test --locked --offline -j2 --bin lanterne sacn_sync_tests::mixed::
```

Le banc croisé passe par deux pilotes en mémoire, le décodage des datagrammes, les files de réception, les repères et le rendu. Il compare aussi 16 univers de sortie de 512 octets pour 1 024 pixels RGBW à quatre paires fines et 8 192 routes. Il couvre une image ArtSync avec un univers manquant, un repère sACN en double, des niveaux sans repère jusqu’à expiration et la coupure de chaque ligne avec une image en attente. Ces contrôles ne mesurent ni un délai réseau physique ni le comportement de MadMapper.
