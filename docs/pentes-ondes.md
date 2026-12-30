# Accel et Decel des ondes du programmeur

Sur une onde absolue à deux pas `PHASER`, **Accel** règle le départ du
niveau choisi et **Decel** l’arrivée à ce niveau. Choisir le pas 1 ou 2
pour agir sur une seule extrémité. **All** agit sur les deux pas de la
couche choisie. **Off** rétablit sa pente linéaire.

**En mode Free, la lumière ou la position peut dépasser l’intervalle
entre les deux niveaux programmés.** Pour préparer une forme, surtout
sur un déplacement de faible amplitude, travailler en aveugle. Le moteur
borne le résultat de l’onde à 0…65 535 avant la suite du mixage.

## Depuis le pupitre

1. Appuie sur **Phaser Steps**. Garde **Abs**, puis choisis **Accel**
   ou **Decel**. Les flèches autour de **Step** changent le pas à éditer.
   Le choix du pas laisse la lecture en mouvement.
2. Touche la roue ou glisse pour préparer une valeur. Le geste fin avec
   Maj avance d’un point tous les cinq pixels. La zone Dimmer
   propose aussi six raccourcis de Off à 200. Toucher le même nom de couche
   ouvre le premier attribut programmé de la banque.
3. Choisis **Proportional** ou **Free**. Une pente nouvelle part en
   Proportional. Une pente existante retrouve son mode même en utilisant
   un raccourci. Le pavé accepte un entier de −100 à 200. Utilise la
   touche **−** avant les chiffres pour une valeur négative. **0 %**
   écrit une pente explicite. Pour la supprimer, choisis **Off**.
4. Au besoin, active **All**. Contrôle la couche, le pas ou la mention All,
   le nombre d’appareils et l’état Live ou Blind dans le pavé.
   **Please** applique le réglage. Échap ferme sans modifier le programmeur.
   Un changement de sélection impose de rouvrir la saisie.
5. Dans **Fixture**, choisis la couche **Accel** ou **Decel**. **Both**
   affiche les pas 1 et 2 dans cet ordre, séparés par une barre oblique.
   **Step 1** et **Step 2** isolent une valeur. Une carte Dimmer garde les
   deux. Une case vide indique l’absence d’onde pour cet attribut.
   P désigne Proportional et F désigne Free.

Le lien **Feature**, les filtres et **Active Only** gardent leur rôle.
**Multi** cible les cycles liés et ne permet pas cette édition des ondes.
Passer en relatif conserve la couche pour régler les
[pentes des cycles liés](pentes-cycles.md). Pour régler la durée
du pas ou son fondu, voir les [deux pas des ondes](pas-ondes.md).

## Choisir la bonne extrémité

| Mouvement | Départ | Arrivée |
| --- | --- | --- |
| Pas 1 vers pas 2 | Accel 1 | Decel 2 |
| Pas 2 vers pas 1 | Accel 2 | Decel 1 |

L’ordre des niveaux compte aussi sur une onde descendante. Les repères
de départ et d’arrivée reprennent ceux du [manuel grandMA3 2.5 sur les
phasers](https://help.malighting.com/grandMA3/2.5/HTML/phaser.html).
La courbe cubique, les bornes et la convention de pleine échelle
décrites ici sont des choix de calcul propres à Lanterne.

- En **Proportional**, −100 donne une tangente horizontale à l’extrémité
  choisie, 0 la pente du segment linéaire et 200 trois fois cette pente.
  Tant que les deux extrémités restent sur Off ou Proportional, le
  mouvement progresse dans un seul sens entre les deux niveaux.
- En **Free**, la référence vaut 65 535, quelle que soit l’amplitude.
  **F0** donne une tangente d’une pleine échelle dans le sens du mouvement.
  Il correspond à P0 sur un trajet de 0 à 65 535 ou inversement.
  Sur une amplitude plus faible, F0 peut déjà provoquer un dépassement
  ou une inversion temporaire. F−100 donne une tangente horizontale.
  Deux niveaux identiques restent immobiles.
- Un réglage explicite à zéro reste mémorisé et distinct de Off. Changer
  de couche, effacer Accel ou modifier la mesure laisse Decel intact.

Sur un trajet de 0 à 60 000 en 400 ms, voici quelques résultats arrondis
sur 16 bits. La ligne Free montre l’effet de la seule pente de départ.

| Accel du départ | Decel de l’arrivée | 100 ms | 200 ms | 300 ms |
| --- | --- | ---: | ---: | ---: |
| Off | Off | 15 000 | 30 000 | 45 000 |
| P−100 | Off | 6 563 | 22 500 | 42 188 |
| P−100 | P200 | 938 | 7 500 | 25 313 |
| F0 | Off | 15 778 | 30 692 | 45 259 |

## Temps de lecture

Les pentes ne changent ni la largeur, ni le sens de transition, ni la
phase. La vitesse et la mesure règlent toujours la durée du tour.
Le premier réglage de pente laisse l’onde historique en interpolation
sortante. Dès qu’une [Transition](pas-ondes.md) est explicite, le pas
courant désigne la cible de la rampe entrante. Les repères du tableau
restent attachés aux niveaux.

Un maintien `CHASE` reste fixe. Une transition de durée nulle donne un
saut immédiat. Une largeur nulle laisse son niveau servir d’extrémité au
mouvement voisin, même au retour vers le premier pas. Les réglages
inactifs sur un saut sont conservés pour une future rampe de durée
positive. [Single Step](pas-programmeur.md) donne encore le niveau brut.

`STORE` et `UPDATE` mémorisent les réglages des valeurs actives.
Une nouvelle affectation `PHASER` repart de sa propre définition.
Modifier le programmeur ne réécrit aucune cue. Annuler ou rétablir une
édition de Width, Transition, Accel ou Decel conserve l’horloge du direct
et son éventuel décalage de vitesse, tant que l’origine de l’affectation,
la définition source, la phase et la base de temps coïncident. Une
réouverture à froid garde les réglages et recrée les horloges.

## Écrire et relire

```text
PROGEDIT révision PSTEP ABS attribut 1|2|ALL ACCEL|DECEL valeur [FEATURE|FILTER liste] [ACTIVE]
```

La valeur est `OFF`, ou bien `P` ou `F` suivi immédiatement d’un entier
de −100 à 200. Utiliser le tiret ASCII pour les négatifs. Les formes
`P+2`, `P-0`, `F00`, les décimales et les nombres sans mode sont refusés.

Le geste s’applique à l’espace courant du programmeur. Les règles
d’activité et de liaison de [PSTEP](pas-ondes.md) sont conservées.
Les valeurs fixes, les presets et les cases vides sont ignorés.
`ACTIVE` exclut les affectations inactives. Une sélection avec un
`CYCLE` absolu encore ciblé après filtrage refuse l’ensemble du geste.
Aucune édition de pente sur les motifs liés, la couche relative, avec
`THRU`, `MULTI`, une macro ou un lot `BATCH` n’est prise en charge.
Une édition acceptée produit une révision et une seule annulation.

```text
PROGEDIT 3 PSTEP ABS DIM 1 ACCEL P-100
OK PSTEP ABS DIM 1 ACCEL P-100
PROGEDIT 4 PSTEP ABS DIM 2 DECEL P200
OK PSTEP ABS DIM 2 DECEL P200
PSTEPVIEW 7 5 1 1 ABS DIM
OK PSTEPVIEW #7 5 1 1 0 ABS DIM@H@1@50@SMOOTH@2@-@-@-@-@P-100@-@-@P200
PCSTEPVIEW 8 5 1 1 ABS 2 DIM
OK PCSTEPVIEW #8 5 1 1 0 ABS 2 DIM@H@1@50@SMOOTH@2@-@-@-@-@P-100@-@-@P200
```

Les cellules `H` de `PSTEPVIEW` et `PCSTEPVIEW` ajoutent exactement quatre
champs si au moins une pente est explicite. L’ordre est Accel 1, Accel 2,
Decel 1, Decel 2. Le tiret seul signifie Off. Sans pente, la cellule
ancienne reste inchangée. Les autres types conservent leur forme.
Relire la révision, le premier appareil, le nombre sélectionné et le mode
aveugle. Les cinq attributs d’une banque décrivent le premier appareil.

`SURFLAYER` accepte les couches `ACCEL` et `DECEL` du programmeur absolu,
avec une cible de cue à 0. La cellule `1:H:P-100/F200` indique une onde
active et les pentes des pas 1 puis 2. `2:H:-/-` indique une onde inactive
sans réglage de la couche. Un tiret seul dans la colonne signifie qu’il
n’y a pas d’onde à deux pas pour cet attribut.

## Calcul et preuve de recette

Soient les niveaux a et b, leur écart d = b − a et x la part écoulée
de la rampe, entre 0 et 1. La tangente de départ u et la tangente
d’arrivée v sont exprimées en unités de niveau par rampe entière.

```text
Off     d
Pn      d × (100 + n) / 100
Fn      signe(d) × 65535 × (100 + n) / 100

niveau = a × (2x³ − 3x² + 1) + b × (3x² − 2x³)
       + u × (x³ − 2x² + x) + v × (x³ − x²)
```

Le calcul garde la fraction exacte jusqu’à l’arrondi final. Un demi-code
est arrondi vers le niveau supérieur. Pour les cas proportionnels, la
dérivée normalisée dépend linéairement de chaque tangente. Aux quatre
couples extrêmes 0 ou 3, elle vaut 6x(1−x), 3x², 3(1−x)² ou 3(2x−1)².
Ces quatre valeurs positives ou nulles garantissent la monotonie sur
toute la plage autorisée.

Sans pente, `COOKPROOF` conserve les signatures historiques et la forme
[Q des ondes](pas-ondes.md). Avec au moins une pente, la forme condensée
est `Hniveau1:niveau2:période:phase:A` suivie de 20 caractères Base64 URL
sans remplissage. Les quinze octets suivent l’ordre du poids fort vers le
poids faible. Aucun suffixe de tempo ou de mesure n’est ajouté.

| Octets | Contenu |
| --- | --- |
| 0 | Largeur source de 1 à 99, bit fort pour SMOOTH |
| 1 | Mesure de référence de la largeur, 1…64 ou 0 pour Off |
| 2 à 3 | Largeur du premier pas, 0…100 fois la référence |
| 4 et 5 | Transitions des deux pas, 0…100 ou 255 pour Off |
| 6 à 10 | Quatre codes de dix bits, Accel 1, Accel 2, Decel 1, Decel 2 |
| 11 à 14 | Vitesse en centi-BPM décalée de sept bits et mesure explicite dans les sept bits faibles |

Un code de pente vaut 0 pour Off, n + 101 pour Pn, n + 402 pour Fn.
Refuser les codes supérieurs à 602 et les quatre codes tous nuls.
Une largeur de référence nulle impose une largeur enregistrée nulle.
Les transitions et la largeur peuvent être toutes sur Off si une pente
est présente. La vitesse vaut 0 ou 1…6 000 000, la mesure 0 ou 1…64.
Pour ces deux champs, 0 signale l’absence du réglage.

`H0:60000:1000:0:AmQAAAP__GUAAAZIAAAAA` désigne une onde SMOOTH à
25 % de largeur source, Accel 1 à P0, Decel 2 à F0, le reste sur Off.
Un moteur antérieur à cette extension ne saura pas rejouer un journal
contenant les nouvelles commandes.
