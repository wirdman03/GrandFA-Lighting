# Conduire une séquence dans la grille

Ouvre **Sequence Sheet**. Le titre suit la séquence de la surface. Selon la place, la ligne du dessous indique le nombre de cues, le mode de fusion, la priorité et la position du fader. Le titre ou **••• → Settings** ouvre la [feuille complète](cues_ui.md). Si elle contient déjà une saisie pour une autre séquence, Lanterne la conserve.

## Préparer et lancer

- Clique sur le nom d’une cue. La colonne des numéros sert à [sélectionner et renuméroter](numeros-cues.md) les cues. Le jaune repère la ligne de travail. Le clic remplace la [ligne de commande](commandes-surface.md) par `Goto Sequence 2 Cue 30` pour la cue 30 de la séquence 2. Vérifie la cible avant de valider avec Entrée. Le clic seul ne lance rien.
- **Go+** avance la séquence depuis sa position de lecture, indépendamment du Goto préparé. **Go−** recule et **Off** arrête cette séquence. Ces trois boutons envoient immédiatement leur commande.
- Le cadre vert indique la cue active, l’orange une pause confirmée et le cyan la prochaine cue dans l’ordre de la feuille. À l’arrêt, **Next** indique la première cue. Il n’y a pas de retour automatique après la dernière.
- Les flèches du bandeau changent de page. Clique sur l’indicateur de lecture en bas, ou sur **••• → Live**, pour retrouver la page de la cue active. Les vues d’une même surface partagent la séquence, la position et la sélection.

**Pause** et **Resume** visent la lecture en cours. Le moteur vérifie le lancement et l’état de pause, même après une relance de la même cue. La [pause locale](pause-sequence.md) laisse les autres séquences et entrées évoluer.

## Lire les temps

La feuille affiche les secondes jusqu’à la milliseconde. Une valeur de **0.35** correspond à **350 ms**. **Columns** alterne les colonnes de temps et de déclenchement. Sur un petit panneau, passe par **•••**.

| Colonne | Lecture |
| --- | --- |
| **Trig Type**, **Trig Time** | Départ de cette ligne. **Follow** et son attente proviennent de la cue précédente. **Go** indique l’absence de cet enchaînement interne. Une source externe peut aussi lancer la cue. |
| **Fade**, **Delay** | Fondu et délai de base de la cue. Des parties ou des réglages individuels peuvent durer plus longtemps. |
| **Follow →** | Attente programmée sur cette cue après la fin des transitions, avant la suivante. |
| **Video** | Numéro de la liaison vidéo enregistrée. |
| **Stored** | Nombre de valeurs explicites. Les valeurs héritées ou issues des recettes ne sont pas comptées ici. |

La barre suit la plus longue transition, délais et parties compris. Elle évolue à chaque relevé réel. En bas, **Δ** indique le temps restant de cette transition et **F** le temps total avant l’enchaînement automatique, transition comprise. En marche, ce sont des estimations à la [vitesse courante](vitesse-sequence.md). En pause, les durées locales restent figées. Si le relevé d’horloge manque ou dépasse deux secondes, la barre disparaît et la commande de pause devient indisponible. Un écran large donne plus de détails. Survole l’indicateur pour lire les temps locaux en millisecondes.

## Corriger une cue

1. Clique sur **Fade**, **Delay** ou **Follow →** dans la ligne voulue. Le premier chiffre remplace la valeur affichée. Entre des millisecondes entières de 0 à 4 294 967 295 ou précise les unités. `500`, `500ms` et `0.5s` donnent le même résultat. `1min2.5s` donne 62 500 ms. Les unités `j`, `h`, `min`, `s` et `ms` se suivent en ordre décroissant, une seule fois chacune. Seul le dernier nombre peut avoir des décimales. Le résultat doit être exact à la milliseconde.
2. Vérifie la séquence et la cue. **Annuler** ou Échap abandonne la saisie. **Please** ou Entrée transmet une seule modification. Le fondu et le délai de base sont écrits ensemble, avec la valeur inchangée de l’autre champ.
3. Attends **Édition vérifiée**. Chaque modification effective correspond à un pas d’annulation. Si la cible ou le spectacle a changé, annule et relis la ligne. En cas d’accusé manquant, incohérent ou d’erreur de sauvegarde, contrôle la feuille et la sauvegarde avant de réessayer.

**Follow →** peut agir sur la lecture en cours. **0** enchaîne dès la fin des transitions. **Off** coupe cet enchaînement. Le réglage **Tracking** demande une confirmation et concerne toute la séquence.

## Voir les parties et les origines

Choisis une ligne puis ouvre **Cue Parts** ou **Track Sheet**. Le menu **•••** indique la cible. Sans ligne choisie, la priorité va à la cue active, puis à la première ligne de la page.

- **Parts** affiche la base, les noms, les fondus et les délais des parties. Le total des attributs tient compte du suivi.
- **Track Sheet** détaille les couches absolues et relatives, la cue d’origine et la valeur ou l’expression. Le blanc signale une valeur locale, le cyan un héritage, le jaune un blocage et l’orange une libération. Les colonnes supplémentaires précisent l’état, la partie et les temps. Cette vue explique le contenu de la cue avant le mélange des séquences et les autres interventions sur la sortie.
- **Open** ou un clic sur une ligne de détail ouvre les [parties](parties-ui.md) ou les [origines du suivi](origine-cues-ui.md). **Back** revient à la liste des cues.

## Vérifications

La surface fournit la page courante et la cue active. Lanterne recoupe la définition de la séquence avec cette page pour chaque révision. En attendant, seules les lignes reçues de la surface sont disponibles, dans la limite de huit, et l’édition reste bloquée. La feuille complète affiche jusqu’à 64 lignes à la fois. Les vues de détail sont lues à la demande. Une incohérence de révision, de cible ou de contenu entre les pages interrompt le détail.

L’écriture utilise `PARTEDIT` avec la révision de départ. La confirmation exige l’accusé exact et la relecture de la nouvelle révision. Lanterne ne répète pas automatiquement une écriture. Pour reproduire les contrôles sur un spectacle temporaire avec le moteur compilé et Tk masqué, lance `python3 -B tests/surface_sequence.py`.

Le [calculateur](https://help.malighting.com/grandMA3/2.5/HTML/ws_calculator.html) et les [temps de fondu](https://help.malighting.com/grandMA3/2.5/HTML/masters_timing.html) servent de références pour le pavé. Les repères de conduite s’inspirent de la [Sequence Sheet du manuel grandMA3 2.5](https://help.malighting.com/grandMA3/2.5/HTML/cue_sequence_sheet.html). La grille et les commandes sont celles de Lanterne.
