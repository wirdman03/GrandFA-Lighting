# Saut rapide sur une séquence

**>>>** rejoint la cue suivante et **<<<** la précédente sans attendre leurs temps de transition. Ces gestes s’inspirent des commandes [GoFastForward](https://help.malighting.com/grandMA3/2.5/HTML/keyword_gofastforward.html) et [GoFastBackward](https://help.malighting.com/grandMA3/2.5/HTML/keyword_gofastbackward.html) du manuel MA 2.5. Les règles ci-dessous décrivent le moteur Lanterne.

## Au pupitre

Dans **F3**, une pression sur **>>>** ou **<<<** prépare la ligne. Avec **ShCuts**, les raccourcis `]` et `[` ont le même rôle. Relis la ligne et valide par **Please** ou Entrée. Échap dans la section de commande abandonne la saisie. Les touches **Go+** et **Go-** restent des départs directs avec les temps ordinaires.

| Saisie | Destination |
|---|---|
| `>>>`, `>` ou `GoFastForward` | Cue suivante de la séquence sélectionnée |
| `<<< Sequence 5` | Cue précédente de la séquence 5 |
| `GoFastBackward Cue 8.125` | Cue 8.125 de la séquence sélectionnée |
| `>>> Sequence 2 Cue 0.1` | Cue 0.1 de la séquence 2 |
| `>>> Executor 103` | [Vérifier la cible de l’exécuteur](sauts-executeurs.md) |

Les noms d’objets, les sélections multiples et les sauts collectifs de page restent hors de cette grammaire. Une erreur conserve le texte avant envoi. Les réponses après un départ exigent une nouvelle lecture.

## Choisir une seule destination

| Ligne locale | Départ au moment de la validation |
| --- | --- |
| `FAST NEXT 2` | Cue suivante de la séquence 2, ou première si elle est arrêtée |
| `FAST BACK 2` | Cue précédente de la séquence 2 en lecture |
| `FAST GO 2:8.125` | Cue 8.125 de la séquence 2, même si elle est déjà en lecture |

La séquence est obligatoire, de 1 à 65535. Les cues entières vont de 1 à 65535 et les cues fractionnaires de 0.001 à 9999.999 au millième près. Écrire des nombres canoniques avec un seul espace entre arguments, par exemple `2:8.1` pour 8.100. Aucun arrondi. L’ordre tient compte des intervalles entre numéros. Un bord de liste, une cible absente ou plusieurs destinations font refuser la commande sans changer de cue. Aucun bouclage implicite.

Le moteur répond par exemple `OK FAST NEXT 2`. Un événement vidéo peut compléter cette ligne. En cas de message `ERR lecture appliquée, …`, le départ lumière a déjà eu lieu. Vérifier la lecture avant tout autre geste. Une répétition de `NEXT` pourrait franchir une deuxième cue.

## Ce qui change en lecture

- Les valeurs absolues et corrections relatives arrivent sans délai ni fondu, y compris les temps individuels et les parties. La restitution suit le tracking, conserve les références de presets et lance les effets à leur phase normale. Une autre séquence, une priorité, un fader ou le programmeur peuvent toujours influer sur la sortie.
- Le saut quitte la pause de la séquence, reprend son taux de lecture et retire son éventuelle enveloppe d’arrêt. Le timecode reprend la main au prochain repère concerné. Les contrôles de lecture préparés sur cette séquence deviennent périmés.
- Le délai `FOLLOW` court depuis la fin immédiate de cette transition. Un délai nul peut donc lancer la suite dès le prochain traitement des automatismes, avant même l’émission d’une trame. Le moteur ne déroule pas les successeurs dans la commande. Leur temporisation ordinaire reste active.
- Les temps enregistrés restent intacts. Un `GO`, `NEXT` ou `BACK` ordinaire les reprend. Les règles de départ vidéo et MIDI restent celles de la lecture normale. Le saut ne donne aucune autorisation supplémentaire.

## Limites et contrôle

La commande est locale, sans ajout au journal ni modification des piles d’annulation. Les macros, le timecode, les lots d’édition, les actions distantes, les pairs et les ordres de réplication ne peuvent pas l’insérer dans leur programme. Elle n’utilise pas les préparations `LOADCUE`. Il n’existe pas de saut global par page.

Les tests `cargo test --offline --locked -j1 --test fast` et `cargo test --offline --locked -j1 --bin lanterne control::load_cue::tests::fast_cut` contrôlent les octets des trames en mémoire, les événements attendus, les refus et la conservation du spectacle. Ils n’ouvrent aucun port.
