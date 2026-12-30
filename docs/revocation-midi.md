# Fermer une sortie MIDI sans reporter ses notes

Pour changer de destination, relever le numéro et la génération avec `MIDI STATUS`, fermer par `MIDI OFF OUT numéro génération`, puis ouvrir explicitement la nouvelle clé. Relire sa génération avant d’autoriser un nouveau plan de cues. Le dernier ordre de fermeture de l’ancienne génération ne peut pas fermer la nouvelle.

**Une confirmation MIDI OFF signifie que Lanterne a retiré le port.** Elle ne garantit ni le retour du pilote, ni la réception d’une extinction par MadMapper. Un ordre déjà confié au système peut encore arriver. Une note qui s’éteint peut elle-même être affectée à une action dans le logiciel vidéo. Vérifier ses affectations avant le spectacle.

Une [mesure avec deux lecteurs ALSA successifs](midi-retrait-alsa.md) montre qu’un logiciel vidéo ouvert trop tôt peut encore recevoir un FOLLOW ou une extinction manuelle. Avant de remplacer le lecteur, retirer le plan, relâcher les commandes manuelles puis fermer la sortie.

## Notes et changements de cible

- Une [impulsion de cue](retrait-cues-midi.md) possède son propre OFF, tenté immédiatement après le ON. Retirer le plan avec `MCLIVE OFF` coupe les rappels restants de ce plan. Les notes manuelles restent indépendantes.
- Après un `MIDI SEND` de note manuelle, le fil de la sortie mémorise la touche et le canal dès qu’il a tenté le ON, y compris si le résultat est incertain. Un OFF manuel ou un ON de vélocité zéro déjà tenté libère cette touche. Une note abandonnée dans la file avant écriture ne crée aucune extinction.
- La fermeture d’un port, la coupure générale et la sortie du fil après panne tentent un OFF de vélocité zéro par touche manuelle restante sur **l’ancien pilote**. Aucun CC global. Un OFF dont le résultat est incertain n’est pas répété. Le système ne transfère aucune dette sur une autre sortie.
- Le suivi utilise un bit pour chaque couple canal et touche, soit 2 048 positions. Plusieurs ON manuels successifs sans OFF sur une touche comptent pour une seule touche tenue. Une impulsion de cue, même au même numéro, ne consomme pas cette extinction manuelle. Le récepteur peut empiler ou fusionner les voix et prolonger une note avec une pédale de maintien.

Exemple avec une sortie ouverte sur la clé A au numéro 7. La commande `MIDI SEND 7 913C58` déclenche la note 60 sur le canal 2. Si la fermeture intervient pendant l’écriture du ON ou écarte le OFF en attente, Lanterne tente `813C00` sur A. Une sortie ouverte ensuite sur la clé B au numéro 7 ne reçoit rien sans nouvelle commande. La forme historique `MIDI SEND numéro données` ne porte pas de génération. Un nouvel ordre arrivé après réouverture vise le port alors sélectionné. Ne pas relancer d’anciens ordres depuis une file externe.

## Délais et diagnostics

Le retrait ciblé valide la génération puis retire la sortie avant d’attendre le traitement d’un lot d’entrée ou l’arrêt d’un transport. Les ordres manuels en attente sont écartés lors de l’abandon du port. Sous Linux, si une écriture brute est temporairement refusée sans accepter d’octet, le fil revérifie l’autorisation et l’âge avant chaque reprise. Après acceptation d’un préfixe, le fil tente seulement de terminer le message. La limite d’âge de 100 ms et la borne de douze écritures brutes restent applicables aux gestes ordinaires. Les extinctions de fermeture passent directement par le pilote, même si l’ancienne file est pleine.

L’API bas niveau `Output::close()` laisse finir la file manuelle d’une sortie saine et attend au plus 500 ms le fil du pilote. Elle signale une erreur si la tentative d’extinction ou la fermeture échoue, ou si ce délai expire. Le pupitre utilise l’abandon du port sans attendre le pilote. Pendant la fermeture, la clé physique reste réservée jusqu’au retour effectif du pilote. Après une note manuelle, cette même clé reste aussi indisponible pour une nouvelle entrée pendant la fermeture. Les autres clés restent indépendantes.

Les tentatives réussies augmentent les compteurs de messages et d’octets du port d’origine. Un abandon augmente `dropped` et la première panne terminale augmente `errors`. La ligne FAULT de `MIDI STATUS` conserve le relevé à la détection de panne, qui peut précéder l’extinction finale. Une sortie retirée disparaît du relevé. Un débranchement, un pilote qui ne répond plus, des alias de ports ou un arrêt brutal du processus peuvent empêcher le relâchement physique.

## Reproduire hors matériel

Les tests emploient une file native avec consommateur simulé, un faux flux brut et des ports en mémoire. Ils vérifient les octets de chaque destination, la coupure pendant une écriture, l’expiration du OFF, le retrait pendant un lot d’entrée, les échecs et le blocage de fermeture.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=1
cargo test --offline --locked -j1 --lib -- midi_native:: --test-threads=1
cargo test --offline --locked -j1 --bin lanterne -- midi_hub:: control::cue_outputs:: --test-threads=1
cargo test --offline --locked -j1 --test midi_native --test midi_cues --test midi_remap --test remote -- --test-threads=1
```
