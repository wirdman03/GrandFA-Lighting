# Lire les plages DMX et les roues avant le patch

Une roue de gobos peut avoir plusieurs positions et plusieurs fonctions sur le même canal. Lanterne peut afficher les bornes de chaque position et garder l’ordre des octets de ce canal. L’inspecteur permet de les consulter et de proposer une association au [catalogue local](catalogue-gdtf.md). **Conserver le fichier d’origine** pour vérifier les plages, les roues et les libellés. Le spectacle et l’export générique conservent le plan des canaux sans recopier ces descriptions.

## Dans le pupitre

1. Choisir **Projecteurs → Importer un patch GDTF ou MVR…**. Sélectionner un mode GDTF ou une ligne de la scène MVR.
2. Ouvrir **Voir les plages DMX…**. Le sélecteur indique l’attribut GDTF, son équivalent Lanterne, la résolution, les offsets et la géométrie. Les offsets commencent à 1. Sur une [matrice de cellules](gdtf-cells.md), ce sont les offsets de la géométrie source avant répétition.
3. Choisir une ligne dans le tableau ou saisir une **valeur DMX** entière puis **Localiser**. Par exemple, saisir `32895` sur un canal de 16 bits. La recherche passe à la page correspondante, par groupes de 128 plages. Les deux bornes de chaque ligne sont incluses.
4. Lire dans le détail le départ de la fonction et celui de la plage, la fonction initiale, le nom de la roue et la position éventuelle. Le numéro de position commence à 1. Les barres de défilement permettent de lire les noms longs. Une case vide indique qu’aucun libellé ou lien n’est fourni.
5. Fermer le détail puis vérifier les ID, l’univers et l’adresse. La lecture des plages et **Annuler** n’envoient rien au moteur. L’ajout et les propositions d’association utilisent exactement l’analyse chargée en mémoire. Pour utiliser un fichier modifié depuis son ouverture, le rouvrir.

Sur un MVR, la ligne sélectionnée sert à lire le détail. L’ajout porte sur **toute la scène**. Si un mode est refusé, le pupitre pointe la première ligne à vérifier et désactive l’ajout. Les collisions entre appareils, les limites des univers et les ID sont encore contrôlés au moment de former le lot. Le moteur vérifie sa compatibilité avec le spectacle courant.

## Choisir une association

- Pour ajouter seulement les appareils, laisser la case **Proposer les plages au catalogue local après l’ajout** décochée et choisir **Ajouter le patch**. C’est le réglage de départ à chaque ouverture.
- Pour ajouter les appareils puis revoir les plages à conserver, cocher cette case et choisir **Ajouter le patch**. Le catalogue attend la réponse du moteur et doit vérifier le patch obtenu. L’ouverture de la fenêtre ne vaut pas accord d’enregistrement. Renoncer à l’association ne retire pas du patch les appareils déjà ajoutés.
- Pour des appareils en place, retrouver le fichier d’origine, choisir le mode et saisir les mêmes ID, univers et adresse, puis choisir **Associer au patch existant…**. Ce bouton propose le plan courant sans ajouter d’appareil. La case réservée à l’ajout n’a pas d’effet sur ce bouton. L’aperçu reste ouvert si une correction est nécessaire. Pour une scène MVR, reprendre la même numérotation à partir du premier ID ou conserver les ID numériques comme lors de l’import.

Une proposition porte sur le mode entier, cellules comprises, ou sur la scène MVR entière. Un GDTF simple conserve le même plan de canaux, avec ou sans cette option. Le patch seul ne permet donc pas de distinguer deux fichiers qui ont le même plan mais des plages différentes. Vérifier le fichier, le mode, les adresses et les libellés avant de confirmer dans le catalogue. Reprendre cette vérification après tout changement de personnalité.

Si l’inspecteur signale un refus des plages **après une demande d’ajout**, lire d’abord le retour du moteur. Un montage ambigu pour le catalogue peut rester valide pour le patch. Si l’ajout a réussi, utiliser **Associer au patch existant…** pour réexaminer les plages au lieu de recommencer l’ajout. L’inspecteur ne réexpédie jamais de lot à la suite d’un refus du catalogue.

## Interpréter les bornes

Dans `DMXFrom`, le nombre après la barre indique un nombre d’octets. Ainsi, `1/2` est la valeur 1 codée sur deux octets. Pour passer d’un octet à deux, le codage ordinaire répète l’octet et le suffixe `s` le décale vers le poids fort. [GDTF 1.2, tableau 1, type DMXValue](https://gdtf-share.com/help/developers/gdtf_1_2/file-format-definition/index.html).

| Départ indiqué | Départ sur 16 bits | Octets fort puis faible |
|---|---:|---|
| `1/2` | 1 | `00 01` |
| `128/1s` | 32 768 | `80 00` |
| `128/1` | 32 896 | `80 80` |
| `255/1s` | 65 280 | `FF 00` |
| `255/1` | 65 535 | `FF FF` |

Le premier départ est zéro. Chaque nouvelle fonction termine la précédente une unité avant son propre départ. La dernière va jusqu’au maximum du canal. Les sous-plages suivent la même règle à l’intérieur de leur fonction. Ainsi, si `128/1s` et `128/1` se suivent sur 16 bits, la première plage couvre exactement 32 768 à 32 895. Lorsqu’un départ est omis, l’aperçu emploie la valeur par défaut `0/1`. [GDTF 1.2, tableaux 58 à 61](https://gdtf-share.com/help/developers/gdtf_1_2/file-format-definition/index.html).

La ligne **niveau** exprime le domaine interne immédiatement avant la conversion en DMX. Sur 16 bits, ces valeurs coïncident avec les bornes DMX. Sur 8 bits, le moteur arrondit le niveau par `(niveau + 128) // 257`. La position DMX 128 correspond donc aux niveaux 32 768 à 33 024. Le mélange, les masters et les calibrations peuvent modifier une valeur programmée avant cette conversion. Le détail ne prédit ni la lumière produite, ni une couleur mesurée, ni la position mécanique du projecteur.

Après association, le [sélecteur du programmeur](plages-programmeur.md) permet de retrouver les codes et de les comparer à la capture DMX.

## Comparer les limites du maître

Dans [Fonctions GDTF…](gdtf-avant-remplacement.md), la comparaison d’une condition porte sur sa référence, sa résolution et ses deux bornes inclusives après conversion. Sur un maître 16 bits, `128/1s` et `32768/2` désignent la même limite. Les écritures d’origine restent dans le catalogue et peuvent donner des empreintes différentes.

Un changement de plage du maître peut laisser le canal dépendant dans la même branche. Si une fonction du maître commence à 32 897 au lieu de 32 896, le niveau 32 895 garde sa fonction précédente mais sa plage gagne un niveau. La mention **Plage de niveaux du maître différente** signale cet écart. Elle tient compte de l’arrondi sur 8 bits. Les codes 0 à 63 sur 8 bits et 0 à 16 319 sur 16 bits couvrent par exemple les mêmes niveaux absolus. Le décompte des niveaux qui changent la fonction, la sous-plage ou la roue du dépendant reste séparé.

Le test des extrémités se lance avec `python3 -B tests/gdtf_master_edges.py -v`. Il utilise des modes inventés, des archives en mémoire et des trames synthétiques de 512 octets. Il ne lance aucun moteur.

## Périmètre vérifié

- Le [lecteur du patch](echange-profils.md) reconnaît un seul canal logique par canal physique de 8 ou 16 bits. Toutes les fonctions doivent déclarer **exactement le même attribut GDTF** que ce canal logique. Même deux noms associés au même attribut Lanterne ne peuvent pas alterner. Les offsets peuvent être inversés ou non contigus. Le premier désigne toujours l’octet de poids fort.
- Les débuts des plages d’une même branche doivent être strictement croissants après conversion et couvrir le domaine dès sa première valeur. Une fonction avec des `ChannelSet` doit commencer avec sa première plage. Les noms de fonction sont uniques dans le canal. Une fonction sans nom prend le nom de l’attribut suivi de son numéro. Une plage peut être sans libellé si elle indique un départ ou une position. Le lecteur refuse les plages vides ou imbriquées, les `SubChannelSet`, les courbes DMX, les relations et les macros. Pour un [mode simple avec maître](gdtf-conditions.md), chaque branche exclusive possède ses propres plages.
- Les valeurs fournies doivent tenir dans le nombre d’octets déclaré. Le lecteur admet les anciens zéros de trois ou quatre octets. Pour ramener une valeur de deux octets à un seul, il exige la réversibilité exacte du codage indiqué. Sur 8 bits, `257/2` et `256/2s` donnent 1. Une réduction avec perte est refusée. Cette règle de prudence et les plafonds sont propres à Lanterne.
- La fonction initiale est la première ou celle indiquée explicitement par un lien complet. Une valeur par défaut doit tomber dans la fonction concernée. Si l’ancien défaut au niveau du canal est présent, il doit correspondre à la fonction initiale et à son défaut éventuel. Ces champs et `Highlight` sont contrôlés sans être appliqués au patch.
- Une fonction liée à une roue doit indiquer une position sur chaque plage. Chaque `WheelSlotIndex` vise une entrée `Slot` dans l’ordre XML. Le lecteur refuse une roue manquante, une position hors limites, un lien incomplet, des noms de roue ou de position répétés et les positions complexes avec facettes ou animation. Les couleurs et filtres éventuels n’alimentent aucune simulation optique. [GDTF 1.2, tableaux 11, 12 et 61](https://gdtf-share.com/help/developers/gdtf_1_2/file-format-definition/index.html).
- La ressource facultative `MediaFileName` d’une position est limitée à un nom simple de 256 caractères au plus, lettres, chiffres, espace, tiret ou tiret bas. Le lecteur vérifie la présence de `wheels/nom.png` dans l’index ZIP. Il n’ouvre pas ce membre, ne valide pas son contenu et ne transfère aucun média. Un chemin externe, une extension fournie ou une référence absente invalide le type GDTF.
- Les plafonds du lecteur d’archives s’appliquent toujours. Une roue référencée accepte 4 096 positions au maximum. Un canal accepte 4 096 intervalles. Le budget commun est de 65 536 intervalles pour tous les modes examinés, y compris les réservations des canaux rejetés après décompte. Les appareils d’un même mode intégré et les répétitions de cellules partagent les descriptions.

## Réutiliser le rapport

`ui.exchange.inspect_archive` accepte un chemin local ou les octets d’une archive. Dans ce dernier cas, un seul XML de tête doit identifier le format. Le rapport immuable contient les lignes de présentation `rows` et les mêmes entrées structurées dans `items`. Une entrée refusée indique `error` et ne livre aucune plage partielle. Les valeurs `first` et `last` sont dans la résolution physique du canal. `function_from` et `dmx_from` gardent les écritures de départ.

```python
from pathlib import Path
from ui.exchange import inspect_archive

rapport = inspect_archive(Path("mode original.gdtf"))
choix = 0
mode = rapport.items[choix]
if mode.error:
    raise ValueError(mode.error)
for canal in mode.channels:
    for plage in canal.ranges:
        print(canal.target, canal.bits, plage.first, plage.last,
              plage.function, plage.label, plage.wheel, plage.slot, plage.slot_name)

patch = rapport.fixtures(22, 3, 1, index=choix)
```

Pour une scène, `rapport.fixtures(preserve_ids=True)` reprend les ID numériques MVR. La fabrication de la liste de projecteurs n’envoie aucune commande.

## Courses angulaires et ouverture

Le champ facultatif `ChannelReport.degrees` expose deux angles dans l’ordre des codes DMX, de zéro au maximum. Une course décroissante garde son sens. Le champ vaut `None` si la définition ne suffit pas. L’inspection se limite aux canaux Pan, Tilt et Zoom dont la définition unique déclare l’unité angulaire et dont la fonction unique porte explicitement deux bornes distinctes. Les ensembles de plages, les bornes Min et Max qui changent la course, les roues et les fonctions optiques additionnelles excluent cette lecture. Lanterne conserve les offsets du patch indépendamment de ce renseignement.

L’interprétation de `PhysicalUnit="Angle"` en degrés et les extrémités `PhysicalFrom` et `PhysicalTo` suivent la [définition des attributs et fonctions GDTF 1.2](https://gdtf-share.com/help/developers/gdtf_1_2/file-format-definition/index.html). La présence de deux angles ne garantit ni la linéarité du moteur, ni le zéro mécanique, ni le sens de montage. Le contrôle ne modifie pas les modèles optiques locaux.

Les [annexes A et B de GDTF 1.2](https://gdtf-share.com/help/developers/gdtf_1_2/annex/index.html) associent `Zoom` à l’ouverture du faisceau et lui attribuent l’unité angulaire. Le lecteur exige tout de même une déclaration explicite dans le fichier. Il distingue une course de zoom des angles statiques de géométrie `BeamAngle` et `FieldAngle`, et ne déduit aucune valeur d’un mode de zoom numérique. La fiche locale conserve les deux extrémités du canal dans leur ordre initial. L’interprétation comme ouverture totale pour le dessin de la scène est une convention de visualisation à vérifier sur l’appareil.

## Contrôle reproductible

Après compilation du moteur optimisé, lancer `python3 -B tests/gdtf_ranges.py -v` depuis la racine du projet. Le banc crée des archives synthétiques sous `.tmp`. Il couvre les conversions exactes, les refus, la lecture sans ouverture d’image, les montages répétés, les limites et la fenêtre Tk masquée. Le moteur reçoit un MVR à l’adresse 32 768.509, annule puis rétablit le patch et relit dix cues sauvegardées. Le test compare les aperçus et une trame émise sur la sortie standard aux octets attendus. Il ne pilote aucun appareil.

Pour contrôler le raccord du catalogue sans appareil ni processus moteur, lancer `TMPDIR="$PWD/.tmp" python3 -B tests/catalog_import.py -v`. Le banc masque les fenêtres Tk et utilise des archives synthétiques. Il vérifie l’absence d’écriture, le maintien du patch simple, la reprise des ID, la proposition unique sur un transfert de 1 024 appareils en plusieurs pages, l’échec du catalogue après l’envoi du lot et la perte de session.
