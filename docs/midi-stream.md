# E2, E3 et M5 · Flux MIDI et horloge musicale

`lanterne::midi_stream` transforme une suite d’octets MIDI 1.0 en commandes de télécommande, messages de timecode et événements de transport. Le suiveur d’horloge estime le tempo et compte la position musicale. Les deux composants sont indépendants du choix des ports et du système d’exploitation. Ils n’ouvrent aucun périphérique et ne produisent aucune sortie.

## Un décodeur par entrée

Créer un `Stream::default()` par flux. Passer chaque octet à `push(byte)` dans son ordre d’arrivée, sans réinitialiser le décodeur entre deux lectures. L’appel retourne `None` ou un seul `Event`. Un message temps réel peut ainsi être livré au milieu d’un message plus long.

```rust
use lanterne::midi_stream::{Event, Stream};

let mut port = Stream::default();
assert_eq!(port.push(0x90), None);
assert_eq!(port.push(60), None);
assert_eq!(port.push(0xf8), Some(Event::Clock));
assert_eq!(port.push(127), Some(Event::Remote([0x90, 60, 127])));
assert_eq!(port.push(60), None);
assert_eq!(port.push(0), Some(Event::Remote([0x90, 60, 0])));
```

Le dernier statut de canal peut être réutilisé pour les données suivantes. Un statut commun ou exclusif annule cette mémoire. Les octets temps réel peuvent interrompre un message sans le terminer. Les codes réservés `F9` et `FD` sont ignorés sans affecter le message. [AMEI, MIDI 1.0, statut implicite](https://amei.or.jp/midistandardcommittee/MIDI1.0.pdf#page=95). Par mesure de reprise propre à Lanterne, le message de réinitialisation `FF` abandonne aussi tout fragment et toute mémoire de canal en attente.

| Octets reçus | Événement | Utilisation |
|---|---|---|
| `8n`, `9n`, `Bn` et deux données | `Remote([u8; 3])` | Message reconstitué pour `REMOTE IN source MIDI hex`. Seuls les CC 0 à 119 sont transmis. |
| `F1` et une donnée | `Quarter([u8; 2])` | Commande `TC MTC hex` du [décodeur de timecode](time_inputs.md). |
| `F0 7F appareil 01 01 heure minute seconde image F7` | `Full([u8; 10])` | Localisation MTC validée, bornes de trame et numérotation avec saut comprises. |
| `F2` et deux données | `Spp(u16)` | Pointeur de morceau sur 14 bits, groupe de poids faible d’abord. |
| `F8`, `FA`, `FB`, `FC` | `Clock`, `Start`, `Continue`, `Stop` | Impulsion et commandes du transport musical. |
| `FE`, `FF` | `ActiveSense`, `Reset` | Signal de présence et réinitialisation. |

Les messages de canal utilisent des données sur sept bits. Les autres familles de messages de canal sont consommées avec leur largeur correcte pour conserver l’alignement du flux. Une note de vélocité nulle reste encodée telle quelle. La [télécommande](remote.md) applique la règle de relâchement. [MIDI Association, tableau MIDI 1.0](https://midi.org/summary-of-midi-1-0-messages).

Le seul message exclusif livré est la localisation MTC de dix octets, délimiteurs inclus. Une trame plus longue est écartée sans agrandir le tampon. Les octets temps réel continuent de passer. Le décodeur reprend à la fin de l’exclusif ou sur un nouveau statut non temps réel. Une nouvelle ouverture `F0` remplace le fragment interrompu. Les quarts d’image restent à assembler sur une même entrée sélectionnée. [MIDI Association, MIDI Time Code](https://midi.org/midi-time-code) et [AMEI, message complet](https://amei.or.jp/midistandardcommittee/MIDI1.0.pdf#page=124).

`Stream::stats()` renvoie des compteurs saturants. `bytes` dénombre les octets, `events` les événements livrés, `ignored` les messages hors périmètre, `invalid` les données orphelines ou messages incorrects et `overflow` les exclusifs trop longs. Un dépassement est compté une seule fois par exclusif. `Stream::reset()` oublie le fragment et le statut implicite en conservant les compteurs.

Sur une déconnexion ou une réinitialisation, le gestionnaire de port doit également libérer les commandes momentanées de cette source et effacer l’assemblage de timecode s’il utilisait cette entrée. L’événement `ActiveSense` n’établit pas à lui seul une surveillance de présence. Ne pas réinjecter dans cette entrée les octets de retour destinés au pupitre.

## Horloge musicale

Créer un `Clock::default()` par entrée. Appeler `push(event, now_us)` puis `status(now_us)` en **microsecondes monotones sur la même base de temps**. Les deux appels peuvent signaler une erreur. Traiter les événements dans l’ordre avant d’observer une date plus récente. Consulter régulièrement l’état même en l’absence de messages pour constater l’expiration.

```rust
use lanterne::midi_stream::{Clock, ClockMode, Event};

let mut suivi = Clock::default();
suivi.push(Event::Start, 0).unwrap();
for i in 1..=24 {
    suivi.push(Event::Clock, i * 500_000 / 24).unwrap();
}
let mesure = suivi.status(500_000).unwrap();
assert_eq!(mesure.mode, ClockMode::Locked);
assert_eq!(mesure.ticks, 24);
assert_eq!(mesure.position_ms, 500);
assert_eq!(mesure.bpm_milli, Some(120_000));
assert_eq!(suivi.status(750_000).unwrap().mode, ClockMode::Lost);
```

Une noire représente 24 impulsions. Une unité de pointeur de morceau en représente six. Ainsi, `Spp(4)` place le curseur à 24 impulsions. Après `Continue` et trois impulsions, il vaut 27. [MIDI Association, horloge et pointeur](https://midi.org/summary-of-midi-1-0-messages) et [AMEI, exemple de localisation](https://amei.or.jp/midistandardcommittee/MIDI1.0.pdf#page=63).

`Start` remet le curseur à zéro et arme la prochaine impulsion. `Continue` conserve le curseur et réarme. Seules les impulsions acceptées font avancer la lecture. `Stop` la fige. Les ordres de départ et de reprise reçus pendant une lecture déjà armée restent sans effet. [AMEI, démarrage](https://amei.or.jp/midistandardcommittee/MIDI1.0.pdf#page=65) et [ordres en double](https://amei.or.jp/midistandardcommittee/MIDI1.0.pdf#page=67).

Le banc applique les décisions de suivi suivantes.

| `ClockMode` | Comportement |
|---|---|
| `Stopped` | État initial ou arrêt explicite. Les impulsions ne font pas avancer le curseur. |
| `Wait` | Départ ou reprise armés. Les impulsions sont comptées pendant l’acquisition du tempo. |
| `Locked` | Trois intervalles ont été mesurés. Le calcul fait la moyenne des 24 intervalles les plus récents au maximum. |
| `Lost` | Au seuil exact de 250 000 µs de silence depuis l’armement ou la dernière impulsion acceptée, la position se fige. La reprise nécessite `Continue` ou `Start`. |

Un intervalle inférieur à 2 000 µs est rejeté sans déplacer le curseur ni repousser la perte. Un horodatage antérieur à la dernière date observée provoque une erreur et suspend la lecture active. Il faut retrouver une date cohérente puis réarmer. `Spp` fixe la position sans armer le transport. `Reset` remet le suiveur à l’arrêt et à zéro. Pour une nouvelle origine temporelle, créer une nouvelle instance ou appeler `Clock::reset()`. Les seuils et le lissage sont des choix du banc.

`ClockState.ticks` donne le curseur après les impulsions acceptées. `position_ms` convertit ce curseur sur la [grille nominale à 120 BPM](tempo.md), à raison de 500 ms par noire, avec un seul arrondi inférieur. Une noire jouée à 60 BPM prend une seconde réelle et déplace toujours le curseur de 500 ms sur cette grille. Cette position musicale est distincte de la localisation absolue MTC.

`bpm_milli` exprime le tempo en millièmes de BPM. `period_us` est la période moyenne d’une impulsion en microsecondes. Ces deux mesures valent `None` hors verrouillage. `last_us` donne la date du dernier `F8` accepté depuis l’armement, ou `None` si aucun n’est encore arrivé. Une impulsion perdue n’est jamais inventée. Une trame horodatée en bloc ne permet pas de déduire l’intervalle réel entre plusieurs impulsions.

## Vérification locale

```sh
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked --test midi_stream
cargo clippy --offline --locked --test midi_stream -- -D warnings
```

Les essais en mémoire couvrent les 16 canaux, les 16 384 positions MIDI, les insertions temps réel, les messages fragmentés et interrompus, les dépassements de taille, la télécommande et le lecteur MTC. Ils contrôlent aussi les tempos entiers de 30 à 300 BPM, trente minutes simulées à 120 BPM, le changement de cadence, la perte, le réarmement et les dates extrêmes. Aucune interface physique, latence de pilote ou synchronisation optique n’est évaluée par ces essais.
