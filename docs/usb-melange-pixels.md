# Deux fondus vers la sortie USB Pro simulée

Ce banc vérifie ensemble les [entrées de pixels](entrees-pixels.md), les
[priorités de lecture](priorites.md) et la [simulation USB](usb-pupitre.md).
Il utilise le moteur réel sur un spectacle temporaire, un émetteur ArtDmx
Python et une seule entrée réseau. Les deux ports UDP sont éphémères sur
`127.0.0.1`. Il laisse le moniteur local du moteur en fonction. Aucun inventaire
USB, port série, pilote de boîtier, serveur vidéo ou service OLA n’est nécessaire.

Avec Python 3.10 ou ultérieur depuis la racine du dépôt, utiliser le moteur déjà
construit dans `target/release/lanterne` ou indiquer son chemin absolu dans la
variable `LANTERNE_TEST_ENGINE`.

```sh
python3 -B tests/usb_pixel_mix.py -v
```

## Ce que l’on doit observer

Les projecteurs 1 et 2 occupent les canaux 1 à 8 et 505 à 512 de l’univers 1.
Les octets forts et faibles sont séparés et parfois inversés. Leurs attributs
16 bits R, G, B et DIM reçoivent les canaux 496 à 511 de l’univers 9, envoyé
avec l’adresse Art-Net 8, port physique 7, source logique 19. Un troisième
projecteur suit la couleur de la séquence 7 seule. Les 245 autres gradateurs
remplissent les 490 canaux restants avec une rampe de pas 255.

| Étape | Propriétaire ou preuve attendue |
|---|---|
| GO des séquences 9, 2, 7 au rang 100 | Les DIM reviennent à 9 et 2 en HTP, avec les codes `7EE7` et `E77E`. La dernière lecture LTP, 7, gagne les couleurs. |
| Rang de 7 porté à 101 puis remis à 100 | Les deux DIM passent à 65 535 puis retrouvent leurs deux propriétaires. |
| ArtDmx 255 complet puis silence | Les huit attributs passent à la vidéo, restent en maintien 720 ms puis reviennent progressivement aux lectures sur 2 048 ms. |
| GO 7:2 pendant ce retour | Les composantes verte et bleue de la conduite évoluent en sens opposés sur 2 048 ms. Le mélange utilise à chaque instant cette conduite en mouvement. |
| USB OFF pendant les deux fondus | Le compteur reste fixe et la dernière trame devient inaccessible. Deux images du moniteur local continuent d’évoluer. Le paquet 1 après 255 arrive à l’entrée mais les routes déjà en retour le refusent. |
| Réarmement USB | L’ancienne génération et une ancienne révision sont refusées séparément. Une confirmation à jour rétablit la sortie au point atteint par les fondus. |
| Après la perte | Le paquet 2 ne reprend aucune route. Un seul réarmement des huit entrées est accepté sur le ticket de mesure. Une répétition du numéro 2 est écartée par le transport. |
| Reprise | Le paquet 3 limité à 510 canaux ne fournit que l’octet fort du dernier DIM. Ce DIM reste à la séquence 2. Le paquet 4 complet transfère le huitième attribut à la vidéo. |

Au total, six datagrammes sont envoyés. Le transport en écarte un comme périmé.
Sur les cinq remis aux routes, trois changent des niveaux et deux sont refusés.
L’épreuve vérifie les compteurs réseau et le silence de la prise émettrice en fin de parcours.

## Vérification des octets

Chaque `USBLINK SAMPLE` examiné contient 518 octets. Le test vérifie l’en-tête
`7E 06 01 02 00`, les 512 valeurs et la fin `E7`, y compris lorsque les
délimiteurs réapparaissent dans les données. Sur les paliers, deux échantillons
encadrent la lecture des huit propriétaires et valeurs par `TRACE`.

Pendant les mouvements, le rouge du premier pixel baisse de 24 unités par
milliseconde de retour et le vert du troisième monte de 24 unités par
milliseconde de cue. Leurs deux temps entiers doivent rester cohérents avec les
origines calculées par [ROUTEMIX](melange-entrees.md) sur le vert du premier
pixel. Pour un niveau vidéo V, une valeur mobile de conduite C et un temps de
retour t borné entre 0 et 2 048, le résultat attendu est la division entière de
`V × (2048 − t) + C × t + 1024` par `2048`. Durant la coupure, les temps de
`FRAME` permettent de calculer les 512 valeurs sans décoder les deux témoins.
Un essai négatif altère tour à tour chacun des 518 octets d’un paquet de
croisement, puis vérifie aussi un décalage de temps et deux longueurs erronées.

La ligne `USB OFF` indique le compteur figé, le décalage des départs, trois
positions du fondu de cue en millisecondes et le nombre d’échantillons relevés
depuis le réarmement jusqu’à la fin de la cue. Ces nombres dépendent du poste.
Le moniteur et la simulation fournissent des instantanés. Ils ne mesurent ni
chaque trame émise ni la cadence électrique, le comportement d’un boîtier ou
l’effet physique d’une coupure. L’arrêt USB ne garantit aucun noir.
