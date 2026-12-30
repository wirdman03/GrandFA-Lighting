# Lire les sorties du moteur depuis le pupitre

Le pupitre local peut demander les douze relevés suivants sur son canal de commande habituel. Chaque requête a son propre numéro. Présenter l’intervalle entre la première demande et la dernière réponse, car les états peuvent changer entre deux lectures. Une réponse absente, refusée ou provenant d’une session précédente laisse la ligne inconnue. Une réponse positive ne vaut jamais autorisation d’émission.

| Requête | Information à lire |
| --- | --- |
| `OUTPUT STATUS N` | Miroirs Art-Net local et sACN local, priorité ou OFF, compteurs |
| `USB STATUS N` | Mode, armement, univers, défaut et compteurs du port série |
| `NET STATUS N` | Configuration, sens, génération et état des routes réseau |
| `NET SACNSEND N` | Émissions sACN des routes, révision et délai de reprise |
| `NET DISCOVERY N` | État des annonces sACN du poste et dernière liste envoyée |
| `LTC STATUS N` | Écoute audio, timecode admis, canal et compteurs |
| `SOCKET STATUS N` | État des canaux de télémétrie et retours, dont OSC |
| `BRIDGE STATUS N` | Adresse OSC, génération, armement, liens, correspondances et compteurs |
| `MIDI STATUS N` | Entrées et sorties MIDI ouvertes, maître, générations et état |
| `MCLIVE STATUS N` | Liaisons MIDI armées pour les cues et révision |
| `MCLOCK STATUS N` | Sortie d’horloge, bail, génération et mesures |
| `MTCOUT STATUS N` | Référence, transport, bail, génération, défaut et éventuel retrait en attente |

Les deux premières formes complètent le protocole. Pour celles-ci, `N` est un entier décimal positif sur 64 bits sans signe ni zéro initial. L’éditeur répond `OK OUTPUT STATUS #N …` ou `OK USB STATUS #N …` avec les mêmes champs que pour `OUTPUT` et `USB STATUS`. Ces anciennes commandes et `USB` gardent leur réponse sans numéro. Une erreur de numéro donne `ERR … STATUS #0 identifiant incorrect` et un suffixe après un numéro valide donne `ERR … STATUS #N argument inattendu`. Seule la lecture historique sans argument variable est transmise au rendu. Les dix autres requêtes conservent leur contrat existant. Corréler le numéro avec la commande et la session, y compris en cas de retard ou de reconnexion.

Le [panneau USB DMX](usb-pupitre.md) propose aussi la simulation en mémoire. Le tableau indique alors **Simulation** et distingue la liaison désarmée d’un port absent. Une action qui change la liaison depuis ce panneau invalide le relevé en cours.

## Ce que les lectures garantissent

Aucune découverte, ouverture de périphérique, interrogation du destinataire, impulsion de test, édition ou prolongation de bail. Les lectures accèdent à l’état du moteur. Les sorties déjà lancées poursuivent leur activité normale. Un lien armé ne prouve ni réception ni présence de MadMapper. Le simulateur interne MM et les miroirs locaux sont distincts de la passerelle OSC et des routes réseau. Comparer les révisions de NET et les générations MIDI avant de rapprocher plusieurs lignes.

Les protections normales restent actives. Un défaut de pilote ou de file peut entraîner le retrait du port et sa mise au repos. MTCOUT vérifie la source et peut constater sa perte. La lecture traite les observations déjà disponibles sans fournir de nouvelle référence ni réveiller le minuteur MTC. Si ce dernier n’a pas encore traité une échéance, le dernier état observé peut encore être RUNNING. Un champ de bail ou de retrait en attente ne suffit donc jamais pour conclure que le port peut émettre.

Les lectures passent par le même éditeur sur l’entrée standard et dans une session locale partagée. Aucun changement des droits des invités. L’éditeur peut attendre la réponse du rendu. Borner l’attente côté pupitre, sans en déduire l’arrêt des sorties.

## Rejouer sans matériel

Depuis une copie de travail dotée d’un répertoire temporaire privé, exécuter les commandes suivantes.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo build --offline --locked -j1 --bin lanterne
python3 -I -B -S -W error tests/ports_read.py --engine target/debug/lanterne
cargo test --offline --locked -j1 --bin lanterne -- ports_read serial:: sacn:: midi_hub:: control::cue_outputs:: bridge:: --test-threads=1
cargo clippy --offline --locked -j1 --bin lanterne --tests -- -D warnings
```

Sur macOS, le processus sans patch rend 48 réponses numérotées sur quatre séries, avec 78 réponses contrôlées au total. La passerelle est armée vers un récepteur UDP privé sur 127.0.0.1 qui ne reçoit aucun paquet. Les routes NET et SOCKET restent configurées sans armement. L’historique reste vide. Le banc Rust obtient 136 réussites et deux essais temps réel ignorés par défaut. Les trois nouveaux essais contrôlent les points suivants.

- Le lecteur de session Unix sur paire de sockets locale transmet uniquement les lectures attendues à un rendu simulé et rejette un suffixe OFF.
- Trente-deux paires de lectures MIDI et MCLIVE laissent le port mémoire silencieux et préservent l’envoi exact au GO suivant.
- De 0 à 250 ms inclus, 251 paires de lectures MIDI et MTCOUT sans renouvellement de référence laissent passer les 25 quarts attendus à 25 images par seconde sur minuteur simulé. À 250 ms le minuteur révoque le bail avant le quart suivant. Les lectures suivantes confirment LOST et REFERENCE.

Aucun pilote réel, destinataire vidéo, banc Windows natif, réseau externe ou mesure de latence en exploitation dans cette vérification.
