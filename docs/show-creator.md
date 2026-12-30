# Créer des groupes et des presets universels

Ouvrir **Menu** avec F2, puis **Show Creator**. Le sélecteur donne aussi accès à **Patch**, **Selection Grid** et **Edit Presets**. **More…** retrouve les outils de programmation, de recettes et de séquences.

La [ligne de commande](commandes-surface.md) accepte également `AutoCreate Selection At Group 1` et les séries de niveaux. Chaque création forme une opération dans l’historique.

## Regrouper des projecteurs

1. Ouvrir **Create Groups**. Choisir les appareils par **Fixture Types**, **Layers**, **MVR Groups** ou **Universes**. Les couches et groupes MVR dépendent des informations du spectacle importé.
2. Choisir l’ordre par identifiant ou adresse DMX. Le premier appareil de la liste est de rang impair, quel que soit son numéro. Avec les identifiants 10, 14 et 16 dans cet ordre, la partie impaire comprend 10 et 16.
3. Saisir le premier emplacement dans **At Group**. Le pavé accepte les numéros de 1 à 65 535.
4. **/All** réunit les appareils dans un groupe. **/Single** crée un groupe par appareil. **/OddEven** sépare les rangs impairs et pairs et exige deux appareils au minimum.
5. Parcourir le résultat proposé et utiliser **Confirmer la création**. Échap annule l’aperçu. Entrée valide une saisie numérique sans publier les groupes.

La création conserve la sélection du programmeur. Elle porte sur 512 identifiants au plus dans cette fenêtre. La présence d’un seul emplacement occupé ou un changement de révision empêche la création du lot. Relire les données et choisir une plage libre. Une annulation retire l’ensemble du lot.

## Préparer des niveaux et une roue de couleurs

Dans **Create Presets**, choisir **Dimmer** avec D ou **Color** avec C. Indiquer le premier numéro avec F.

- **Dimmer Increment** (I) accepte un entier de 5 à 50 %. Les niveaux commencent à 0 et se terminent à 100 %, y compris lorsque le pas ne divise pas 100. Le moteur arrondit au code 16 bits le plus proche.
- **Amount Hue** (H) définit de 3 à 36 teintes. **Amount Saturation** (S) définit de 1 à 20 saturations. **Sort By** (O) change l’ordre des deux axes. Pour quatre saturations, la série utilise 100, 75, 50 et 25 % à valeur constante de 100 %. Ce choix évite de répéter le blanc. Avec 12 teintes et 4 saturations, la série contient 48 presets RGB.

Vérifier **Preview** (P), puis **Create Dimmer** ou **Create Color**. Lors de la confirmation visible, **Confirm** ou Ctrl + Entrée publie tout le lot en une opération. Après 20 secondes, vérifier de nouveau la proposition. Le calcul et la validation des emplacements appartiennent au moteur. Le pupitre lit les résultats par pages. La taille maximale de la roue est de 720 couleurs.

## Utiliser le nuancier

Ouvrir **Color Presets** depuis **Show Creator** ou ajouter sa fenêtre dans les presets avec **Add Window**. Sélectionner une case pour lire ses trois codes de 0 à 65 535. Une case libre peut recevoir la couleur préparée. Le remplacement et la suppression exigent une confirmation et sont bloqués en mode **Blind**.

Le rappel copie les composantes RGB absolues dans le programmeur courant. En **Blind**, les changements y restent jusqu’à la sortie de ce mode. La couleur rappelée est indépendante des modifications ultérieures du nuancier. Pour travailler avec des références, voir [les palettes](palettes.md). Une sélection incompatible bloque tout le rappel. Les numéros des couleurs sont indépendants des numéros de palettes.

## Contrat et vérification

- La vue des groupes associe `SCENEGET` et `GROUPPAGE` sur une même révision. La commande `GROUPEDIT` porte la révision, le numéro de requête et l’instruction `CREATEGROUPS`.
- Les presets utilisent `PRESETPAGE` et `PRESETPLAN` en lecture, puis `PRESETEDIT` avec `CREATEPRESETS` ou `COLORPRESET`. La confirmation est liée aux données affichées. La console relit le résultat après l’accusé du moteur.
- Les tests groupes, presets, rappels et pupitre vérifient notamment les révisions périmées, les conflits et les retours arrière. Sur deux pixels RGB, le rappel d’un rouge plein donne `FF 00 00 FF 00 00` en début d’univers. Une annulation rend les niveaux précédents, la suivante retire le lot.

Le parcours s’appuie sur les pages [Create Groups](https://help.malighting.com/grandMA3/2.5/HTML/sc_create_groups.html), [Create Presets](https://help.malighting.com/grandMA3/2.5/HTML/sc_create_presets.html) et [Preset Pools](https://help.malighting.com/grandMA3/2.5/HTML/presets_pools.html). Les règles de calcul et de protection ci-dessus sont celles de Lanterne. Les classes d’appareils et les nuanciers commerciaux de la référence restent à couvrir.
