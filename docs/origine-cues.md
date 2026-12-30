# Retrouver l’origine des valeurs d’une cue

`TRACKVIEW` permet de répondre à une question de programmation. Si la cue est lancée avec les données actuelles du spectacle, quelles valeurs la séquence va-t-elle réclamer et d’où viennent-elles ?

L’analyse suit l’ordre numérique des cues. Elle distingue l’absolu et le [décalage enregistré](relatif.md) d’un même attribut. Une valeur peut venir d’une cue ancienne et son décalage de la cue choisie. Les deux reçoivent les temps de la cue choisie.

Pour connaître le niveau effectivement émis et son propriétaire au milieu des autres séquences, utiliser `TRACE appareil attribut`. Une modification du spectacle peut changer la cible d’un prochain GO pendant que la piste joue encore la cible précédente.

## Consulter une cue

`TRACKVIEW 3:12 1 99 0 21` demande la cue 12 de la séquence 3, pour les appareils 1 à 99 inclus. Le zéro désigne la première ligne. Le nombre 21 identifie la requête. Il n’est pas nécessaire de sélectionner les projecteurs dans le programmeur. La lecture ne lance ni la cue ni ses liens, ne modifie aucune piste et conserve le journal, l’annulation et le rétablissement.

Voici un exemple de résultat pour cette demande.

| Appareil | Attribut et couche | Origine | Valeur | Temps retenus |
|---|---|---|---|---|
| 2 | PAN absolu | Hérité de la cue 8, recette 4, groupe 5 | Preset 7 à 200 décalé de −1, soit 199 | Partie 2, fondu 250 ms sans délai |
| 2 | PAN relatif | Saisi dans la cue 12 | 0 explicite | Partie 2, fondu 250 ms sans délai |
| 6 | DIM absolu | Barrière dans la cue 12 | 65 535 | Coupure après 20 ms |

Les appareils sans contribution dans la plage demandée sont omis. En suivi désactivé, les contributions abandonnées depuis la cue immédiatement précédente restent visibles comme libérations.

### Interpréter l’état

| État | Lecture |
|---|---|
| `LOCAL` | La cue consultée fournit la valeur gagnante de cette couche. Elle peut provenir d’une saisie, d’une recette ou de son calcul figé. |
| `TRACK` | Le suivi est actif. La ligne identifie la dernière cue ayant écrit cette couche. Cette cue peut précéder de plusieurs numéros la voisine immédiate. |
| `BLOCK` | La cue réécrit explicitement la même expression que celle qui serait héritée. Une modification de la cue d’origine ne traverse plus cette barrière. |
| `DROP` | Le suivi est coupé. La cue précédente fournissait cette couche et la cue consultée la laisse libre. L’expression et le niveau indiquent ce qui disparaît. |

**Un zéro explicite reste une valeur.** Un décalage à zéro peut masquer une correction précédente. Quand `ONLY` rétablit l’état à la cue suivante, il peut y laisser un zéro explicite si la couche n’existait pas auparavant. Une libération signifie que la séquence cesse de réclamer la couche. Le calcul compare deux voisines de la feuille. Un saut depuis une autre cue en lecture peut libérer d’autres attributs.

La barrière est une propriété vérifiable de l’état actuel du spectacle. Le stockage des valeurs de cue ne permet pas d’attribuer avec certitude leur écriture à `BLOCK`, `ONLY`, une copie ou une saisie répétée. Quand la valeur précédente change, la même écriture locale peut passer de `BLOCK` à `LOCAL` sans que sa cible ait changé. Deux presets distincts au même niveau restent deux expressions différentes. La comparaison tient aussi compte de la phase et de l’horloge des motifs. Une valeur matérialisée à partir d’un preset peut toujours rester liée à ce preset.

### Sources et temps

- `MANUAL` représente une écriture explicite, y compris les valeurs matérialisées. `USE … COPY` est lu comme un nombre sans lien. La référence d’un preset lié reste lisible avec son numéro et son décalage. Le modèle actuel des presets ne conserve pas de nom textuel.
- `ROW` donne la ligne de [recette](recettes.md) et son groupe actuels. Les lignes s’appliquent par numéro croissant, puis les saisies explicites de cette même cue prennent le dessus pour chaque couche. Seule la source gagnante apparaît.
- `COOKED` indique que l’affectation entre appareil et preset a été figée. Le lien au preset subsiste. Le calcul enregistré ne conserve pas la ligne et le groupe d’origine. Les déduire des lignes actuelles pourrait être trompeur après une modification.
- Les [temps individuels](parts.md) `KEY` priment sur la partie `PART` puis sur les temps généraux `CUE`. Un temps nul s’applique même s’il remplace un fondu long. Une ligne `DROP` n’a aucun temps cible.
- L’analyse montre les valeurs avant fusion, priorité, faders, corrections du programmeur, routes, calibration et conversion DMX. `PHASER` et `CYCLE` désignent des valeurs dynamiques. Leur niveau dépend d’horloges qui ne sont pas échantillonnées pendant la lecture.

## Contrat de la commande

```text
TRACKVIEW séquence:cue premier_ID dernier_ID début requête
```

Les identifiants valent de 1 à 65 535, avec les deux bornes incluses et dans l’ordre. L’adresse complète est obligatoire. `début` est un entier non signé de 32 bits à partir de zéro. `requête` est un entier non signé de 64 bits. Chaque nombre est écrit en chiffres décimaux sans signe. Une plage sans correspondance et un départ au-delà de la dernière ligne donnent une page vide.

Le pupitre reçoit une seule ligne. L’exemple précédent donne, pour une révision fictive 172, la réponse suivante.

```text
OK TRACKVIEW #21 cue=3:12 first=1 last=99 tracking=ON previous=8 seqname=- cuename=46696E fade=0 delay=20 start=0 total=3 2@PAN@ABS@TRACK@8@ROW@4@5@P7:-1@199@2@250@0@PART 2@PAN@REL@LOCAL@12@MANUAL@-@-@0@0@2@250@0@PART 6@DIM@ABS@BLOCK@12@MANUAL@-@-@65535@65535@0@0@20@CUE revision=172
```

`previous` indique la voisine précédente ou `-`. Les noms de séquence et de cue suivent le codage UTF-8 hexadécimal des [libellés](parts.md), jusqu’à 80 octets avant conversion. Le tiret marque un nom absent. Ici `46696E` donne « Fin ». Les durées de l’en-tête sont celles de la cue entière. Les lignes suivent l’ordre des ID croissants, des attributs en ordre lexical ASCII, puis `ABS` avant `REL`.

```text
appareil@attribut@couche@état@cue_origine@source@ligne@groupe@expression@niveau@partie@fondu@délai@origine_temps
```

- Chaque ligne a 14 champs. La couche `REL` décrit la valeur enregistrable de `ADJUST`. La correction directe appelée `REL` dans le programmeur est exclue.
- L’origine vaut le numéro de cue courant pour `LOCAL` et `BLOCK`, un numéro antérieur pour `TRACK` et le numéro précédent pour `DROP`. Ligne et groupe valent `-@-` hors d’une recette `ROW`.
- Une expression est un entier, une référence comme `P7:-1`, `PHASER` en absolu ou `CYCLE` suivi du numéro de motif. Le niveau résolu est compris entre 0 et 65 535 en absolu, entre −65 535 et 65 535 en relatif. Le décalage signé d’une référence est appliqué avant saturation. Les effets dynamiques portent `-` au champ niveau.
- Le numéro de partie est compris entre 1 et 32, ou vaut 0 hors partie. `KEY` peut s’appliquer à une clé avec ou sans partie. Les durées sont en millisecondes de 0 à 4 294 967 295. Pour une libération, les quatre derniers champs valent `0@-@-@-`.

### Pagination et cohérence

Chaque page contient au plus 64 lignes et la réponse complète tient sous 8 192 octets. `total` compte les couches, libérations comprises, dans la plage demandée. Pour poursuivre, ajouter le nombre de lignes reçues à `start` et choisir un autre numéro de requête. Vérifier l’adresse, les bornes, le numéro de requête et la révision avant de joindre les pages. Si la révision change, reprendre la lecture à zéro. Une erreur porte `ERR TRACKVIEW #requête` quand ce numéro est lisible.

Le moteur expose `Engine::tracking_view(&self, words)` avec le verbe inclus. L’éditeur ajoute la révision à la réponse. Le calcul reprend les mêmes affectations ordonnées que la lecture lumière. Une première passe compte les clés uniques dans une table de 16 octets par ID demandé, au plus 1 Mio. Une seconde conserve au plus 64 couples avant/après. La durée dépend des cues et des groupes à parcourir. Aucune recherche de provenance ne s’ajoute au rendu des trames.

## Vérification

`cargo test --offline --locked --test tracking_view` couvre les deux couches, les noms, les durées nulles, les groupes modifiés, les références réaffectées, les calculs figés, `ONLY`, `BLOCK`, les changements d’adresse, l’historique, les motifs, les limites et les pages. Les essais comparent aussi les trames calculées, la position des pistes et les notifications lumière et vidéo en attente avant et après une lecture valide ou refusée. Ils utilisent un spectacle synthétique en mémoire.
