# E3 · Entrée ligne LTC

Lanterne peut suivre un timecode LTC reçu sur un canal audio. La capture reste fermée au démarrage. L’inventaire, le choix de l’entrée et le passage de l’écoute à la conduite du spectacle sont trois opérations distinctes. Le moteur ne conserve aucun enregistrement audio et ne réouvre jamais une entrée après une interruption.

## Parcours de la régie

Le [guide de la fenêtre Ligne LTC](ltc-ui.md) détaille les boutons et les indications du pupitre.

1. Demander la liste des entrées. Choisir explicitement une entrée ligne, la cadence LTC, le format mono ou stéréo et le canal à lire. En stéréo, 1 correspond au premier canal et 2 au second. Aucun mélange des canaux.
2. Passer en écoute. Contrôler le niveau, la position, la direction et l’âge des dernières lectures. Un niveau non nul ne suffit pas à identifier une trame LTC. Le moniteur attend deux positions voisines, dans le même sens de lecture.
3. Armer volontairement la source sur la révision du spectacle affichée. Une seule source de temps peut piloter la lecture. L’armement ne rejoue aucune position conservée pendant l’écoute.
4. En cas de défaut, fermer la source, vérifier le branchement et refaire la sélection. Les fragments d’une ancienne entrée ne peuvent pas compléter ceux d’une nouvelle.

Les cadences reconnues sont 23,976, 24, 25, 29,97 et 30 images par seconde. Le [décodeur LTC](time_inputs.md) interprète le sens de lecture et le marquage des numéros d’image omis. L’entrée doit délivrer le signal LTC au canal choisi. Lanterne ne modifie ni le gain, ni les paramètres de confidentialité, ni le routage de la carte.

## Contrat du transport

| Appel Rust | Effet |
|---|---|
| `ltc_audio::list()` | Inventaire explicite de 128 entrées au plus. Chaque `Device` expose `id`, clé ASCII opaque de 1 à 256 caractères, et `name`, libellé Unicode nettoyé de 128 caractères au plus. Les libellés peuvent se ressembler. |
| `Stream::open(&id, channels, channel)` | Vérifie à nouveau l’identité dans un inventaire actuel. Accepte 1 ou 2 canaux et un numéro compris entre 1 et `channels`. Une seule capture native par processus. |
| `stream.try_recv()` | Retour immédiat. `Ok(None)` si aucun bloc n’attend. `Ok(Some(block))` si des échantillons consécutifs sont disponibles. Toute erreur termine le flux. |
| `block.at`, `block.first` | Instant monotone de réception par le fil de capture et numéro du premier échantillon depuis l’ouverture, à partir de zéro. La date inclut le délai du pilote. |
| `block.as_bytes()` | De 1 à 480 échantillons mono, en octets non signés utilisables directement par `TimeInputs::ltc` avec la fréquence `"48000"`. |
| `stream.check()` | Signale aussi les pannes survenues en l’absence de bloc à lire. |
| `stream.cancel()` | Invalidation immédiate par un drapeau atomique. Les diagnostics restent consultables. |
| `stream.close()` | Consomme le flux. L’éditeur peut attendre la libération jusqu’à 500 ms. Une erreur de capture ou de fermeture est renvoyée. Le simple abandon du flux demande son arrêt sans attendre. |

La carte fournit du PCM signé sur 16 bits à 48 kHz. Le fil de capture prend l’octet de poids fort de chaque valeur du canal choisi et inverse son bit de signe. Le silence vaut 128, les extrêmes valent 0 et 255. Le niveau crête reste calculé sur 16 bits avant cette conversion.

`stats()` retourne les compteurs cumulatifs saturants `blocks` et `samples` admis dans la file, le nombre de pertes détectées `dropped`, le nombre de pannes terminales `errors` et le niveau `peak` du dernier bloc admis, de 0 à 32 768. Les compteurs sont relevés séparément. Une perte détectée peut invalider plusieurs blocs. Leur nombre ne permet pas de reconstituer le volume perdu dans le pilote.

## Délais, pertes et arrêt

- L’inventaire et l’ouverture se font hors du rendu sur des fils dédiés. Le temps d’attente de chaque opération est limité à trois secondes. Un fil bloqué conserve sa réservation jusqu’à sa sortie effective.
- Le rendu consomme au plus 16 blocs par passage. La file accepte 16 blocs de 10 ms au maximum chacun. Un débordement, un bloc incomplet, un trou dans la numérotation, un retour de l’horloge ou un intervalle de 100 ms entre blocs invalident toute la file.
- Les captures natives rejettent aussi un bloc vieux d’au moins 100 ms ou une suspension du fil de capture de cette durée. Après 250 ms sans aucun échantillon, le contrôle de progression expire. Une suite d’échantillons silencieux reste un flux PCM valide. Le moniteur détecte séparément la perte du timecode.
- L’identité est revérifiée environ toutes les 250 ms. Sous macOS et Windows, huit tampons tournent dans une file ordonnée. Le rappel publie seulement des nombres dans une file atomique bornée. Un tampon inconnu, désordonné, un épuisement de la réserve ou deux rappels concurrents invalident la capture. Un numéro d’inscription unique empêche un rappel tardif de rejoindre l’entrée suivante.
- Aucun appel de pilote ne s’exécute dans le rendu. L’arrêt logique coupe la réception immédiatement. Un appel système déjà commencé peut finir plus tard. Si la restitution d’un descripteur ou d’un tampon reste incertaine, la capture native est bloquée jusqu’au redémarrage. Cette isolation par fil ne protège pas d’un plantage interne au pilote.

Les seuils sont des choix de Lanterne. L’horodatage de réception ne mesure pas le retard entre le câble et la restitution physique du spectacle. Aucune compensation de cette latence n’est appliquée ici.

## Interfaces système et limites

L’implémentation Rust utilise la bibliothèque standard. Aucun pilote ni SDK n’est livré avec cette couche. La [licence MIT du projet](../LICENSE) couvre le code de Lanterne.

### macOS

L’inventaire interroge les [propriétés Core Audio](https://developer.apple.com/documentation/coreaudio/audioobjectgetpropertydata%28_%3A_%3A_%3A_%3A_%3A_%3A%29) des appareils possédant un flux d’entrée. La clé contient l’UID complet, encodé en hexadécimal. Les UID de plus de 125 octets UTF‑8 ne sont pas proposés. La [file Audio Queue](https://developer.apple.com/library/archive/documentation/MusicAudio/Conceptual/AudioQueueProgrammingGuide/AQRecord/RecordingAudio.html) reçoit [l’UID sélectionné](https://developer.apple.com/documentation/audiotoolbox/kaudioqueueproperty_currentdevice) avant le démarrage. Le pilote vérifie le format et l’identité, surveille un changement d’entrée et vérifie la continuité des positions d’échantillons. Le module libère les [objets Core Foundation retournés](https://developer.apple.com/documentation/audiotoolbox/audioqueuegetproperty%28_%3A_%3A_%3A_%3A%29) et demande la [destruction synchrone de la file](https://developer.apple.com/documentation/audiotoolbox/audioqueuedispose%28_%3A_%3A%29).

L’exécutable du moteur doit fournir [NSMicrophoneUsageDescription](https://developer.apple.com/documentation/bundleresources/information-property-list/nsmicrophoneusagedescription). L’ouverture est refusée si cette déclaration manque. Les [autorisations macOS](https://developer.apple.com/documentation/avfoundation/requesting-authorization-to-capture-and-save-media) et, suivant l’emballage, le droit d’accès à l’entrée audio restent nécessaires. Une première ouverture réelle peut afficher une demande système. Si elle dure plus que le délai d’ouverture, il faut refaire la sélection après l’autorisation. Le banc ne demande aucune permission.

### Windows

Le module associe l’index WinMM à [l’identifiant du point d’entrée audio](https://learn.microsoft.com/en-us/windows/win32/coreaudio/device-roles-for-legacy-windows-multimedia-applications) obtenu par `waveInMessage`. Il écarte les entrées sans identifiant exploitable ou dépassant 124 octets UTF‑8. Il appelle [waveInOpen](https://learn.microsoft.com/en-us/windows/win32/api/mmeapi/nf-mmeapi-waveinopen) avec l’index confirmé, puis recoupe [l’index du descripteur ouvert](https://learn.microsoft.com/en-us/windows/win32/api/mmeapi/nf-mmeapi-waveingetid).

À la réception de [WIM_DATA](https://learn.microsoft.com/en-us/windows/win32/multimedia/wim-data), le fil identifie le [tampon WAVEHDR](https://learn.microsoft.com/en-us/windows/win32/api/mmeapi/ns-mmeapi-wavehdr) rendu, valide les octets utiles et remet le tampon en file. Le rappel n’appelle aucune fonction multimédia. [waveInReset](https://learn.microsoft.com/en-us/windows/win32/api/mmeapi/nf-mmeapi-waveinreset) rend les blocs en attente. Si la restitution ou [waveInUnprepareHeader](https://learn.microsoft.com/en-us/windows/win32/api/mmeapi/nf-mmeapi-waveinunprepareheader) échoue, les blocs encore potentiellement utilisés restent alloués jusqu’à la sortie du processus. Le nombre de ces blocs est borné à huit.

### Linux

Le moteur GNU/Linux avec glibc charge `libasound.so.2` dynamiquement à l’ouverture. La bibliothèque [ALSA sous LGPL 2.1](https://github.com/alsa-project/alsa-lib/blob/master/COPYING) doit être installée sur le système. Aucune copie n’est intégrée à Lanterne. Le binaire musl lié statiquement refuse explicitement cette capture. Le décodeur et les essais en mémoire restent disponibles.

L’inventaire utilise les [métadonnées du noyau](https://docs.kernel.org/sound/designs/procfile.html) dans `/proc/asound`. Le moteur construit l’adresse matérielle à partir des deux numéros vérifiés, puis vérifie que l’[interface PCM ALSA](https://www.alsa-project.org/alsa-doc/alsa-lib/group___p_c_m.html) correspond bien au matériel demandé. Le tampon demandé est de 40 ms, le seuil de refus de 100 ms. La capture est non bloquante et n’autorise pas de rééchantillonnage automatique. Un périphérique occupé ou incompatible peut être refusé. La lecture ne tente aucune récupération automatique après un débordement. Les [constantes de l’interface ALSA](https://www.alsa-project.org/alsa-doc/alsa-lib/pcm_8h_source.html) sont limitées aux formats et modes utilisés.

Aucun des systèmes ne garantit la distinction de deux appareils exposant exactement la même identité au même emplacement. Un retard ou une perte cachée par le pilote peut aussi échapper à la détection.

## Recette sans matériel

```sh
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked --lib ltc_audio::
cargo test --offline --locked --test ltc_audio --test time_inputs --test timing
cargo test --offline --locked --bin lanterne line_time
cargo clippy --offline --locked --all-targets -- -D warnings
```

`Stream::memory(channels, channel)` fournit un flux et un producteur `Feeder`. Les instants de `push(at, interleaved)` sont simulés. Leur ordre et les intervalles sont vérifiés indépendamment de l’horloge réelle. `interrupt()` et la destruction du producteur simulent une rupture définitive.

Les essais couvrent les 65 536 valeurs de conversion, les deux canaux, le découpage arbitraire, les cadences fractionnaires, les deux sens de lecture, les erreurs de la file, les fermetures tardives et les pertes de référence. Des en-têtes Core Audio synthétiques, un double WinMM et une table de fonctions ALSA en mémoire exercent les contrôles propres à chaque système. Ces essais ne sollicitent aucun inventaire réel, aucune entrée, aucun fichier PCM et aucune permission. Les vérifications de compilation croisée ne certifient ni les pilotes disponibles sur site ni la latence physique.
