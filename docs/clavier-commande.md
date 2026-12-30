# Clavier tactile et historique des commandes

Sur le [pupitre](surface.md), touche le clavier jaune à gauche de la ligne de commande. Une fenêtre de saisie apparaît au-dessus de la ligne. Le nom **Live** ou **Blind** et le numéro de la séquence sélectionnée t’aident à vérifier la destination.

## Préparer une commande

- Touche **Français** ou **English** pour passer du clavier AZERTY au QWERTY. **Shift** agit sur la prochaine lettre. **é ç** et **#+=** ouvrent les accents et les symboles. **ABC** revient aux lettres.
- Les flèches horizontales du clavier déplacent le curseur. **All** sélectionne tout le texte. **Clear** vide la saisie. Les touches de programmation du pupitre ont leurs propres fonctions.
- Les flèches verticales retrouvent les lignes saisies depuis cet écran. Après un rappel, redescendre jusqu’au bout retrouve le brouillon.
- Touche **×**, l’icône du clavier ou Échap pour réduire la fenêtre et garder le texte. La flèche à droite de la barre affiche ou masque les boutons de vues de cet écran. **Please** ou Entrée valide la ligne. **F3** ouvre les touches de programmation.
- Le texte est partagé entre les écrans du même pupitre. Les positions des curseurs, la séquence choisie et les raccourcis restent propres à chaque écran. Une modification du texte pendant un appui annule cette validation, même si le texte retrouve ensuite son état initial.

## Rappeler une commande

Touche le symbole à gauche du clavier pour ouvrir ou fermer **Command Line History**. L’historique contient jusqu’à 2 048 lignes. **Jump to Bottom** retrouve les derniers messages. **Clear** efface les lignes de cet écran et conserve le spectacle.

Maintiens une [commande de conduite](commandes-surface.md) pendant un peu plus d’une demi-seconde, puis relâche au même endroit. La ligne se détache sur un fond rouge. Le menu propose quatre choix.

| Touche | Résultat |
|---|---|
| Copy | Copie la saisie dans le presse-papiers du système. |
| Execute Again | Rejoue la commande sur le contexte actuel et conserve le brouillon. Les confirmations d’enregistrement restent actives. |
| Copy and Overwrite to Command Line | Remplace le brouillon et attend ta validation. |
| Add to Command Line | Ajoute la commande en fin de ligne. Un espace sépare les deux textes si nécessaire. |

Pour rejouer, vérifie la sélection courante et la séquence indiquée dans le menu. Si l’état a changé depuis l’ouverture ou si la ligne entière ne tient pas dans le menu, replace-la dans la saisie pour la relire avant de valider. Les diagnostics, les réponses des moteurs et les commandes brutes ne sont jamais des cibles d’appui long. Seules les commandes traduites sur le pupitre, imprimables et d’au plus 1 024 octets, sont proposées. Le journal de diagnostic conserve le détail de l’échange.

## Repère et contrôle

Le manuel décrit la synchronisation des champs d’une station, le clavier, le maintien sur une commande et les choix d’historique. [MA Lighting, Command Line 2.5](https://help.malighting.com/grandMA3/2.5/HTML/ws_ui_command_line.html). Lanterne utilise ses propres dessins, ses dispositions française et anglaise et son interpréteur local. La synchronisation ne s’étend pas aux postes distants.

Essais Tk sur un spectacle temporaire. Ils contrôlent notamment le clavier compact, la saisie de caractères accentués et hors du plan multilingue de base, les deux écrans, le verrouillage, les cibles disparues, le refus d’un Store et la conservation du brouillon. Le presse-papiers est simulé pour ne pas écraser celui du poste.
