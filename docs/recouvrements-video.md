# Repérer les cibles vidéo communes à plusieurs cues

Avant une répétition, ouvrir **MadMapper → Répétition à blanc** et saisir les adresses lumière qui peuvent se croiser, par exemple `1:1-8 2:3 3:1`. Choisir **Examiner**. Le bouton **Cibles communes** indique combien de cibles programmées apparaissent dans au moins deux cues différentes. Le même contrôle est disponible depuis [Conduite…](mapper-conduite.md) sur toute la liste de la revue OSC, y compris ses lignes masquées.

**Ce sont des conflits potentiels.** Le relevé ignore l’ordre des départs, leur simultanéité, les actions manuelles et la réception par le logiciel vidéo. Une répétition volontaire est possible. Même avec zéro cible commune, deux commandes différentes peuvent viser la même action dans le projet vidéo.

## Lire le relevé

1. Choisir une cue surlignée. Le détail donne les premiers numéros de cibles à vérifier. Une alerte propre à la cue, par exemple un contrat divergent, reste prioritaire dans la colonne **Contrôle**.
2. Presser **Cibles communes** pour voir le tableau complet. La première cible partagée de la cue est sélectionnée, ou la première du tableau si la cue ne partage rien. Les recouvrements entre plusieurs séquences apparaissent avant ceux d’une même séquence. Dans chaque ensemble, les écarts de type ou de valeur passent en tête.
3. Sélectionner une cible. **Cues** compte les adresses lumière distinctes. Le détail donne la cible complète, le nombre de séquences, tous les rangs programmés, leurs valeurs et leur admission locale. Les adresses sont classées numériquement. Au-delà de 32 rangs, la page contenant la première occurrence de la cue s’ouvre. **Précédents** et **Suivants** permettent de parcourir les autres rangs.
4. Choisir une **adresse soulignée** pour relire immédiatement la cue et le rang concerné. Les deux adresses d’un écart sont accessibles même si elles figurent sur des pages différentes. Au clavier, dans le tableau, appuyer sur **Entrée**, parcourir les liens avec **↑** et **↓**, puis appuyer sur **Entrée** pour suivre le lien choisi.
5. Le détail de la cue rappelle le numéro de cible, le rang dans cette cible, la commande et sa destination, puis le bilan complet de la cue. Les liens de l’écart permettent de passer d’une cue à l’autre. **Cibles communes** retrouve la cible et la page du rang choisi. **Retour aux cues** garde la sélection courante sans choisir un nouveau rang.
6. **Effacer** retire les deux tableaux. Après modification, refaire **Examiner**. Une nouvelle lecture, même identique, annule la navigation précédente. Un changement de sélection ou de page pendant un appui annule cet appui.

Le numéro de rang à gauche est la position dans la liste de la cible. Par exemple, le rang 2 048 d’une cible partagée par 64 cues peut renvoyer à **MAP 32** dans la dernière cue. Ces numéros ne donnent aucun ordre de déclenchement.

La colonne **Programmation** compare tous les rangs mémorisés. **Rangs admis** retient les commandes admises localement au moment du relevé. **Écart** indique deux valeurs ou types différents entre deux cues. Le détail donne les numéros et les adresses, même sur des pages séparées. **1 cue** indique que les rangs admis appartiennent tous à la même cue. Un point d’interrogation signale les admissions inconnues. Si des valeurs programmées diffèrent sans écart établi entre les rangs admis, **Écart programmé** donne deux exemples de la programmation. L’indication d’admission reste inchangée, y compris si elle est inconnue. Aucun de ces états ne confirme la réception dans MadMapper.

Une lecture de l’éditeur MIDI portant sur les mêmes réglages conserve la répétition. Les deux lectures privées de la répétition exigent des numéros d’armement. Même avec les mêmes cues, le même port et le même spectacle, un nouvel armement annule le bilan précédent. Refais **Examiner** si le numéro change, si un plan valide ne correspond plus à ses rangs ou si le pont OSC signale moins de cues mappées que celles admises dans la liste. Les autres fenêtres peuvent continuer leurs observations sans numéro. Elles ne remplacent aucune des deux lectures privées.

Si `1:1` et `2:3` appellent toutes deux la vidéo 5 et règlent l’opacité à 0,25 et 0,75 sur la même destination, deux lignes apparaissent. **Même départ** invite à contrôler si la vidéo doit être relancée. **Valeurs différentes** invite à décider quelle cue doit piloter l’opacité. Rien ne permet ici de dire quelle valeur sera reçue la dernière.

## Isoler un conflit dans Cibles communes

En vue par cible, l’heure du relevé, la session et la révision figurent en fin de détail. Dans une petite fenêtre avec de gros caractères, choisir **Retour aux cues** pour retrouver le champ des adresses et sa saisie. La recherche de cible reste disponible.

Le bandeau indique le nombre de cibles visibles sur le total du relevé et la cue sélectionnée. Pour retrouver un réglage, saisir une partie du chemin dans **Cible** ou le nom d’une famille comme `NOTE`. La recherche ignore la casse et lit les caractères tels quels. Les chemins `/Gain` et `/gain` restent deux cibles distinctes.

Les trois cases se combinent avec la recherche.

- **Écarts prog.** garde les changements de type, de valeur ou de vélocité entre cues. Ils restent visibles même si les commandes sont bloquées ou si leur admission est inconnue. Vérifier aussi **Rangs admis**.
- **Multi-séq.** garde les cibles communes à plusieurs séquences, même pour deux commandes identiques.
- **Cette cue** garde toutes les cibles communes de la cue indiquée dans le bandeau. Pour les voir toutes, choisir **Tout**, puis **Cette cue**. Chaque cible conserve ses autres cues pour permettre la comparaison.

**Ctrl+F**, ou **⌘F** sur Mac, place le curseur dans **Cible**. **Entrée** ou **↓** rejoint le chemin exact si la casse correspond, sinon la sélection visible ou le premier résultat. Par exemple, saisir `/v2` puis appuyer sur **Entrée** permet d’atteindre `/v2` même si `/v21` le précède. Dans la liste, **Entrée** donne ensuite accès aux adresses soulignées.

Les numéros de cibles et de rangs restent ceux du relevé entier. Si la sélection disparaît, le détail se vide. **Tout** ou **Échap** dans le champ retire les filtres et retrouve la sélection et sa page si aucune autre ligne n’a été choisie. Zéro résultat peut simplement indiquer un filtre trop étroit. Un retour par adresse conserve les critères et actualise **Cette cue**. **Examiner** et **Effacer** réinitialisent les filtres. Une modification des filtres pendant un appui annule le saut en cours.

## Ce qui est comparé

| Famille | Critère |
|---|---|
| Vidéo | Même numéro de 1 à 65 536, porté par LINK MM ou par le paramètre OSC entier `/cues/selected/cues/start_by_number`. Le numéro dépend de la banque sélectionnée côté vidéo. Deux numéros différents sur ce raccourci restent distincts. |
| OSC | Même chemin littéral, casse comprise. La comparaison porte sur le type et la valeur encodée, y compris vecteurs, chaînes, booléens et impulsions. Les réels sont comparés à la précision 32 bits transmise. |
| NOTE | Même sortie, canal et note. Les vélocités sont comparées. Une note ON suivie de son OFF représente un seul rang. |
| CC ou PC | Même sortie, même canal, même famille et même numéro de contrôleur ou de programme. Pour un CC, la valeur est aussi comparée. |

Les couples IP et port OSC différents restent séparés. Le numéro de vidéo d’un LINK utilise la destination de la passerelle au moment du relevé. Pour un MAP, la destination vient du contrat enregistré, même si la passerelle ne l’admet pas. Une ligne sans destination établie peut être rapprochée d’une seule destination connue pour cette cible. Si plusieurs destinations sont connues, les lignes sans destination sont comparées entre elles uniquement. Un MAP sans contrat reste non admis.

Pour le MIDI, chaque sortie ouverte correspond à une seule clé physique dans le relevé. La fenêtre indique le numéro logique et la génération disponible, sans afficher de clé de pilote. En l’absence de sortie vérifiable, la comparaison est celle de la programmation sur le port logique. Aucune équivalence entre numéro vidéo, note et programme MIDI n’est supposée.

## Limites et vérification

La [lecture à blanc](repetition-video.md) conserve ses limites de 64 cues distinctes, 32 paramètres OSC, 16 rangs MIDI et un LINK par cue, avec les limites de messages de chaque port. Au maximum, 3 136 rangs peuvent former 1 568 groupes partagés. Des rangs répétés dans une seule cue ne créent pas de groupe transversal. Dans le tableau des cues, **Contrôle** et le détail signalent séparément les [cibles répétées dans une cue](repetition-video.md).

Le second tableau réutilise le même relevé complet. Le consulter, le parcourir ou le quitter ne demande aucune lecture supplémentaire et ne change aucune autorisation. Une révision ou admission observée différente, un changement de saisie ou une session remplacée invalident les deux tableaux. Le relevé reste ponctuel. Un changement entre deux observations peut lui échapper.

Avec un moteur optimisé local dans `target/release`, exécuter `python3 -B tests/mapper_overlap.py`, `python3 -B tests/mapper_jump.py` puis `python3 -B tests/mapper_scope.py`. Le deuxième essai vérifie la navigation sur 2 048 rangs simulés et la relecture d’une liste de 64 cues dans le moteur privé. Le troisième filtre 1 568 cibles simulées et contrôle trois cues dont deux décimales sur le moteur privé. Les essais Tk masqués utilisent des réponses synthétiques pour les admissions actives et un moteur privé par tubes pour vérifier les trois séquences sans émission. Les essais existants sont `tests/mapper_rehearsal.py` et `tests/mapper_run.py`.
