# Actualiser plusieurs recettes figées

Si la connexion change pendant une revue, suivre la [procédure de reprise](recettes-bascule-moteur.md) avant de confirmer la fusion.

Après un changement de groupe, ouvre **Programmeur → Recettes de cue…**, indique la **Séquence** et choisis **Lot de cues…**. Le numéro de cue peut rester vide. Si tu modifies une ligne, mémorise-la ou efface la saisie avant d’ouvrir le lot.

La fenêtre consulte le spectacle tel qu’il est enregistré dans le moteur. Elle ne lance aucune cue. **Une fusion confirmée désarme les plans MIDI de cues**, même en aveugle. Les lectures déjà engagées gardent leurs niveaux. Les prochains départs, y compris ceux qui suivent une valeur héritée, pourront utiliser les nouveaux liens.

Pour retrouver les mêmes cues sur un autre exemplaire du spectacle, [transmettre et vérifier une proposition de recettes](recettes-equipe.md).

## Repérer les changements

Le bandeau indique la séquence et la révision lues. Chaque page contient au plus 32 cues dans l’ordre de leurs numéros. Les rangs indiquent la position dans la liste. La colonne **Cue** donne le numéro réel, même quand la numérotation comporte des trous. Utilise les flèches ou saisis une page puis choisis **Aller**. Après un changement de séquence, choisis **Lire la séquence**.

| État | Décision |
| --- | --- |
| À recalculer | Les liens figés diffèrent de ceux proposés aujourd’hui. Cette cue peut rejoindre le lot. |
| Figé à jour | Les liens concordent. Un changement de valeur du preset seul ne demande pas de recalcul. |
| Dynamique | La cue suit déjà les groupes lors de ses départs. |
| Sans recette | Aucune ligne ni aucun calcul figé. La cue peut contenir des saisies manuelles. |
| Figé sans ligne | Des liens subsistent après retrait des lignes. Examine cette cue séparément dans [l’éditeur individuel](recettes-ui.md) avant d’envisager le retour au mode dynamique. |
| Cue absente | La cible de l’aperçu n’existe plus. Le lot entier est bloqué. |

**Lignes** compte les règles de recette. **Avant** et **Après** comptent les liens calculés, un par appareil, attribut et couche absolue ou relative. À cible et couche identiques, la dernière ligne par numéro l’emporte. Un changement de preset ou de décalage figure dans **Modifs**. Vérifie aussi **Retraits** car un lien retiré peut révéler une valeur héritée.

Les **Saisies** manuelles sont toutes conservées. **Masqués** compte les propositions couvertes par une saisie sur la même couche. Sélectionne une cue comportant des lignes puis **Détail des liens…** pour voir les appareils, les couches et les propositions par pages de 128. `P7:-3` désigne le preset 7 décalé de −3. Un ancien lien retiré sous une saisie est compté dans le bilan, mais le détail affiche **Manuel gardé** pour cette cible. Le bandeau distingue les retraits visibles et ceux sous une saisie. **Retour au bilan** conserve l’aperçu en cours.

La fenêtre [Dépendances…](recettes-dependances.md) permet de remonter les liens entre groupes et presets jusqu’à huit pages et de constituer le lot à partir des cues repérées.

## Choisir et confirmer

1. Touche la colonne **Choix**, utilise **Cocher / retirer** ou presse **Espace** sur la ligne. **Oui** indique une cue cochée, un point une cue admissible et un tiret une cue exclue. **Cocher la page** ajoute seulement les calculs périmés. Quand l’ajout ferait dépasser 32 cues, la sélection reste intacte. **Vider le lot** retire toutes les coches, y compris sur les autres pages.
2. Choisis **Prévisualiser le lot**. Relis les numéros retenus, les ajouts, les modifications et les retraits. Tu peux encore consulter les liens de chaque cue. Le seul calcul proposé est la fusion figée qui préserve les saisies. Aucun remplacement ni traitement partiel n’est possible.
3. Choisis **Vérifier la fusion…**. Vérifie la séquence, la révision et la liste complète. **Annuler** reçoit le focus. Utilise **Confirmer la fusion** dans les 20 secondes pour envoyer l’ordre unique. **Échap**, **Annuler**, la perte du focus de la fenêtre à cette étape ou le rappel d’un espace interrompent la confirmation. Il faut refaire l’aperçu.
4. Après l’accusé, choisis **Lire la séquence** pour vérifier le résultat. La fusion complète constitue une seule opération dans l’historique. Une annulation ou un rétablissement porte sur tout le lot. Ferme la revue pour retrouver l’éditeur individuel et utilise **Actualiser** si sa cue est périmée.

Si la révision, l’identité d’une cue, le bilan ou la connexion change, relis la séquence. Une autre demande de lot ou un arrêt général peut aussi rendre la confirmation caduque. Le panneau ne renvoie jamais l’ordre. Une fois la fusion envoyée, fermer la fenêtre ne l’annule pas. Sans accusé après huit secondes, vérifie d’abord le résultat dans le spectacle. En cas de **sauvegarde automatique suspendue** après application, sauvegarde le spectacle sans répéter la fusion.

## Vérification hors plateau

Dans le scénario de test, la cue 5 lit un groupe qui passe des appareils 1 et 2 aux appareils 2 et 3. L’appareil 1 porte une saisie absolue et une correction relative calculée. Sur les trois dimmers 16 bits synthétiques, les niveaux restent à `3800, 4800, 0` pendant la revue et après la fusion. Un nouveau départ demandé par le test donne `4000, 4800, 4800`. La correction de l’appareil 1 a disparu et sa saisie demeure. Une annulation suivie d’un départ rétablit les niveaux initiaux.

Les essais utilisent des fenêtres masquées. Le test de conduite exige un binaire local `target/release/lanterne` prenant en charge le [protocole de lots](recettes-lots.md). Il utilise un dossier de spectacle temporaire et le moniteur interne.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp"
python3 -B tests/recipe_batch_ui.py
python3 -B tests/recipe_batch_live.py
python3 -B tests/recipes_ui.py
```
