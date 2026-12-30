# Synchroniser une position vidéo par MIDI Time Code

Le [générateur MTC](../src/mtc_out.rs) prépare des positions absolues pour un appareil qui suit la lecture de la [frise](timecode.md). Il peut aussi préparer une localisation ponctuelle à l’arrêt. Son rôle diffère de celui des impulsions [MIDI Clock](tempo-partage.md), qui indiquent un tempo musical. Il ne commande ni les cues, ni le lancement du lecteur.

## Côté MadMapper 5.6.6

La page 4 du guide **Knowledge Base** fourni dans `Contents/Resources/Guides` du paquet macOS décrit une affectation MIDI de la position du film. Placer le film en pause, ajouter un contrôle MIDI sur son curseur de position, choisir l’événement **Time Code**, puis régler la plage source de zéro à la durée du film en secondes. Pour un film de deux minutes, les bornes sont 0 et 120. La page 4 de **Cue Scheduler** traite des sources du tempo global et de l’intervalle entre cues.

Ces pages ne suffisent pas à garantir la prise en charge des quatre cadences et du saut de numéros par le lecteur installé. La réaction à une localisation, le délai d’acquisition, la compensation des deux images, le comportement après une coupure, la précision vidéo et la latence de projection restent à qualifier. Les vérifications ci-dessous ont utilisé deux lecteurs logiciels en mémoire. Elles n’ont ouvert aucune instance vidéo, aucun port ni aucun pilote réel.

## Formats et chronologie

La [MIDI Association](https://midi.org/midi-time-code) distingue les quarts d’image de lecture et la localisation complète. Le [chapitre 3 de MIDI 1.0 publié par l’AMEI](https://amei.or.jp/midistandardcommittee/MIDI1.0.pdf#page=120), pages 3-1 à 3-5, précise leur codage binaire, leur ordre et leur placement dans le temps. Le [décompte SMPTE ST 12-1, sections 5 à 7](https://pub.smpte.org/pub/st12-1/st0012-1-2014.pdf#page=9) fixe notamment les numéros omis en vidéo NTSC.

| Cadence `Rate` | Images/s exactes | Code | Images par jour d’étiquettes | Premier retard refusé |
| --- | ---: | ---: | ---: | ---: |
| `24` | 24 | 0 | 2 073 600 | 5 209 µs |
| `25` | 25 | 1 | 2 160 000 | 5 000 µs |
| `29.97` | 30 000 / 1 001 | 2 | 2 589 408 | 4 171 µs |
| `30` | 30 | 3 | 2 592 000 | 4 167 µs |

**En lecture avant à vitesse nominale**, les messages `F1` arrivent à raison de quatre par image. Chaque groupe de huit décrit le début de sa première image. Les parties 0 à 7 portent successivement les deux moitiés du numéro d’image, des secondes, des minutes et de l’heure avec le code de cadence. L’émetteur met les bits réservés à zéro. Le [décodeur de Lanterne](time_inputs.md) ajoute deux images après la huitième partie. À l’instant nominal de cette dernière partie, il reste un quart d’image avant le début du groupe suivant.

Lanterne commence à la première frontière d’image de rang pair à partir de la position demandée, en comptant depuis l’origine du spectacle. Une demande déjà sur cette frontière autorise la première partie immédiatement. Sinon, le délai initial est inférieur à deux images avant l’arrondi à la microseconde. À 25 images/s, demander 1 000 ms conduit à la première partie à 1 040 ms, au début de l’image absolue 26. Dans l’étiquette, il s’agit de l’image 01 de la seconde 01. Le numéro affiché peut ainsi être impair aux secondes impaires.

**À l’arrêt**, une demande explicite de localisation produit un message `F0 7F 7F 01 01 hh mm ss ff F7`. Il vise tous les récepteurs du port choisi. Le numéro d’image est celui qui contient l’instant demandé, sans avance de deux images. Ni l’ouverture ni l’arrêt ni la reprise ne demandent cette localisation automatiquement.

### Changement de minute et de jour

À 30 000 / 1 001, le compteur saute les numéros 00 et 01 de la première seconde de chaque minute, sauf les multiples de dix. La cadence des messages reste uniforme. Par exemple, 60 059 ms donne 00 h 00 min 59 s image 29 et 60 060 ms donne 00 h 01 min 00 s image 02.

Une position entière en millisecondes ne représente pas toujours une frontière exacte. L’image 00 h 10 min 00 s 00 commence à 599 999,4 ms. Une localisation à 599 999 ms désigne encore l’image précédente. Une lecture lancée à cet instant programme la partie 0 du groupe suivant 400 µs plus tard.

La frise de départ reste croissante. Les étiquettes seules bouclent au bout d’un jour de décompte. Pour le code 2, la boucle survient à 86 399 913,6 ms, soit 86,4 ms avant le jour civil. Une localisation à 86 400 000 ms donne alors 00 h 00 min 00 s image 02. Les trois autres cadences bouclent à 86 400 000 ms. Le protocole ne transporte pas de numéro de jour.

## Raccordement du maître

Le module Rust n’ouvre aucun port. Il ne lit pas l’heure système. Le pilote fournit une seule origine de temps monotone en microsecondes et une position de frise en millisecondes. Les échéances partent de l’ancrage initial, par calcul rationnel entier puis arrondi supérieur à la microseconde. Un réveil tardif admissible ne décale aucune échéance ultérieure.

| Appel sur `mtc_out::Clock` | Règle |
| --- | --- |
| `start(rate, position_ms, now_us)` | Depuis `Off`, ouvrir un segment avant à vitesse 1×, sans émettre. |
| `deadline_us()` | Lire la prochaine échéance du pilote, éventuellement celle de la surveillance. |
| `poll(now_us, admit)` | Sur le fil dédié, soumettre au plus un `Quarter`. Aucun appel en avance, à l’arrêt ou en perte. |
| `observe(generation, position_ms, at_us)` | Vérifier un relevé réellement daté de la frise, à une cadence indépendante du flux MIDI. |
| `fail(generation)` | Signaler un refus ultérieur du pilote. Une autre génération reste intacte. |
| `resume(position_ms, now_us)` | Depuis `Lost`, conserver la cadence et repartir de la position confirmée, en partie 0 avec une nouvelle génération. |
| `stop()` | Revenir à `Off` sans envoi, y compris en milieu de groupe. |
| `locate(rate, position_ms, now_us, admit)` | Depuis `Off` uniquement, remettre un `Full` de dix octets sur demande et rester à l’arrêt. |
| `status()` | Consulter état, génération, cadence, échéance, dernier quart, dernier relevé, compteurs, retard maximal et défaut. |

Un réveil du rendu à 40 Hz serait insuffisant pour produire de 96 à 120 quarts par seconde. `poll` ne fait ni allocation ni attente. Le rappel d’admission d’un quart doit être non bloquant. Il reçoit les octets, l’indice de partie, la génération, la cadence, l’échéance `due_us`, l’heure `at_us` et le premier âge interdit `timeout_us`. L’aval doit contrôler de nouveau la validité et l’âge juste avant la remise au pilote. Un acquittement local n’atteste ni la réception ni l’affichage vidéo.

### Rupture et reprise

Le premier relevé `observe` active une surveillance de la référence jusqu’à la fin du segment. Pour bénéficier de cette protection dès le départ, fournir le premier relevé avec l’ancrage initial, puis des relevés réguliers à chaque rendu. À la reprise, réinitialiser aussi cette surveillance. Utiliser l’heure de la mesure, même si elle arrive après un réveil du pilote. Les relevés doivent rester ordonnés entre eux. Un relevé d’une ancienne génération est refusé sans toucher au segment actif.

Un retour en arrière, une position contradictoire au même instant ou un écart à l’ancrage supérieur à 1 ms déclenche une perte. Cette tolérance couvre la quantification de la frise à la milliseconde. Le contrôle n’asservit pas la cadence et ne remplace pas la coupure immédiate sur pause, déplacement, changement de maître ou perte de la référence. La marche arrière et les vitesses variables demandent une autre stratégie.

Une référence surveillée absente depuis 250 ms, une régression de l’horloge, un dépassement de la capacité des compteurs, un refus de sortie et un retard atteignant la moitié d’un quart d’image interrompent les admissions. Le pilote doit révoquer le bail associé et ne transmettre aucun ordre en attente. Une remise antérieure déjà acceptée par le système ne peut pas être rappelée. Aucune rafale ne rattrape le temps perdu. Une demande explicite de reprise ouvre un segment distinct. Un nouvel arrêt suivi d’un départ permet de changer de cadence.

## Vérification

Le banc tests/mtc_out.rs compare les messages à un calcul indépendant des étiquettes, au parseur MIDI et au décodeur de position existants. Pour chaque cadence il vérifie les premières et dernières images de chaque seconde d’une journée, les groupes autour des 1 440 changements de minute, les seuils de retard et les huit points possibles de rupture. Un autre essai impose 120 000 réveils irréguliers par cadence et vérifie chaque échéance à moins d’une microseconde de l’instant rationnel. Les essais de saturation et de réutilisation de génération s’exécutent en mémoire.

```sh
cargo test --offline --locked --lib mtc_out::
cargo test --offline --locked --test mtc_out --test time_inputs --test midi_stream --test sync_clock
```

## Remise aux pilotes MIDI

Le module [midi_native::MtcLease](../src/midi_native/mtc.rs) réserve une sortie déjà choisie et ouverte. Le bail de timecode, le bail des [cues MIDI](midi-cues-transport.md) et celui du [tempo MIDI Clock](tempo-partage.md) s’excluent mutuellement. Une commande manuelle ne peut pas s’intercaler dans une série MTC. Toutes les copies du bail partagent le même numéro de réservation et le même ordre de parties.

- `quarter(due, allowed_age, bytes)` exige deux octets, un statut `F1`, les bits réservés à zéro et des parties dans l’ordre 0 à 7. L’âge maximal admissible vient de la cadence du générateur. La limite supérieure acceptée par le pilote est de 5 209 µs. Une date future, un délai nul, une rupture d’ordre, une commande trop ancienne ou une file pleine révoquent la série. La file native et le fil du pilote contrôlent à nouveau le ticket. Le dernier contrôle d’âge précède l’écriture système.
- L’appel ne patiente jamais pour qu’une place se libère. Un refus ultérieur ou une échéance dépassée retire l’autorisation. Le maître doit alors appeler `fail` pour la génération correspondante et reprendre avec un nouveau bail. Le pilote n’essaie jamais de rejouer un quart. Une erreur définitive du port exige de le rouvrir.
- `mtc_locate(bytes)` exige un port sans bail et une trame complète de dix octets pour tous les appareils, avec une étiquette horaire valide. L’éditeur attend au maximum 100 ms de confirmation locale, hors du rendu. Une commande encore en attente à cette limite ne part pas. Si la remise reste incertaine, le port est invalidé. Un appel système déjà engagé peut se terminer plus tard. L’absence de réponse ne justifie donc aucune répétition automatique.

| Plateforme | Contrat d’écriture vérifié dans le code |
| --- | --- |
| macOS | Un seul [MIDIPacket](https://developer.apple.com/documentation/coremidi/midipacket) horodaté zéro par message via [MIDISend](https://developer.apple.com/documentation/coremidi/midisend(_:_:_:)). Le SysEx occupe à lui seul le paquet, selon `MIDIServices.h` du SDK Apple. |
| Linux | Un seul appel d’écriture sur le port ALSA raw non bloquant. Le [pilote Linux](https://github.com/torvalds/linux/blob/master/sound/core/rawmidi.c) peut accepter un préfixe. Dans ce cas Lanterne invalide le port et ne retransmet ni le préfixe ni la fin du message. |
| Windows | Un quart utilise [midiOutShortMsg](https://learn.microsoft.com/en-us/windows/win32/api/mmeapi/nf-mmeapi-midioutshortmsg). Pour la localisation, WinMM peut traiter [midiOutLongMsg](https://learn.microsoft.com/en-us/windows/win32/api/mmeapi/nf-mmeapi-midioutlongmsg) de manière asynchrone. Lanterne garde un seul tampon de sortie [préparé](https://learn.microsoft.com/en-us/windows/win32/api/mmeapi/nf-mmeapi-midioutprepareheader) à adresse stable. |

Sur Windows, le rappel [MOM_DONE](https://learn.microsoft.com/en-us/windows/win32/multimedia/mom-done) transmet uniquement l’adresse à vérifier pour cette ouverture. Le fil du pilote attend le retour de son tampon puis la réussite de [midiOutUnprepareHeader](https://learn.microsoft.com/en-us/windows/win32/api/mmeapi/nf-mmeapi-midioutunprepareheader) avant de le libérer. En cas de retard, la fermeture accorde jusqu’à 200 ms supplémentaires au retour du tampon. Si un pilote défaillant ne le restitue jamais, la fermeture signale l’erreur et l’allocation reste conservée jusqu’à la fin du processus pour éviter de libérer une zone encore utilisée. Lanterne évite `midiOutReset` qui peut provoquer d’autres messages MIDI.

Les essais publics du port et les doubles internes sous `src/midi_native` couvrent les conflits de réservation, les 256 valeurs possibles de l’octet de données, la saturation, la fermeture, les écritures partielles, les délais et les retours WinMM erronés ou tardifs. L’analyse croisée vérifie la compilation des chemins natifs. La conformité de périphériques ou de pilotes physiques reste à mesurer.
