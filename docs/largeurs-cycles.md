# Régler la largeur de deux pas d’un cycle

Dans le programmeur, **Width** fixe la durée d’un pas en pourcentage d’un
battement. Le réglage appartient à l’affectation `CYCLE` de l’appareil et
de l’attribut, en absolu ou en relatif. Les autres utilisateurs du même
motif gardent leurs propres durées. Le tour entier conserve sa vitesse,
sa mesure et sa phase.

**Modifier une largeur peut changer immédiatement le niveau du direct.**
La position dans le tour reste la même et les limites des pas se déplacent.
Pour préparer le mouvement sans modifier le direct, travailler en aveugle.

## Depuis le pupitre

1. Sélectionner un ou plusieurs appareils portant un cycle lié. Ouvrir
   **Phaser Steps**, choisir **Abs** ou **Rel**, puis **Width**.
2. Les flèches parcourent les pas. Toucher **Step** entre les flèches
   pour saisir directement un numéro. La roue affiche la largeur
   effective du premier appareil en pourcentage du battement. Une valeur
   précédée de **≈** reste exacte dans le moteur. Le pavé attend alors un
   nouvel entier pour éviter de valider silencieusement un arrondi.
3. Tourner la roue ou saisir un pourcentage. Deux pas peuvent avoir
   une largeur imposée. Leurs boutons, en haut du pavé, permettent
   de passer à l’un de ces pas sans appliquer la valeur en cours.
4. **Off** libère la largeur du pas choisi. **All Off** prépare la
   suppression des deux largeurs, même en cas de suspension. **Please**
   confirme. Échap ou **Annuler** laisse la programmation inchangée.
   Un changement de sélection ou de révision impose de rouvrir le pavé.
5. Dans la feuille, ouvrir **Width** ou **WidthRel**. Un réglage isolé
   indique le numéro et le pourcentage. **S1/S3** désigne deux pas imposés.
   Le détail au survol donne les montants. **Step 1** et **Step 2**
   permettent de les isoler sur les deux premiers pas. **Auto** laisse
   le moteur partager le temps disponible entre les pas libres.

Une étoile marque un pas mémorisé au-delà de la longueur courante. Ouvrir
**Width**, toucher son bouton en haut du pavé, rouvrir la roue puis choisir
**Off** pour ne libérer que ce pas. **Keep** indique que tous les pas
réglés sont hors du motif. **Hold** indique que les largeurs restent
mémorisées et que le moteur applique provisoirement la durée source.

La [couche Width du manuel grandMA3](https://help.malighting.com/grandMA3/2.5/HTML/phaser.html)
fournit le repère en battements. La répartition des durées restantes,
le nombre de réglages locaux et leur suspension sont des choix de Lanterne.

## Exemple de répartition sur quatre pas

Le motif `PATTERN 8 0:300:0 30000:100:0 40000:200:0 50000:400:0`
dure une seconde. Avec une mesure automatique de quatre battements, un
battement dure 250 ms. Régler le pas 1 à 75 % et le pas 3 à 100 % donne
les durées suivantes.

| Pas | Source | Width imposé | Part du tour | Durée obtenue |
| --- | ---: | ---: | ---: | ---: |
| 1 | 300 ms | 75 % | 3/16 | 187,5 ms |
| 2 | 100 ms | Off | 9/80 | 112,5 ms |
| 3 | 200 ms | 100 % | 1/4 | 250 ms |
| 4 | 400 ms | Off | 9/20 | 450 ms |

Il reste 562,5 ms pour les pas 2 et 4. Comme leurs durées source
sont dans le rapport 1 à 4, ils reçoivent respectivement un cinquième et
quatre cinquièmes du temps restant. Les limites s’appliquent au moment
exact du calcul, même entre deux millisecondes entières.

Chaque largeur garde la fraction du tour établie à sa saisie. Pour un
réglage n et une [mesure](mesure-programmeur.md) de Mref battements,
cette fraction vaut `n / (100 × Mref)`. Un passage à huit battements
double la durée du tour à tempo constant. La fraction du premier pas
reste 3/16 et sa largeur affichée devient 150 % d’un battement. Le pas 3
peut ensuite recevoir un réglage avec une référence de huit battements
sans modifier la référence de quatre battements du pas 1.

## Zéro, Off et déplacements dans le motif

- **0 %** rend le pas instantané. Il reste consultable avec
  [Single Step](pas-programmeur.md). **Off** sur un pas retire son
  réglage et le réintègre au partage proportionnel de la durée libre.
- Une somme de 100 % **du tour** laisse zéro durée aux pas libres.
  Avec deux pas seulement, si on impose les deux durées, leur somme doit
  couvrir exactement le tour. On peut aussi régler uniquement le premier
  pas et laisser le deuxième prendre le complément.
- Chaque pas conserve sa courbe et sa proportion native de maintien et
  de fondu, sauf si une [transition](transitions-cycles.md) lui donne
  un autre pourcentage. Une modification de largeur seule conserve le
  sens entrant ou sortant du mouvement.
- En mode sortant, la fin du pas précédent vise le niveau du pas nul.
  En mode entrant, la montée du pas suivant part du niveau du pas nul.
  Le voisin immédiat sert de repère, même si plusieurs pas consécutifs
  ont une durée nulle. Au bouclage, un dernier pas nul fournit donc le
  départ du premier pas entrant. Un premier pas nul fournit la cible du
  dernier pas sortant. Un intervalle de durée nulle ne produit aucune
  trame qui lui soit propre.

Modifier la définition du motif conserve les réglages par numéro. Si un
pas disparaît, sa largeur devient dormante, reste en mémoire et réserve sa
place parmi les deux réglages. Sa durée n’est plus retranchée du tour
courant. Elle redevient effective au retour du pas. Le partage des pas
libres suit leurs nouvelles durées source.

| Repère des largeurs | Situation | Durées utilisées |
| --- | --- | --- |
| `ON` | Au moins un réglage présent et applicable | Largeurs imposées et partage proportionnel |
| `KEEP` | Tous les pas réglés sont absents | Durées source |
| `HOLD` | Le motif vient de passer à deux pas, tous deux réglés, sans couvrir tout le tour | Durées source jusqu’à correction |

Le repère `HOLD` indique une suspension des **largeurs**. La lecture et
les transitions se poursuivent. Pour sortir de cet état, retirer l’un
des réglages, compléter le tour ou rétablir un troisième pas. Cette règle
permet de conserver les liens des cues existantes sans déplacer les
réglages d’un numéro vers un autre.

## Appliquer et annuler

```text
PROGEDIT révision PCSTEP ABS|REL attribut i WIDTH n|OFF [FEATURE|FILTER liste] [ACTIVE] [MULTI]
PROGEDIT révision PCSTEP ABS|REL attribut ALL WIDTH OFF [FEATURE|FILTER liste] [ACTIVE] [MULTI]
```

Le numéro i va de 1 à 64 et n de 0 à 100 fois la mesure effective
de chaque cible. Le maximum absolu est de 6 400 %. Les entiers s’écrivent
sans signe ni zéro initial. Le programmeur applique les
[mêmes filtres que pour les transitions](transitions-cycles.md).
La couche sélectionnée et l’état actif ou inactif restent distincts.

Chaque geste accepté donne une seule révision et une seule annulation.
Une erreur sur une cible refuse la totalité du geste.

- Réécrire une largeur sur le même pas la remplace. Une troisième largeur
  distincte est refusée. La somme des deux fractions enregistrées, y
  compris celles des pas absents, ne peut jamais dépasser un tour.
- Toute nouvelle largeur exige un pas existant. Un `i WIDTH OFF` sur un
  pas disparu est permis si son réglage est encore en mémoire sur chaque
  cible concernée. `ALL WIDTH OFF` efface les deux largeurs et conserve
  les transitions. Une largeur numérique avec `ALL` est refusée.
- En sélection hétérogène, chaque affectation utilise sa mesure courante.
  La lecture du premier appareil ne garantit ni la compatibilité des
  autres ni une place libre sur chacun.
- Le journal conserve la commande intérieure. `STORE` et `UPDATE` capturent
  les réglages actifs. Une nouvelle affectation `CYCLE` repart des durées
  source. Une annulation de largeur seule conserve la position du cycle
  libre, même après un changement de vitesse.
- Le moteur conserve les journaux antérieurs. Chaque moteur qui rejoue
  le nouveau geste doit prendre en charge `PCSTEP … WIDTH`. Les
  [ondes à deux pas](pas-ondes.md) gardent leurs propres commandes.

## Lecture des réglages

La requête `PCSTEPVIEW` reste celle des transitions. Les cellules sans
largeur locale et celles des ondes restent identiques. Les cellules de
cycle avec une largeur mémorisée ajoutent trois champs après `IN` ou `OUT`.

```text
PROGEDIT 4 PCSTEP ABS DIM 1 WIDTH 75
OK PCSTEP ABS DIM 1 WIDTH 75
PROGEDIT 5 PCSTEP ABS DIM 3 WIDTH 100
OK PCSTEP ABS DIM 3 WIDTH 100
PCSTEPVIEW 7 6 1 1 ABS 1 DIM
OK PCSTEPVIEW #7 6 1 1 0 ABS 1 DIM@C8@1@4@4@1000@300@0@LIN@-@-@OUT@W1:75/4:300,3:100/4:200@ON@3/16
```

1. Le champ `W` énumère une ou deux largeurs en ordre croissant de pas,
   sous la forme `i:n/Mref:duréeSource`, séparées par une virgule.
   La durée source est la somme du maintien et du fondu en ms, ou `-`
   pour un pas disparu.
2. Le repère vaut `ON`, `KEEP` ou `HOLD`.
3. La fraction effective du tour est réduite et comprise entre `0/1`
   et `1/1`. Elle vaut `-` si le pas demandé n’existe pas. La largeur à
   afficher en pourcentage d’un battement vaut cette fraction multipliée
   par 100 et par M courant.

Sur la feuille, `SURFLAYER WIDTHINFO` et `WIDTHINFOREL` montrent les
réglages absolus et relatifs. La cellule `1:C8:W1/75/4+3/100/4:4:4:ON`
donne l’activité, le motif, les réglages `i/n/Mref` séparés par `+`, le
nombre de pas, la mesure effective et le repère. Sans réglage local, le
cycle garde une cellule vide `-`. La couche historique `WIDTH` reste
inchangée. `PATTERNVIEW MOTION` annonce `MIXED` si une réaffectation
ordinaire ferait perdre une largeur, même dormante.

## Preuve de recette

Les signatures historiques et la [forme Q](transitions-cycles.md) restent
inchangées sans largeur locale. Dès qu’une largeur est mémorisée,
`COOKPROOF` écrit `Xmotif:W` suivi de 34 caractères Base64 URL sans
remplissage. Ces 25 octets utilisent l’ordre de poids fort en premier.

| Octets | Entier non signé |
| --- | --- |
| 0 à 3 | `(angle << 18) \| (base << 9) \| écart`, trois angles de 0 à 359 |
| 4 à 5 | `(maître << 11) \| taux`, mêmes codes et bornes que Q |
| 6 à 9 | `(centiBPM << 7) \| mesureExplicite`, mêmes bornes que Q |
| 10 à 17 | Mot de transition Q, zéro admis pour une affectation sans transition locale |
| 18 à 24 | Deux champs de 27 bits aux décalages 27 puis 0 |

Chaque largeur occupe `(i << 20) | (Mref << 13) | n`. Le premier champ
est obligatoire. Le second vaut zéro s’il est libre. Vérifier les bornes
de i et Mref de 1 à 64, de n de 0 à 100 × Mref, l’ordre strict et la somme
des fractions au plus égale à un. Les bits inutilisés des entiers et de la
fin du texte Base64 doivent être nuls. Les repères et fractions effectives
se déduisent du motif lu séparément. Une définition de motif peut donc
changer sans modifier le champ W de ses affectations.

- `X1:WAAAAAAAAAAAAAAAAAAAAAAAAAIIAAAAAAA` encode une largeur nulle sur
  le pas 1 sous une référence de deux battements, horloge libre native,
  phase nulle et aucune transition locale.
- `X8:WAAAAAAAAAAAAACQCABlQAAAAAIQCWDCAZA` reprend les deux largeurs du
  premier exemple, avec une transition commune à 35 %, le pas 1 sur Off
  et le pas 3 à 20 %.
