# E2, E3 et M5 · Gestion des ports MIDI dans le processus

Le module `midi_hub` relie les [ports natifs](midi-native.md) aux [décodeurs MIDI 1.0](midi-stream.md). L’éditeur gère la sélection des ports, le rendu consomme les ordres. Aucune ouverture, découverte ni émission au démarrage. Ces sélections sont volatiles. Les affectations du spectacle relèvent des [commandes REMOTE](remote.md).

## Commandes de l’éditeur

Chaque commande occupe une ligne ASCII imprimable de 1 024 octets au plus. L’éditeur normalise les mots en majuscules. Les clés et noms sont transmis en hexadécimal pour conserver la casse originale et les caractères Unicode. Le numéro `n`, de 1 à 65 535, reprend la source utilisée par les liaisons REMOTE. L’application accepte huit entrées et huit sorties simultanées. Un numéro et une clé physique sont uniques dans chaque direction.

| Commande | Réponse et effet |
|---|---|
| `MIDI LIST tag` | Demande explicite d’un inventaire système. Renvoie la première page de huit lignes au plus. |
| `MIDI LIST tag start` | À partir de l’index `start` sur la même copie. Le départ zéro relance la découverte. |
| `MIDI STATUS tag` | État des sélections et des compteurs, sans nouvelle découverte. |
| `MIDI INPUT n id_hex mode` | `OK MIDI INPUT n mode=MODE generation=G` si l’ouverture réussit. |
| `MIDI OUTPUT n id_hex` | `OK MIDI OUTPUT n generation=G`. L’ouverture seule n’allume aucun témoin. |
| `MIDI SEND n hex` | `OK MIDI SEND n bytes=N` confirme l’admission en file d’un ordre explicite. |
| `MIDI OFF IN n [generation]` | `OK MIDI OFF IN n` ferme une entrée. Une génération indiquée doit correspondre exactement. |
| `MIDI OFF OUT n [generation]` | `OK MIDI OFF OUT n` ferme une sortie avec la même vérification facultative. |
| `MIDI OFF` | `OK MIDI OFF` désactive les deux directions et oublie la copie de l’inventaire. |

`tag` est un entier décimal non signé sur 64 bits envoyé sans dièse. Le retour ajoute le dièse. Chaque ouverture réussie reçoit une génération positive croissante, partagée entre les deux directions et conservée après `OFF` durant la vie du gestionnaire. Pour fermer un port depuis une vue, passer la génération du relevé affiché. Si cette sélection a changé, l’ancienne fermeture est rejetée. Ne pas remplacer le port en place. Fermer la sélection précédente puis ouvrir la nouvelle.

Les modes d’entrée sont `REMOTE`, `MTC`, `CLOCK`, `REMOTE+MTC` et `REMOTE+CLOCK`. Un seul port MIDI peut piloter le temps, y compris dans les modes combinés. L’éditeur consulte `Control::master()` pour coordonner les autres sources de temps. Une horloge arrêtée ou en perte reste réservée au même port. Une panne terminale libère cette réservation et laisse la ligne fautive visible jusqu’à fermeture.

Les seules émissions autorisées par `SEND` sont les notes complètes `8n` et `9n`, les contrôleurs `Bn` de 0 à 119 avec leurs deux données de 0 à 127, et l’impulsion isolée `F8`. Le gestionnaire ne fait jamais suivre automatiquement une entrée à une sortie. Le câblage externe doit lui aussi éviter les boucles.

## Format des réponses

Les lignes ci-dessous décrivent un banc fictif comportant une entrée nommée « A » et une sortie nommée « B ». Les clés d’exemple servent uniquement à expliquer le format.

```text
OK MIDI LIST #42 start=0 next=- total=2 ports=IN@61@41,OUT@62@42
OK MIDI STATUS #43 master=- inputs=- outputs=-
OK MIDI INPUT 7 mode=REMOTE+CLOCK generation=1
OK MIDI OUTPUT 7 generation=2
OK MIDI STATUS #44 master=CLOCK@7 inputs=7@61@REMOTE+CLOCK@1@ON@-@0@0@0@0@0@0@0@0@STOPPED@0@0@-@0@- outputs=7@62@2@ON@0@0@0@0@-
OK MIDI OFF IN 7
ERR MIDI OFF génération MIDI périmée
```

Un tiret indique une valeur absente ou une liste vide. La virgule sépare les lignes d’un champ, `@` sépare leurs colonnes. `LIST` conserve au plus 256 ports. La colonne `DIR` vaut `IN`, `OUT` ou `IO`. La clé est un identifiant opaque de 1 à 256 caractères ASCII alphanumériques ou tirets. Le nom est un libellé Unicode. Les deux sont encodés en UTF‑8 puis en hexadécimal majuscule. Les noms peuvent se répéter. `next` donne le départ de la page suivante ou `-` à la fin. Une nouvelle première page remplace la copie précédente. Le pilote revérifie la clé à l’ouverture, même si la ligne provient d’une page déjà lue.

```text
ports=DIR@IDHEX@NAMEHEX
inputs=n@IDHEX@MODE@generation@STATE@age_ms@sense@packets@bytes@dropped@errors@invalid@ignored@overflow@clock@ticks@position_ms@bpm_milli@resets@fault_hex
outputs=n@IDHEX@generation@STATE@packets@bytes@dropped@errors@fault_hex
```

`STATUS` trie les lignes de chaque direction par numéro croissant. `master` vaut `-`, `MTC@n` ou `CLOCK@n`. `STATE` vaut `ON` ou `FAULT`. Dans ce dernier cas `fault_hex` contient la raison en UTF‑8 hexadécimal. Après une erreur terminale, la nouvelle ouverture nécessite un `OFF` de la ligne en défaut.

| Champ | Interprétation |
|---|---|
| `age_ms` et `sense` | Âge du dernier paquet traité en millisecondes ou `-`. `1` signifie que la surveillance Active Sensing est armée, `0` qu’elle est inactive. |
| `packets`, `bytes`, `dropped` et `errors` | Compteurs du port sur 64 bits. `errors` comprend également une panne terminale constatée par le gestionnaire. |
| `invalid`, `ignored` et `overflow` | Messages incorrects ou impulsions rejetées, messages écartés par le décodeur, dépassements de sa taille SysEx. |
| `clock` | `STOPPED`, `WAIT`, `LOCKED` ou `LOST` pour CLOCK. `-` dans les autres modes. |
| `ticks` et `position_ms` | Impulsions acceptées et position sur la grille nominale à 120 BPM. Zéro hors mode CLOCK. |
| `bpm_milli` | Estimation du tempo en millièmes de BPM, disponible seulement en état `LOCKED`. |
| `resets` | Réinitialisations de la source après `FF`, expiration d’Active Sensing ou panne terminale. |

Les erreurs analysables commencent par `ERR MIDI <verbe>`. Pour `LIST` et `STATUS`, le numéro `#tag` suit le verbe lorsqu’il a pu être lu. Une ligne invalide avant analyse peut donner seulement `ERR MIDI` suivi du motif.

## Rendu et transitions

`start()` livre un `Control` pour l’éditeur et un `Listener` pour le rendu. L’éditeur appelle `Control::off()` lorsque la session doit être désarmée. L’abandon du contrôleur a le même effet. Les [pilotes natifs](midi-native.md) possèdent déjà leurs fils d’entrée et de sortie. Les appels système d’inventaire, d’ouverture et de fermeture restent hors de la section partagée.

Le rendu traite intégralement `for signal in listener.poll(now)` à chaque passage, avec un `Instant` monotone. La garde de l’itérateur empêche `OFF` de confirmer une coupure au milieu de la livraison d’une ancienne génération. Pendant cette boucle, appliquer les signaux immédiatement sans appeler le contrôleur, attendre une réponse externe ou transférer les signaux vers une autre file. Si l’éditeur est en train d’échanger des ports, le rendu reprend au passage suivant sans attendre. Les libérations de l’ancienne génération précèdent tous les ordres de la nouvelle.

Chaque entrée peut consommer au plus 16 nouveaux paquets et 256 octets par passage. Elle s’interrompt après huit signaux ordinaires, en conservant le fragment restant. Les libérations et transitions simultanées disposent de places supplémentaires. La capacité préallouée du lot est de 112 signaux. Une entrée saturée ou porteuse de données vieilles de 250 ms ou davantage est désactivée. Les autres sources restent opérationnelles. Une régression de la date de rendu désactive les entrées actives.

| Signal | Traitement |
|---|---|
| `Remote(source, [u8; 3])` | Message de note ou de contrôleur pour la télécommande correspondante. |
| `Mtc(source, octets)` | Quart d’image de deux octets ou localisation complète de dix octets, à fournir au [lecteur MTC](time_inputs.md). |
| `Clock(source, état, changement)` | `Start`, `Continue`, `Tick`, `Seek`, `Stop` ou `Lost`. Le champ `position_ms` de l’état suit les impulsions reçues. |
| `Release(source)` | Libérer les commandes momentanées de cette source lorsque le mode comprend `REMOTE`. |
| `ResetTime` | Oublier l’assemblage et retirer la référence de temps du maître concerné. |

L’horloge perd son verrouillage à 250 ms sans impulsion acceptée après l’armement ou la dernière impulsion. `Lost` fige la position. Une nouvelle commande `Start` ou `Continue` est nécessaire. Les échéances sont calculées à partir des dates de réception, pour conserver le tempo lorsque plusieurs paquets sont lus en même temps.

Le message optionnel `FE` arme la surveillance de présence. Après cet armement, chaque paquet décodé rafraîchit la date du dernier trafic. Lanterne applique un seuil de 300 ms sans donnée. Il libère les commandes momentanées, efface les fragments, réinitialise le maître éventuel et revient au fonctionnement sans surveillance jusqu’au prochain `FE`. Une entrée silencieuse qui n’a jamais envoyé `FE` reste valide. Le message `FF` réinitialise immédiatement cette source. Ces comportements suivent le [tableau MIDI 1.0 de la MIDI Association](https://midi.org/summary-of-midi-1-0-messages) et le [diagramme de surveillance de l’AMEI](https://amei.or.jp/midistandardcommittee/MIDI1.0.pdf#page=68).

## Intégration au rendu

Depuis le pupitre, ouvrir **Ports MIDI**. Seule la commande STATUS est lancée à l’ouverture. Voir le [guide des ports](ports-midi-ui.md). L’inventaire système nécessite un geste distinct. Les noms des périphériques et leurs identifiants sont exclus du journal d’affichage. Les liaisons physiques ne sont enregistrées ni dans le spectacle ni dans l’espace de travail.

Le rendu consomme un lot borné avant l’avancement de la ligne de temps. Le moteur applique les notes et les CC aux [télécommandes](remote.md) de leur source, y compris les liaisons de cue et les priorités. Une libération du port concerne les gestes MIDI, sans annuler les commandes OSC du même numéro. L’indicateur STATS donne les nombres de messages appliqués et refusés, de libérations, de signaux temporels et la durée maximale de routage par trame.

Un maître MIDI temporel nécessite un transport arrêté. Tant qu’il est actif, les lectures et modifications de marqueurs restent possibles. Les autres sources, recherches et variations de vitesse sont refusées. La commande explicite `TC STOP` retire l’entrée maître et arrête le transport, y compris pour une voie combinée. Le retrait d’une entrée par le menu fige la position atteinte. Les ports sont également fermés à la déconnexion de la session, au chargement d’un spectacle et à l’arrêt du moteur.

L’horloge CLOCK suit la convention de la ligne de temps à 120 BPM, soit 500 ms de spectacle pour 24 impulsions. Les marqueurs et les motifs en mode TC sont échantillonnés à la dernière impulsion reçue sans extrapolation. START, CONTINUE et la localisation musicale seuls ne déclenchent aucune cue. La première impulsion de reprise peut rencontrer un nouveau marqueur. Un START explicite repart de l’origine. MTC utilise les mêmes règles de localisation, de sens et de maintien que le [décodeur de timecode](time_inputs.md).

## Banc sans périphérique

```sh
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked --bin lanterne midi_hub
cargo test --offline --locked --release --bin lanterne midi_hub::tests::poll_load_on_eight_ports -- --nocapture
```

Les doublures fournissent l’inventaire, les octets horodatés, les pannes et les sorties en mémoire. Les essais contrôlent aussi une sélection périmée, la coupure pendant un changement de maître, les messages retardés, les limites de page et les accès concurrents au rendu. Le test optimisé mesure 10 000 passages avec huit entrées de 256 octets à filtrer, puis autant de passages avec 64 messages de télécommande par lot. Il chronomètre la lecture et l’itération des signaux. La latence des pilotes, le traitement des commandes par le moteur et la production des trames sont à mesurer séparément.
