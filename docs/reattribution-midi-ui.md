# Réattribuer une liaison depuis le pupitre

Ouvre **MadMapper → Cues MIDI**. Dans **Messages de cue**, lis une cue et sélectionne le rang enregistré à reprendre. Clique sur **Réattribuer…**. Tu peux aussi sélectionner une ligne dans **Revue et armement**, puis cliquer sur **Réattribuer le rang…**. Cette deuxième entrée reprend la liste des cues de la revue et annule les validations de pages en cours. Il faudra refaire la revue avant tout armement.

1. Vérifie la cue, le rang et la révision en haut de la fenêtre. Le type du message reste fixe. La sortie désigne un numéro logique dans Lanterne.
2. Saisis la sortie, le canal et le numéro de destination. Indique de 1 à 64 cues dans le champ **Cues**. Par exemple, `1:2-4 2:9` désigne quatre cues. Le pupitre développe les plages, refuse les doublons et affiche les cues dans l’ordre des séquences et des numéros.
3. Clique sur **Vérifier le lot**. Pour chaque cue, contrôle le rang et les octets avant et après. Une note comporte un départ et un relâchement. Un changement de programme n’a pas de valeur séparée. Les valeurs des contrôleurs et les vélocités restent propres à chaque cue.
4. Si la source ou la destination porte encore un plan de départ, ferme cette fenêtre et examine **Sorties et plans actifs**. Retire explicitement le plan concerné avant de recommencer. En cas de source absente, de plusieurs occurrences, de collision ou de dépassement du nombre de messages, corrige les rangs ou la liste. Un lot bloqué ne modifie aucune cue.
5. Vérifie les affectations dans MadMapper. Le pupitre n’ouvre aucun port et ne déclenche aucun départ pour les tester. Pour appliquer le lot, clique sur **Réattribuer…** et confirme la révision et les deux liaisons.

**Avant de confirmer**, conserve une sauvegarde distincte si une ancienne version de Lanterne doit encore ouvrir le spectacle. Les anciennes versions ne savent pas relire ces lots. Si AUTOSAVE est actif, l’édition est immédiatement soumise à la sauvegarde automatique. La confirmation coupe tous les plans de départ MIDI, y compris ceux des autres sorties.

Le pupitre relit les messages de chaque cue et vérifie la coupure des plans. Si la liaison se coupe ou si la réponse arrive trop tard, contrôle le résultat en relisant les cues. Aucune confirmation n’est réémise. Fermer la fenêtre après envoi n’annule pas l’édition. Utilise **Annuler** pour revenir sur l’ensemble du lot ou **Rétablir** pour le restaurer. Aucun de ces gestes ne réarme les sorties.

Le [guide du protocole](reattribution-midi.md) décrit les limites, les codes de blocage et le format du journal.
