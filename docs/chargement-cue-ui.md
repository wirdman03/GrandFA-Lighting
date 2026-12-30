# Préparer une cue dans la feuille de séquence

**Préparer** met une cue en attente sans départ. Le direct, les fondus et les enchaînements déjà en cours continuent. Le pupitre dispose d’un seul emplacement, commun aux séquences. La préparation ne réserve aucune sortie et ne fige pas les niveaux.

## Préparer, lancer ou abandonner

1. Dans **Vues → Feuille de séquence**, afficher la séquence et sélectionner une ligne. Si des temps restent en cours de saisie, les appliquer ou choisir **Reprendre la ligne** pour les abandonner.
2. Ouvrir **Préparation…**, à droite de la révision. Le haut du panneau indique le direct et la ligne de travail. Vérifier son numéro, son nom et ses temps, puis cliquer sur **Préparer**.
3. Attendre la cible en jaune. Le pupitre vérifie une seconde fois la préparation auprès du moteur. Les numéros restent visibles même si un nom long doit être abrégé.
4. Vérifier l’adresse complète et choisir **GO** suivi de cette adresse pour lancer. **Abandonner** suivi de l’adresse retire uniquement la préparation. Aucun de ces boutons ne sélectionne une autre ligne.

Par exemple, pour préparer la cue 8 pendant que la séquence 2 joue la cue 4, sélectionner la ligne 8 et la préparer. On peut ensuite sélectionner la ligne 12 pour la consulter. Dans le panneau, **GO 2:8** vise toujours la cue 8. Dans la feuille, **GO sélection** et **Ctrl + Entrée** visent la ligne 12. Les commandes **NEXT**, **BACK** et **STOP** gardent également leur sens habituel.

**Un départ agit sur le direct** et peut déclencher le rappel vidéo et les messages MIDI associés. Le panneau reprend les temps généraux enregistrés et le numéro de liaison vidéo quand il existe. Il ne dresse pas la liste des messages MIDI. Vérifier séparément les liaisons et les sorties armées. Le moteur lance depuis l’état réel de la scène et applique les règles ordinaires de lancement, y compris [la vitesse de séquence](vitesse-ui.md). Un départ depuis une pause remet la séquence en marche.

## Garder une préparation en vue

**Fermer** ou **Échap** dans le panneau conserve la cible. Le bouton de la feuille affiche son adresse après vérification. Rouvrir ce panneau pour la consulter, la lancer ou l’abandonner. Laisser le panneau fermé n’empêche pas le suivi de la préparation.

Afficher une autre séquence ne change pas la cible. Pour la lancer, revenir à la séquence indiquée et attendre sa relecture. On peut l’abandonner depuis l’autre séquence. Le direct de cette dernière reste indépendant.

Fermer **la feuille entière** demande le retrait de sa propre préparation sur le même moteur. Si la préparation vient de partir et que le moteur n’a pas encore répondu, le pupitre place une seule annulation ciblée à sa suite. Une fermeture pendant ou après un départ ne l’annule pas. Un retrait demandé pendant une perte de liaison n’est pas garanti.

## Quand le bouton GO reste indisponible

- Une autre préparation existe déjà. L’abandonner explicitement avant d’en faire une nouvelle. Une préparation trouvée sans accusé reconnu par la feuille est consultable et peut être abandonnée. Pour la lancer, l’abandonner puis la préparer de nouveau.
- Le numéro de séquence saisi diffère de la feuille affichée, la ligne est périmée ou une édition attend sa réponse. Vérifier la [feuille de séquence](cues_ui.md) et les numéros. Une saisie seule ne déclenche rien.
- Le direct ou le spectacle a changé. Sur la séquence visée, une nouvelle lecture, même sur la même cue, un arrêt ou un changement effectif de pause ou de vitesse invalident la préparation. Une nouvelle révision, une annulation ou un rétablissement, un remplacement du spectacle, STOP ALL, RELEASE général ou un détachement la retirent également.
- Le relevé a plus de deux secondes, le moteur ne répond plus ou ses réponses ne concordent pas. Vérifier le direct et la préparation. Les commandes envoyées ne sont jamais répétées automatiquement. Si le pupitre indique que la lecture a été appliquée malgré une erreur vidéo, contrôler la lecture et la liaison avant toute nouvelle action.

Le panneau ne consulte l’état de préparation qu’après son ouverture, puis au rythme de la feuille pendant son utilisation ou le suivi d’une cible. Les contrôles vérifient la sélection pour préparer et l’adresse en attente pour lancer. Le moteur vérifie à son tour la révision et l’identifiant de préparation avant de consommer l’appel. Cet identifiant et la préparation sont volatils et exclus des sauvegardes. Les [règles du moteur](chargement-cue.md) précisent les limites.

## Essais locaux

Les deux scripts utilisent des fenêtres masquées. Le premier simule les réponses et les erreurs. Le second démarre le moteur optimisé dans un dossier temporaire et contrôle les trames DIM16 internes d’un spectacle fictif, sans équipement.

~~~sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_BUILD_JOBS=2
cargo build --locked --offline --release
python3 -B tests/loadcue_ui.py
python3 -B tests/loadcue_live.py
~~~
