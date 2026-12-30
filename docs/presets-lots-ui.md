# Modifier plusieurs presets ensemble

Ouvre **Programmeur → Lots de presets…**. La fenêtre réunit jusqu’à 32 changements dans une seule opération de l’[historique](historique-ui.md). Elle commence par consulter le catalogue et la sélection du [programmeur](programmeur-ui.md). Elle ne sélectionne aucun projecteur et n’envoie aucun départ de cue.

Les valeurs d’un preset lié au programmeur direct ou à une piste en lecture peuvent changer la sortie dès l’application. Le moteur réserve les lots au mode direct. En aveugle, la fenêtre laisse consulter le catalogue. Si tu passes au direct dans le programmeur, utilise ensuite **Actualiser**.

## 1. Composer

Choisis une ligne du catalogue puis **Choisir**, ou saisis un numéro de preset existant de 1 à 65 535. Le catalogue est paginé par groupes de 128. Les flèches changent de page et **Voir** ouvre le numéro indiqué. Tu peux saisir le numéro d’un preset situé sur une autre page.

| Action | Valeur à fournir | Résultat |
|---|---|---|
| Fixer une valeur | Code entier de 0 à 65 535 en absolu, de −65 535 à +65 535 en relatif | Modifie la définition en conservant les liens et leurs décalages. |
| Sélection entière | Aucune | Capture la valeur fixe commune à tous les projecteurs sélectionnés. |
| ID sélectionné | ID d’un projecteur de la sélection | Capture uniquement la valeur fixe de cet appareil. |
| Relier et retirer | Numéro du preset cible, ou ligne du catalogue puis **Comme cible** | Transfère tous les liens puis supprime le preset source. |

La capture prend la valeur saisie dans la couche du programmeur direct correspondant au preset, sur le même attribut. Un lien vers un autre preset, un cycle, un effet ou la valeur finale du mélange ne constituent pas une valeur fixe. Avec **Sélection entière**, chaque appareil doit avoir la même valeur fixe. Le bandeau indique le nombre total et les douze premiers ID. Le moteur examine la sélection complète, même quand elle dépasse cette liste. Au-delà de 131 070 valeurs à comparer, réduis la sélection ou indique un ID. Le moteur mutualise les captures d’un même attribut dans une même couche.

**Ajouter** enregistre la proposition dans la fenêtre. Sélectionne une ligne du lot puis **Modifier** pour la corriger. **Retirer** enlève uniquement cette ligne du lot local. **Nouvelle ligne** vide le formulaire. Termine ou abandonne la saisie en cours avant de choisir **Aperçu**.

Un numéro source ne peut figurer qu’une fois. Un remplaçant doit avoir le même type et le même attribut. Plusieurs sources peuvent converger vers lui. Il doit rester inchangé dans ce lot. Une mise à jour sans changement de valeur est refusée. Deux définitions de valeur identique peuvent en revanche être reliées, puisque les liens et les numéros changent.

## 2. Examiner les impacts

Le tableau supérieur compare les définitions actuelles et futures. Une valeur dans **Cible** indique que le numéro source sera supprimé. Sélectionne un preset pour voir la répartition des liens dans le programmeur direct, le programmeur aveugle, les saisies de cues, les rangs de recette, les résultats calculés et les pistes en lecture.

Le tableau inférieur montre 64 liens par page. **Lectures actives** ouvre la page de la première piste concernée et la sélectionne. Cliquer sur un lien sélectionne son preset dans le tableau supérieur. Les colonnes permettent de retrouver la séquence et la cue, le projecteur, ou le rang et le groupe d’une recette.

- Une saisie manuelle peut masquer un résultat de [recette](recettes-ui.md). Le rang et chaque résultat calculé sont comptés séparément.
- Une piste en lecture peut conserver un lien par suivi d’une ancienne cue ou être masquée dans le mélange. Les liens du programmeur direct peuvent intervenir même quand aucune piste n’est en lecture.
- Les niveaux avant et après incluent le décalage propre au lien. Une étoile signale une valeur limitée à la borne de sa couche. Le nombre de saturations porte sur la valeur future. Un niveau déjà saturé peut rester identique.
- Ces valeurs précèdent la fusion des couches, les fondus, les priorités, les masters et la calibration. Vérifie la trame du rendu pour connaître le résultat lumineux. Les copies fixes et les instructions littérales des macros ne sont pas réécrites.

Les compteurs et la confirmation portent sur **toutes les pages**. L’aperçu reste un relevé ponctuel. Après un départ automatique ou un changement du programmeur, redemande l’aperçu. Si la fenêtre l’indique, commence par **Actualiser**.

### Exemple de contrôle

Un preset P1 absolu DIM vaut 10 000. Une piste le suit avec un décalage de +400. Capturer 20 000 sur un projecteur sélectionné fait passer le lien de 10 400 à 20 400. Si la couche relative de cette piste suit P3 à −1 000 avec +10, le remplacement de P3 par P4 à +4 000 fait passer cette couche de −990 à +4 010. Dans ce cas simple, sans autre contribution ni réduction, la somme passe de 9 410 à 24 410. Le lot supprime P3 et laisse P1 et P4 disponibles.

## 3. Appliquer et suivre

**Appliquer…** ouvre une confirmation dans la fenêtre. Vérifie le nombre de suppressions et les liens déjà en jeu. Une édition du spectacle retire les autorisations MIDI de cue. **Confirmer** relit la première page et, si elle est différente, la page affichée. Le moteur compare encore la révision, le compteur de départs, les séquences actives, les captures et les définitions avant d’écrire.

**Annuler** ou **Échap** interrompt la confirmation, y compris pendant la dernière relecture. La confirmation expire après 25 secondes. Masquer ou désactiver la fenêtre et rappeler un espace de travail l’annulent également. Après transmission du lot, attends l’accusé. Un doute sur le résultat demande une relecture. La fenêtre ne répète jamais automatiquement l’édition.

Le volet **Suivi** affiche les presets relus et leurs liens. Pour une réaffectation, le total de la cible inclut ses liens antérieurs. Une cible commune à plusieurs sources est présentée sur chaque ligne concernée. **Usages…** ouvre le [détail des références](references-ui.md) de la ligne sélectionnée.

**Historique…** permet d’annuler ou de rétablir le lot en une opération. Après annulation la fenêtre relit les sources initiales. Après rétablissement elle consulte les presets conservés et les remplaçants. Les valeurs de suivi correspondent à l’état actuel et peuvent donc différer de l’ancien lot si d’autres opérations sont intervenues. Cette consultation ne soumet aucune modification.

En cas d’échec de sauvegarde automatique, vérifie les valeurs relues avant de poursuivre. L’opération peut déjà être appliquée en mémoire. Corrige la cause de l’échec et sauvegarde le spectacle. Un chargement, une déconnexion ou la fermeture de la vue abandonne le brouillon local et le suivi de la fenêtre. Les éditions déjà appliquées appartiennent à l’historique du spectacle. L’ouverture d’un spectacle contenant un lot exige une version comprenant la commande `PRESETLOT`.

## Essais locaux

Avec le moteur optimisé dans `target/release`, exécute les deux bancs dans le dossier du projet.

```sh
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
python3 -B tests/preset_batch_protocol.py
python3 -B tests/preset_batch_ui.py
```

Les essais utilisent des spectacles fictifs sous `.tmp` et des fenêtres Tk masquées. Ils couvrent les 32 opérations, la pagination de 140 liens, les captures, les conflits au dernier instant, le suivi, les codes DIM16, l’historique et un échec de sauvegarde automatique. Aucun périphérique de scène n’est sollicité. Le [contrat des lots](presets-lots.md) précise les formats et les limites.
