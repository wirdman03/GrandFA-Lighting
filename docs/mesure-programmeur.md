# Régler la mesure d’un mouvement dans le programmeur

À 120 BPM, un battement dure 500 ms. Avec quatre battements par tour, le
mouvement se répète toutes les deux secondes. La mesure s’applique à
l’ensemble du mouvement pour chaque appareil, attribut et couche.

## Sur le pupitre

1. Dans **Phaser Overall**, choisir **Absolute** ou **Relative** puis **Measure**. La roue indique **Auto 2** si le motif suit automatiquement ses deux pas. Un réglage fixe de deux battements reste distingué de ce cas.
2. Tourner la roue ou ouvrir le pavé pour choisir de 1 à 64. **Steps** ou la touche S reprend le nombre de pas de chaque mouvement de la sélection. Avec deux motifs de deux et trois pas, les mesures fixées seront respectivement deux et trois. Valider avec **Please**. **Off** rétablit le suivi automatique. Les raccourcis sous Dim appliquent le réglage immédiatement.
3. Dans la feuille **Fixture**, **Measure** et **MeasRel** indiquent les nombres de battements absolus et relatifs. **Speed** ou **SpeedRel** puis **Readout** jusqu’à **Cycle** donne la durée du tour, y compris le multiplicateur éventuel. L’affichage TC suit le temps de la source externe.
4. Le nombre de pas du motif, son tempo et sa mesure restent trois données distinctes. Modifier le nombre de battements par tour peut déplacer la position lue. Pour changer la vitesse seule sur une horloge libre, utiliser **Speed**.

## Éditer

Sur un appareil qui porte déjà une onde DIM de 1 000 ms, la vitesse
native est de 120 BPM. Pour passer de deux à quatre battements par tour,
puis relire le réglage, envoyer les lignes suivantes en remplaçant les
révisions et les identifiants par les valeurs de la sélection.

```text
PROGEDIT 81 PMEASURE ABS DIM 4
OK PMEASURE ABS DIM 4
PMEASUREVIEW 7 82 6 1 ABS DIM
OK PMEASUREVIEW #7 82 6 1 0 ABS DIM@1000@2@-@FREE@100@H@1@4
```

```text
PROGEDIT révision PMEASURE ABS|REL attribut 1..64|STEPS|OFF [FEATURE|FILTER liste] [ACTIVE] [MULTI]
```

- Un entier de 1 à 64 fixe le nombre de battements par tour. Cette plage
  est une limite de Lanterne. Chaque valeur s’écrit sans signe ni zéro initial.
- `STEPS` fixe la mesure au nombre de pas actuel de chaque affectation.
  Une onde `PHASER` compte deux pas. Un motif `CYCLE` en compte de 2 à 64.
  Si un motif passe ensuite de trois à quatre pas, la mesure capturée reste
  à trois battements.
- `OFF` rétablit la mesure automatique, toujours égale au nombre de pas
  actuel. Le tempo est conservé. Inversement, `PSPEED … OFF` rétablit le
  tempo natif tout en conservant la mesure.
- La sélection et les [filtres de phase](phase-programmeur.md) concernent
  le programmeur courant, direct ou aveugle. La couche `REL` accepte
  les motifs relatifs. `ACTIVE` limite aux valeurs actives. `MULTI`
  limite aux motifs actifs et exclut les ondes à deux niveaux.
  Les valeurs fixes et presets restent intacts.
- Une édition peut viser toute la sélection. Elle utilise une révision et
  une entrée d’historique. Si la révision a changé, si l’attribut source
  manque sur un appareil ou si aucune affectation ne convient, le moteur
  refuse le geste complet. La commande intérieure tient en 512 octets.
  La mesure ne prend ni `THRU`, ni `BATCH`, ni macro.

## Calculer la durée

Le manuel grandMA3 2.5 relie la durée au nombre de battements par tour et au
tempo. [Phasers](https://help.malighting.com/grandMA3/2.5/HTML/phaser.html)
et [prise en main](https://help.malighting.com/grandMA3/2.5/HTML/qsg_phasers.html)
décrivent la mesure et le rapport initial entre battements et pas.
Le [mot-clé Measure](https://help.malighting.com/grandMA3/2.5/HTML/keyword_measure.html)
précise la capture du nombre de pas et le rapport avec leur largeur.

Dans Lanterne, `N` désigne le nombre de pas, `P` la période native en ms
et `M` la mesure effective. Sans mesure explicite, `M = N`.
Les périodes avant action de l’horloge sont les suivantes.

| Réglage de vitesse | Période en ms |
| --- | --- |
| Tempo natif | `P × M / N` |
| BPM explicites | `60 000 × M / BPM` |

Les proportions existantes restent celles de la source. Une onde 25/75
sur quatre battements consacre un battement au premier pas et trois au
second. Un motif conserve les rapports entre maintiens et fondus ainsi
que les courbes. Sur une onde absolue à deux pas, le réglage de
[Width](pas-ondes.md) répartit la durée du tour. Après changement de
mesure, le rapport entre les deux largeurs est conservé. Toute modification ultérieure de la durée ou
du nombre de pas de la source peut changer le tempo natif. Pour conserver
une durée de tour indépendante de ces deux paramètres, fixer le tempo et
la mesure.

Le calcul utilise des fractions entières. Seul l’affichage de la période
dans `SURFLAYER SPEED` et `SPEEDREL` arrondit à la milliseconde la plus
proche, les demis vers le haut. Prévoir un entier 64 bits pour cette durée,
de 1 à 137 438 953 440 ms. Une période native de 3 ms sur deux pas, avec
une mesure de 1, reste exactement de 1,5 ms au rendu.

## Horloges et enregistrement

En écoute directe `FREE`, un changement de vitesse conserve la position
si la mesure effective reste identique. Changer le nombre de battements
recalcule la position depuis l’origine de l’horloge existante. Un saut de
phase est donc possible. `SYNC1` à `SYNC16` et `TC` gardent leur propre
position. La mesure n’écrit aucune vitesse partagée.

Les cues existantes gardent leur mesure. `STORE` capture les réglages
actifs. Une nouvelle affectation `CYCLE` ou `PHASER` retrouve le tempo
natif et la mesure automatique. Une mesure explicite rend le rappel
simplifié `PATTERNVIEW … MOTION` incomplet. Le lecteur indique alors
`MIXED` et conserve la liaison PAN/TILT.

Les anciens journaux restent lisibles. Un moteur antérieur à `PMEASURE`
ne peut pas rejouer une nouvelle édition. Dans `COOKPROOF`, les
signatures H et X reçoivent `:M` suivi de la mesure explicite, après
l’éventuel suffixe `:B` en centièmes de BPM. Exemples valides sur
une onde au tempo natif et sur un motif réglé à 120,5 BPM.

```text
H5:1300:2000:0:70:SMOOTH:M4
X9:350:350:20:SYNC3:120:B12050:M3
```

## Lire sans modifier

```text
PMEASUREVIEW ticket révision premier nombre ABS|REL attribut [attribut …]
OK PMEASUREVIEW #ticket révision premier nombre aveugle ABS|REL cellule …
ERR PMEASUREVIEW #ticket motif
```

Les [gardes de PSPEEDVIEW](vitesse-programmeur.md) s’appliquent. La
requête tient en 128 octets, avec un ticket non nul sur 64 bits et un à
cinq attributs distincts du premier appareil. Le lecteur doit vérifier
l’identité du processus, le ticket, la révision, la sélection, le mode
aveugle et la banque. Le format de `PSPEEDVIEW` reste identique.

La nouvelle réponse ajoute une colonne à la cellule disponible,
`attribut@périodeNativeMs@pas@bpm@horloge@taux@nature@activité@mesure`.
La dernière valeur vaut `-` si la mesure est automatique ou si la case
ne contient aucun mouvement. La forme courte `attribut@-` signale un
attribut absent du profil.

| Cellule | Signification |
| --- | --- |
| `DIM@1000@2@-@FREE@100@H@1@4` | Onde active de quatre battements au tempo natif |
| `PAN@3000@3@120@SYNC2@50@C7@2@-` | Motif 7 inactif en mesure automatique |
| `G@-@-@-@-@-@S@1@-` | Valeur fixe ou preset actif |
| `B@-@-@-@-@-@-@0@-` | Case vide |
| `W@-` | Attribut absent du profil |
