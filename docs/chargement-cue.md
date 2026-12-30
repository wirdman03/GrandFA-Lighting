# Préparer une cue et décider de son départ

La feuille peut mettre **une seule cue en attente** pour le pupitre local.
Le spectacle continue de jouer. La préparation ne change aucun niveau,
ne déplace pas la sélection du programmeur et ne réserve aucune sortie.
**Déclencher** lance la cue préparée. **Annuler** retire la préparation
sans arrêter la lecture en cours.

Le bouton GO ordinaire garde sa cible habituelle. Il ne consulte jamais
la préparation. Une autre séquence peut jouer pendant cette attente.
Sur la séquence concernée, un nouveau départ ou un arrêt retire l’appel,
même si le numéro de cue visible redevient identique.

## Parcours du pupitre

1. Lire la feuille avec `SHEET` puis demander `LOADCUE VIEW` pour la même
   séquence. Vérifier la révision, la cue en cours et l’état de la demande.
   La feuille affiche le libellé, les temps, le FOLLOW et le lien vidéo.
2. Sélectionner une cue de cette feuille et envoyer `PREP` avec la garde
   de la vue et la révision courante. Vérifier la cible et le ticket de
   l’accusé. Le ticket reste visible si l’on consulte une autre séquence.
3. Pour lancer la cue, confirmer expressément la cible et envoyer `FIRE`
   avec les valeurs de la préparation reconnue. Pour abandonner, envoyer
   `CANCEL` avec les mêmes valeurs. Ne jamais convertir un second GO, une
   sélection, une actualisation ou une reconnexion en confirmation.
4. En quittant le contexte de travail ou en fermant la feuille, envoyer
   l’annulation ciblée si une préparation locale reste en attente. La garde
   envoyée à `PREP` est aussi son futur ticket, ce qui permet de placer
   l’annulation à sa suite sur le même canal ordonné avant réception
   de l’accusé. En cas de réponse perdue, relire l’état et vérifier la
   lecture. Ne pas réémettre automatiquement l’appel.

La consultation `VIEW` rend l’état du transport. Un aperçu DMX séparé
est possible avec la commande existante `PREVIEW 2:8 500 1`, qui calcule
la cue 2:8 à 500 ms sur le premier univers d’une copie du journal.
Cet aperçu isolé ne prédit pas le mélange de toutes les sources en salle.
La préparation ne prend aucun instantané des valeurs, des phases ou du
niveau de sortie. Au départ, le GO utilise la situation effective.

## Commandes du canal local

```text
LOADCUE VIEW <tag> <séquence>
LOADCUE PREP <tag> <révision> <séquence>:<cue> <garde>
LOADCUE FIRE <tag> <révision> <séquence>:<cue> <ticket>
LOADCUE CANCEL <tag> <révision> <séquence>:<cue> <ticket>
```

Nombres décimaux sans signe ni zéro de tête. La séquence et la cue
vont de 1 à 65 535. Le numéro de requête, la garde et le ticket sont
des entiers positifs sur 64 bits. La révision accepte aussi zéro.
La commande canonique occupe 96 octets ASCII au maximum, avec un espace
entre les champs. Le numéro de requête sert uniquement à reconnaître
une réponse dans la file du pupitre.

Exemple pour un spectacle contenant déjà 2:8, avec des identifiants
illustratifs. Toujours réutiliser les nombres effectivement reçus.

```text
LOADCUE VIEW 21 2
OK LOADCUE #21 VIEW seq=2 live=4 state=RUNNING guard=701 target=- ticket=0 revision=40
LOADCUE PREP 22 40 2:8 701
OK LOADCUE #22 PREP seq=2 live=4 state=RUNNING guard=701 target=2:8 ticket=701 revision=40
LOADCUE VIEW 23 3
OK LOADCUE #23 VIEW seq=3 live=- state=IDLE guard=701 target=2:8 ticket=701 revision=40
LOADCUE FIRE 24 40 2:8 701
OK LOADCUE #24 FIRE seq=2 live=8 state=RUNNING guard=702 target=- ticket=0 revision=40
LOADCUE FIRE 25 40 2:8 701
ERR LOADCUE #25 préparation périmée, relire LOADCUE VIEW
```

À la place du premier `FIRE`, la commande `LOADCUE CANCEL 24 40 2:8 701`
aurait renvoyé la cible vide et une nouvelle garde. La cue 4 serait restée
en lecture, sauf intervention indépendante.

| Champ | Interprétation |
|---|---|
| `seq` | Séquence consultée pour VIEW, séquence de la cible pour les autres réponses |
| `live`, `state` | Numéro de cue et état RUNNING ou HELD de cette séquence, ou `-` et IDLE à l’arrêt ou si absente |
| `guard` | Identifiant à reprendre sans calcul pour PREP à vide. Il reste identique au ticket pendant la préparation |
| `target`, `ticket` | Adresse et identifiant de l’unique préparation, ou `-` et 0 à vide |
| `revision` | Révision du spectacle sur le fil de rendu qui a traité la commande |

Les erreurs portent `ERR LOADCUE #<tag>` puis le motif. Un numéro illisible
donne `#0`. Un refus de syntaxe, une garde étrangère ou un ancien ticket
ne retire pas une préparation valide plus récente. Un `PREP` en présence
d’un autre appel est refusé. Le pupitre doit d’abord l’annuler explicitement.
Un appel affiché après réouverture de la feuille et dont le pupitre ne
reconnaît pas l’accusé doit être vérifié ou abandonné.

## Validité et effets

- La garde à vide reste stable sur la même séquence tant que son transport,
  la révision et l’attachement du pupitre sont inchangés. Changer de séquence
  consultée à vide exige sa propre garde. Pendant une préparation, les
  consultations ne changent ni la cible ni le ticket.
- Au lancement, à l’arrêt ou au changement effectif de pause ou de vitesse,
  la séquence avance un compteur local. Celui-ci couvre aussi les exécuteurs,
  les commandes distantes ordinaires, FOLLOW, le timecode et le redépart sur
  la même cue. Le prochain ordre compare ce compteur avant toute action.
  Revenir à IDLE ou rétablir la vitesse précédente ne valide rien à nouveau.
  Écoulement du temps, fondu en cours et mouvement transitoire du fader
  ne changent pas cette identité. Une pause ou vitesse déjà identique ne
  crée pas de nouvelle transition.
- Toute édition qui avance la révision, UNDO, REDO et les remplacements
  du spectacle invalident la garde, même avec maintien des lectures.
  STOP ALL, RELEASE général et la déconnexion du pupitre retirent également
  toute préparation. Le dossier de spectacle, les sauvegardes, l’historique
  et les répliques ne contiennent ni appel ni ticket. SAVE et PREVIEW ne
  retirent pas la préparation.
- Une garde consommée n’est jamais réutilisée dans le moteur. La valeur
  initiale du compteur est diversifiée à la création de l’état de conduite
  par `RandomState` de la bibliothèque standard. Comme pour un identifiant
  aléatoire, l’absence de collision entre processus indépendants est
  probabiliste. Le redémarrage recrée toujours un état vide. Le protocole
  exige une nouvelle consultation et une nouvelle préparation. Les limites
  des compteurs empêchent tout rebouclage. Le ticket sert à la corrélation,
  l’autorité reste celle du canal local du pupitre.
- Ni les macros, ni BATCH, ni les liaisons REMOTE, ni COLLAB ou CLUSTER EXEC
  ne permettent de préparer, confirmer ou annuler cet appel. L’armement
  éventuel des sorties vidéo ou MIDI reste indépendant.
- Le fil de rendu valide la cible, la révision, la garde et l’état local,
  puis consomme le ticket avant le GO. Il n’existe aucune attente entre
  ces étapes. La même voie que `GO 2:8` reprend les transitions, les valeurs
  suivies, les parties, les effets, les corrections et les notifications.
  Un départ depuis une pause lance la nouvelle cue en marche.
- Les champs de l’accusé décrivent l’instant du départ. Un FOLLOW ultérieur
  peut déjà avoir fait avancer la lecture lorsque le pupitre reçoit l’accusé.
  Le simulateur vidéo local lié à la cue emprunte le même chemin que GO.
  Son diagnostic détaillé reste consultable dans `MM STATUS` et `MM SYNC`.
  Un refus après le départ est signalé par `ERR LOADCUE #<tag> lecture appliquée`
  avec le motif. La lumière a déjà démarré, le ticket est consommé.
  Un accusé positif ne prouve aucune réception sur un matériel extérieur.

## Vérification reproductible

Les tests Rust utilisent une horloge simulée, des commandes locales,
une sortie MIDI mémoire et un échange entre l’éditeur et le rendu en mémoire.
Le script de processus crée un spectacle temporaire, active le seul simulateur
intégré sur ses propres ports éphémères de bouclage et vérifie aussi les
échecs vidéo, la relecture après sauvegarde et le démarrage d’un moteur neuf.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=2
cargo test --offline --locked -j2 --bin lanterne -- control::load_cue:: control::tests:: control::cue_outputs:: --test-threads=1
cargo test --offline --locked -j2 --test sheet --test sequence_hold --test sequence_rate --test tracking_view --test relative_cycles --test midi_cues --test remote --test parts -- --test-threads=1
cargo clippy --offline --locked -j2 --all-targets -- -D warnings
cargo build --offline --locked -j2 --release --bin lanterne
python3 -B tests/load_cue.py
```
