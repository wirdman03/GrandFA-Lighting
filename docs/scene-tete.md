# Repérer une tête commune dans la scène 3D

La scène distingue les **commandes de tête** et les **pixels** des [appareils M5](gdtf-tete-pixels.md). Un canal DIM ou PAN de tête ne suffit pas à établir que ce bloc produit sa propre lumière. La scène garde sa position et ses octets DMX sans lui attribuer d’émission supplémentaire.

## Lire le plateau

- En orbite, de face ou de dessus, un carré doré et une étiquette comme **T41** signalent la tête. Sélectionner son ID pour lire son montage et ses éventuels canaux DIM, PAN et TILT. Les adresses sont décimales. Les octets capturés sont hexadécimaux, poids fort puis fin. Par exemple, `PAN 503 + 500 = 12 34` indique 0x12 en 503 et 0x34 en 500. Sans trame valide, seules les adresses restent indiquées.
- La tête n’ajoute aucune tache, visée ou mesure photométrique. L’isoler laisse le sol sans faisceau. Son ID reste accessible par **Trouver**, y compris au sol. La commande **Optique…** et la copie d’un profil sur toute la page l’excluent. Les fichiers de réglages antérieurs restent en place.
- En choisissant un pixel, lire son ID, son rang, le numéro de tête, l’univers de celle-ci et le départ GDTF du pixel. Dans l’exemple M5, le pixel d’ID 43 affiche la tête 41 en U3 et 2/3 pixels en U9. La capture et les faisceaux suivent uniquement l’univers choisi. Le compteur englobe toutes ses pages, seules les 32 lignes de la page courante sont dessinées. Le nombre d’ID inclut les commandes de tête.
- Le montage importé suit l’axe local −Z du bloc. Pour cette vue indicative, l’azimut vaut zéro sur un axe vertical et l’inclinaison est limitée à 45°. Une pose hors plateau prend un repère de secours, signalé à l’écran. Un réglage de position concerne l’ID sélectionné. Déplacer la tête dans ce plan ne transforme pas les poses des autres ID.
- Le dessin du pixel utilise sa pose, ses propres valeurs capturées et son éventuel modèle optique local. Aucun mouvement de groupe, produit de gradateurs ou relation mécanique avec la tête n’est déduit. Le comportement physique du projecteur reste à vérifier séparément.

## Lecture du moteur

La lecture existante `SCENE U` rassemble le patch, les poses et la révision. Pour les seuls ID M5, la source de pose devient `MVR5`, [`MVRLIMIT5` pour une orientation indicative](optique-mesures.md), `USER5` ou `OUTSIDE5`. Si cet univers contient de tels ID, la réponse `POSES U` inclut un suffixe avant la révision de SCENE.

```text
M5 2 41:41:4:1:2:3 42:41:4:1:2:3
```

Après le nombre de lignes suivent les champs `id:ancre:total_blocs:départ:total_départs:univers_tête`. Le total des blocs inclut la tête. Les pixels occupent les ID suivants. Le rôle est lié à la révision, au processus et à l’univers de la lecture. Le lecteur recoupe les deux listes, les groupes, les plages d’ID et les départs visibles. Une lecture incomplète ou périmée suspend le rendu des faisceaux et les écritures jusqu’à un relevé cohérent. Un changement de rôle invalide également l’éditeur optique ouvert.

Aucun nouveau sondage, envoi DMX ou format de sauvegarde. Les lectures sans M5 restent inchangées. Utiliser un moteur et un pupitre comprenant tous deux **les rôles de scène M5**. Une ancienne réponse sans aucune indication de rôle reste une lecture ordinaire, dont les canaux seuls ne permettent pas d’identifier une tête.

La recherche du moteur porte sur 512 lignes au maximum et consulte leurs ancres dans le patch. La section ajoute au plus 512 jetons de 28 octets chacun, plus un en-tête de 7 octets et un caractère par pose marquée. Le lecteur limite le relevé à 2 Mio. Même une borne conservatrice de 1 040 octets par ligne de patch, 1 800 par pose et 28 par rôle, plus 128 octets de structure, reste en dessous. Ce calcul couvre les profils de 1 024 octets et les coordonnées écrites en décimal très long.

## Vérifier en simulation

Après compilation du moteur privé avec `cargo build --release --offline --locked -j2`, lancer `python3 tests/scene_head.py -v` avec le répertoire temporaire de l’essai. Les scénarios cachent les fenêtres Tk, comparent les captures complètes et le journal, contrôlent les changements de rôle et de processus, les départs non consécutifs sur un univers, les copies optiques et le cas de 512 lignes sur U32768, avec coordonnées subnormales. Ils ne nécessitent aucun matériel.
