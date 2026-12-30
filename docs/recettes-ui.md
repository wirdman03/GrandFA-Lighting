# Éditeur de recettes de cue

Dans le pupitre, activer [Show Recipes](recettes-timecode-pupitre.md) puis **Éditer**, ou ouvrir **Programmeur → Recettes de cue**. Saisir les numéros de **Séquence** et de **Cue**, puis choisir **Ouvrir**. La fenêtre ne consulte aucune cue avant ce choix. Une adresse libre est signalée. La mémorisation de la première ligne y crée une cue à temps nuls.

Une recette applique un preset à un groupe d’appareils. Les boutons **Groupes…** et **Presets…** ouvrent la [grille](grille-ui.md) et le [programmeur](programmeur-ui.md) pour retrouver leurs numéros. Les lignes d’une cue sont communes au spectacle, même si le programmeur est en aveugle.

**Lot de cues…** ouvre la [revue des recettes d’une séquence](recettes-lots-ui.md). Elle permet de repérer les calculs périmés puis de les fusionner sans perdre les saisies manuelles. Un seul geste d’annulation restaure le lot.

## Saisir une ligne

1. Saisir les numéros de ligne, de groupe et de preset, de 1 à 65 535. Le décalage facultatif accepte un entier de −65 535 à +65 535. Une case vide vaut zéro.
2. Cliquer sur **Mémoriser la ligne**. Le preset fixe l’attribut et le type, absolu ou relatif. Le moteur vérifie la compatibilité de tous les appareils du groupe.
3. Pour un numéro situé hors de la page, **Chercher** ou Entrée dans **Ligne** retrouve sa page ou vérifie que le numéro est disponible. Cliquer sur une ligne existante pour la modifier ou la retirer.
4. Un remplacement et un retrait demandent un second appui sur le bouton correspondant. Le retrait de la dernière ligne est refusé s’il laisserait la cue sans aucune saisie manuelle. **Effacer la saisie** vide uniquement le formulaire local.

Les lignes s’appliquent par numéro croissant. Pour le même appareil, attribut et type, la dernière ligne gagne. Un absolu et un relatif peuvent donc coexister. Par exemple, une ligne DIM absolue de 20 000 décalée de +500, puis une ligne DIM relative de −1 000 décalée de +50, donnent 19 550 avant les autres traitements de sortie.

## Prévisualiser et appliquer

Choisir un mode puis **Prévisualiser**. Le tableau de droite indique une décision par appareil, attribut et couche de cette cue. Cliquer sur une décision donne son explication dans le bandeau inférieur. La mention `P7:-3` signifie que le preset 7 a un décalage de −3. Le tiret indique l’absence de proposition.

| Mode | Effet de la validation |
|---|---|
| **Fusion figée** | Conserve les saisies manuelles et mémorise les liens calculés pour les appareils ciblés. |
| **Remplacement figé** | Efface toutes les saisies manuelles de cette cue, y compris celles sans proposition. Mémorise les liens calculés. **Remplacer…** affiche le bilan. Un second appui sur **Confirmer l’effacement** applique le remplacement. |
| **Dynamique** | Retire le calcul figé. Les lignes retrouvent les membres actuels de leurs groupes au prochain GO. Les saisies manuelles présentes restent en place. |

Le calcul figé mémorise les cibles et les références. Une modification de valeur du preset lié peut donc changer immédiatement une lecture en cours. Après modification d’un groupe ou d’une ligne, **Figé · à recalculer** indique que les cibles ou les liens calculés ne correspondent plus aux lignes actuelles. L’ancien calcul reste en place jusqu’à une nouvelle validation. Après retrait de la dernière ligne d’une cue contenant aussi des saisies manuelles, **Dynamique** peut retirer ce calcul résiduel.

Les compteurs couvrent toute la cue, quelle que soit la page affichée.

- Une **collision** est une proposition qui rencontre une saisie manuelle sur le même appareil, attribut et type. Les recouvrements entre recettes sont déjà résolus par ordre de ligne.
- **Manuel gardé** conserve la priorité de la saisie, même si une proposition figure à droite. **Manuel effacé** matérialise une suppression. Sans proposition locale, une valeur héritée d’une cue antérieure peut réapparaître.
- **Calcul retiré** indique une valeur précédemment générée qui disparaît. **Ajout**, **Mise à jour** et **Identique** comparent les liens calculés aux liens en place. Une première fusion peut afficher **Identique** lorsque les lignes dynamiques visent déjà les mêmes appareils.

Le calcul n’envoie aucun GO et ne lance aucune vidéo. Pour une cue déjà en lecture, les modifications de ses lignes et le résultat du calcul seront pris en compte au prochain GO. Le fonctionnement des séquences et de l’héritage est détaillé dans [Conduite](conduite.md).

## Contrôles et reprise

Les deux tableaux sont paginés par 128 lignes. Une modification du formulaire invalide l’aperçu. Mémoriser ou effacer la saisie avant de prévisualiser. Tout changement de mode, d’adresse ou de révision impose un nouvel aperçu. La confirmation d’un remplacement ou d’un retrait expire après huit secondes. Échap, un changement de saisie, de page ou de fenêtre l’annule.

La vue utilise `RECIPES adresse début numéro` et `COOKCHECK adresse mode début numéro`. Elle vérifie le numéro de requête, la révision, les comptes et le contenu des pages. Les modifications passent par `RECEDIT révision` avec `ROW`, `UNROW` ou `COOK`. Le moteur refuse une édition périmée. Un remplacement de calcul demande explicitement `REPLACE CONFIRM`. Les requêtes de lecture et le préfixe de révision restent hors du journal.

Après une perte de liaison ou un délai dépassé, **Actualiser** relit l’état. Une écriture déjà partie peut avoir abouti. La fenêtre ne la renvoie jamais automatiquement.

## Vérification

Après compilation optimisée, `python3 -B tests/recipes_ui.py` utilise Tk masqué et un spectacle fictif. Le banc contrôle les trames DMX 16 bits avant et après des GO explicites, les deux couches, les trois modes, une fusion répétée, la suppression avec ou sans proposition, l’annulation et le rétablissement. Il vérifie aussi les pages de 130 appareils, les recherches, la révision modifiée après aperçu, les réponses incohérentes et le journal. Aucun projecteur, serveur vidéo ou réseau de spectacle n’est nécessaire. L’ergonomie sur écran tactile physique reste à vérifier.
