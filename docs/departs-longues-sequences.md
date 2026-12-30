# Calcul des départs dans une longue séquence

Dans une séquence en tracking, chaque canal garde sa dernière valeur écrite
tant qu’une nouvelle cue ne la remplace pas. Le moteur peut donc repartir
des cibles **symboliques** de la lecture en cours puis appliquer les écritures
des cues suivantes, dans leur ordre habituel. Un saut en avant parcourt aussi
les cues intermédiaires. Rejouer la même cue réutilise ses cibles.

Les temps, les valeurs de départ d’un fondu, les priorités, les faders,
les inhibitions et le mélange des autres lectures sont calculés à nouveau.
Un preset ou une phase reste une référence. Une valeur échantillonnée à
l’instant précédent ne remplace jamais cette référence.

Une écriture sur le groupe ou la table des cues retire le droit de reprendre
le calcul. Le moteur utilise la même protection lors d’un retour en arrière,
du premier GO, d’un remplacement du spectacle, d’un changement d’activation
du relatif et du passage par une lecture sans tracking. Le suivi des écritures
dans la feuille et les opérations d’édition continuent à lire l’historique
complet. Ces repères de calcul sont locaux à la mémoire du moteur. Aucun
champ supplémentaire dans les fichiers ou les messages.

## Vérifier sans horloge externe

```sh
cargo test --locked --offline --lib engine::tracking::resume
cargo test --locked --offline --release --lib engine::tracking::resume::measure_full_and_incremental_history -- --ignored --nocapture
```

Le premier groupe confronte deux moteurs, dont un obligé de relire la
séquence depuis le début. Il vérifie notamment 180 changements de cue
sur deux univers. Chaque changement est contrôlé à quatre instants, avec
comparaison des trames et de l’origine de trois paramètres.

La mesure en version optimisée enchaîne 3 601 cues avec un niveau DIM16,
un départ vidéo et un timecode simulé par cue. Elle compare **1 843 712
octets** pour les deux méthodes et contrôle les 3 601 numéros vidéo et
les 3 601 numéros de cue. Chaque série de 512 octets doit aussi contenir
exactement le niveau attendu, suivi de 510 zéros.

| Calcul du départ et de la trame en mémoire | Médiane | 95e centile | Maximum |
|---|---:|---:|---:|
| Historique complet | 49,125 | 57,541 | 72,250 |
| Reprise des cibles | 0,666 | 0,792 | 0,958 |

Le coût dépend du nombre de cibles, des effets et des éditions. Ces mesures
ne couvrent ni l’attente du système, ni l’émission, ni le rendu optique.
Le [banc audiovisuel](banc-av-local.md) les complète séparément.
