# Organiser les parties et les temps d’une cue

Ouvrir **Vues → Parties et noms de cue…** et saisir la séquence puis la cue. **Lire la cue** récupère les temps sans lancer de lecture. Depuis la [feuille de séquence](cues_ui.md), choisir une ligne puis **Parties…** pour ouvrir directement la cue correspondante.

Le tableau de gauche affiche les attributs présents dans la cue, y compris les valeurs suivies. Il indique la couche absolue, relative ou les deux, la partie, les temps effectifs et leur origine. Les flèches parcourent les résultats par pages de 128 attributs. L’indication de lecture en haut décrit le dernier relevé.

## Affecter une partie

1. Choisir un numéro de 1 à 32 dans le panneau **Parties**. Saisir le fondu et le délai en millisecondes et cliquer sur **Créer la partie**. Pour une partie existante, **Appliquer les temps** actualise ses réglages. La partie 0 reprend les temps généraux de la cue.
2. Surligner une ou plusieurs lignes à gauche. Un clic sur une ligne renseigne l’attribut et ses temps. Le bouton **Sélectionner ces ID** remplace la sélection du programmeur par les appareils de ces lignes. Le surlignage seul reste local. Échap dans le tableau le retire.
3. Vérifier la sélection du programmeur indiquée sous le tableau. Elle peut inclure des appareils d’autres pages. Seuls les douze premiers ID sont affichés pour les longues sélections.
4. Choisir l’attribut puis **Affecter à** la partie préparée. **Tous** couvre les attributs présents dans la cue pour chacun des appareils de la sélection. Chaque appareil doit avoir au moins un attribut dans la cue.

Les réglages de partie sont communs aux couches absolue et relative de l’attribut. **Partie 0…** libère l’affectation des attributs de la sélection. **Dissoudre…** supprime la partie et rend tous ses attributs à la partie 0, y compris ceux des autres pages.

## Comprendre les temps

Un temps individuel a priorité sur la partie. La partie a priorité sur le temps général de la cue. La colonne **Origine** indique la règle appliquée. Dans le panneau de sélection, **Temps individuels** enregistre le fondu et le délai saisis. **Retirer les temps…** rétablit ceux de la partie ou de la cue. La dissolution d’une partie conserve les temps individuels.

Par exemple, avec une cue immédiate, une partie à 500 ms de fondu et 100 ms de délai fait évoluer ses appareils de 100 à 600 ms après le départ. Un appareil de cette partie avec un temps individuel de 0 ms et un délai de 650 ms bascule directement à 650 ms. Les valeurs vont de 0 à 4 294 967 295 ms. Les modifications de temps s’appliquent au prochain départ.

## Comparer au départ en cours

Surligner une ligne puis choisir **Comparer en lecture…**. La [fiche de lecture](lecture-parties.md) distingue les temps programmés des temps lancés, la cible et la contribution de chaque couche avant fusion. **Actualiser** demande un nouvel instantané de cette ligne sans relancer la cue.

## Noms et structure

Les noms de séquence, de cue et de partie conservent accents et casse dans une limite de 80 octets UTF-8. Retirer les espaces aux extrémités et les caractères de contrôle. Cliquer sur **Nommer** pour enregistrer un nom ou confirmer son effacement après avoir vidé le champ.

- **Copier** crée une nouvelle cue à une adresse libre. La copie ordinaire reprend les données propres à la source et s’inscrit dans le suivi de la destination. **Copier tout l’état suivi** inclut les valeurs héritées et conserve les références de presets. L’enchaînement et le lien vidéo éventuels suivent les deux modes de copie. La source reste affichée.
- **Déplacer la cue…** renumérote la cue et met à jour les exécuteurs, les télécommandes GO et les repères de timecode associés. Les macros restent littérales. Les vérifier ainsi que le nouvel ordre du suivi avant le prochain départ.
- **Supprimer…** retire la cue, ses parties et son lien vidéo éventuel après confirmation. Une cue en lecture ou visée par un exécuteur, une télécommande ou le timecode est protégée. Une suppression peut modifier le suivi des cues suivantes.

## Vérifications

La ligne **En préparation** signale les noms ou les temps de partie saisis localement. La vue contrôle le numéro de chaque réponse `PARTS` et le moteur vérifie la révision de chaque `PARTEDIT`. Une révision périmée exige une relecture et la vérification de la sélection avant de reprendre. Aucune opération refusée n’est automatiquement répétée. Seules les commandes appliquées entrent dans l’historique et les sauvegardes.

Le parcours de la vue masquée vérifie notamment les trames DMX du moteur isolé, les temps, la pagination, les deux modes de copie, la protection des liens, les annulations et la reprise du journal. Les essais du moteur couvrent aussi le déplacement d’une cue en cours de fondu.
