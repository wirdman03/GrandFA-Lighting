# E7 · Réplique du journal en mémoire

L'éditeur reste l'unique autorité sur le spectacle. Dans le même processus, un second lecteur peut vérifier une copie complète des commandes d'édition. Cette copie n'a ni accès à un émetteur ni fonction de promotion. Le contrôle se fait sur demande sur le fil de commande. Un grand spectacle peut donc retarder la commande qui suit.

## Commandes

| Commande | Comportement |
|---|---|
| `REPLICA STATUS` | Compare la révision et le contenu de la copie au journal de l'éditeur. |
| `REPLICA SYNC` | Valide et remplace l'instantané si la liaison simulée est ouverte. |
| `REPLICA OFFLINE` | Simule une coupure, conserve l'instantané et refuse SYNC. |
| `REPLICA ONLINE` | Tente une resynchronisation complète, même après plusieurs éditions. Rouvre la liaison seulement après succès. |

Au départ, la liaison simulée est ouverte et aucune copie n'existe. La réponse indique `connected` pour la liaison, `primary` pour la révision de l'éditeur, `replica` pour la dernière révision acceptée et `lag` pour le nombre de révisions de retard. Un tiret indique une valeur indisponible. Le champ `synced` indique si les contenus et les révisions coïncident, même si la liaison est fermée. Le champ `cues_checked` donne le nombre de cues contrôlées à la dernière validation. Le champ `emitter` reste toujours à `false`.

## Contrôle de l'instantané

1. Refuser une révision antérieure ou un contenu différent sous le même numéro. Une annulation peut raccourcir le journal mais doit faire avancer son numéro.
2. Comparer les octets reçus au texte canonique de l'éditeur, puis vérifier la relecture et le réencodage à l'identique. Le contrôle repose sur la disponibilité locale du journal d'origine.
3. Rejouer indépendamment les éditions dans un moteur de référence. Comparer les 512 canaux de chaque univers à froid avec la session reconstruite. Pour les 16 premières cues par numéro de séquence puis de cue, y compris celles issues des macros, arrêter les lectures de contrôle, vider le programmeur, lancer la cue seule et comparer les sorties calculées à 0 ms, 500 ms et deux fois la durée maximale sur 32 bits en millisecondes. Ce dernier instant couvre le délai et le fondu maximum, les effets peuvent encore évoluer.
4. Remplacer la dernière copie seulement si toutes les vérifications réussissent. Les moteurs de contrôle sont détruits. Seul le texte accepté et ses métadonnées sont conservés. Aucun événement vidéo ou paquet DMX ne sort des moteurs de contrôle.

Les deux relectures partagent la même implémentation de calcul. Les comparaisons recherchent une divergence entre états et ne peuvent pas révéler une erreur métier commune aux deux lecteurs.

## Essai de partition

Dans une session de laboratoire, saisir les commandes suivantes.

```text
REPLICA SYNC
REPLICA OFFLINE
MASTER 1234
MASTER 40000
REPLICA STATUS
REPLICA ONLINE
REPLICA STATUS
```

Le premier état intermédiaire donne `lag=2 synced=false`, le dernier `lag=0 synced=true`. La synchronisation n'ajoute aucune édition au spectacle.

```sh
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked --bin lanterne replica::tests
```

## Limites

L'instantané disparaît à la fin du processus. Il ne remplace pas les sauvegardes. La lecture en cours, les positions de timecode, les échantillons vidéo, les impulsions et la pile de rétablissement ne sont pas transférés. Le transport entre machines, les conflits entre opérateurs, l'élection d'un maître et le basculement de sortie restent à construire et à éprouver séparément. Une vraie redondance exigera une autorité indépendante capable d'empêcher simultanément deux émetteurs après une partition.

## Copie passive dans un second processus

**Sauvegardes → Créer une copie de secours vérifiée** envoie REPLICA PUSH. Après le contrôle en mémoire, le moteur lance le même exécutable en mode passif. L’enfant lit sur son entrée un identifiant de format, la révision, la longueur et le journal v2 avec CRC. Il refuse toute donnée en trop, tronquée ou supérieure à 32 Mio. Il reconstruit le spectacle, écrit `standby.journal` avec rotation de `standby.journal.bak`, relit le fichier puis confirme la révision. Le parent compare le contenu complet à son journal. La réponse est attendue huit secondes. En cas d’expiration, le fichier peut déjà avoir été publié. Vérifier son contenu avant toute reprise.

Ce processus ne crée aucun témoin, port vidéo ou horloge de lecture. Il se termine après l’écriture. STANDBY recharge explicitement la copie avec les lectures arrêtées. La copie est indépendante de SAVE et AUTOSAVE, sur le même volume et sans transfert du fichier d’implantation 3D. La révision figure dans l’échange, pas dans le fichier v2. REPLICA STATUS concerne la réplique en mémoire uniquement. Cette étape ne protège pas d’une panne du volume et ne permet aucune bascule automatique.

`python3 -B tests/standby.py` vérifie la séparation des PID, l’absence d’écriture pendant la coupure simulée, la rotation, la poursuite de la lecture dans le parent, la reprise après arrêt forcé et la conservation d’un fichier endommagé.
