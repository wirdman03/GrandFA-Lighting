# Conduite vidéo au millième

Une cue lumière comme `3:1.001` peut déclencher le numéro vidéo `65536`. La première adresse désigne la séquence 3 et la cue 1.001. Le numéro adressé au lecteur vidéo reste un entier de 1 à 65 536.

## Préparer un départ

1. Lire et confirmer le [catalogue OSCQuery](catalogue.md) du projet voulu. Dans [Plusieurs cues](mapper-plan.md), saisir par exemple `3:1.001 3:1.002`. Énumérer les cues décimales une à une.
2. Vérifier les numéros et paramètres dans la [répétition vidéo](repetition-video.md). La revue des paramètres contrôle la génération de la passerelle jusqu’à la relecture finale. Une révocation en cours de revue impose de recommencer. Consulter ne modifie aucune autorisation.
3. Vérifier séparément l’autorisation des numéros **LINK MM** et les [indices admis dans chaque cue](mapper-bindings.md). La sélection des indices reste vide tant que l’opérateur ne l’a pas composée. L’armement seul ne rejoue aucun départ.
4. Contrôler la projection et, si le projet le permet, [relire les valeurs](retour-mapper.md). Une opacité lisible peut être comparée. Un ordre de départ en écriture seule et une impulsion ne prouvent aucune lecture vidéo.

## Ce que le pont transmet

Dans un même lancement, le pont considère d’abord le lien MM autorisé puis les paramètres admis par indice croissant. Sur le seul chemin OSC `/cues/selected/cues/start_by_number`, il regroupe les répétitions du dernier numéro transmis. Le détail de la répétition vidéo signale les lignes concernées. Le comptage des réglages enregistrés et admis reste inchangé.

| Programmation autorisée, dans l’ordre | Datagrammes produits |
|---|---|
| LINK 42, MAP départ 42 | Un départ 42 |
| LINK 42, opacité 0,25, MAP départ 42 | Un départ 42 puis une opacité |
| MAP départ 42, MAP départ 7, MAP départ 42 | Les trois départs dans cet ordre |
| Deux impulsions identiques | Deux impulsions |
| Deux lancements distincts de la même cue, chacun vers 42 | Un départ 42 par lancement transmis |

Le regroupement s’arrête à la fin de chaque lancement. Il ne rapproche ni deux séquences, ni deux envois manuels, ni un message MIDI et un ordre OSC. Une autre méthode OSC peut aussi déclencher une vidéo selon le projet. Vérifier ces correspondances sur place. Une ligne regroupée ne compte ni comme un datagramme envoyé ni comme un rejet. Les retraits d’autorisation, interruptions et délais du pont continuent de s’appliquer.

## Après une renumérotation

Si `3:1.001` devient `3:1.002` et que l’ancienne `3:1.002` est décalée à `3:1.003`, les liens stockés, l’exécuteur et les repères de timecode suivent les identités déplacées. Les paramètres des cues déplacées perdent leur admission. La permission globale des numéros LINK peut rester active. Pour empêcher tout départ pendant la révision, utiliser **Arrêt total** sur la passerelle.

**Relire aussi les macros avant de les exécuter.** Elles conservent les adresses littérales de leur texte. Après ce décalage, `LINK 3:1.002 MM 42` viserait la nouvelle occupante de `3:1.002`. Si l’ancienne adresse a disparu, une action qui demande cette cue échoue. Vérifier les références dans le texte, corriger celles qui doivent suivre une identité et revoir les autorisations avant la prochaine restitution.

## Perte et reprise

Un échec de consultation HTTP seul laisse possibles les émissions UDP déjà admises. En cas de doute, couper explicitement la passerelle. Relire l’identité du serveur, le port et les contrats avant de [réarmer](mapper-rearm.md). La réouverture du spectacle conserve les réglages et oublie les permissions. Vérifier les indices à nouveau. La première émission automatique attend un nouveau départ.

## Vérification isolée

Exécuter `python3 -B tests/mapper_milli.py --engine chemin/vers/lanterne`. Le banc crée un spectacle temporaire et utilise un serveur HTTP et un témoin UDP sur deux ports éphémères de `127.0.0.1`. Il vérifie chaque octet de 27 datagrammes, les compteurs du pont, 13 consultations GET, les trames DIM16 de 512 octets, le journal et son point de retour. Il couvre une révocation tardive, la macro, le timecode avant et après renumérotation, une identité de serveur modifiée, une réponse HTTP 503, le réarmement, l’annulation, le rétablissement et la réouverture. Les retours OSCQuery sont synthétiques. Le banc n’évalue ni MadMapper réel, ni les délais d’un réseau de spectacle, ni la projection.
