# Examiner les liens entre canaux d’un GDTF

Dans **Plages GDTF**, choisir **Liens GDTF…** puis **Ouvrir un GDTF…**. Cette fenêtre examine une copie du fichier local, y compris lorsque le patch refuse son mode. Elle ne lit pas les niveaux de sortie et ne modifie ni la sélection, ni le catalogue, ni le spectacle. Pour examiner un fichier modifié, le rouvrir et vérifier les douze premiers caractères de son empreinte SHA-256.

1. Choisir le mode. Le bandeau indique si le lecteur du patch accepte ce mode. Les liens sont étudiés séparément.
2. Choisir un dépendant. Le détail donne le nom du canal source, la référence `ModeMaster`, les blocs concernés et les seuils inclusifs. **B2 · 9+7** désigne les octets relatifs 9 puis 7 du deuxième départ, poids fort en premier. Le premier octet d’un départ est numéroté 1. Les décalages des références sont déjà appliqués. Un départ peut ensuite être affecté à un univers et une adresse lors du patch.
3. Si le maître est unique, saisir ses **codes DMX** et ceux du dépendant, puis **Simuler**. Un canal sur 8 bits accepte 0 à 255, un canal sur 16 bits 0 à 65 535. La fonction, la plage du dépendant et la position de roue éventuelle s’affichent. En cascade, on utilise le code brut du maître immédiat. Sa propre fonction peut dépendre d’un autre lien.
4. Un changement de mode ou de ligne efface les deux codes. Modifier un code efface le résultat précédent.

| Portée | Ce que le fichier permet d’établir |
| --- | --- |
| Local | Le maître existe dans le même bloc physique, par exemple dans le même pixel répété. |
| Entre blocs | Une unique occurrence du maître a été trouvée ailleurs dans le mode. Le calcul sert uniquement à examiner les deux codes fournis. |
| Ambigu | Plusieurs occurrences du maître existent hors du bloc. Le détail les énumère. Aucun choix par distance, ordre ou départ et aucune simulation. |

Par exemple, dans le témoin M2 du banc, le maître de **Base** occupe les octets 9 puis 7. Le vert des pixels **Gauche** et **Droite** utilise respectivement 2 et 5. Avec un code vert de 128, le maître à 32 767 désigne **Fixe**, plage **B**. À 32 768, il désigne **Mobile**. Les deux liens restent consultables même si le lecteur du patch, qui résout chaque bloc séparément, indique un maître absent ou ambigu.

Sur un lien **Entre blocs**, [Préparer les blocs…](gdtf-edition-blocs.md) ouvre une deuxième fenêtre pour choisir les ID, les départs et les codes. L’ajout, la sélection et la saisie des niveaux demandent chacun une confirmation explicite. Le bouton **Simuler** reste sans effet sur le spectacle.

## Limites de la lecture

Cette inspection couvre un GDTF 1.2 seul, avec les contrôles d’archive, de canal, de fonctions et de géométrie de Lanterne. Les offsets sont calculés à partir des profils physiques. Les références de condition sont résolues sur les noms de canaux du XML avant de distinguer les occurrences. Le nom d’une instance de pixel ne remplace pas celui du modèle dans une référence.

Sont examinés les blocs simples, les départs directs numérotés, les matrices M2 à un modèle par étage avec au plus un niveau de module, les références directes M3 à M5 et les têtes répétées M4 ou M5 reconnues par le lecteur géométrique. Les références de matrice demandent des départs explicites. Un mélange non vérifié, une collision, une référence inconnue, une fonction initiale incompatible, un cycle, un trou ou un chevauchement de conditions interrompt le diagnostic du mode. Les limites comprennent 64 Mio par archive, 4 Mio pour le XML, 256 modes, 512 canaux physiques par mode et 65 536 plages pour l’ensemble des modes, occurrences comprises.

La simulation teste le sens des deux codes déclarés. Elle ne vérifie ni l’appareil physique, ni une scène MVR, ni la capacité de programmer le lien. Les commandes de [paire](gdtf-conditions.md) et d’[ensemble](gdtf-ensemble.md) appliquent tous les attributs à tous les ID sélectionnés. Elles restent réservées aux cas locaux déjà pris en charge. La commande [SETCELLS](blocs-programmeur.md) règle ensemble plusieurs ID distincts dans le programmeur. Le simple examen d’un lien ne la déclenche jamais. Une racine transformée avec un commun M2 reste consultable sans permettre de déduire la pose du commun.

Le banc `python3 -B tests/gdtf_links.py` utilise des archives inventées et un moteur local sur tubes. Il couvre les départs décalés, les références répétées, les frontières de plage et la conservation du journal et des trames.
