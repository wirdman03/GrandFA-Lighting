# Insérer et renuméroter des cues

## Insérer entre deux départs

Pour ajouter un état entre 1 et 2 dans la séquence 3, prépare les niveaux dans le programmeur puis saisis `Store Sequence 3 Cue 1.5 CueFade 0.5`. Lanterne enregistre la cue 1.5 avec un fondu de 500 ms. Contrôle le résultat dans **Sequence Sheet**. Si la cue existe déjà, vérifie le contenu avant toute mise à jour. Une insertion peut changer le suivi des valeurs et le prochain départ automatique.

Les numéros utilisent au plus trois décimales. Entre 1 et 1.2, l’ordre de lecture est par exemple 1, 1.01, 1.1, 1.11, 1.2. Le pupitre accepte `1.100` et affiche `1.1`. Les écritures `1.11` et `1.110` désignent la même cue. La première adresse disponible est `0.001`. Les numéros de séquence restent entiers.

- **Go+**, **Go−** et **Follow** parcourent les cues présentes dans cet ordre.
- Pour préparer un saut, touche le nom de la cue. Relis l’adresse dans la ligne de commande avant d’appuyer sur **Please**.
- Pour changer de numéro sans changer l’ordre de lecture, utilise **Renumber**. Pour déplacer une cue dans l’ordre, utilise la [feuille complète](cues_ui.md).

## Changer les numéros

1. Dans la [feuille de séquence](sequence-surface.md), touche un numéro ou fais glisser le doigt verticalement sur plusieurs numéros. Le nom de la cue reste disponible pour préparer un saut.
2. Appuie sur **Edit**, puis touche un numéro de la sélection. Le menu **Renumber** ouvre le même pavé.
3. Entre le nouveau numéro. Déplie le triangle pour régler le début et la fin de la sélection, le nouveau départ et le pas. Appuie sur **Please** ou Entrée pour demander l’aperçu.
4. Si une alerte **Macros** apparaît, contrôle les adresses que les scripts conserveront. Parcours les lignes avec les flèches. **Suite** lit le lot suivant et **Voir cues** ouvre le tableau des changements. Aucun de ces boutons ne renumérote les cues.
5. Compare les colonnes **Avant** et **Après**, y compris les cues qui suivent la sélection. Ferme l’aperçu pour renoncer. **Appliquer** confirme tout le lot en une fois.
6. Contrôle les nouvelles adresses et l’état de la sauvegarde. La cue en cours garde son identité, ses temps et sa position dans le fondu. Aucune nouvelle commande de départ n’est envoyée.

Exemple avec un pas de 0.01. Tu renommes seulement la cue 1.11 en 1.2. Deux numéros suivants occupent déjà les places nécessaires.

| Avant | Après | Raison |
| --- | --- | --- |
| 1 | 1 | Cue précédente inchangée |
| 1.11 | 1.2 | Nouveau départ voulu |
| 1.2 | 1.21 | Décalage pour libérer 1.2 |
| 1.21 | 1.22 | Décalage pour libérer 1.21 |
| 2 | 2 | Première place disponible sans déplacement |

La cible doit être supérieure à la cue précédente. Le pas doit être positif. L’aperçu accepte 128 lignes, décalages compris. S’il en faut davantage, réduis la sélection ou choisis un pas plus petit. Aucun changement partiel en cas de dépassement. Un aperçu expire après une minute. Une autre demande de renumérotation ou une édition concurrente oblige à relire la feuille.

## Vérifier les adresses des macros

L’aperçu examine les macros enregistrées dans le spectacle ouvert. La liste orange donne le numéro de macro, l’étape, la commande et son adresse. Pour une copie ou un déplacement, la source et la destination peuvent produire deux lignes. Les numéros sans séquence explicite désignent la séquence 1.

Dans l’exemple précédent, les macros qui contiennent ces adresses méritent une vérification.

| Adresse | Alerte | Effet après renumérotation |
| --- | --- | --- |
| 1.11 | Libérée | Une commande qui exige une cue à cet endroit risque d’échouer. |
| 1.2 | Réutilisée | Un script comme `LINK 1.2 MM 42` modifierait la cue venant de 1.11. L’ancienne cue 1.2 se trouvera en 1.21. |
| 1.22 | Occupée | Une commande prévue pour une place libre pourrait rencontrer la cue venant de 1.21. |

**Les scripts restent inchangés.** La liste indique les adresses écrites dans le texte. Elle ne simule ni les effets des étapes précédentes ni l’état du programmeur. Vérifie séparément les scripts que tu prévois d’exécuter. Les lignes tapées à la main, scripts externes et plans tactiles ne font pas partie du relevé des macros du spectacle.

Si le compteur porte un signe `+`, il reste une partie du catalogue à examiner. **Suite** passe au lot suivant sans prolonger la minute de validité du ticket. Pour revoir un lot précédent, utilise **Modifier** et demande un nouvel aperçu. En cas de modification du spectacle, de déconnexion ou d’expiration, relis la feuille et recommence.

## Contrôler les liens et revenir en arrière

Les repères de la frise, les affectations d’exécuteurs et de télécommandes, les parties, les recettes et les liens vidéo structurés du spectacle suivent les cues. Les plans MIDI à armer demandent une nouvelle vérification. Une touche de plan tactile enregistrée à part reste rattachée au numéro saisi. Le plan revient en édition. Vérifie aussi les macros, les lignes de commande tapées à la main et les commandes des applications externes avant de reprendre la conduite.

Une renumérotation compte pour une seule édition dans l’historique. Utilise **Undo** pour revenir aux anciens numéros et **Redo** pour rétablir le changement. Un point de retour est créé avant publication. Restaurer ce point depuis l’historique arrête la restitution. Si le pupitre indique que la commande a été appliquée avec une sauvegarde suspendue, contrôle les numéros et enregistre dans un fichier disponible avant de poursuivre. Répéter la commande risquerait de modifier une autre cue.

## Compatibilité

Le [mot-clé Cue](https://help.malighting.com/grandMA3/2.5/HTML/keyword_cue.html) et la [procédure de renumérotation](https://help.malighting.com/grandMA3/2.5/HTML/cue_renumber.html) de grandMA3 2.5 servent de repères. Lanterne prend en charge les millièmes de 0.001 à 9999.999 et conserve aussi ses anciens numéros entiers de 10000 à 65535. La vérification de l’aperçu et la confirmation du lot sont propres à Lanterne.

Conserve une copie d’origine avant d’ouvrir le spectacle sur plusieurs postes de versions différentes. Les anciennes versions peuvent refuser un journal qui contient une cue fractionnaire ou une renumérotation. Utilise la même génération du moteur et du pupitre sur tous les postes. Les formats des [plans tactiles](layouts.md) et des [propositions de recettes](recettes-equipe.md) évoluent séparément.
