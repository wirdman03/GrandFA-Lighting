# Remplacer les modes dans le plan de patch

Ouvre **Projecteurs → Plan de patch… → Remplacer…** pour changer le mode de 1 à 1 024 projecteurs en gardant leurs ID. La même opération peut réorganiser les adresses sur plusieurs univers. Les groupes, presets, cues, étalonnages, cellules manuelles et positions utilisateur restent liés à ces ID.

**Les sorties peuvent changer dès la confirmation, y compris pendant une lecture.** Vérifie d’abord le mode et l’adresse des appareils, les renvois, les plages de commande et les [optiques locales](optique.md). Un même code peut produire des mouvements ou des effets différents d’un modèle à l’autre. Lanterne ne change aucun réglage interne du matériel.

## Préparer le lot

1. Attends la lecture complète du patch et des routes. Le bandeau indique le nombre d’appareils, les univers d’entrée et la révision.
2. Indique le périmètre en haut. **Par ID** accepte par exemple `12-18, 24`. **Par univers** retient tous les appareils des univers indiqués. Les bornes sont incluses et les doublons refusés. Avec une sélection dans le plan de patch, ses ID sont proposés à l’ouverture. Sinon, la proposition prend **tout l’univers affiché**.
3. Pour composer le lot dans le tableau, choisis un **Univers du patch** puis sélectionne des lignes. **Prendre les lignes** remplace la saisie du haut. **Ajouter au lot** la complète. **Sélection du patch** reprend les ID actuellement sélectionnés dans le plan. La sélection du programmeur reste inchangée.
4. Choisis le **Mode commun**. **Mode actuel** conserve le mode propre à chaque ID. Tu peux choisir un des [dix modes intégrés](personnalites.md), **Copier un mode** depuis une ligne ou utiliser **Personnaliser…**. Dans l’éditeur, les positions commencent à 1. Laisse l’octet fin vide pour 8 bits. Valide chaque modification par **Ajouter / remplacer**, puis choisis **Utiliser ce mode**.
5. Choisis l’adressage et les réserves. Clique **Vérifier** pour limiter l’aperçu au lot saisi et le soumettre au moteur sur une copie. Seuls les ID dont le mode ou l’adresse change figurent dans la commande. Sans changement, l’outil ne propose aucune écriture.

### Attribuer plusieurs modes dans un seul lot

Par exemple, pour passer l’ID 12 de RGB à RGBW et l’ID 13 de DIM à DIM16, saisis `12-13` dans **Par ID**. Choisis **RGBW**, sélectionne uniquement la ligne 12 dans le tableau puis touche **Figer les lignes**. Une étoile apparaît près de la cible. Choisis ensuite **DIM16** comme mode commun. L’ID 12 garde sa cible RGBW et l’ID 13 prend DIM16.

**Figer les lignes** fixe le mode de ces ID sans les ajouter à la liste du haut. Choisir une autre cible puis figer les mêmes lignes remplace leur affectation. Figer **Mode actuel** permet de conserver certains modes pendant une redistribution. Un ID figé hors du lot bloque la vérification. **Tout libérer** retire toutes les affectations particulières. Les modes figés sont locaux et sont effacés à la relecture du patch.

## Garder ou redistribuer les adresses

| Choix | Résultat |
|---|---|
| Conserver les adresses | Chaque ID garde son univers et son premier canal. Si la nouvelle empreinte rencontre un canal occupé ou réservé, l’ensemble reste inchangé. |
| Compacter par adresse | Les nouvelles empreintes sont placées dans l’ordre des anciens univers et des anciennes adresses. |
| Compacter par ID | Les nouvelles empreintes sont placées par ID croissant. |

Pour compacter, indique **Vers U**, **Canal** et **Jusqu’à U**. Les univers vont de 1 à 32 768 et les canaux de 1 à 512. La borne finale est incluse. La recherche commence au canal saisi, libère ensemble les anciennes empreintes du lot et conserve en place les autres projecteurs. Elle saute les emplacements trop courts et continue au canal 1 de l’univers suivant si nécessaire. Aucune empreinte n’est divisée entre deux univers.

Dans **Réserves**, `3, 4.1-32, 5.512` protège tout l’univers 3, les canaux 1 à 32 de l’univers 4 et le dernier canal du 5. Ces réserves restent propres à cette fenêtre. Le calcul tient aussi compte des univers d’entrée déclarés, des trous internes des modes et des intervalles réservés dans les matrices du patch. La validation du moteur contrôle les contraintes finales.

## Examiner la proposition

Avant **Vérifier**, le tableau de gauche simule le choix du mode sur l’univers parcouru. À droite, **Avant** et **Après** affichent les positions relatives dans les modes. Une fois la proposition calculée, le tableau de gauche affiche uniquement le lot, avec les départs, les arrivées et les tailles des empreintes. Le tableau de droite passe aux **adresses absolues** de la ligne choisie.

- Pour un attribut 16 bits, le premier numéro est le canal fort et le deuxième le fin. Ils peuvent être éloignés ou inversés. Par exemple, un PAN aux positions `7 + 4` dans un mode commençant au canal 5 occupe les canaux `011 + 008`.
- **Baisse suivante** parcourt les ID dont une sortie passe de 16 à 8 bits. L’orange signale la perte de précision. Le moteur conserve les valeurs internes sur 16 bits et réduit la précision à la sortie. La confirmation rappelle le nombre d’attributs touchés.
- Le vert signale notamment les ajouts et les augmentations de résolution. Les attributs supplémentaires ne reçoivent aucune programmation par analogie. Le rouge signale un attribut absent, un changement de gradateur virtuel ou une fiche de scène importée.
- La bande inférieure montre l’univers d’arrivée. Le bleu indique les emplacements fixes, l’or les réserves, le vert les empreintes du lot et le vert clair l’ID examiné.

Le moteur [décide de la compatibilité](remplacement.md). Il exige la conservation de chaque attribut d’origine et du statut du gradateur virtuel. Il refuse une modification de la largeur d’un attribut piloté par une entrée `VIDEO` ou `ROUTE`, ainsi que le remplacement d’une fiche liée à une description de scène importée. Pour déplacer une matrice en conservant son mode, utilise [Lots…](patch-lots.md).

## Appliquer et contrôler

**Appliquer…** devient disponible après l’accord du moteur. Relis les écarts et la révision dans le dialogue. La réponse proposée est **Non**. **Annuler l’aperçu** ou Échap retire la proposition. Le rappel d’un espace retire également les aperçus en attente. Une édition déjà envoyée peut encore aboutir.

L’application transmet le même lot vérifié en une seule opération conditionnée par la révision. Le plafond est de 60 000 octets, verbe `PROFILESET` compris. Les lectures de patch et de routes doivent partager une même révision. Le moteur contrôle de nouveau la révision à l’écriture. Une autre édition ou un changement de moteur impose de reprendre la vérification.

Après acceptation, le pupitre relit les modes, les adresses et les positions utilisateur. Un seul **Annuler** ou **Rétablir** du pupitre concerne le lot complet s’il s’agit de la dernière édition correspondante. Vérifie [l’historique](historique-ui.md) avant d’agir. Les octets déjà émis ne peuvent pas être rappelés. Enregistre le spectacle pour mettre à jour ta sauvegarde manuelle.

En cas d’accusé incomplet, de déconnexion, de dépassement du délai de 12 secondes ou d’erreur de sauvegarde après application, utilise **Relire le patch** et contrôle le résultat avant toute autre tentative. Le pupitre ne réexpédie jamais une écriture de lui-même.

## Vérification sans appareil

Depuis les sources, `python3 -B tests/patch_profiles_ui.py -v` utilise des fenêtres masquées et des réponses synthétiques. Les essais couvrent les différences de canaux, 60 placements comparés à une recherche indépendante, un lot de 1 024 appareils, les limites de 60 000 et 60 001 octets, les refus, le rappel d’un espace pendant la confirmation et le traitement des réponses tardives. Les essais du [moteur](remplacement.md) contrôlent séparément la programmation et les octets DMX.
