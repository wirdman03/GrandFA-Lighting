# Lire un retrait de sortie MIDI Time Code

Le [témoin moteur](mtc-retrait.md) avertit qu’un dernier message peut encore parvenir à la vidéo. Le volet **Position vidéo · MTC** affiche alors **Écriture engagée**, le numéro de sortie, sa génération d’ouverture et le segment. Ces identifiants restent lisibles si la sortie a disparu de la liste ou si son numéro a été réattribué. Une autre génération ne sera pas présentée comme le port concerné.

Le panneau désactive le départ, la reprise, le repérage et le choix de cadence. Une confirmation préparée devient invalide. L’arrêt de secours et la consultation restent disponibles. Une fois le retrait terminé, vérifier la position, le port et le récepteur avant de confirmer une nouvelle action. La disparition de l’avertissement ne redémarre rien.

Le bandeau conserve le rappel **MTC · Retrait** même si le volet est fermé. Un ordre général, une ancienne réponse d’arrêt ou une consultation du diagnostic ne peuvent acquitter cette alerte. Le bandeau demande un nouvel état, avec un seul numéro de consultation attendu à la fois pendant le retrait. Une réponse de plus de trois secondes est écartée. En cas de perte de liaison, le bandeau appelle à vérifier le dernier numéro connu. La reprise des consultations ne crée aucune autorisation d’émission.

Un pilote qui reste bloqué exige une vérification indépendante de la liaison. Aucun délai logiciel ne permet de déduire que le récepteur a traité le dernier message. Les liaisons sans rapport avec la sortie retirée restent utilisables dans les limites décrites par le moteur.

## Essais sur pupitre masqué

```sh
python3 -B tests/mtc_send_ui.py
python3 -B tests/mtc_report.py Parser Panel
```

Les réponses sont synthétiques. Les essais couvrent les adresses maximales, les lectures de génération contradictoire, le dernier repérage sans confirmation, la sortie disparue ou remplacée, la confirmation invalidée en cours de revue, l’arrêt de secours et les réponses périmées. Le bandeau est exercé sans démarrer de moteur ou ouvrir de port. Ces essais ne vérifient pas la réception physique par le logiciel vidéo.
