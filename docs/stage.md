# Calcul et limites de l’implantation 3D

Le [guide de conduite](scene3d.md) décrit les gestes et l’édition. La vue reçoit le patch, les positions et la trame de sortie du pupitre. Le calcul reste local, en Python et Tk, sans service de rendu, appareil ni commande de conduite supplémentaire.

## Données et portée

Le témoin du pupitre fournit les 512 octets de l’univers choisi. Les niveaux utilisés sont ceux du témoin après le traitement du moteur. Le témoin ne renseigne pas sur la réception physique par les projecteurs. Une capture manquante, périmée ou mal formée éteint les contributions lumineuses. Le dernier patch valide peut encore servir de repère.

Le plan et les niveaux suivent deux flux distincts. Le pupitre interroge normalement le plan toutes les deux secondes et le redemande après une édition de position. Un changement d’univers ou de patch peut donc provoquer un bref délai de chargement. L’ID est recherché parmi les 512 départs physiques possibles de l’univers. Le calcul des volumes et des taches porte sur les 32 départs de la page active. Les [cellules GDTF](gdtf-cells.md) comptent chacune comme une ligne. Les autres pages et univers n’éclairent pas la scène affichée.

Chaque appareil possède un point de suspension et un axe. Les montages fournis par le spectacle priment sur les poses MVR. Quand un placement importé dépasse les limites, un avertissement indique le recours à un placement de substitution. La matrice du fichier source reste conservée par le moteur. En l’absence de pose exploitable, la vue consulte l’ancien plan local, puis distribue les têtes en rangées de huit à 5,4 m de haut. Les ponts dessinés au-dessus des rangées automatiques servent de repères. Une implantation importée complète n’ajoute aucun pont fictif.

## Du canal au faisceau

Les profils intégrés et les modes personnalisés partagent le [décodage du patch](personnalites.md). Une valeur simple est étendue sur 16 bits par multiplication par 257. Pour un canal fin, la valeur vaut 256 fois le poids fort plus le poids faible, même si les adresses sont éloignées. Dans le tableau, chaque variable notée v est ramenée dans l’intervalle de 0 à 1.

| Attribut | Convention de l’aperçu |
|---|---|
| DIM | Intensité du blanc ou multiplication des composantes colorées. Le dimmer virtuel d’un pixel déjà appliqué par le moteur ne s’applique qu’une fois |
| R, G, B, W, A, LIME, UV | Composition additive indicative puis écrêtage |
| C, M, Y | Atténuation du rouge, du vert et du bleu |
| CTO et CTB | Le chaud réduit le vert et le bleu. Le froid réduit le rouge et le vert |
| PAN | Ajout de −135° à +135° à l’azimut de montage |
| TILT | Ajout de −35° à +35° à l’inclinaison, résultat limité à ±55° |
| ZOOM | Facteur 0,45 + 1,35 × v, ou 1 si absent |
| IRIS | Facteur 1 − 0,8 × v |
| FROST | Élargissement de 1 à 1,45, diffusion du bord et baisse de l’éclat central |
| FOCUS | Bord progressivement plus net |
| GOBO, GOBO2 | Codes normalisés et, si demandé, projection de découpes synthétiques sur le sol |
| GOBOROT, GOBOROT2 | Orientation illustrative indépendante de chaque roue, 360° × v sans animation |
| SHUTTER, STROBE | Code normalisé affiché, sans obturation ni clignotement |

La tangente du demi-angle vaut 0,16 multiplié par les facteurs de zoom, d’iris et de diffusion. L’ouverture annoncée est l’angle total. Pour ce modèle standard, la pente maximale vaut 0,4176. Même à 55° d’inclinaison, les génératrices coupent encore le plan du sol. Un [profil optique local](optique.md) peut modifier les axes et l’ouverture. La pente du profil, iris et diffusion inclus, est plafonnée à tan(30°) et l’inclinaison totale à ±55°. La vue signale chaque limitation.

Le volume utilise 24 rayons par anneau et trois à neuf couches selon la charge. Les rayons sortants s’arrêtent aux parois latérales virtuelles. Les empreintes au sol sont calculées séparément. Les contributions s’ajoutent indépendamment sur les canaux rouge, vert et bleu avant saturation à 255. L’ordre des projecteurs n’influe pas sur ce mélange. En vue de face, le sol apparaît de profil.

## Empreinte et pénombre

Pour une hauteur z, une inclinaison α et une pente k, on pose `A = cos²(α) − k² sin²(α)`. Les limites de l’aperçu garantissent une valeur strictement positive. L’intersection du cône avec le sol donne une ellipse. Les distances suivantes sont mesurées dans le plan du sol à partir de la verticale de la tête.

| Grandeur | Valeur géométrique |
| --- | --- |
| Point visé, sur la direction du pan et de l’azimut | `z tan(α)` |
| Centre de l’ellipse sur cette même droite | `z sin(α) cos(α) (1 + k²) / A` |
| Demi-axe longitudinal | `z k / A` |
| Demi-axe transversal | `z k / √A` |

Pour chaque ligne de l’image, le calcul retrouve la droite du sol correspondante puis coupe chaque ellipse à cette profondeur. Les intervalles s’arrêtent au bord du plateau. Un pixel compte si son centre tombe dans l’intervalle. La sélection par toucher utilise la projection inverse et les coordonnées de l’ellipse à pleine précision. Les très petites taches disposent aussi d’une cible de prise de 12 pixels de rayon dans le plan au sol.

Le calcul de surface transforme l’ellipse en disque unité et le rectangle du plateau en parallélogramme. Chaque côté est partagé aux intersections du cercle. La somme des triangles intérieurs et des secteurs circulaires extérieurs donne l’aire commune. Cette valeur ne dépend ni du zoom, ni des pixels, ni de la couleur. Une fraction inférieure à `10⁻¹²` est ramenée à zéro, avec la même tolérance près de la couverture complète. Le contour d’aide dessiné sur la sélection utilise 96 points, complétés aux intersections des bords.

La pénombre utilise six à 42 ellipses emboîtées avec une progression lissée `t²(3 − 2t)` du bord vers le cœur. Le focus et la diffusion règlent la largeur de cette transition. La surface projetée s’accroît avec l’inclinaison. Pour garder les mélanges lisibles, le rendu applique au sol le facteur indicatif `min(1, 5/z) × A^0,75 / (1 + 0,6 × FROST)`, avec FROST entre zéro et un. La référence de cinq mètres est une convention d’affichage. Les incréments sont calculés par différence de niveaux cumulés arrondis pour conserver les faibles valeurs.

Les volumes sont schématiques. Le modèle ne caractérise ni les optiques et roues propres au constructeur, ni les ombres, obstacles, réflexions, prismes, mouvements mécaniques, roulis, atténuation atmosphérique et mesures en lux. Les codes de température de couleur ne représentent pas une mesure en kelvins. Pour l’export des axes et des matrices, voir les [limites MVR](formats.md).

## Projection des gobos fictifs

La [convention de la vue 3D](scene3d.md) définit six motifs synthétiques et deux secteurs sans découpe. La simulation est facultative. Les secteurs ouverts ou inconnus et les canaux absents conservent le faisceau existant. Les motifs n’affectent que la contribution au sol de leur projecteur. Les têtes, les volumes, l’ellipse d’aide et la surface géométrique restent inchangés. Les deux vignettes indiquent les roues séparément, de face, sans le pan ni l’inclinaison du projecteur.

Soit θ la somme de l’azimut de montage et du pan, α l’inclinaison, k la pente du cône et H la tête à la hauteur z. Les ouvertures sont des polygones convexes dans un disque de rayon un. Après rotation dans le plan optique, un sommet de coordonnées u et v définit un rayon dans la base suivante.

| Vecteur | Composantes X, Y, Z |
|---|---|
| Axe D | sin θ sin α, −cos θ sin α, −cos α |
| Droite U | cos θ, sin θ, 0 |
| Vers le public V à azimut nul | sin θ cos α, −cos θ cos α, sin α |

Le point sur le sol est `H + z (D + k u U + k v V) / (cos α − k v sin α)`. L’origine du dessin tombe donc sur la visée, même si l’ellipse est décentrée. À angle constant les côtés droits restent droits sous la projection. Les ouvertures sont découpées au plateau avant projection caméra, y compris pour les rayons extrêmes qui dépassent la salle.

Le calcul réunit les ouvertures de chaque roue et garde leur intersection lorsque les deux sont actives. Il estime la pénombre par une moyenne de rayons voisins autour du point considéré. Le rayon de prélèvement dans le disque vaut `0,085 (1 − FOCUS)² + 0,16 FROST`, les deux contrôles étant ramenés entre zéro et un. Les décalages sont identiques sur les deux roues. La moyenne est arrondie séparément pour chaque composante avant addition des projecteurs. Cette convention de diffusion est illustrative. Elle ne reproduit pas la distance focale ou les plans mécaniques de roues réelles.

## Navigation et charge graphique

La perspective tourne autour du plateau avec une élévation de 4 à 90°. Les vues orthogonales de face et de dessus conservent l’échelle indépendamment de la profondeur. Le cadrage prend les huit coins de la salle comme limites, en prévoyant la hauteur des supports. Un glissé d’au moins cinq pixels annule le clic même si le pointeur revient au départ. Une tête a un rayon de prise d’au moins dix pixels. Les étiquettes secondaires sans espace libre sont omises.

Le moteur de dessin conserve une seule génération de géométrie. Les variations d’intensité et de couleur peuvent réutiliser les mêmes tranches. Le calcul des lumières vise au plus 165 000 pixels pendant les mouvements et 640 000 au repos, avec réduction entière de résolution. Il tient aussi compte de la somme des surfaces des rectangles englobant les empreintes visibles, pour limiter le coût des recouvrements au zoom. Tk remet ensuite l’image à la taille de la zone. Une reprise plus fine est demandée après 220 ms sans changement. Les repères et le pointeur restent à la résolution de la fenêtre. Les dimensions du poste et la charge du pupitre influent sur la cadence.

Avec les gobos fictifs, le choix d’échelle tient aussi compte de la hauteur visible multipliée par le nombre d’ouvertures et de la largeur des lignes à masquer. Chaque roue comporte au plus cinq ouvertures de douze sommets au maximum. La diffusion emploie quatre ou huit échantillons en fonction de la charge. Pour une mise au point nette ou une forte charge, une seule coupe centrale suffit au dessin. **Bords simplifiés** avertit quand la vue réduit ainsi la diffusion des découpes. La pénombre du cône reste active. Les lignes de masque conservées pour la dernière image sont limitées à 4 Mio par fenêtre, selon la taille des entiers et des tuples Python. Les tampons de travail, la scène et les images Tk s’y ajoutent. Un dépassement de ce budget provoque un recalcul au prochain dessin.

## Validation et sauvegarde

La consultation `SCENE univers` retourne le patch et les positions dans la même réponse, terminée par `revision=N`. L’écriture attend une correspondance entre moteur, univers, patch, ID et révision du formulaire. Une réponse incomplète, une révision antérieure, une adresse occupée deux fois ou des poses contradictoires pour une même révision bloquent l’édition. La reprise d’un moteur invalide la révision du formulaire même si le numéro est réutilisé.

L’envoi prend l’une des formes suivantes.

```text
SCENEEDIT N POSITION id x y z azimut inclinaison
SCENEEDIT N POSITION id RESET
```

Le moteur contrôle la révision avant l’écriture. La fenêtre attend l’accusé `OK POSITION` puis relit le plan à la révision suivante et compare les coordonnées. En cas de refus ou après cinq secondes sans confirmation, elle suspend l’écriture jusqu’au prochain relevé. Elle ne renvoie aucune requête d’édition automatiquement. Seule la commande `POSITION` rejoint le journal du spectacle. Elle suit l’ID au réadressage.

Le fichier facultatif `lanterne-scene-v1.json` fournit les anciennes positions liées à l’univers, l’ID, l’adresse et la personnalité. Pour incorporer une position héritée dans le spectacle, la confirmer par **Enregistrer** dans le pupitre. Seule la vue autonome sans moteur écrit encore ce fichier. Elle vérifie sa version, ses clés, ses bornes et sa taille maximale de 2 Mio, puis utilise un fichier temporaire dans le même répertoire et un remplacement atomique. Un fichier illisible ou modifié depuis l’ouverture bloque le remplacement. L’historique autonome conserve jusqu’à 64 changements dans la fenêtre.

## Vérification locale

Avec le moteur optimisé construit et le dossier temporaire du projet disponible, lancer depuis la racine du projet sur macOS ou Linux.

```sh
TMPDIR="$PWD/.tmp" python3 -B tests/scene3d.py
TMPDIR="$PWD/.tmp" python3 -B tests/scene_masks.py
TMPDIR="$PWD/.tmp" python3 -B tests/scene_optics_ui.py
```

Le test ouvre Tk masqué et utilise des spectacles fictifs. Il vérifie les projections, le cadrage et le zoom au pointeur, les têtes et taches superposées, la navigation de l’adresse 1 à l’adresse 512, les couleurs et les angles limites. Il compare les masques de sol à 945 000 tests de rayon indépendants, y compris en perspective, puis contrôle les coins et la tangence aux bords. Une scène de 32 faisceaux larges superposés au zoom maximal borne le nombre de tranches conservées et publie la durée de calcul locale.

Le banc exerce aussi une panne de remplacement du fichier local, la fermeture de la fenêtre et la libération des images. Le pupitre relié au moteur optimisé par ses flux standard permet de vérifier une révision périmée, l’annulation ciblée et l’intégrité des 512 octets avant et après l’édition. Ces essais ne qualifient ni un poste graphique particulier ni une chaîne physique de sortie.

Le second banc vérifie les 65 536 codes de roue et remonte des pixels du sol jusqu’aux ouvertures pour comparer les trois composantes avec le dessin. Il contrôle l’orientation aux deux limites d’inclinaison, la combinaison des roues, les trames absentes et rétablies, une rotation au poids faible et son annulation. Les mesures sur 32 doubles gobos en mouvement et au repos portent sur le calcul des pixels pour une vue de 1 920 × 1 080, hors affichage par Tk.
