# Vérifier une confirmation de cue MIDI

Dans **MadMapper → Cues MIDI**, relis la sélection à chaque changement du spectacle. Les réglages de [la cue](mapper-midi-ui.md) et la [réattribution de plusieurs cues](reattribution-midi-ui.md) utilisent les mêmes sorties logiques.

- **Messages de cue**. Si la ligne vient de changer et que ses champs sont encore en cours de chargement, le pupitre affiche le rang choisi et suspend l’action. Vérifie les octets avant de recommencer. Saisir un autre numéro de rang reste possible et retire la surbrillance précédente.
- **Remplacement ou retrait**. Si la sélection ou les plans de départ changent pendant la confirmation, refais la vérification. Une édition peut couper tous les plans. La progression des compteurs de messages à elle seule ne change pas le plan.
- **Réattribuer**. Le choix d’une autre cue, d’un autre rang ou la modification des champs source ferme la proposition en attente. Depuis la revue, vérifie la sortie et la liste de départ. Changer cette liste annule la proposition. Le champ **Cues** de la fenêtre de réattribution permet toujours de définir un autre lot puis de le vérifier.
- **Armer**. Une révision plus récente reçue pendant la préparation ou la confirmation impose une nouvelle revue. Une réponse retardée de l’ancienne révision ne la rétablit pas. Après une reconnexion, relis les rangs et sélectionne explicitement la sortie.
- **Couper le plan choisi**. Si le plan change sur la même sortie, sélectionne à nouveau sa ligne après actualisation. **Couper tous les plans** reste accessible dès que le moteur est joignable.

Une modification reçue par le bandeau du pupitre suffit à invalider une confirmation encore ouverte sur l’ancien spectacle. Cela vaut aussi pour un changement de plusieurs cues. Après le remplacement du moteur, sa première révision peut être plus petite que celle de la session précédente.

Une opération déjà transmise peut avoir abouti. Vérifie les rangs et les plans actifs avant de renouveler une demande. Le pupitre ne répète aucune écriture automatiquement.

## Portée des contrôles

Chaque armement reçoit un numéro qui change au prochain armement sur la même ouverture. Le pupitre exige ce numéro dans le relevé, le compare à l’accusé d’armement et l’envoie avec la sortie et la génération pour toute coupure ciblée. Un remplacement pendant la relecture est signalé. Si le clic arrive après le remplacement, le moteur le refuse. Après une reconnexion, les commandes en attente sont abandonnées. Les compteurs d’envoi ne changent pas l’identité du plan.

Le [protocole historique](midi-cues-transport.md) reste disponible à un ancien client. Pour bénéficier de la protection des arrêts ciblés, utilise le moteur et le pupitre du même paquet. Si le relevé numéroté est absent, le pupitre laisse la coupure générale accessible et ne tente aucune coupure ciblée avec une cible incomplète.

Le contrôle du bandeau couvre une modification simultanée lors de la confirmation, l’arrivée de la révision avant le reçu de la même action, la coupure ciblée, l’arrêt général et la reconnexion après UNDO. Depuis la racine, avec le moteur compilé en mode optimisé, utiliser `python3 -B tests/mapper_midi_revision.py`. Le scénario enregistre la valeur 99 sur le rang modifié puis contrôle son maintien à la nouvelle adresse dans un moteur privé. Les armements restent simulés.

Ces deux commandes exécutent les parcours avec un moteur simulé et des fenêtres Tk masquées. Elles n’ouvrent aucun port MIDI et ne vérifient aucune réception dans MadMapper.

```sh
python3 -B tests/mapper_midi_ui.py --double
python3 -B tests/midi_remap_ui.py
```
