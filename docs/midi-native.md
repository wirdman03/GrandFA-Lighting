# E2, E3 et M5 · Ports MIDI natifs

`lanterne::midi_native` transporte les octets MIDI 1.0 entre des ports sélectionnés et le moteur de Lanterne. Les [flux MIDI et l’horloge](midi-stream.md), les [télécommandes](remote.md) et la [lecture MTC](time_inputs.md) restent séparés du pilote. La bibliothèque ne lance aucune découverte au démarrage. Une ouverture ne transmet aucun ordre.

## Sélection et état

L’appel explicite `list()` fournit au plus 256 objets `Endpoint`. `id` est une clé ASCII opaque de 1 à 256 caractères, composée de lettres, chiffres et tirets. `name` est le libellé Unicode à afficher. Les indicateurs `input` et `output` précisent les directions prises en charge. Les noms peuvent se ressembler ou être identiques. Conserver la clé complète sans la déduire du libellé.

`Input::open(&id)` et `Output::open(&id)` vérifient à nouveau l’appareil et la direction. Ils n’essaient aucun autre port en cas d’échec. Une entrée et une sortie distinctes permettent de séparer les commandes reçues du retour lumineux. Le choix d’une source et l’autorisation d’émettre relèvent de l’application. Rien dans cette couche ne persiste ni ne réarme un port lors de la lecture d’une sauvegarde.

| Appel | Résultat |
|---|---|
| `input.try_recv()` | Retour immédiat. `Ok(None)` si la file est vide, `Ok(Some(packet))` pour un bloc de 1 à 256 octets. Une erreur invalide le flux. |
| `packet.at` et `packet.as_bytes()` | Instant monotone de réception locale et tranche utile. La limite du bloc peut couper un message. |
| `output.send(&bytes)` | Met en file un seul message court complet et validé. `Ok(())` confirme son admission. |
| `output.check()` | Relève une panne asynchrone. À consulter aussi entre deux envois. |
| `stats()` | Compteurs cumulatifs saturants `packets`, `bytes`, `dropped`, `errors` de ce port. |
| `close()` | Consomme le port et signale les erreurs de fonctionnement ou de fermeture. Une sortie saine finit sa file. |

Les compteurs mesurent les paquets admis dans la file de réception, les écritures acceptées par l’API système ou les remises au récepteur simulé. `dropped` compte les pertes observables par le module, y compris un rejet pour ancienneté. Les paquets encore en file lors d’une rupture d’entrée sont invalidés en bloc. `errors` compte les tentatives d’envoi mal formées et la première panne fatale. Plusieurs lectures de la même panne n’augmentent pas ce compteur. Ces mesures ne confirment ni l’arrivée physique d’un ordre ni son exécution par l’appareil.

## Exemple entièrement en mémoire

```rust
use lanterne::midi_native::{Input, Output};
use lanterne::midi_stream::{Event, Stream};
use std::time::Instant;

let (mut entree, source) = Input::memory();
let (mut sortie, voyants) = Output::memory();
let mut flux = Stream::default();
let depart = Instant::now();
source.push(depart, &[0x90, 60]).unwrap();
source.push(depart, &[127]).unwrap();

let mut evenements = Vec::new();
while let Some(paquet) = entree.try_recv().unwrap() {
    let date_us = paquet.at.saturating_duration_since(depart).as_micros();
    assert_eq!(date_us, 0);
    evenements.extend(paquet.as_bytes().iter().filter_map(|b| flux.push(*b)));
}
assert_eq!(evenements, [Event::Remote([0x90, 60, 127])]);

// Retour d’état produit par la régie, sur une file de sortie séparée.
sortie.send(&[0xb0, 7, 80]).unwrap();
assert_eq!(voyants.try_recv().unwrap(), [0xb0, 7, 80]);
assert!(entree.try_recv().unwrap().is_none());
sortie.check().unwrap();
sortie.close().unwrap();
entree.close().unwrap();
```

Créer un décodeur et un suiveur d’horloge par entrée. Utiliser le même `Instant` d’origine que le moteur et traiter les paquets par ordre de réception avant de consulter l’horloge. Un bloc peut contenir plusieurs événements de même date. La date utilisée est celle du rappel ou de la lecture locale. Le module ne reconstruit pas d’intervalles entre des impulsions déjà regroupées par un pilote.

En cas d’erreur de lecture, libérer les commandes momentanées de la source avec `REMOTE RELEASE <source>`. Oublier ses fragments MIDI, réinitialiser son horloge et l’assemblage MTC associé. Fermer le port puis effectuer une nouvelle sélection explicite. Ne jamais recopier une réponse `REMOTE RETURN` vers `REMOTE IN`. Une boucle physique externe reste possible si un appareil réémet les octets reçus.

## Délais et limites

Les seuils suivants sont des choix de Lanterne.

| Élément | Comportement |
|---|---|
| Files | 256 blocs par file. Les rappels macOS et Windows disposent d’une file intermédiaire de même taille et de 32 inscriptions simultanées au plus. Une saturation invalide la direction concernée. |
| Entrée native | Un paquet reçu depuis au moins 250 ms ou une date régressive invalide le flux. Le banc en mémoire autorise une origine simulée arbitraire et vérifie l’ordre des dates. |
| Sortie native | Un ordre encore en attente à 100 ms est abandonné avec erreur. Une sortie saine accepte les messages de canal, les messages communs `F1`, `F2`, `F3`, `F6` et les octets temps réel définis. Chaque message porte son statut. Les SysEx en sortie et le MIDI 2.0 ne sont pas couverts. |
| Pilote | Un fil dédié par direction. Vérification de l’identité toutes les 250 ms environ. Une seconde sans progression du fil déclenche une panne. Le silence d’un appareil connecté est légitime. |
| Ouverture et arrêt | L’ouverture attend le pilote jusqu’à trois secondes. `close()` attend au plus 500 ms. L’abandon du port par `Drop` demande l’annulation des ordres restants sans attendre. |

Une écriture déjà confiée au système peut se terminer après une annulation. Un pilote qui ne rend jamais la main peut maintenir un fil et ses ressources jusqu’à la fin du processus. La découverte explicite appelle directement les API système et peut prendre du temps. L’isolation actuelle utilise des fils du même processus. Elle ne protège pas d’un plantage natif du pilote. Les contrôles d’identité permettent de repérer un remplacement visible par l’API. Deux appareils matériellement identiques, présentant les mêmes informations au même emplacement, peuvent rester indiscernables.

## Choix d’implémentation et références

Le code Rust utilise `std` et les API installées par le système. Le projet reste sous sa [licence MIT](../LICENSE). Il ne redistribue ni pilote, ni SDK, ni bibliothèque MIDI tierce. Les alternatives [midir et ses dépendances](https://github.com/Boddlnagg/midir/blob/master/Cargo.toml), sous MIT, et [RtMidi](https://github.com/thestk/rtmidi/blob/master/LICENSE), sous licence de type MIT, apportent des abstractions multiplateformes. Leur intégration nécessiterait des dépendances ou une construction C++ supplémentaires. Le choix des appels directs implique de maintenir et de vérifier les interfaces binaires décrites ci-dessous.

### macOS

La direction et le [numéro unique CoreMIDI](https://developer.apple.com/documentation/coremidi/kmidipropertyuniqueid) identifient un point d’entrée ou de sortie. Le [port MIDI 1.0](https://developer.apple.com/documentation/coremidi/midiinputportcreate%28_%3A_%3A_%3A_%3A_%3A%29) délivre ses paquets sur un fil prioritaire. Cette API historique est dépréciée. Une migration vers les listes d’événements UMP nécessiterait une gestion distincte des protocoles. Le module libère chaque port et conserve un seul client jusqu’à la fin du processus, conformément à la [recommandation d’Apple](https://developer.apple.com/documentation/coremidi/midiclientdispose%28_%3A%29).

Le rappel parcourt les [listes à longueur variable](https://developer.apple.com/documentation/coremidi/midipacketlist) conformément à `MIDIServices.h`. Il lit les longueurs sans supposer d’alignement sur Intel et aligne le paquet suivant sur quatre octets sur ARM. Limites de traitement de 65 536 octets et 256 paquets par liste. Seuls les octets utiles sont copiés dans les files. La validité de la mémoire fournie le temps du rappel dépend du contrat CoreMIDI, qui ne livre pas la taille réelle de l’allocation. Les sorties utilisent [MIDISend](https://developer.apple.com/documentation/coremidi/midisend%28_%3A_%3A_%3A%29) avec une date nulle pour l’envoi immédiat.

### Windows

WinMM fournit l’index de chaque direction, le fabricant, le produit, la version du pilote et le nom UTF‑16. La clé inclut ces informations et la vérification porte aussi sur le descripteur ouvert. Voir [les capacités en entrée](https://learn.microsoft.com/en-us/windows/win32/api/mmeapi/nf-mmeapi-midiingetdevcapsw) et [en sortie](https://learn.microsoft.com/en-us/windows/win32/api/mmeapi/nf-mmeapi-midioutgetdevcapsw). Une réorganisation des index peut nécessiter une nouvelle sélection.

Le [rappel WinMM](https://learn.microsoft.com/en-us/previous-versions/dd798460%28v%3Dvs.85%29) dépose un message court ou l’adresse opaque d’un tampon rendu. Aucun appel multimédia ne se produit dans le rappel. Huit tampons de 256 octets permettent les [réceptions exclusives](https://learn.microsoft.com/en-us/windows/win32/api/mmeapi/nf-mmeapi-midiinaddbuffer). Le fil vérifie que l’adresse appartient à son groupe de tampons et reprend la propriété avant de lire la [structure MIDIHDR](https://learn.microsoft.com/en-us/windows/win32/api/mmeapi/ns-mmeapi-midihdr). Il vérifie le pointeur et la longueur puis recycle le tampon. À l’arrêt, `midiInReset` rend les tampons. Si le pilote refuse encore `midiInUnprepareHeader`, la fermeture signale l’erreur et la mémoire potentiellement utilisée est conservée jusqu’à la sortie du processus. [Réinitialisation](https://learn.microsoft.com/en-us/windows/win32/api/mmeapi/nf-mmeapi-midiinreset) et [restitution des tampons](https://learn.microsoft.com/en-us/windows/win32/api/mmeapi/nf-mmeapi-midiinunprepareheader).

Le premier octet du message court occupe les bits de poids faible de `midiOutShortMsg`. L’appel peut attendre le périphérique, d’où son exécution sur le fil de sortie. [Microsoft, midiOutShortMsg](https://learn.microsoft.com/en-us/windows/win32/api/mmeapi/nf-mmeapi-midioutshortmsg).

Sur les deux systèmes, le contexte de rappel est un numéro d’inscription unique. Le module ne le déréférence jamais. Un rappel arrivé après fermeture ne peut pas atteindre une nouvelle inscription.

### Linux

L’entrée et la sortie utilisent les fichiers bruts ALSA `/dev/snd/midiC…D…` avec ouverture non bloquante et refus des liens symboliques. Les numéros de périphérique sont recoupés avec `/sys/class/sound`, la carte et les directions avec `/proc/asound`. L’identité du fichier ouvert est vérifiée à nouveau. Un port dont les renseignements sont absents, une direction comportant plusieurs sous-flux ou un point UMP sont écartés. Le module observe le compteur de débordements d’entrée exposé par ALSA lors des contrôles périodiques. Les erreurs déjà survenues dans le pilote ne sont pas toutes détectables en temps réel. Une écriture partielle reprend uniquement sur le suffixe restant, dans la limite de douze tentatives.

Les drapeaux de fichier sont définis pour x86, x86‑64, ARM, ARM64 et RISC‑V 64. La valeur de `O_NOFOLLOW` diffère sur ARM. [Interface RawMidi](https://www.alsa-project.org/alsa-doc/alsa-lib/rawmidi.html), [implémentation du noyau Linux](https://github.com/torvalds/linux/blob/master/sound/core/rawmidi.c), [drapeaux génériques](https://github.com/torvalds/linux/blob/master/include/uapi/asm-generic/fcntl.h) et [drapeaux ARM64](https://github.com/torvalds/linux/blob/master/arch/arm64/include/uapi/asm/fcntl.h).

## Vérification reproductible sans port

```sh
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked --lib midi_native
cargo test --offline --locked --test midi_native --test midi_stream
cargo clippy --offline --locked --test midi_native -- -D warnings
```

Les essais couvrent les fragments, l’ordre des messages, la saturation des files, la perte et la réouverture, les erreurs asynchrones et la fermeture d’un pilote bloqué. Ils utilisent des données synthétiques, un double WinMM, des listes CoreMIDI en mémoire et des descriptions ALSA fictives. Aucun inventaire réel ni accès à un port physique n’est nécessaire. Une qualification sur chaque système avec interface réelle demeure nécessaire pour mesurer la latence, la précision de l’horloge, les variantes de pilotes et le comportement au débranchement.

## Horloge de sortie réservée

L’horloge de sortie utilise exclusivement l’octet `F8`, à raison de 24 impulsions par noire. Les messages de démarrage, de poursuite et d’arrêt sont distincts. Le transport d’horloge ne les émet pas. [Tableau MIDI 1.0 de la MIDI Association](https://midi.org/summary-of-midi-1-0-messages).

`Output::clock_lease()` réserve une sortie déjà ouverte. Il partage le droit exclusif des [plans de cues](midi-cues-transport.md). Un même port accepte donc une seule réservation à la fois. L’ouverture et la réservation restent silencieuses. Pendant la réservation d’horloge, un nouvel envoi manuel renvoie `WouldBlock` sans provoquer de panne. Les envois manuels hors réservation d’horloge, dont un `F8` manuel, conservent leur traitement habituel.

`ClockLease` est clonable et donne uniquement accès à `pulse(due, allowed_age)`, `valid()` et `revoke()`. Chaque copie désigne la même réservation. Une révocation explicite, la disparition de la dernière copie ou la fermeture du port annule les impulsions encore en file. Une ancienne copie ne peut ni atteindre une sortie rouverte, ni invalider la réservation suivante.

Le fil de cadence fournit l’instant prévu sur l’horloge monotone locale et la demi-période correspondant au tempo, positive et plafonnée à 42 ms. À 120 BPM, la demi-période vaut environ 10,42 ms. Seules les impulsions déjà dues et **strictement plus jeunes** que la limite sont admises. À la limite exacte, l’impulsion est écartée. Le contrôle intervient à l’admission puis juste avant l’appel au pilote. L’admission est non bloquante. L’écriture système reste sur le fil du port.

| Événement | Conséquence pour l’horloge |
| --- | --- |
| Date future, âge excessif, limite nulle ou supérieure à 42 ms | L’impulsion est écartée et la réservation concernée devient invalide. |
| File saturée à l’admission d’une impulsion, écriture temporairement indisponible ou interrompue | La réservation devient invalide. Aucune reprise de l’impulsion ni rafale de rattrapage. Le port reste réutilisable si le pilote fonctionne. |
| Erreur durable du pilote, fermeture du canal ou absence de progression prolongée | Défaut de la sortie. Une nouvelle sélection explicite est nécessaire. |
| Ancienne impulsion annulée en file | L’ordre est écarté sans invalider la réservation de remplacement. |

Une perte d’horloge incrémente `dropped` et, si le droit est encore actif, `errors` une seule fois pour cette réservation. Les autres ordres annulés incrémentent seulement `dropped`. Une impulsion remise au pilote compte pour un paquet et un octet. Après une admission réussie, le fil de cadence doit continuer à vérifier `valid()` pour détecter une expiration ou une erreur asynchrone.

Sur Linux, l’écriture ALSA d’une impulsion réservée effectue une seule tentative non bloquante, y compris en cas d’interruption. Les autres messages gardent leurs reprises bornées. Sur tous les systèmes, une opération déjà confiée au pilote peut terminer plus tard. Les vérifications logicielles ne mesurent pas la date de sortie physique de l’octet.

Les tests en mémoire couvrent les limites à une nanoseconde près, la surcharge, les annulations concurrentes, les anciens ordres en attente et la réutilisation du port. Aucun port physique n’est requis.
