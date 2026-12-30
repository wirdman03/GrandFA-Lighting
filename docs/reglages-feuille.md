# Réglages de la feuille Fixture

Dans la vue **Fixtures**, touche le logo Lanterne en haut à gauche de la feuille, ou le texte du titre. **Fixture Sheet Settings** s’ouvre par-dessus la grille. Les groupes restent en place et la saisie de commande est conservée. Pour ouvrir le patch, passe par **Menu → Patch** ou par l’icône d’outils du rail.

Dans **Display**, choisis directement une présentation ou appuie plusieurs fois sur **Sheet Mode**.

| Mode | Contenu |
| --- | --- |
| **Fixture** | Tableau des appareils, attributs en colonnes, couche et page choisies. |
| **Channel** | Fiches avec identifiant, profil, niveau d’intensité et aperçu de la couleur. Ce mode correspond à l’ancien bouton Graphic. |
| **Dimmer+** | Fiches enrichies avec niveau, couleur et valeurs de la famille choisie sur la barre d’encodeurs. |

**Apply**, **Entrée** ou la **croix** appliquent les choix à la session. **Cancel** ou **Échap** abandonnent les changements du menu. Pour retrouver ces choix après redémarrage, utilise **Store**. Ce bouton enregistre les réglages de feuille de cet écran puis ferme le menu. Le bouton **Store** de la ligne de commande reste indépendant.

## Lire les valeurs

Dans les fiches, **Output** désigne les valeurs de sortie fournies par Lanterne. Le carré utilise la même lecture que le niveau. Les fiches ne remplacent pas un contrôle du signal sur le câble. Un tiret indique une donnée absente. La dernière couche du tableau reste mémorisée pendant le passage en fiches.

En **Dimmer+**, choisis par exemple **Color** sur la barre d’encodeurs. Les fiches affichent les composantes R, G et B disponibles, même si la couche précédemment ouverte dans le tableau était Absolute. **Position** propose Pan et Tilt, **Focus** propose Zoom. **Dimmer** indique l’adresse en plus du niveau. La lecture directe de la page couvre ces sept attributs, jusqu’à seize appareils. Pour les autres familles, les valeurs absentes sont signalées. Le tableau et ses pages de couche donnent accès au détail disponible.

- **Readout** propose Auto, Percent, DMX ou 16 Bit. Auto suit les unités des encodeurs. Une autre unité reste propre à la feuille. En DMX, l’intensité s’affiche sur une échelle de 0 à 255. Pour inspecter les octets de sortie, choisis la couche DMX du tableau.
- **Max Columns** fixe une limite de une à huit fiches par rangée. Auto s’adapte à la place disponible. Une rangée peut afficher moins de fiches pour garder lisibles les valeurs à cinq chiffres. Les flèches du titre parcourent les appareils.
- **Filter Selection** garde les appareils sélectionnés sur la page. **Prog Only** garde ceux dont une valeur active est connue. Ces filtres se cumulent. Un filtre qui vide la page peut être retiré directement sur la feuille. **Feature Sort** place d’abord la famille choisie dans le tableau.
- **Layers** ou **Table Layer** donne accès aux couches existantes. Choisir une couche ramène au tableau. **Attr. Page**, **Speed Unit** et **Steps** suivent ses pages et ses unités de lecture. **Layer Toolbar** affiche la barre sous le tableau quand la hauteur le permet.
- Au clavier, utilise **1**, **2** ou **3** dans Display pour choisir un mode. **D** et **L** changent d’onglet. **Tab**, **Maj + Tab** et les flèches parcourent les commandes. **Espace** active la commande encadrée.

## Retrouver ses réglages

Une fenêtre de pupitre conserve un jeu de réglages pour toutes ses feuilles Fixture. L’indication D1 à D7 identifie cette fenêtre. **Store** crée ou met à jour `surface-fixture-N.json` à côté des vues de ce poste. Les boutons de vues continuent à mémoriser la disposition. La vue Dimmer indépendante, les préférences d’écran, les profils d’opérateur, le journal et le spectacle restent inchangés. La famille d’encodeurs, la sélection et la page des appareils ne sont pas enregistrées par ce menu.

**Default** prépare les réglages d’origine. **Reload** relit le fichier dans le menu. Confirme avec **Apply** pour essayer ou **Store** pour conserver au redémarrage. Si le dossier ou le fichier a changé ailleurs, l’enregistrement est refusé. Relis les réglages avant de réessayer. Un fichier incorrect ne peut pas être remplacé automatiquement.

## Références

Le trajet du logo à Dimmer+ suit le [premier parcours grandMA3 2.5](https://help.malighting.com/grandMA3/2.5/HTML/qsg_first_view.html). Les noms et principes de présentation s’appuient sur les [réglages de Fixture Sheet du manuel 2.5](https://help.malighting.com/grandMA3/2.5/HTML/fixture-sheet-settings.html). Les dessins sont propres à Lanterne. Cette fenêtre se limite aux trois modes et aux lectures décrites ici.
