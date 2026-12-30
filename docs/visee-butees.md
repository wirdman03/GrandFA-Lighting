# Vérifier la visée aux butées

Dans [Stage 3D](scene-surface.md), sélectionne la lyre et survole sa tête
pour lire le détail. Les valeurs PAN et TILT affichées sont les codes DMX
du direct après calibration. La simulation du pupitre utilise les courses
standard. Pour essayer une autre course, ouvre la [fiche optique](optique.md)
puis le [pointage](pointage.md) sur trame figée.

**MVR indicatif** apparaît sur la visée du premier appareil sélectionné
quand sa pose MVR comporte un axe PAN ou TILT. Le relevé du direct donne
la direction de montage −Z. Deux bases en miroir peuvent produire exactement
ce relevé, avec des sens de rotation différents. L’axe passe en orange et
reste rouge si son impact sort du plateau. Sur un panneau étroit, le libellé
peut se réduire à **indicatif**. Le pointage détaillé signale aussi la
limite du relevé. Vérifie le [pointage du fichier MVR](pointage-mvr.md)
avant d’interpréter le sens des mouvements. Il dispose de la matrice complète
et écarte les montages réfléchis. Aucun code n’est inversé automatiquement.

## Exemple au dernier cran

À 3 m de hauteur, avec une pose de 42,6° et une course de −90° à +46°,
l’octet TILT 192 donne exactement 55°. Retenir 191 déplacerait le centre
de visée de 83,77 mm. Le solveur et la photométrie acceptent 192 avec cette
optique. Stage emploie sa course standard de −35° à +35°. Pour cette même
pose et ce même octet, son indication **tilt limité** est donc justifiée.
Avec un montage de 20° et la course standard, 255 donne exactement 55°
dans les deux vues.

Le dessin plafonne l’inclinaison totale à ±55°. Seul un résidu extérieur
d’au plus 10⁻¹⁰ degré est ramené à la butée. Même pour une course de 0,0001°,
un cran de 16 bits reste plus grand. Au bord du plateau, un résidu extérieur
inférieur à 10⁻¹⁴ m est ramené sur la limite de X ou Y. Ces corrections de
calcul ne modifient ni les positions enregistrées ni les octets émis.

## Contrôle local

Avec le moteur de test dans `target/release`, exécute depuis la racine
du projet, dans un espace de travail doté d’un dossier `.tmp`.

```sh
python3 -B tests/stage_stops.py -v
python3 -B tests/stage_mounts.py -v
```

Ces essais utilisent des archives fabriquées en mémoire, des trames complètes
de 512 octets sur tubes privés et des fenêtres Tk masquées. Ils vérifient
aussi le changement de caméra et de vue, la calibration, l’annulation et
le rejet d’un ancien relevé. La projection ne qualifie ni le montage physique
ni les mouvements internes d’un appareil.
