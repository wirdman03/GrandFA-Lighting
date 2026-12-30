# Projeter un GDTF dont le maître se trouve dans un autre bloc

La [lecture des liens GDTF](gdtf-liens.md) peut retrouver un maître unique sur une tête et plusieurs dépendants sur ses pixels. La projection prépare un patch distinct pour ce cas. Le refus de l’import ordinaire reste en vigueur. Examiner le fichier, le mode, les blocs et les adresses avant tout transfert explicite. La projection seule ne commande ni le moteur ni les appareils.

## Choisir les adresses

Le premier ID est l’ancre. Chaque bloc reçoit ensuite un ID dans l’ordre du mode. Les ID restent consécutifs, même si les adresses ne le sont pas. Indiquer une origine par départ du fichier, dans l’ordre B1, B2 et suivants. Une origine est le couple univers et adresse du **premier octet du départ**. Les offsets du fichier commencent à 1.

| Mode | Origines à indiquer |
| --- | --- |
| M2 | Une seule pour le commun et ses cellules. Le commun peut se trouver après les pixels sur la ligne. |
| M3 direct | Une par départ numéroté. Chaque profil conserve ses propres offsets. |
| M4 | Une par départ, partagée par les blocs qui y sont rattachés. |
| M5 | Comme M4, la tête commune occupe le premier bloc du premier départ. |

Exemple du banc M2 avec l’ancre 41 et l’origine 32768.504.

| ID | Bloc | Début du profil | Octets du lien |
| --- | --- | --- | --- |
| 41 | Base | 510 | 512 puis 510 pour le maître sur 16 bits |
| 42 | Gauche | 504 | 505 pour le vert |
| 43 | Droite | 507 | 508 pour le vert |

Un mode doit présenter au moins un lien **Entre blocs**. Un maître ambigu, une condition incomplète, un profil incohérent, une géométrie non vérifiée ou une collision font refuser la proposition. Les modes à seuls liens locaux restent du ressort des [paires](gdtf-conditions.md) et [ensembles](gdtf-ensemble.md) déjà pris en charge.

Les limites sont de 1 à 65 535 pour les ID, de 1 à 32 768 pour les univers et de 1 à 512 pour les octets. Le dernier octet de chaque intervalle doit encore tenir dans son univers. Les départs multiples sont limités à 32. Un appareil peut occuper jusqu’à 512 blocs et 512 canaux physiques au total. Les collisions internes sont contrôlées avant le transfert. Le patch complet doit aussi rester compatible avec les appareils déjà présents.

## Retrouver le même appareil

Conserver le fichier GDTF exact. Seule l’ancre porte le nom du mode et la référence `Lanterne-GDTF-<sha256>.gdtf`, calculée sur toute l’archive. Ce libellé ne contient aucun chemin et ne permet pas de retrouver le fichier. Renommer l’archive conserve l’association. Modifier ses octets, y compris en recompressant le même XML, change l’empreinte. Les douze premiers caractères affichés ne suffisent jamais à l’identifier.

Après un déplacement, relever à nouveau le patch complet. La vérification reconstruit les origines à partir des adresses actuelles et compare la signature de l’appareil, ses profils exacts, les rangs, les offsets, les noms et les matrices relatives de tous ses blocs. Un déplacement cohérent de l’appareil conserve l’association. Un seul octet fin inversé la fait refuser. La pose utilisateur dans la vue de scène reste indépendante de cette vérification.

## Contrat d’intégration

- `origins_count(book, mode)` vérifie le mode issu de la lecture courante et indique le nombre de couples à demander.
- `project(book, mode, anchor, origins)` prend un tuple de couples, par exemple `((32768, 504),)`. Il fournit les fiches à examiner et vérifie leur compatibilité avec le transfert de scène.
- `verify(book, mode, scene, anchor)` prend un `Snapshot` complet issu de la relecture et renvoie les fiches de référence aux adresses actuelles. Le résultat sert à identifier les cibles. Il ne reconstitue pas les poses personnalisées de la scène.

Les trois fonctions refusent une incohérence par `ValueError`. Elles travaillent sur la copie immuable produite par `read_file`. L’appelant doit préserver cette identité, contrôler la fraîcheur du fichier, du processus et de la révision avant une écriture, et abandonner les pages de patch de révisions différentes. Le lien de condition lui-même reste dans le GDTF. Aucune nouvelle entrée de catalogue ni aucune commande de niveaux ne sont créées. Un export générique ne garantit pas la conservation de l’association.

Le banc `python3 -B tests/gdtf_projection.py` emploie uniquement des archives synthétiques et le moteur local sur tubes.
