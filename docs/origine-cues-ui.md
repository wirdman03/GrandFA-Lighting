# Lire le suivi d’une cue

Dans la [feuille de séquence](cues_ui.md), sélectionne la cue de travail et clique sur **Suivi…**, près de l’horloge. Le panneau ouvre la cue sélectionnée, même si une autre cue est en lecture. Il consulte le contenu enregistré du spectacle. Il ne lance aucune cue et ne change ni le tracking de la séquence ni la sélection du programmeur.

## Retrouver une valeur

1. Vérifie les numéros de **Séquence** et de **Cue** et les noms dans les deux champs en lecture seule. La mention **Suivi actif** ou **Suivi coupé** indique la règle de cette séquence.
2. Pour isoler des appareils, saisis le premier et le dernier ID inclus, entre 1 et 65 535. Utilise le même numéro deux fois pour un seul appareil. **Lire la cue** relit la plage depuis la première page. **Tous les ID** reprend la plage complète.
3. Choisis la ligne d’un attribut. Les couches **Absolu** et **Relatif** peuvent chacune avoir une origine différente. Sous le tableau apparaissent l’explication, la source de l’écriture et les temps effectifs.
4. Pour une valeur héritée ou libérée, **Voir l’origine** ouvre la cue source et limite la plage à cet appareil. **Retour** rétablit la plage, la page et la ligne de départ. Un changement manuel des critères abandonne ce retour.
5. Pour regrouper les lignes par cue source, clique sur la colonne **Origine**. Un second clic inverse le sens. Les colonnes **ID** et **État** permettent aussi de trier. Le choix **Tri de la page** indique l’ordre appliqué et la ligne choisie reste sélectionnée.

Le moteur fournit **64 lignes par page** au maximum, en ordre d’ID, d’attribut puis de couche absolue avant la couche relative. Un tri local réordonne seulement la page affichée. Utilise **Première**, **Précédente**, **Suivante** et **Dernière** ou saisis un numéro de page puis clique sur **Afficher**. Les deux couches d’un attribut peuvent tomber sur deux pages successives.

## Comprendre les quatre états

| État | Interprétation |
|---|---|
| Locale | La cue consultée contient la valeur, issue d’une saisie ou d’une recette. |
| Héritée | Le suivi est actif. L’écriture vient de la cue indiquée dans **Origine** et reste valable ici. |
| Barrière | Le suivi est actif. Une saisie explicite répète à l’identique l’écriture héritée de la cue précédente. Une modification de l’écriture antérieure ne traversera plus cette barrière. Cette indication ne permet pas de savoir si la commande BLOCK a été utilisée. |
| Libérée | Le suivi est coupé. La couche présente dans la cue précédente est absente de celle-ci. La ligne rappelle son ancienne écriture. Le tiret dans **Temps** indique qu’aucun fondu de cette cue ne lui est attribué. |

**Exemple.** Dans la séquence 3, la cue 8 écrit le PAN absolu de l’ID 2 à partir du preset 7 avec un décalage de −1. La cue 12 ajoute seulement un PAN relatif de zéro. Si le suivi est actif, la couche absolue apparaît comme **Héritée**, origine 8. La couche relative apparaît comme **Locale**, origine 12. Avec le suivi coupé et la cue 8 comme précédente, la ligne absolue devient **Libérée**. La couche relative conserve son zéro explicite.

## Lire les sources et les temps

- **Saisie** indique une écriture manuelle. **Rang** indique une ligne de [recette](recettes-ui.md) et son groupe, précisés sous le tableau. **Calculée** indique un résultat de recette déjà développé pour cet appareil.
- **Écriture** donne le code fixe, la référence à un [preset](references-ui.md) avec son décalage éventuel, un phaser ou un cycle. Par exemple, `P7 -1` signifie preset 7 moins une unité. Une barrière qui répète cette référence reste sensible aux modifications du preset lui-même.
- **Niveau** donne le code fixe ou la valeur du preset après décalage, de 0 à 65 535 pour l’absolu et de −65 535 à +65 535 pour le relatif. **Variable** indique qu’un effet ou un cycle dépend de sa phase. La vue ne simule pas sa lecture.
- **Partie** et **Temps** concernent la cue consultée, même pour une écriture héritée. Le temps individuel prime sur celui de la [partie](parties-ui.md), puis sur le temps général. La partie 0 est implicite. Un fondu ou un délai de 0 ms reste affiché.

Ces valeurs décrivent la cible avant la fusion, les masters et la calibration. Un appareil libéré par une séquence peut encore être piloté par une autre. Pour connaître la sortie effective, consulte la trame DMX du pupitre.

## Révisions et interruptions

La lecture est ponctuelle. Le panneau n’interroge pas le spectacle en continu. La révision affichée identifie l’état consulté. Modifier un critère, cliquer sur **Annuler** ou presser Échap pendant une requête retire la lecture en attente. Une réponse tardive ne remplace pas l’affichage courant.

Si le spectacle change entre deux pages ou pendant une visite de l’origine, le panneau retire les lignes et signale le changement de révision. Après une déconnexion, une réponse incohérente ou six secondes sans réponse, vérifie les critères et utilise **Lire la cue**. Aucun ordre de conduite n’est envoyé lors de la reconnexion.

## Vérification de la vue

```sh
TMPDIR="$PWD/.tmp" python3 -B tests/tracking_ui.py
TMPDIR="$PWD/.tmp" python3 -B tests/cues_ui.py
```

Le parcours Tk masqué utilise des réponses simulées. Il contrôle les noms de 80 octets, les valeurs et temps maximaux, les ruptures de page, les deux couches, les modifications de révision et le retour à la ligne choisie. La seule consultation de la vue est `TRACKVIEW séquence:cue premier_ID dernier_ID début numéro`. La feuille ouverte conserve ses consultations habituelles.

Les [règles du suivi](origine-cues.md) détaillent le calcul de chaque colonne. Deux scénarios avec le moteur contrôlent 131 couches sur trois pages, le retour à la ligne d’origine et la mise à jour après changement d’un preset, annulation, rétablissement et chargement. Ils comparent la trace du gradateur avant et après consultation et les octets du journal sauvegardé.
