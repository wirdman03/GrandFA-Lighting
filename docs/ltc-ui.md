# Écouter une ligne LTC et lui confier le spectacle

Ouvrir **Sorties locales → Entrée LTC…**. La fenêtre distingue l’écoute audio de l’autorisation de piloter le timecode. À l’ouverture, elle interroge seulement le moteur. Si une autre fenêtre a déjà armé l’entrée, l’état **Conduite active** le signale.

**Fermer la fenêtre laisse l’entrée dans son état actuel.** Pour couper la ligne, choisir **Fermer cette entrée** et vérifier la mention **Entrée fermée**. Si le flux a changé ou si son état est incertain, **Arrêt LTC général** demande la fermeture de toute entrée LTC du moteur, quelle que soit sa génération. Ces boutons restent utilisables pendant les confirmations. L’arrêt LTC ne remplace pas une commande d’arrêt de toutes les séquences.

Une fois la fenêtre fermée, le pupitre principal garde un témoin cliquable tant que l’entrée est active ou en défaut. Le menu **Sorties locales → Arrêt LTC général** reste disponible. Si **Pilote à vérifier** apparaît après un arrêt, le moteur a retiré la conduite mais le pilote n’a pas confirmé sa fermeture. Contrôler la capture dans le système avant d’ouvrir une autre ligne.

## Préparer la source

1. Préparer une entrée ligne dédiée au LTC à **48 kHz**. Cliquer sur **Rechercher…** pour interroger les entrées locales. Le système peut demander une autorisation audio. Aucune entrée n’est choisie d’office.
2. Sélectionner une ligne et contrôler le nom et la clé. Deux périphériques peuvent porter le même nom. Les champs en lecture seule permettent de parcourir le texte jusqu’au bout. **Suite** et **Retour** consultent l’inventaire par pages de 16 entrées, dans la limite de 128. Une nouvelle recherche crée un nouvel inventaire.
3. Choisir le signal mono, le canal 1 ou le canal 2 d’un signal stéréo. Régler la cadence d’après l’émetteur. Les valeurs proposées sont 23,976, 24, 25, 29,97 et 30 images/s. Pour 29,97, le bit du mot LTC indique si la numérotation saute certaines images. Les règles détaillées figurent dans le [guide du décodeur](time_inputs.md).
4. Choisir **Écouter…**, vérifier l’entrée, le canal et la cadence puis **Confirmer l’écoute**. La vue relit l’état du moteur avant d’envoyer la demande. En **Écoute seule**, l’entrée ne conduit aucun repère.
5. Vérifier le niveau, la progression de la position, le sens et la mention **Synchronisé**. Pour changer le format ou la source, fermer l’entrée et refaire une recherche.

## Lire les mesures

| Indication | Interprétation |
| --- | --- |
| Position, sens, âge | Dernière position décodée en heures, minutes, secondes et millisecondes. Les trois derniers chiffres sont des millisecondes. L’âge en ms est celui indiqué par le moteur au moment de la lecture. |
| Crête | Amplitude maximale du dernier bloc reçu sur le canal choisi. La valeur brute va de 0 à 32 768. Le niveau en dBFS vaut 20 fois le logarithme décimal de la crête divisée par 32 768. Le silence donne −∞. |
| Blocs, échantillons | Compteurs de la capture. S’ils augmentent sans position décodée, contrôler le canal, la cadence et le niveau fourni. |
| Blocs perdus, erreurs audio | Incidents signalés par le pilote ou la file de réception. Une rupture peut placer la ligne en défaut. |
| Positions décodées, mots invalides | Lectures valides et erreurs de décodage. Un signal absent peut simplement laisser le lecteur en acquisition. |

Les mesures sont relues environ trois fois par seconde. Le moteur décode le signal indépendamment de cet affichage. Deux positions voisines dans le même sens et une dernière lecture âgée de moins de 100 ms sont nécessaires pour signaler la synchronisation. Des mots répétés à position fixe ne suffisent pas.

## Autoriser la conduite

Arrêter le transport du timecode et libérer tout maître MIDI ou ArtTimeCode avant l’armement. Cliquer sur **Autoriser la conduite…**. Lire le sens annoncé, y compris en marche arrière, puis **Confirmer la conduite**. Les repères peuvent lancer des cues et modifier les niveaux du spectacle. Le moteur attend un nouveau mouvement cohérent avant d’appliquer une position.

Chaque confirmation expire après 20 s. **Annuler**, Échap ou le masquage de la fenêtre la retirent avant l’envoi. Une autre sélection, une nouvelle session ou une révision différente invalide la demande. Le dernier contrôle doit répondre en moins de 500 ms. Pour l’armement, la vue vérifie à nouveau le flux, le sens et la synchronisation. Le moteur contrôle encore la génération, la révision et la disponibilité du signal lors de l’exécution.

Si le mouvement exploitable manque pendant 250 ms en conduite, le moteur retire la référence et marque la ligne **Entrée en défaut**. Les dernières mesures servent au diagnostic. Fermer cette entrée puis reprendre toute la procédure. Après une perte de liaison ou une réponse incomplète, utiliser **Relire l’état**. Une demande dont la réponse manque peut avoir été exécutée. Lanterne ne répète aucun ordre d’ouverture ou d’armement.

## Vérification et limites

Le test `tests/line_time_ui.py` utilise Tk masqué, un inventaire fictif et une horloge simulée. Il vérifie les deux confirmations, les doublons de noms, les changements de génération et de sens, les refus, les délais dépassés, l’arrêt prioritaire et la reconnexion. Le moteur optimisé est lancé dans un répertoire temporaire avec un filtre qui n’autorise que `LTC STATUS` pour la vue.

Aucune entrée physique n’est ouverte par ces essais. La compatibilité du pilote, la qualité du signal et le décalage entre un repère audio et la lumière réelle restent à mesurer sur le matériel de la régie avant une utilisation en spectacle.
