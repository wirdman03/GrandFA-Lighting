# Changer de cadence MTC sans reprendre un ancien quart

La [commande MTC](mtc-protocole.md) sépare la génération de la sortie MIDI, celle du segment MTC et la révision de la frise. Pour changer de cadence, retirer le segment, relire les états puis confirmer un nouveau départ. Après une perte, la reprise volontaire conserve la cadence. Un arrêt, une ouverture ou un retour de minuterie ne lance rien.

À 25 i/s, le fil peut attendre 140 ms après une partie à 130 ms. Si la même frise est réarmée à 30 i/s avec une position de 131 ms, la première frontière de paire est à 133 334 µs. Un réveil de commande permet de recalculer la cible. Attendre le retour de 140 ms ferait arriver le premier quart avec 6 666 µs de retard pour une limite stricte de 4 167 µs. La sortie doit alors se couper sans rattrapage. Le calcul conserve l’origine de la mesure, y compris le temps passé à traiter l’ordre.

Le retrait invalide le bail avant la notification au minuteur. Un réveil résiduel oblige à relire l’état actuel. Un ancien numéro de génération ne peut ni fermer un port rouvert ni autoriser un quart. Le fil du port natif contrôle aussi le ticket et l’âge avant remise. Une opération déjà engagée après le dernier contrôle peut se terminer. L’accusé d’arrêt ne garantit pas le rappel des octets ni leur réception par le logiciel vidéo.

Les [essais de bascule](../src/midi_hub/mtc_tests.rs) injectent les instants de réveil et observent les tentatives d’admission sur des baux mémoire. Ils couvrent les quatre cadences, une interruption précoce, une régression, la perte de référence, la limite exacte, le retrait et la réutilisation d’un numéro de port. Ils ne mesurent ni la performance du système ni le délai du pilote.

```sh
cargo test --offline --locked --bin lanterne midi_hub::mtc::checks::switching:: -- --test-threads=1
```
