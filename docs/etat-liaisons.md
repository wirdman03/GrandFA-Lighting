# Relire les entrées et les sorties du poste

Ouvre **Sorties locales → État des liaisons…**. Au retour sur un moteur détaché, relis les états avant de reprendre la conduite. Cette vue ne contient aucun bouton pour armer, désarmer ou envoyer une valeur.

Le bouton **Cadence** ouvre les [mesures du moteur](cadence-moteur.md), y compris sur un ordinateur sans sortie raccordée.

## Lire le tableau

- **Relire** ou **F5** demande un nouveau relevé. Chaque ligne décrit le dernier état que le moteur a constaté. Les douze lectures sont successives. La fenêtre donne la durée de la collecte et l’âge depuis son début.
- **Actives ou à vérifier** masque les lignes inactives sans alerte. Le filtre ne fait aucune requête. Sélectionne une ligne pour lire sa destination, ses compteurs ou son défaut. Le défilement horizontal permet de retrouver une adresse longue.
- **Suivre toutes les 3 s** relance une collecte trois secondes après la fin de la précédente. Cette option est désactivée à l’ouverture. Elle s’arrête quand la fenêtre est masquée, en cas de relevé incomplet, de perte de liaison ou de modification détectée de la configuration. Un relevé vieux de huit secondes est effacé. Relis après un changement de spectacle ou de moteur.
- **À vérifier** inclut les lignes inconnues et les compteurs d’incidents. Certains compteurs sont cumulatifs. Lis deux fois pour voir s’ils augmentent. Le signe `!` signale un défaut ou un incident comptabilisé.
- **Inconnu** signifie que le moteur n’a pas répondu à temps, a refusé la lecture ou a fourni des informations contradictoires. N’en déduis aucun arrêt. Vérifie la liaison avec le pupitre et relis.

## Interpréter les lignes

| Famille | Vérification |
|---|---|
| Art-Net et sACN | Une ligne prête est configurée. Une ligne armée peut recevoir ou émettre. Vérifie séparément les annonces et la Sync sACN dans la [vue réseau](net-dmx-ui.md). |
| DMX sur USB | Vérifie le sens, l’univers et la source d’entrée si elle existe. « Absent » concerne le port de cette session. Aucun inventaire du matériel n’est lancé. |
| MadMapper et OSC | Distingue les GO liés, les cues admises et les canaux de retour OSC. La [conduite vidéo](mapper-conduite.md) détaille les affectations programmées. |
| MIDI | Un port ouvert, un plan de cues admis, une horloge et un timecode constituent des lignes distinctes. Ils peuvent tous utiliser le même port. Un changement d’ouverture invalide les anciennes autorisations. |
| MTC et LTC | Un appel MIDI déjà engagé peut finir après un ordre d’arrêt. Une référence perdue peut être signalée lors du traitement suivant de l’horloge. Pour le LTC, distingue écoute et conduite. |
| Témoins locaux | Le moniteur Art-Net et le miroir sACN restent sur le poste. Le miroir à priorité zéro est activé. Il est indiqué « coupé » après désactivation. |

Le total compte des **lignes actives**, entrées comprises. En cas de lecture partielle, **≥** précède le nombre de lignes actives confirmées. Un tiret indique que ce nombre est inconnu. Il ne donne ni le nombre de périphériques physiques ni le nombre de destinataires. Une lecture peut constater un défaut et la protection du pilote peut fermer la liaison. Aucune lecture ne prolonge les droits. La réception d’un signal, l’affectation dans MadMapper et l’état d’un projecteur demandent des contrôles distincts.

Le [contrat de lecture](ports-lecture.md) décrit chaque réponse. Le test `python3 -B tests/port_overview.py` exerce la péremption, le retour du pupitre, le contrôle des générations et deux collectes pendant la lecture d’un spectacle privé. Les tests locaux ne nécessitent aucun port physique.
