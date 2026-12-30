# Exécuteurs, plans et télécommandes sur le même pupitre

## Changer de fenêtre pendant la conduite

**FLASH et SOLO.** Une case déjà maintenue dans une des trois fenêtres refuse un second maintien local. Relâche la première commande avant de reprendre cette case. Deux cases différentes peuvent rester actives ensemble. La [combinaison des impulsions](solo-mix.md) admet par exemple le FLASH de la case 2 pendant le SOLO de la case 1. Revenir à l’édition du plan relâche son FLASH. Le SOLO continue jusqu’au relâchement de sa propre touche, à son expiration ou à une autre interruption.

Le plan limite l’appui à trois secondes, les exécuteurs à cinq secondes et le simulateur à 4,8 secondes. Une perte de focus peut finir un geste plus tôt. L’appui bloqué ne part pas quand la case se libère.

**Course de fader.** Sur la fenêtre principale, un glissé ou une touche de curseur encore en attente peut être interrompu si une autre vue modifie la même séquence. Le pupitre le signale et conserve la saisie locale. Consulte le niveau réel du bandeau avant de reprendre le curseur ou de valider **DIM**. Le niveau transitoire des [exécuteurs](wing.md) et le pourcentage du curseur principal peuvent différer. Valider ce dernier écrit un niveau dans le spectacle. Le grand master et l’autre séquence restent indépendants.

L’interruption se produit dès l’envoi par le pupitre d’un déplacement protégé visant un autre niveau, y compris si le moteur finit par le refuser. Un premier franchissement qui présente exactement le niveau attendu garde la saisie principale. Le pupitre observe aussi les changements confirmés dans les relevés du bandeau. Ces observations sont périodiques. Elles ne verrouillent pas la séquence entre deux échantillons.

## Essayer une liaison MIDI ou OSC

1. Dans **Télécommandes MIDI et OSC**, sélectionne une liaison. Pour un exécuteur, vérifie la case, la page et la cue affichées au-dessus de l’état. Une case libre reste indisponible.
2. Coche **Armer · agit sur la conduite**. Ce simulateur peut déclencher une cue et sa liaison vidéo. Une entrée physique et le simulateur qui réutilisent le même numéro de source et la même adresse représentent le même contrôle. Réserve une source distincte aux essais.
3. Pour un fader, rejoins le niveau réel. La fin normale du glissé conserve la prise. Changer de liaison ou modifier ses paramètres, même en revenant ensuite au même numéro, exige une nouvelle prise. Un premier échantillon isolé de l’autre côté du niveau ne doit pas suffire à le franchir.
4. Pour interrompre la simulation, choisis **Relâcher mes gestes**. Une désactivation, un déplacement ou un redimensionnement de cette fenêtre annule aussi le mouvement en attente et libère ses contrôles. Un GO déjà parti conserve son effet.
5. En cas de refus, de perte du reçu ou de relevés contradictoires, vérifie la conduite effective. Utilise **Actualiser la liste**, contrôle les nouvelles affectations puis réarme explicitement. En cas de perte de liaison, rouvre la vue depuis le pupitre rattaché. Le pupitre ne rejoue aucun geste.

Les [plans tactiles](layouts.md) et les exécuteurs relâchent une page, une case et un identifiant d’appui. Le [simulateur](telecommandes-ui.md) relâche l’adresse d’origine sur le canal moteur d’origine, même si la liaison a changé de numéro. Un relâchement de fader efface sa prise sans envoyer une valeur nulle. Une libération générale ou de la source concernée retire la prise locale. L’exclusion des maintiens vise les trois vues du même pupitre. Les contrôleurs physiques, les commandes directes et les autres pupitres conservent leurs règles.

## Vérifier la cible au moment du geste

La liste des [liaisons](remote.md) fournit un descripteur par numéro. Le simulateur exige le même descripteur, à l’identique, dans la réponse étiquetée de l’état. Le retour MIDI ou OSC sert uniquement à l’affichage. Exemple avec une liaison SOLO sur la première case.

```text
REMOTE STATE 1 71
OK REMOTE STATE #71 id=1 source=42 held=0 available=1 active=0 level=0 route=1@42@NOTE:1:60@EXEC:1:DOWN:SOLO page=3 target=2:7 revision=80
REMOTE TEST 72 80 1 3 2:7 42 MIDI 903C7F
OK REMOTE TEST #72 id=1 edge=DOWN
REMOTE UP 42 NOTE 1 60
```

Le geste transporte la révision lue, le numéro de liaison et, pour un exécuteur, la page et la cible attendues. Les liaisons directes utilisent deux tirets à la place de la page et de la cible. Le moteur revérifie ces données et l’adresse avant l’action. Une liaison suivante ou précédente reste relative à la lecture au moment de son exécution. La vue refuse de revenir automatiquement à l’ancien `REMOTE IN` si le moteur ne sait pas vérifier le geste.

Les numéros des lectures et des gestes distinguent les réponses tardives, y compris après réouverture. La vue limite les attentes à 64 reçus de simulation, avec deux secondes par reçu. Elle traite un dépassement comme une situation incertaine. Le délai du pupitre ne garantit pas que la commande n’a pas été exécutée. Un nouveau geste volontaire reste nécessaire.

## Reproduire sur un moteur privé

Avec le moteur optimisé incluant `REMOTE STATE id tag` et `REMOTE TEST` présent dans `target/release`, utiliser depuis la racine du projet

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp"
python3 -B tests/gestes_sessions.py -v
python3 -B tests/remotes_ui.py --pipes
python3 -B tests/gestes_ecrans.py -v
python3 -B tests/wing_guard_ui.py -v
```

Les tests retirent les fenêtres Tk et lancent les moteurs dans des dossiers temporaires. Deux gradateurs 16 bits produisent initialement 32 768 et 40 000, avec les 508 autres canaux à zéro. Un déplacement à 42 000 depuis les exécuteurs doit survivre au relâchement tardif d’un curseur principal préparé à 90 %. Une nouvelle affectation adressée directement au moteur entre la lecture et le geste doit laisser le compteur de départs vidéo simulés à zéro. Une activation volontaire de la nouvelle liaison GO le fait passer à un.

Le test substitue un canal d’attachement sur le même moteur, injecte une perte de liaison et vérifie aussi un second moteur indépendant. Il utilise les tubes locaux. Il ne valide pas une reconnexion par socket du système, un écran physique, un pilote MIDI ou MadMapper sur un poste de spectacle.
