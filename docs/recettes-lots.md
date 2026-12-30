# Actualiser les calculs figés d’une séquence

Une recette associe des groupes à des presets. En mode automatique, ses lignes suivent la composition actuelle des groupes. Un calcul figé garde les liens déterminés lors du calcul précédent. Si un groupe ou une ligne change, les liens enregistrés peuvent devenir périmés.

La revue compare les liens par appareil, attribut et couche absolue ou relative. Sur une même couche, la dernière ligne applicable l’emporte. La comparaison tient compte du preset et de son décalage. Modifier la valeur d’un preset sans changer le lien ne périme pas le calcul. Rétablir un groupe à composition identique peut suffire à remettre le calcul à jour.

## Lire une séquence

Demande une page avec `COOKPAGE requête séquence début`. Le début est un index dans la liste ordonnée des cues. La première page commence à 0, la suivante à 32. Les numéros absents ne consomment aucune ligne. Une séquence vide renvoie une première page vide.

```text
COOKPAGE 1 4 0
OK COOKPAGE #1 revision=18 seq=4 start=0 total=2 5@1@STALE@2@4@4@2@0@2@2@1 9@2@STALE@2@4@4@2@0@2@2@1
```

Conserve la même révision entre les pages. Chaque mot décrit une cue dans cet ordre.

```text
numéro@identité@état@lignes@avant@après@ajouts@modifications@retraits@saisies@collisions
```

| État | Signification |
| --- | --- |
| EMPTY | Aucun calcul figé et aucune ligne. Des valeurs manuelles peuvent exister. |
| AUTO | Calcul dynamique. Les nombres avant et après sont identiques. |
| FRESH | Les liens figés correspondent aux lignes actuelles. |
| STALE | Des lignes subsistent et le calcul figé diffère. Seul cet état permet une actualisation groupée. |
| ORPHAN | Les dernières lignes ont été retirées, mais des liens figés subsistent. Examiner cette cue séparément avant de décider si un retour à AUTO convient. |
| MISSING | La cue demandée dans un aperçu est absente. L’identité et les compteurs valent zéro. |

Dans l’exemple, chaque cue a deux lignes et quatre liens figés. Deux liens disparaîtraient et deux seraient ajoutés. Deux saisies manuelles restent en place, dont une masque un lien proposé. La revue compte les liens même sous une saisie manuelle. Le détail de `COOKCHECK 4:5 MERGE 0 66` indique alors `KEEP` et peut compter moins de retraits visibles. Aucune saisie manuelle ne sera effacée.

## Préparer et confirmer

Sélectionne explicitement 1 à 32 numéros distincts de la même séquence, sans préfixe de séquence. Les entrées sont des entiers décimaux sans signe ni zéro initial. Les numéros de requête sont positifs sur 64 bits. Les séquences et les cues vont de 1 à 65 535. Chaque demande tient dans 512 octets ASCII.

```text
COOKPLAN 2 18 4 9 5
OK COOKPLAN #2 revision=18 seq=4 ticket=1 state=READY changed=2 9@2@STALE@2@4@4@2@0@2@2@1 5@1@STALE@2@4@4@2@0@2@2@1
COOKMERGE 3 18 1 4 9 5
OK COOKMERGE #3 revision=19 seq=4 changed=2
```

L’aperçu demande le numéro de requête, la révision, la séquence et les cues. La confirmation ajoute le ticket après la révision et reprend strictement le même ordre. Le numéro de requête identifie la réponse. Le ticket est celui de l’aperçu `READY` du moteur courant. `INVALID` renvoie un ticket nul et le nombre de cues périmées, sans permettre de fusion partielle.

Une nouvelle commande de lot, même refusée, consomme le ticket précédent. Toute édition du spectacle, un arrêt général, une libération ou une déconnexion oblige à reprendre la revue. Les consultations individuelles `RECIPES` et `COOKCHECK` restent possibles. Les aperçus de calibration et de réattribution MIDI ont leurs propres confirmations.

La fusion actualise uniquement les liens figés. Elle ne lance aucune cue, ne modifie aucun groupe et laisse les lectures en cours dans leur état actuel. Les nouvelles associations seront utilisées lors des prochains départs qui les sollicitent, y compris par le suivi de séquence. Comme toute édition, elle retire les plans de départ MIDI. Elle ne réarme aucune sortie.

Le journal reçoit une seule entrée `BATCH` composée de commandes `COOK … MERGE`. Une seule annulation ou restauration couvre tout le lot. Si la réponse signale « commande appliquée » et une suspension d’AUTOSAVE, l’édition est déjà effective. Relis le résultat et sauvegarde le spectacle sans renvoyer la confirmation.
