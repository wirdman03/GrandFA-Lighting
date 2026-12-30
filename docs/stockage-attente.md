# E6 · Interruption avant publication et retour du pupitre

Une sauvegarde en conduite fige une révision. Tant que le reçu indique
`WRITING`, ne pas conclure à partir de la seule présence de nouveaux octets.
Après une perte de liaison, [vérifier le dernier reçu](recus-apres-coupure.md)
et comparer la révision enregistrée au travail courant. Une annulation et un
rétablissement changent la révision, même si les niveaux reviennent à l’état
initial.

## Intervention pendant le contrôle du fichier temporaire

Le [banc de stockage](../src/storage/tests.rs) arrête le rédacteur juste à
la sortie de la relecture de son image privée. Un second rédacteur Lanterne
est refusé par le verrou. Le banc simule alors une intervention externe qui
ignore ce verrou et modifie sur place le journal existant. Le journal reste
valide et de même longueur.

Le rédacteur contrôle désormais le temporaire avant de relire les fichiers
associés et les octets de la destination à remplacer. Juste avant le renommage,
il vérifie encore le dossier verrouillé, l’identité du temporaire et sa
longueur et sa date de modification. Sur Unix il compare aussi la date de
changement de statut. Cette séquence conserve une passe complète par fichier
à cette étape. Le banc injecte également une modification de taille inchangée
du temporaire, avec un horodatage distinct, après la lecture de ses octets.
Un test reproduisait la publication d’un en-tête altéré avant cet ultime
contrôle. Le principal et le précédent doivent maintenant conserver leurs
octets intacts. Le banc d’interruptions compte huit instants, y compris cette
fin de relecture, pour chacun des cinq rôles.
Le [protocole de publication](stockage-incidents.md) garde sa rotation, sa
synchronisation et ses contrôles après publication.

Le test exige le refus et la conservation des octets intervenus pour le
principal, le précédent et la restauration. Il vérifie aussi qu’un changement
du précédent pendant cette attente empêche de remplacer le dernier principal
intact. Un temporaire dont le nom a été réattribué est conservé.

## Deux interruptions du pupitre sur le même moteur

Le [banc de conduite](../src/control/live_save_stall.rs) place deux barrières
autour d’une écriture réelle en répertoire privé. Il écarte le reçu initial,
déclenche deux fois la procédure de déconnexion de l’éditeur et vérifie
l’identité du moteur et le ticket par les commandes locales. Le fil de
traitement de la scène calcule les 512 octets après chaque commande reçue.
Les deux derniers canaux portent le gradateur 16 bits. Un seul GO et une seule
lecture active doivent subsister.

| Point observé | Révision figée | Révision courante | Niveau | État |
| --- | ---: | ---: | ---: | --- |
| Première déconnexion, avant écriture | 5 | 5 | 40 000 | WRITING |
| Fader à 32 768 puis UNDO | 5 | 7 | 20 000 puis 40 000 | WRITING |
| Deuxième déconnexion, après publication | 5 | 7 | 40 000 | WRITING |
| REDO puis retour du rédacteur | 5 | 8 | 20 000 | SAVED, travail courant à sauvegarder |

Le ticket du premier START est refusé pendant puis après la suspension.
Le journal principal contient la seule révision 5, le précédent garde
exactement le journal initial. Le travail courant contient une seule action
de fader.

## Manque de place en conduite

Quand **Enregistrer en conduite** échoue, contrôler la dernière révision confirmée et l’espace du volume avant de réessayer. Le spectacle courant peut comporter des modifications encore absentes du fichier. Un nouveau départ de sauvegarde nécessite une nouvelle demande. Pour vérifier une version sans remplacer le travail en mémoire, consulter les [copies disponibles](choix-reprise.md).

Le banc de manque de place utilise uniquement une petite zone de mémoire réservée dans un invité Linux. Il simule le cas où le fichier principal ne peut pas être terminé, puis le cas où l’écriture du secours échoue à son tour. Il vérifie les deux fichiers, l’annulation, le rétablissement, les 512 canaux et la nouvelle demande de sauvegarde après libération de la place. Le démarrage suivant relit séparément le fichier principal et le secours.

## Rejouer dans une extraction privée

~~~sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0
cargo fmt --check
cargo test --offline --locked -j1 --lib storage::
cargo test --offline --locked -j1 --bin lanterne live_save
cargo test --offline --locked -j1 --test storage --test conduite --test history --test macro_history
cargo clippy --offline --locked -j1 --lib --bin lanterne --tests -- -D warnings
python3 -B tests/storage_incidents.py
~~~

Les barrières et l’observation des trames existent uniquement dans les
exécutables de test. Aucune suspension du support réel, reconnexion de
socket, mesure de cadence ni coupure électrique. La validation de la scène
porte sur des réponses et des trames à des instants imposés par les commandes.
Le verrou ne contraint pas les logiciels externes. Une intervention après
le dernier contrôle d’un fichier reste possible, notamment sur le contenu
d’un temporaire de même longueur si les dates restent indistinguables. Le contrôle intégral après publication
peut alors signaler une confirmation incertaine. Conserver le dossier privé
et examiner les deux journaux avant toute nouvelle écriture.
