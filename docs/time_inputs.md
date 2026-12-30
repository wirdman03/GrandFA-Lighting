# Références MTC et LTC sur le banc local

Le [lecteur de timecode](timecode.md) accepte des messages MIDI déjà isolés et des blocs de signal LTC synthétique. Lanterne les décode en mémoire. Aucun port MIDI, microphone, fichier audio ni périphérique de scène n’est ouvert par ces commandes.

| Commande | Résultat attendu |
|---|---|
| `TC MTC F07F7F01012000000AF7` | Localisation à 400 ms, transport en pause. |
| `TC MTC F108` | Premier quart d’image d’un groupe en marche avant. |
| `TC LTC 25 48000 80` | Un échantillon au niveau de silence. La commande accepte de 1 à 2 000 échantillons. |
| `TC STATUS` | État du transport, position en millisecondes et nombre de repères. |

Chaque message ou bloc forme une commande. Les octets hexadécimaux sont contigus, deux chiffres par octet. `TC MTC WAIT` ou `TC LTC WAIT` signifie qu’aucune nouvelle position complète n’a été reconnue. Une réponse comme `TC LTC position_ms=400` donne la référence reçue à cet instant. Le lecteur peut déjà s’être déplacé au prochain `TC STATUS`.

## MIDI Time Code

Un message complet SysEx a la forme `F0 7F dd 01 01 hh mm ss ff F7`. Le banc accepte une destination sur sept bits, y compris la diffusion à tous les appareils. Il traite la position comme une localisation et maintient le transport en `PAUSED`. Les heures incluent le code de cadence. Les autres valeurs temporelles sont en binaire.

Pendant la lecture, chaque message `F1` contient un numéro de partie et quatre bits de données. Ce groupe de huit commandes envoyé d’un seul bloc donne une position de 400 ms à 25 images/s, puis le transport passe en `SYNC`.

```text
TC MTC F108
TC MTC F110
TC MTC F120
TC MTC F130
TC MTC F140
TC MTC F150
TC MTC F160
TC MTC F172
```

En marche avant, l’ordre 0 à 7 reconstitue l’image 8 dans cet exemple. Lanterne ajoute deux images pour compenser l’assemblage avant la conversion en millisecondes. En marche arrière, l’ordre 7 à 0 termine sur la frontière de l’image indiquée. La position est alors utilisée directement et le transport passe en `REVERSE`. Les bits réservés des quarts d’image sont ignorés. [MIDI Association, MIDI Time Code](https://midi.org/midi-time-code) et [AMEI, MIDI 1.0, chapitre 3](https://amei.or.jp/midistandardcommittee/MIDI1.0.pdf#page=120). Les identifiants ciblés sont également décrits dans [l’implémentation MIDI du Roland VS-2400CD](https://cdn.roland.com/assets/media/pdf/VS-2400CD_AP.pdf#page=117).

Une répétition exacte de la partie précédente est tolérée. Elle ne prolonge pas le délai entre deux parties utiles. Le contrôle de recul du temps inclut aussi les doublons. Une rupture d’ordre abandonne le groupe et la prochaine partie 0 ou 7 peut ouvrir le suivant. Un écart de 50 ms ou plus entre deux quarts réinitialise l’assemblage. Ce seuil du banc laisse passer plusieurs périodes ordinaires de 8 à 11 ms et écarte une interruption d’un cycle entier. Les messages MIDI temps réel imbriqués, le découpage d’un SysEx et la sélection d’un port restent à traiter en amont.

## LTC sur PCM mono

`TC LTC cadence fréquence hex` prend des échantillons mono non signés sur 8 bits, centrés sur 128, sans en-tête. La fréquence vaut `44100` ou `48000` Hz. Le plus long bloc comporte 4 020 caractères de commande avec les espaces simples. Une trame peut chevaucher plusieurs blocs. Fournir les échantillons dans l’ordre, sans répéter les échantillons de jonction.

Le générateur suivant écrit une seule commande de 1 922 échantillons pour l’image 10 à 25 images/s. Il inclut le niveau avant le premier front et le front qui termine le dernier bit. La position décodée est de 400 ms. Inverser l’ordre des échantillons avec `signal.reverse()` avant l’affichage donne une lecture arrière.

```python
word = bytes.fromhex("0001000000000000FCBF")
level = 24
signal = bytearray([level])
for byte in word:
    for bit in range(8):
        for half in range(2):
            if half == 0 or byte & (1 << bit):
                level = 255 - level
            signal.extend([level] * 12)
signal.append(255 - level)
print("TC LTC 25 48000", signal.hex())
```

Le décodeur utilise deux seuils, bas jusqu’à 96 inclus et haut à partir de 160. Entre les deux, il garde le niveau précédent. Il mesure les demi-périodes et périodes entières du codage biphase mark. La première période entière permet de distinguer un début de bit d’une entrée en cours de bit. Le contrôle de durée tolère deux échantillons d’écart par intervalle mesuré et sur le total des 80 bits. Le mot de synchronisation détermine le sens. Les chiffres décimaux codés en binaire sont validés séparément. Les groupes utilisateur, la couleur et la correction de polarité ne modifient pas la position. [SMPTE ST 12-1:2014, sections 8 et 9](https://pub.smpte.org/pub/st12-1/st0012-1-2014.pdf#page=12).

Si plusieurs mots s’achèvent dans un bloc, la dernière position valide est retenue. Sans mot valide, une étiquette reconnaissable et incohérente provoque une erreur. Un signal sans synchronisation laisse le lecteur en attente d’une position. La cadence et la fréquence sont déclarées par l’émetteur du banc. Le détecteur ne peut pas distinguer de façon fiable deux cadences très proches par la seule mesure d’un mot. Il ne corrige ni la vitesse d’une bande ni les erreurs de données qui donneraient par hasard une autre étiquette valide.

L’horodatage LTC correspond au début du mot décodé. Il est appliqué à la réception de la commande qui termine ce mot. Un raccordement physique devra tenir compte de la durée d’acquisition, du bloc audio et du délai de restitution. La précision optique reste à mesurer.

## Cadence et passage de jour

| Code MTC et ArtTimeCode | Paramètre LTC | Règle de décompte |
|---|---|---|
| — | `23.976` | 24 000/1 001 images/s, numéros 0 à 23. |
| 0 | `24` | 24 images/s, numéros 0 à 23. |
| 1 | `25` | 25 images/s, numéros 0 à 24. |
| 2 | `29.97` | 30 000/1 001 images/s, numéros 0 à 29. MTC et ArtTimeCode utilisent le saut de numéros. En LTC le bit 10 sélectionne le décompte avec ou sans saut. |
| 3 | `30` | 30 images/s, numéros 0 à 29. Le banc refuse un drapeau de saut à cette cadence. |

Avec saut de numéros, les images 0 et 1 de la première seconde sont omises à chaque minute sauf aux multiples de dix. Ainsi, 00 h 01 min 00 s image 02 correspond à 60 060 ms et 00 h 10 min 00 s image 00 à 599 999 ms. Le calcul entier conserve la fraction exacte jusqu’à la troncature finale en millisecondes. [SMPTE ST 12-1:2014, sections 5 à 7](https://pub.smpte.org/pub/st12-1/st0012-1-2014.pdf#page=9).

La compensation MTC tient compte des numéros omis et boucle après le dernier numéro du jour. Une étiquette reçue à minuit reprend les repères du début par une recherche. Aucun compteur de jours n’est déduit. En l’absence de nouvelle étiquette, la prolongation seule ne boucle pas à minuit. En arrière, elle s’arrête à zéro.

Sur une entrée de ligne, deux étiquettes voisines peuvent franchir minuit dans les deux sens. À 23,976 ou à 29,97 sans saut de numéros, le compteur se boucle après 86 486 400 ms. À 29,97 avec saut, il se boucle après 86 399 913,6 ms. Le décodeur garde la durée arrondie à la milliseconde supérieure pour vérifier l’écart entre deux étiquettes et renouvelle la qualification à chaque changement de numérotation. L’affichage donne le temps écoulé, qui peut dépasser 24 heures pour la fin d’une journée sans saut.

## Perte, changements de source et historique

Seule une position complète est transmise au transport. Deux positions identiques dans le même sens ne prolongent pas le délai de 250 ms. À cette échéance le transport externe indique `LOST` et conserve la position atteinte. Un changement de sens à position égale est pris en compte. Une localisation SysEx maintient sa position sans échéance de perte.

Une seule source peut être assemblée à la fois. Changer de protocole, de cadence LTC ou de fréquence PCM abandonne le mot incomplet. L’assemblage est aussi réinitialisé si l’horloge du moteur recule ou si une position reste incomplète pendant 250 ms. Un `TC PLAY`, `TC PAUSE`, `TC SEEK`, `TC STOP`, `TC SYNC`, `TC ART` ou `STOP ALL` réussi efface les fragments. `UNDO` et `REDO` transfèrent l’état du décodeur avec le transport. Aucun octet MTC ou LTC n’entre dans le spectacle enregistré.

## Vérification et dépendances

```sh
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked --test time_inputs --test timing
cargo test --offline --locked --lib art_time::
cargo clippy --offline --locked --test time_inputs -- -D warnings
```

Les essais utilisent une horloge simulée et des échantillons créés en mémoire. Ils couvrent les 1 440 changements de minute en décompte avec saut, 1 800 images consécutives à 30 000/1 001 images/s, les 1 920 décalages d’acquisition dans une image à 25 images/s et 48 kHz dans chacun des deux sens, les doublons, le bruit, les ruptures, l’annulation et les valeurs calculées de sortie. Ils ne qualifient aucune interface physique.

La bibliothèque [midi-msg](https://docs.rs/midi-msg/latest/midi_msg/struct.TimeCode.html) couvre les deux messages MTC. Son [manifeste MIT](https://github.com/AlexCharlton/midi-msg/blob/master/Cargo.toml) inclut notamment `micromath` et `bstr` pour SysEx. [libltc](https://x42.github.io/libltc/) fournit un décodeur et un encodeur en C sous LGPL-3.0 ou ultérieure, avec une [construction native](https://github.com/x42/libltc/blob/master/configure.ac). Le banc conserve son contrat Rust 1.85 et sa compilation hors ligne avec la bibliothèque standard. Les décodeurs et signaux d’essai sont originaux. Aucun composant de ces bibliothèques ni document normatif n’est redistribué.
