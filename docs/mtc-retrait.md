# Arrêt MTC et dernier message engagé

Un arrêt retire le droit d’envoyer d’autres quarts. **Un message peut déjà avoir franchi le dernier contrôle du pilote.** La commande d’arrêt rend la main sans attendre sa fin. Le témoin de retrait identifie la sortie concernée tant que cet appel peut encore s’achever.

## Consultation

Le [protocole MTC](mtc-protocole.md) conserve toutes ses commandes. Seuls `MTCOUT STATUS n`, `MTCOUT OFF n génération` et `MTCOUT OFF` peuvent recevoir le dernier champ facultatif `pending=port:ouverture:segment`. Exemple synthétique après l’arrêt d’urgence.

```text
OK MTCOUT OFF #0 state=OFF generation=1 port=- lease=- rate=25 source=PLAY transport=2 position_ms=330 quarters=31 losses=0 max_late_us=184 drift_us=- fault=- pending=7:1:1
```

- `7` identifie le numéro de sortie MIDI au moment du départ, entre 1 et 65 535.
- Le premier `1` identifie la génération d’ouverture de ce port, celle du bail présenté à la commande. Un appareil sur la sortie 7 avec l’ouverture 2 est une autre liaison.
- Le dernier `1` est le numéro du segment MTC, égal à `generation`. Les deux générations sont positives sur 64 bits.

En `OFF`, la route d’envoi est absente et les champs habituels `port` et `lease` restent à `-`. En `LOST`, ils désignent la route réservée et doivent concorder avec le témoin. Un repérage qui échoue conserve son refus habituel. Relire `STATUS` pour savoir si le pilote travaille encore sur le message complet. `DIAG` garde son format et ne vaut jamais confirmation d’arrêt. Les autres réponses conservent leur format habituel. Un ancien lecteur strict qui ignore les extensions devra accepter ce seul suffixe ou classer la réponse comme inconnue.

Le témoin décrit l’instant du relevé. Il peut avoir disparu avant la réponse si l’appel s’est déjà terminé. Son absence n’indique ni l’heure de livraison, ni le succès de l’écriture, ni la réception par MadMapper. Les compteurs de quarts restent des admissions locales.

## Effet pour l’opérateur

Pendant le retrait, un nouveau départ MTC, une reprise et un repérage sont refusés, même sur une autre sortie. Une nouvelle horloge MIDI maîtresse est aussi refusée. La clé exacte de l’ancienne liaison reste réservée pour l’entrée comme pour la sortie, même si le poste supprime le port. La clé n’est pas publiée dans le témoin. Une clé différente peut réutiliser le numéro libéré avec une autre génération. Les télécommandes et les envois de cue sur des clés indépendantes restent disponibles. Un envoi manuel sur la sortie réservée est refusé sans la mettre artificiellement en défaut.

Une seconde demande d’arrêt, la perte de la référence ou la suppression du port ne suppriment pas un retrait en cours. Le retour du pilote ne déclenche aucun envoi. Après disparition du champ, vérifier le port et la position. En `LOST`, demander une reprise explicite si la sortie d’origine est saine. En `OFF`, choisir explicitement un départ ou un repérage. Après une erreur du pilote, fermer la sortie en défaut et confirmer une nouvelle ouverture avec sa nouvelle génération.

**Si le pilote ne rend jamais la main**, le témoin et les refus restent actifs dans ce processus, sans expiration de convenance. Le contrôle de santé peut signaler la panne mais ne rend aucun droit. Ne pas réessayer en boucle ni considérer un redémarrage comme un accusé vidéo. Vérifier séparément la liaison, le pilote et le logiciel distant avant une remise en service supervisée. Le registre local n’établit aucune exclusion entre processus, entre deux clés physiques désignant le même appareil, ni dans les files du système après retour du pilote.

## Ordre des opérations

1. Un ordinal de bail non réutilisable identifie les messages d’une ouverture. Un ordre en file n’est jamais considéré engagé. Le fil du port conserve les contrôles d’âge, d’ordre et d’annulation.
2. Juste avant une remise MTC, le fil inscrit atomiquement le bail dans `mtc_writing` puis relit le bail actif et l’état de la sortie. Un retrait déjà effectué fait abandonner l’ordre avant tout appel. Le garde est aussi utilisé sur le double mémoire.
3. L’arrêt retire atomiquement le bail puis lit `mtc_writing`. Ces opérations et celles du point précédent sont séquentiellement cohérentes. Si le dernier contrôle a vu l’ancien bail, la marque le précède et reste visible jusqu’au retour. Si la révocation précède le contrôle, l’écriture ne peut plus commencer avec ce bail. Une brève alerte prudente est possible au croisement des deux opérations.
4. Un garde libère la marque sur tous les retours, erreur comprise. Une nouvelle attribution vérifie la marque avant et après l’acquisition de son propre bail. Un ancien quart resté en file ne peut donc pas être remis après un nouveau repérage. Cette propriété concerne les appels du processus au pilote. Le matériel et le système peuvent conserver leurs propres files.
5. Le témoin conserve des compteurs partagés et le numéro de bail. Il ne détient aucun canal, fil ou descripteur de sortie. Le transport conserve au plus une clé de 256 octets et une adresse. Le test ne demande ni allocation par quart natif, ni nouvelle attente, ni rappel de pilote depuis le rendu. L’unique repérage volontaire conserve son accusé local préexistant, borné à 100 ms. Le contrôle ne change ni les seuils d’âge ni le réveil des minuteurs.

## Reproduction sans pilote

Une barrière dans le double de sortie suspend la remise d’un quart pendant la révocation. Avant correction, `mtc_withdrawal_does_not_reassign_an_engaged_output` permettait une nouvelle attribution avant la levée de la barrière. Il vérifie maintenant la réservation, l’absence de réémission et le nouveau repérage explicite. Des variantes couvrent la perte du bail, le retour en échec, le retrait du port et une localisation dont le demandeur a expiré. Les essais du transport utilisent une horloge simulée et un témoin contrôlé séparément. Les trois essais qui lancent le vrai minuteur restent disponibles dans leur suite habituelle.

```sh
cargo test --offline --locked -j2 --lib -- \
  midi_native::worker::tests:: midi_native::tests:: midi_native::mtc:: --test-threads=1
cargo test --offline --locked -j2 --bin lanterne -- midi_hub::mtc::checks:: \
  --skip eight_quarters_and_a_stop_ --skip a_lost_reference_requires_ \
  --skip loss_of_all_render_samples_ --test-threads=1
cargo test --offline --locked -j2 --test mtc_driver --test midi_native --test mtc_out -- --test-threads=1
cargo clippy --offline --locked -j2 --all-targets -- -D warnings
```
