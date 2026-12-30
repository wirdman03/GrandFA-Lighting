# Accel et Decel sur un cycle lié

Sur un `CYCLE` de 2 à 64 pas, **Accel** règle le départ d’un niveau et
**Decel** l’arrivée sur ce niveau. Le trajet 3 → 1 d’un motif de trois
pas utilise donc Accel 3 et Decel 1. Cette règle vaut dans les deux sens
de [transition](transitions-cycles.md). Elle reste la même si le motif
passe par zéro ou si les deux niveaux sont négatifs.

Ces réglages appartiennent à l’affectation d’un attribut sur un appareil.
Ils suivent le motif sans modifier sa définition, sa phase, son horloge,
sa [mesure](mesure-programmeur.md), sa vitesse ou ses
[largeurs](largeurs-cycles.md). Une cue déjà enregistrée conserve ses
propres réglages. Une modification ultérieure de la définition du motif
continue de concerner toutes les affectations liées à ce motif.

**Un réglage en direct peut déplacer la lumière immédiatement.** Essayer
en aveugle si nécessaire. En particulier, le mode Free peut sortir de
l’intervalle entre les deux niveaux, y compris à `F0`.

## Au pupitre

1. Sélectionne les appareils concernés. Sous **Phaser Steps**, choisis
   **Abs** ou **Rel** puis **Accel** ou **Decel**. Utilise les flèches ou
   touche le numéro de pas. Changer de pas ne déclenche pas **Single Step**.
2. Touche le nom de l’attribut. La ligne sous **Proportional** et **Free**
   montre la valeur commune et les exceptions du premier appareil. **A16**
   indique le départ du pas 16. **D1** indique l’arrivée au pas 1. Une
   étoile marque un réglage mémorisé hors du cycle actuel.
3. Touche une exception pour aller à ce pas sans valider la saisie.
   Rouvre l’attribut. La touche **All · valeur** en haut copie la valeur
   commune dans la saisie pour libérer une exception. La touche **All**
   en bas vise tous les pas de la couche et retire ses exceptions. Pour
   libérer seulement le pas choisi, laisse la touche du bas éteinte.
4. Vérifie la portée, le mode et le pas dans le titre avant **Please**.
   **Off** rétablit la pente d’origine. Il occupe une exception si la
   valeur commune est différente. Une troisième exception est refusée.
   **Échap** abandonne la saisie.
5. Dans **Fixture**, choisis **Accel**, **Decel**, **AccelRel** ou
   **DecelRel**. La lecture résumée donne par exemple `P0 +2*` quand la
   couche contient deux exceptions dont au moins une en mémoire. Touche
   **Steps** pour lire les deux premiers pas séparément. Au-delà du pas 2,
   un appui supplémentaire suit le pas en cours d’édition. Ce mode
   **Follow** est également disponible dans les [réglages de la feuille](reglages-feuille.md).
   Si le pas est absent, la feuille affiche un tiret ou l’exception
   marquée d’une étoile. La carte Dimmer conserve la lecture résumée.

## Comparer deux appareils sur le même motif

Exemple de commandes de préparation du spectacle et d’écriture gardée
sur un éditeur neuf, de révision initiale 0.

```text
PATCHSET 1:1:1:DIM16 2:1:3:DIM16
SELECT ALL
PATTERN 8 0:100:300:IN 60000:0:400:OUT 30000:0:400:EASE
CYCLE DIM 8 0 0 FREE
SELECT 1
PROGEDIT 5 PCSTEP ABS DIM 1 ACCEL P0
```

Le premier pas maintient le niveau 0 pendant 100 ms, puis rejoint
60 000 en 300 ms. À 250 ms, l’appareil 1 donne 30 000 et le 2 donne
15 000. À 600 ms, les deux donnent 37 500. Le deuxième trajet est resté
intact. `PROGEDIT 6 PCSTEP ABS DIM 1 ACCEL OFF` rétablit exactement
la courbe source et son arrondi. Les instants sont relatifs au début
du cycle. En conduite, lire la révision courante avant chaque geste.

## Régler la pente

```text
PROGEDIT révision PCSTEP ABS|REL attribut i|ALL ACCEL|DECEL Pn|Fn|OFF [FEATURE|FILTER liste] [ACTIVE] [MULTI]
```

- `ABS` vise un cycle absolu et `REL` un cycle relatif. L’indice i commence
  à 1. L’entier n va de −100 à 200, sans signe plus, zéro initial, fraction
  ni zéro négatif. Les formes `P-100`, `P0` et `F200` sont valides.
- `ALL` définit la valeur commune de la couche choisie et retire toutes
  ses exceptions, y compris dormantes. L’autre couche reste intacte.
  `ALL ACCEL OFF` puis `ALL DECEL OFF` retirent toutes les pentes.
- Chaque affectation accepte **deux exceptions au total pour Accel et
  Decel réunies**. Un réglage différent de la valeur commune occupe une
  place. Si le réglage commun vaut `P0`, un `OFF` isolé en occupe une.
  Réappliquer `P0` sur cet indice libère la place. Une troisième exception
  est refusée sans éviction ni écriture partielle sur les autres cibles.
- Une réduction du motif conserve les exceptions des pas disparus. Elles
  comptent dans la limite, restent lisibles et redeviennent effectives
  au retour de leur indice. Un indice absent accepte uniquement le retrait
  de sa propre exception en réappliquant sa valeur commune.
- `FEATURE` et `FILTER` suivent les portées de `PCSTEP`. Par défaut, les
  cycles actifs et inactifs du programmeur courant sont concernés sans
  changement d’activité. `ACTIVE` limite aux actifs. `MULTI` vise les cycles
  actifs et ignore les ondes `PHASER`. Une onde ciblée sans `MULTI` refuse
  le geste et demande `PSTEP`. Une valeur statique ou absente est ignorée.
  Une sélection sans cycle applicable refuse le geste.
- La commande intérieure tient en 512 octets. Une révision périmée, une
  erreur d’indice ou de capacité sur une seule cible refuse tout le geste.
  Un succès journalise un seul `PCSTEP`, annulable et rétablissable. Une
  seconde écriture présentée à l’ancienne révision doit refaire sa lecture.

## Comprendre la courbe

Pour un trajet du niveau a au niveau b, les pentes se calculent sur le
temps du fondu ramené à l’intervalle [0, 1]. Ce modèle de Lanterne ne
prétend pas reproduire le calcul interne d’un autre pupitre.

| Réglage | Tangente au départ ou à l’arrivée |
| --- | --- |
| `Pn`, proportionnel | `(b − a) × (100 + n) / 100` |
| `Fn`, Free | `signe(b − a) × 65535 × (100 + n) / 100` |
| `OFF` avec l’autre extrémité réglée | `b − a` |
| Deux extrémités sur `OFF` | Courbe et arrondi d’origine du trajet |

Avec deux extrémités sur Off, le trajet suit sa courbe `LIN`, `IN`,
`OUT`, `EASE` ou `SINE`. Sinon le moteur emploie une interpolation
cubique d’Hermite, équivalente à une courbe de Bézier de points de
contrôle `a`, `a + Accel/3`, `b − Decel/3` et `b`. Un seul `P0`
explicite et l’autre extrémité sur Off donnent un trajet linéaire, même
sur une source `SINE`. Les deux extrémités proportionnelles gardent un
trajet monotone. À −100 la tangente est nulle. À 200 elle est triple.
En Free, l’échelle reste 65 535 même si l’écart signé dépasse cette valeur.
Des niveaux identiques restent constants.

Le niveau final de chaque couche est arrondi à l’entier le plus proche,
les demis s’éloignent de zéro. Le résultat est borné à 0…65 535 en absolu
ou −65 535…65 535 en relatif avant mélange. Ainsi −0,5 donne −1 en
relatif. Le calcul utilise des entiers, sans arrondi intermédiaire du temps.

Une pente ne crée aucun fondu sur un saut. Un pas de largeur nulle reste
instantané. Les extrémités suivent les voisins du motif, y compris au
retour vers le premier pas. Le mode [Single Step](pas-programmeur.md)
continue d’afficher le niveau brut. Une transition sortante joue le fondu
après le maintien du pas de départ. Une transition entrante le joue au
début du pas d’arrivée. Régler une pente ne change jamais cette convention.

## Lire les réglages

```text
PCSTEPVIEW ticket révision premier nombre ABS|REL i attribut…
```

Cette lecture passive du premier appareil conserve les contrôles de
`PCSTEPVIEW`, notamment le ticket, la sélection, la révision, la couche
et les 1 à 5 attributs distincts. Elle est limitée à 128 octets. Pour
l’exemple après la première édition, la requête `PCSTEPVIEW 7 6 1 1 ABS 1 DIM`
retourne la ligne suivante.

```text
OK PCSTEPVIEW #7 6 1 1 0 ABS 1 DIM@C8@1@3@3@1200@100@300@IN@-@-@OUT@S@-@1:P0@-@-
```

Si l’affectation contient une pente commune ou une exception, sa cellule
de cycle reçoit `@S@communAccel@exceptionsAccel@communDecel@exceptionsDecel`
après l’éventuel bloc `@W`. Une liste se lit par indice croissant, par
exemple `1:-,64:F-100`. Le signe `-` signifie Off ou liste vide selon le
champ. Un indice supérieur au nombre de pas désigne une exception dormante.
Sans pente mémorisée, la cellule est inchangée. La forme des ondes reste
celle de `PSTEPVIEW`.

Les feuilles `SURFLAYER` proposent `ACCEL`, `DECEL`, `ACCELREL` et
`DECELREL`. La cellule `1:C8:3:P0:1/-+3/F-100` indique un cycle actif,
le motif 8 à trois pas, une valeur commune P0 et deux exceptions. Le
préfixe `2` indique un cycle inactif. `1:C8:3:-:-` indique un cycle sans
réglage sur la couche lue. Une valeur statique ou absente donne `-`.
Une onde conserve sa cellule absolue, par exemple `1:H:P-100/F0`.
`PATTERNVIEW MOTION` signale `MIXED` si une réaffectation risquerait
d’effacer une pente, même dormante.

## Comparer les recettes

Dans `COOKPROOF`, une affectation de cycle contenant des pentes utilise
`XS` puis 44 caractères Base64 URL sans remplissage, soit 33 octets.
Les entiers sont non signés, octet de poids fort en premier. La couche
reste celle du lien lu. Les pas du motif se contrôlent séparément.
Quand le dernier réglage disparaît, l’écriture retrouve la forme X
historique ou ses variantes [Q](transitions-cycles.md) et
[W](largeurs-cycles.md) selon le reste des réglages.

| Octets | Contenu |
| --- | --- |
| 0 à 1 | Motif de 1 à 65 535 |
| 2 à 5 | `maître × 2²⁷ + angle × 2¹⁸ + base × 2⁹ + écart` |
| 6 à 10 | `taux × 2²⁹ + centiBPM × 65 + mesureExplicite` |
| 11 à 18 | Mot de transition Q, zéro permis |
| 19 à 25 | Mot de largeur W, zéro permis |
| 26 à 32 | Mot de pentes obligatoirement non nul |

Le maître vaut 0 en FREE, 1 en TC et 2 à 17 en SYNC1 à SYNC16. Les
trois angles vont de 0 à 359. La différence angle − base est un multiple
du PGCD de l’écart et de 360. Le taux vaut 0 à 1 600 en SYNC et zéro
ailleurs. Les 29 bits bas se divisent par 65. Le quotient est le tempo
en centièmes de BPM de 0 à 6 000 000 et le reste la mesure de 0 à 64.
Le zéro de chacun de ces champs conserve son sens natif.

Les 56 bits des pentes portent les deux valeurs communes sur 10 bits,
Accel au décalage 46 et Decel au décalage 36, puis deux exceptions de
18 bits aux décalages 18 et 0. Une exception contient la couche au bit 17
(0 Accel, 1 Decel), l’indice de 1 à 64 aux bits 16 à 10 et le code sur
10 bits. Off vaut 0, `Pn` vaut `n + 101` et `Fn` vaut `n + 402`.
Rejeter les codes supérieurs à 602, un indice illégal, une exception
égale à sa valeur commune, un ordre autre que strictement croissant
par couple (couche, indice), ou une place vide avant une place utilisée.
Une place libre a ses 18 bits à zéro. Les mots Q et W suivent leurs
règles de forme canonique, y compris les bits réservés.

| Motif 8, FREE natif, phases nulles, sans largeur ni transition locale | Preuve |
| --- | --- |
| Accel du pas 1 à P0 | `XSAAgAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAARlAAA` |
| Même réglage, Decel du pas 2 à F0 | `XSAAgAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAARlgmS` |

Sur 64 liens avec deux références signées complètes par lien, la réponse
de preuve tient dans 8 107 octets, en comptant deux identifiants de
20 chiffres et la fin de ligne CRLF. Un lecteur doit refuser une forme
inconnue ou non canonique avant de confirmer une comparaison.
