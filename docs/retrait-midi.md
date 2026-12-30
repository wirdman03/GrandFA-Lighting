# Retirer une commande MIDI pendant la conduite

Une entrée peut avoir reçu un appui avant que le rendu ne le traite. Par exemple, la note 60 commandait la cue 1, associée au numéro vidéo 31. Pendant que le message attendait en file, la note a été réaffectée à la cue 2 et au numéro 32. L’ancien appui pouvait lancer le nouveau numéro. Le moteur écarte désormais cet appui et attend une descente puis un nouvel appui. Le même principe couvre les messages commencés avant la réaffectation et terminés après.

## En entrée

- Une nouvelle liaison `REMOTE BIND`, même réécrite à l’identique, exige des messages captés depuis sa déclaration. `REMOTE UNBIND` retire la cible. Les autres commandes directes gardent leur validité.
- `REMOTE UP` et `REMOTE RELEASE` invalident les messages en attente sur la touche ou la source concernée. `RELEASE` et `STOP ALL` invalident les messages sur toutes les liaisons MIDI. Le changement de page invalide les commandes d’exécuteurs. Affecter ou libérer une case invalide les ordres de ce numéro de case, même pour une autre page.
- Une annulation, un rétablissement ou un remplacement qui reprend la conduite écarte par prudence **tous** les gestes MIDI antérieurs à l’installation du nouvel état. Les numéros affichés peuvent être identiques et leurs effets différents. Une simple préparation du journal à côté du moteur ne touche pas aux liaisons actives.
- Un ancien message ne prend pas le contrôle d’un fader et ne lance aucune cue. Une touche haute reste mémorisée pour ne pas interpréter un doublon comme un nouvel appui. Une valeur basse peut toujours libérer l’appui. Le moteur mémorise aussi le cas où une note ou un CC est reçu sans liaison puis répété après une annulation. En cas de bouton maintenu, relâcher puis appuyer de nouveau. Une fermeture d’entrée efface cet état physique avant le premier geste de la nouvelle sélection.
- Une entrée retirée et ouverte à nouveau reçoit une nouvelle génération. Une ancienne commande de fermeture portant la génération précédente est refusée. La nouvelle ouverture explicite sur le même numéro logique reçoit les affectations du spectacle. Le moteur ne reconnecte pas de pilote automatiquement.

Le rejet d’un geste devenu caduc augmente `midi_refused`. L’appel moteur signale « message MIDI antérieur à la liaison active ». Les valeurs `held` de `REMOTE STATE` décrivent les appuis et ne constituent pas une preuve de départ. Le protocole de commande, les [messages directs du banc](remote.md) et le format de sauvegarde restent inchangés.

### Limite de capture

Le repère conservé est celui de la création locale du paquet, avant son passage dans la file de Lanterne. Un compteur atomique de processus permet de départager deux messages ayant la même date de pilote. Chaque liaison possède son propre seuil. Les nouvelles éditions d’un autre spectacle ne modifient pas un seuil déjà installé. La saturation du compteur interdit toute nouvelle autorisation ayant atteint cette limite.

Le décodeur retrouve le début d’une note ou d’un CC avec les deux derniers octets hors temps réel. En statut courant, la première donnée constitue le début du geste. F8 et les autres événements temps réel intercalés ne changent pas ce repère. Les fragments, les restes du quota d’un tour et les tampons longs WinMM conservent leur ancienneté. Le rendu utilise une table fixe de 112 repères et une mémoire des commandes sans affectation bornée à 512 octets de bits par entrée sur huit entrées. Les limites de temps et de débit des [ports MIDI](midi-hub.md) restent en vigueur. Aucun verrou de pilote ni attente de place supplémentaire.

Un message qui attend encore dans un appareil ou dans le système avant sa première capture locale reste indiscernable d’un geste neuf. Cette vérification porte sur les liaisons REMOTE MIDI. Elle ne fige pas le contenu des cues, les retours OSC, le tempo ni le timecode.

## En sortie

Le retrait d’une affectation d’entrée n’annule pas un lancement déjà effectué. Pour interrompre aussi un [plan de sortie MIDI](midi-cues-transport.md), retirer explicitement son autorisation avec `MCLIVE OFF requête sortie génération` ou tous les plans avec `MCLIVE OFF requête`. Les groupes en attente portent le bail de l’ouverture qui les a admis. Un ancien bail révoqué ne peut plus envoyer de geste, ni supprimer un bail ultérieur. L’expiration à 100 ms d’un groupe déjà révoqué ne met pas en panne son successeur. Une écriture déjà confiée au pilote peut se terminer. Après une tentative de note ON, l’extinction OFF associée reste tentée. Aucun renvoi automatique. L’envoi manuel et les transports de temps ont leurs propres règles de coupure.

## Reproduire sans périphérique

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked -j2 --bin lanterne -- midi_hub:: control::cue_outputs:: --test-threads=1
cargo test --offline --locked -j2 --lib -- midi_native::worker:: midi_native::callback:: midi_native::windows:: midi_native::tests:: --test-threads=1
cargo test --offline --locked -j2 --test midi_stream --test midi_native --test midi_remap --test midi_cues --test remote
```

Les [essais de retrait](../src/midi_hub/tests/withdrawal.rs) injectent des octets en mémoire à date fixe. Les essais de sortie emploient des pilotes simulés et contrôlent les octets, les erreurs et l’ordre d’annulation. Ces vérifications ne mesurent pas la latence d’une interface physique.
