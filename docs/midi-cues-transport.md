# M1 et M2 · Envoi des cues MIDI

Une cue peut déclencher un groupe court de messages sur une [sortie MIDI déjà ouverte](midi-hub.md). L’ouverture seule reste silencieuse. L’opérateur choisit les cues et confirme le plan d’envoi sur cette sortie. Les messages du spectacle peuvent être sauvegardés. L’autorisation d’émettre reste en mémoire et disparaît dès que le plan est retiré.

## Sélection d’une sortie

L’éditeur contrôle quatre informations avant d’autoriser le rendu.

1. La révision du spectacle et l’identité des cues correspondent au plan présenté.
2. Le numéro de sortie de 1 à 65 535, la génération et la clé exacte `IDHEX` du dernier `MIDI STATUS` désignent encore la sortie active. `Control::output_matches(port, generation, id_hex)` vérifie ces trois valeurs et l’état du port sans ouvrir de périphérique. Même si une génération est réutilisée après redémarrage, une clé différente entraîne le refus.
3. Aucune entrée active ne possède cette même clé. La vérification s’applique aussi quand on tente d’ouvrir une entrée sur une sortie déjà réservée. Un numéro logique identique dans les deux directions est admis avec des clés différentes.
4. La sortie reste libre pour un plan. `Control::lease(port, generation)` accorde un seul bail à la fois. Une sortie en défaut ou une ancienne génération échoue, sans sélection de remplacement.

Les noms affichés ne servent jamais à identifier les ports. Cette protection empêche les boucles directes entre deux sélections de clé identique. Des clés distinctes peuvent désigner des directions du même appareil ou un retour câblé dans un logiciel externe. Vérifier le routage externe avant l’armement. Voir les [limites d’identification des pilotes](midi-native.md).

## Groupes et ordre des messages

Le rendu appelle `lease.send(at, messages)` avec l’`Instant` du lancement et un tableau de 1 à 16 triplets. La fonction `lanterne::midi_native::valid_cue_group` sert à la fois au contrôle du spectacle et à l’envoi. Dans le tableau suivant, `n` est le canal de 0 à 15 sur le fil, de 1 à 16 dans l’éditeur.

| Geste | Triplets internes en hexadécimal | Bornes et transmission |
|---|---|---|
| Contrôleur | `Bn cc vv` | Contrôleur 0 à 119, valeur 0 à 127. Trois octets. |
| Changement de programme | `Cn pp 00` | Programme 0 à 127. Le dernier zéro est un remplissage interne. Seuls `Cn pp` sont transmis. |
| Impulsion de note | `9n kk vv` immédiatement suivi de `8n kk 00` | Même canal et même touche 0 à 127. Vélocité initiale 1 à 127. Deux messages de trois octets, sans délai de tenue. |

Un groupe contenant un seul octet invalide est refusé en entier. Une note seule, une extinction isolée, les modes de canal 120 à 127, les horloges et les messages système ne font pas partie de ces gestes. Le format des messages de canal suit le [tableau MIDI 1.0 de la MIDI Association](https://midi.org/summary-of-midi-1-0-messages). Le remplissage et la paire obligatoire sont des conventions internes à Lanterne.

L’admission de tout le groupe occupe une seule place dans la file bornée à 256 ordres par sortie. La file est partagée avec `MIDI SEND`. Le fil de sortie respecte l’ordre d’admission et ne mélange jamais deux groupes. La simultanéité entre sorties différentes dépend de leurs pilotes respectifs.

## Délais, annulation et pannes

`Lease` est clonable et utilisable entre fils. Les copies partagent un même droit. Il s’agit d’une référence faible vers la file. Un ancien bail ne maintient ni le pilote ni son fil en vie. Le rendu valide au plus 16 messages, les copie dans un tableau de taille fixe et tente une [admission immédiate](https://doc.rust-lang.org/std/sync/mpsc/struct.SyncSender.html#method.try_send). Il n’attend ni la place dans la file, ni une réponse du pilote, ni la garde des entrées. Le [fil du port natif](midi-native.md) effectue les écritures.

| Situation | Effet |
|---|---|
| Date future ou âge de 100 ms ou plus à l’appel | Refus immédiat du groupe. La sortie reste disponible pour un lancement récent. |
| Groupe encore en attente à 100 ms, même après un premier message | Les messages restants sont écartés et la sortie passe en défaut. |
| File pleine, rupture du port ou échec du pilote | Défaut terminal du port. La sélection doit être fermée et ouverte de nouveau avant une nouvelle autorisation. |
| `lease.revoke()` ou abandon de sa dernière copie | Annulation des groupes encore en attente de ce bail. La sortie reste ouverte. La révocation d’une ancienne copie ne peut pas annuler le bail suivant. |
| `MIDI OFF OUT`, `MIDI OFF` ou abandon du contrôleur | Invalidation des baux concernés et annulation des ordres restants. La coupure générale désactive les sorties avant d’attendre la fin d’un lot d’entrées déjà en cours. |

L’éditeur révoque les baux de cue dès qu’il a validé la commande `MCLIVE OFF requête [sortie génération]`, avant d’attendre le rendu. Un retrait ciblé compare le numéro **et** la génération. Une demande mal formée, un numéro absent ou une ancienne génération laissent les autres plans intacts. Le retrait sans cible, `RELEASE` et `STOP ALL` annulent tous les plans. Le retrait des plans garde les ports ouverts et ne coupe pas lui-même le tempo ou le timecode. En cas de perte du pupitre ou de `MIDI OFF`, les sorties sont désactivées avant l’attente des autres transports. Une absence de réponse ne rétablit jamais une autorisation retirée.

Depuis le pupitre, **Couper le plan choisi** utilise la variante [PLANS du protocole](contrats.md). La génération distingue deux ouvertures d’un port. Le numéro d’armement distingue deux autorisations sur une même ouverture, même si le spectacle et les octets n’ont pas changé. Il n’autorise aucun envoi à lui seul. L’éditeur compare le numéro lors du retrait atomique, puis le moteur contrôle le même triplet avant de retirer la ligne de conduite. Un arrêt ancien ne peut donc ni retirer le plan suivant ni invalider son prochain départ. Les compteurs d’envoi peuvent évoluer entre le choix et la coupure.

La lecture et la coupure historiques restent disponibles aux clients précédents. La forme historique ciblée coupe le plan courant de la génération, sans vérifier l’armement. Un nouveau pupitre exige les numéros pour cibler un plan et ne retente jamais une coupure ciblée sous forme générale. **Couper tous les plans** reste une commande distincte.

Le fil vérifie le bail avant chaque nouveau geste. Une annulation a priorité sur une expiration du même ordre, afin qu’un ancien plan en retard ne mette pas le suivant en défaut. Une écriture déjà confiée au pilote peut se terminer. Après toute tentative de note ON, le fil tente immédiatement son OFF, y compris après une erreur d’écriture incertaine, une révocation ou une expiration. Aucune nouvelle note ne passe entre les deux. Un débranchement physique ou un pilote qui ne rend jamais la main peut empêcher cette extinction. Un appareil peut aussi prolonger le son avec un [contrôleur de maintien](https://midi.org/midi-1-0-control-change-messages). Une coupure ne réinitialise aucun contrôleur externe.

À l’ouverture, le processus réserve la clé exacte de la sortie jusqu’au retour de la fermeture du pilote. Une ouverture de même clé, même sous un autre numéro, est refusée tant que le fil précédent peut encore transmettre un OFF. Le programme ne relance pas l’ouverture. Cette réservation reste locale au processus et ne couvre ni les alias de périphérique ni les messages déjà tamponnés par un pilote externe. Une fermeture bloquée conserve sa clé, dans la limite de 256 réservations simultanées, ouvertures et fermetures comprises. Les autres clés restent disponibles dans cette limite.

`Ok(())` indique l’admission locale. Dans `MIDI STATUS`, `packets` et `bytes` comptent séparément les messages et les octets acceptés par le pilote. `dropped` compte les messages écartés, y compris le reste d’un groupe interrompu. `errors` inclut les groupes mal formés et la première panne terminale. Ces compteurs ne prouvent pas la réception par MadMapper ou par un appareil. Une annulation ne peut pas défaire les messages déjà écrits.

## Vérification sans périphérique

La fabrique `Control::memory_output(port)` n’existe que dans les tests du binaire. Elle renvoie la génération et un récepteur d’octets pour la clé `mock-out-{port}`. Aucun inventaire ni appel système MIDI n’est nécessaire. La sortie en mémoire livre un seul vecteur par groupe, avec les octets utiles concaténés. Par exemple, les triplets `C0 02 00 B0 07 01` donnent `C0 02 B0 07 01`. Les tests du fil de sortie utilisent en plus un faux pilote qui reçoit chaque message séparément et peut bloquer, échouer ou reprendre à chaque étape.

```sh
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked --lib midi_native
cargo test --offline --locked --test midi_native
cargo test --offline --locked --bin lanterne -- midi_hub control::cue_outputs
cargo clippy --offline --locked --all-targets -- -D warnings
```

Les essais vérifient la limite exacte de 100 ms, les coupures avant et après chaque message, l’ordre en présence d’envois manuels, la saturation et les écritures partielles simulées. Ils couvrent aussi la réutilisation d’un numéro, les conflits de clé dans les deux sens, la perte de connexion et l’abandon d’un plan pendant le rendu. La qualification du comportement matériel et de la latence de chaque pilote reste distincte de ces vérifications en mémoire.
