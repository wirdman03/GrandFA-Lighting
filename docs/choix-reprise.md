# Choisir une sauvegarde avant de charger

Dans **Sauvegardes → Comparer les sauvegardes…**, Lanterne affiche six emplacements du dossier du spectacle. **Aucune ligne n’est présélectionnée.** La consultation et la vérification laissent les fichiers, la conduite, la frise et les niveaux en cours inchangés. Le rendu poursuit son propre déroulement pendant la lecture des copies.

## Décider en trois temps

1. **Comparer.** Relève le nombre d’éditions, d’appareils et de cues du travail en mémoire. Choisis une ligne pour voir le nom réel du fichier, sa taille et le premier écart connu. **Actualiser** relit les six emplacements.
2. **Vérifier cette copie.** Le moteur relit et reconstitue entièrement le fichier sélectionné. La fenêtre exige que le bilan soit toujours celui présenté. Une copie vide reçoit une mention explicite. Une ancienne v1 reste lisible, avec la mention « sans CRC ».
3. **Charger en mémoire…** Relis le fichier et ses compteurs avant de confirmer. **Non** est proposé par défaut. Le moteur exige la même révision du travail, le même réglage de sauvegarde automatique et les octets exacts vérifiés à l’étape 2. Un changement d’enveloppe entre v1 et v2 fait aussi refuser le chargement.

Le moteur crée d’abord un [point de retour](historique-ui.md) pour le travail actuel. Si cette sauvegarde échoue, il ne remplace pas le spectacle. Une reprise réussie ferme les lectures et les passerelles, abandonne les rétablissements et remplace le travail en mémoire en une seule révision. **Le rendu peut changer immédiatement**, notamment si le fichier contient des valeurs du programmeur. Aucune séquence n’est relancée automatiquement. La frise repart à l’arrêt.

Les six fichiers restent intacts. **La sauvegarde automatique est suspendue après le chargement.** Pour la réactiver, utilise le menu Sauvegardes après contrôle. Si tu choisis ensuite `SAVE`, les règles de [rotation et de protection du disque](stockage.md) s’appliquent. Cette fenêtre ne répare aucun fichier. Les commandes historiques `LOAD`, `RECOVER`, `RESTORE`, `RESUME` et `STANDBY` gardent leurs propres effets.

Pour revenir au travail précédent, note le nom **Retour …** affiché après chargement. Ouvre **Historique… → Points de retour**, sélectionne ce nom et vérifie-le avant restauration. La capacité du dossier est de 1 024 points. Le point conserve les éditions, sans les autorisations de sortie ou les lectures en cours.

## Interpréter la comparaison

La comparaison porte sur les commandes persistantes validées, dans l’ordre du journal courant. Elle ignore le format du fichier, la date, la pile des opérations à rétablir et les états de lecture. Un lot `BATCH` compte pour une seule édition dans le tableau. Les appareils sont ceux du patch obtenu après reconstruction. Le nombre de cues est cumulé sur toutes les séquences.

| Indication | Interprétation |
|---|---|
| Identique | Les deux journaux contiennent les mêmes éditions. |
| Prolonge | La copie commence par toutes les éditions en mémoire et en contient d’autres. |
| Plus court | La copie correspond exactement au début du journal en mémoire. |
| Diverge | Les deux journaux ont des éditions différentes après le début commun. Le détail indique la première différence, à partir de 1. |

Une copie plus longue peut contenir des actions devenues indésirables. Deux journaux différents peuvent aboutir aux mêmes niveaux. Le contrôle CRC de la v2 aide à détecter une altération accidentelle. Il ne fournit aucune preuve d’origine. La présence d’un CRC correct ne dispense jamais de la reconstruction.

## Refus et incidents

- Une copie absente, liée, inaccessible, trop grande, tronquée, incompatible, non UTF-8 ou invalide reste indisponible. Un fichier sans contenu, un journal de commandes volatiles et une erreur de lecture ne sont jamais assimilés à un spectacle vide.
- La vérification est valable au plus 120 secondes. Une autre vérification, y compris dans l’historique, un changement de sélection, une nouvelle édition, `RELEASE`, `STOP ALL`, la fermeture ou la perte de la liaison imposent de vérifier de nouveau. Masquer la fenêtre ou répondre **Non** retire également son autorisation.
- Après 30 secondes sans réponse, la fenêtre abandonne la demande et ne renvoie pas l’ordre. Une coupure après confirmation peut laisser le résultat incertain. Relis le travail et les points avant toute nouvelle décision. Un retour déjà créé reste disponible même si le moteur s’interrompt avant de confirmer l’échange.
- La lecture des fichiers est séquentielle. D’autres programmes peuvent les remplacer entre deux consultations. Le moteur compare de nouveau le fichier choisi à tous les octets gardés lors de la vérification et reconstruit cette version précise. Une modification externe ultérieure n’altère pas le candidat en mémoire.

### Reconnaître un point de retour après une interruption

Le bandeau différencie le dernier point déjà prouvé et la nouvelle reprise dont l’issue est inconnue. Après une expiration, un reçu valide arrivé en retard sur la même liaison peut préciser le nom du point de retour. Le pupitre ne recharge rien. Utilise **Actualiser** pour relire le travail en mémoire puis consulte l’historique avant toute nouvelle décision. Le reçu répété d’une reprise antérieure ne remplace pas le nom actuel.

Si la liaison s’interrompt, le dernier nom connu reste attribué à la liaison précédente jusqu’au rattachement. Un ticket ne survit ni à une révision plus récente observée par le pupitre, ni à une interruption de la boîte de confirmation. Les délais de 30 et 120 secondes excluent leur borne finale.

Les essais de réponses retardées et le parcours sur deux reprises vérifient le refus d’un fichier remplacé sans changement de taille, la récupération du niveau de la première reprise par le second point, l’absence de renvoi et les six fichiers d’origine.

## Protocole local

Les seules clés sont les suivantes.

| Clé | Fichier |
|---|---|
| `SHOW` | `show.journal` |
| `SHOW_BAK` | `show.journal.bak` |
| `AUTO` | `autosave.journal` |
| `AUTO_BAK` | `autosave.journal.bak` |
| `STANDBY` | `standby.journal` |
| `STANDBY_BAK` | `standby.journal.bak` |

`RECOVERY SCAN tag` renvoie `OK RECOVERY #tag SCAN revision=N autosave=on|off entries=N fixtures=N cues=N` suivi de six lignes compactes dans cet ordre, séparées par un espace. `RECOVERY CHECK révision clé tag` renvoie le même en-tête avec `CHECK`, suivi de `ticket=N` et d’une seule ligne. Le serveur conserve un seul contenu vérifié, partagé avec la confirmation des points nommés. Le numéro de demande, la révision et le ticket sont des entiers décimaux non signés sur 64 bits. Les requêtes sont limitées à 128 octets ASCII et ne prennent aucun chemin libre.

```text
clé@état@version@crc@octets@éditions@appareils@cues@relation@commun
SHOW@OK@2@PASS@88@5@1@1@SHORTER@5
SHOW_BAK@MISSING@-@-@-@-@-@-@-@-
```

`commun` compte les éditions identiques au début des deux journaux. Les relations sont `SAME`, `LONGER`, `SHORTER` et `DIVERGED`. `-` indique une valeur indisponible. Les états sont `OK`, `MISSING`, `UNREADABLE`, `LIMIT`, `UTF8`, `UNSUPPORTED`, `CHECKSUM` et `INVALID`. Le contrôle CRC vaut `NONE` en v1, `PASS` ou `BAD` en v2, et `-` si le moteur ne l’a pas effectué.

Après décision explicite, `RECOVERY APPLY révision clé ticket tag` renvoie `OK LOAD RECOVERY #tag source=clé back=HEX autosave=off revision=N`. Le nom du retour est encodé en UTF-8 hexadécimal. La fenêtre effectue une nouvelle consultation de contrôle après cette réponse. Un refus prend la forme `ERR RECOVERY #tag raison`, avec `#0` si la demande ne peut être identifiée. Le terminal ne doit jamais rejouer une commande de chargement sur simple expiration.

Les fichiers suivent les [protections du stockage](stockage-incidents.md), dont le maximum local de 128 Mio, les refus de liens et le contrôle des noms. Le diagnostic limite chaque reconstitution à 100 000 opérations, actions internes des lots comprises. Une ligne ordinaire est limitée à 65 536 octets. Un import `PATCHSET` peut atteindre 16 Mio avec 1 024 entrées de 65 536 octets au maximum chacune. Le travail actuel est également vérifié avant comparaison. Ces limites de relecture protègent le diagnostic, sans modifier le format des journaux ni les commandes historiques. La mémoire de l’instance reconstituée dépend du contenu du spectacle.

## Banc sans périphériques

Depuis le dépôt, les essais utilisent des données synthétiques dans `.tmp` et les commandes locales du moteur. Le banc du protocole couvre les six emplacements, la frise en lecture et en pause, une copie remplacée conservant taille et compteurs, les confirmations croisées, les points de retour et le dossier à capacité maximale. Le banc du pupitre emploie des doubles pour les sélections, confirmations, déconnexions et résultats ambigus.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --locked --offline --bin lanterne control::recovery::
cargo build --locked --offline --release
python3 -I -B -S tests/recovery_protocol.py
python3 -I -B -S tests/recovery_ui.py
```

Le banc distingue les deux types de liens avant tout essai sur le moteur. Il contrôle que la cible existe et que chaque lien créé désigne exactement cette cible. Un volume qui refuse explicitement un type de lien donne un cas ignoré et motivé. Un succès annoncé sans lien vérifiable reste un échec. Les autres scénarios se poursuivent, y compris le dossier saturé et la restauration.
