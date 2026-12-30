# Relâcher la bonne note MIDI après une nouvelle ouverture

Pour les clients qui envoient des notes manuelles et traitent leurs reçus
plus tard, utiliser `MIDI NOTE sortie génération appui hex` pour **les deux
gestes**. La génération identifie l’ouverture. L’appui distingue deux
utilisations successives de la même touche sur cette ouverture. La commande
est volontaire et n’ajoute aucun envoi au démarrage.

Les [plans de cue MadMapper](mapper-midi-ui.md) continuent d’envoyer une paire
ON et OFF immédiate. Une confirmation de plan ne demande aucun OFF manuel.
L’éditeur de ports ignore les reçus de notes, même pendant le rattachement.
La nouvelle commande s’adresse au terminal et aux clients du protocole.

## Exemple de conduite

Supposons que le dernier `MIDI STATUS` confirme la sortie 7, la bonne clé et
la génération 2. Le client réserve l’identifiant 41 pour la note 60 du canal
2 et garde ce triplet jusqu’au relâchement.

~~~text
MIDI NOTE 7 2 41 913C59
OK MIDI NOTE 7 generation=2 press=41 data=913C59
MIDI NOTE 7 2 41 813C00
OK MIDI NOTE 7 generation=2 press=41 data=813C00
MIDI NOTE 7 2 42 913C5A
OK MIDI NOTE 7 generation=2 press=42 data=913C5A
MIDI NOTE 7 2 41 813C00
ERR MIDI NOTE appui MIDI périmé ou touche occupée
MIDI NOTE 7 2 42 913C00
OK MIDI NOTE 7 generation=2 press=42 data=913C00
~~~

L’ancien reçu 41 a provoqué une seconde demande de relâchement. Le moteur
la refuse et la note 42 continue jusqu’à son propre OFF, ici un ON de
vélocité nulle. Une demande portant l’ancienne génération 1 est également
refusée, même si le client réutilise le numéro d’appui 41 sur la nouvelle
ouverture. Les refus de garde ne modifient ni les notes ni les compteurs.

## Limites et vérification

Le reçu confirme l’admission locale. Sérialiser les demandes et garder les
identifiants dès l’envoi. Le moteur ne reconstitue pas l’ordre de commandes
qui lui parviennent inversées. Après une perte de connexion ou un redémarrage,
écarter les anciens rappels et vérifier la destination avant toute nouvelle
action. Un processus neuf peut réutiliser les mêmes numéros. Si l’état d’une
note est inconnu, vérifier le port avant de le fermer volontairement avec sa
génération. Une fermeture tente de libérer les notes de cet ancien pilote.
Un débranchement ou une écriture bloquée peut empêcher le relâchement réel.

Les tests du gestionnaire utilisent des sorties mémoire. Le faux pilote du
[test de retrait](../src/midi_native/worker/retirement.rs) révoque le plan
pendant le ON puis, dans une autre exécution, pendant le OFF. Il force une
nouvelle réservation avant retour, élimine un groupe périmé à exactement
100 ms et rejoue un ancien retrait pendant le nouvel appui sur la même
touche. Les deux paires restent ordonnées, suivies du seul nouveau programme.
Le bilan par exécution donne cinq messages, quatorze octets, quatre abandons
et aucune erreur.

~~~sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=1
cargo fmt --check
cargo test --offline --locked -j1 --lib -- midi_native::worker::retirement:: midi_native::worker::revocation:: --test-threads=1
cargo test --offline --locked -j1 --bin lanterne -- midi_hub:: control::cue_outputs:: --test-threads=1
cargo test --offline --locked -j1 --test midi_native --test midi_cues --test midi_remap --test remote -- --test-threads=1
cargo clippy --offline --locked -j1 --lib --bin lanterne --tests -- -D warnings
~~~

Ces sélections donnent 15, 102 et 48 réussites. Deux mesures MTC facultatives
sont ignorées. Le parcours Tk masqué de `tests/midi_ports_ui.py` a été rejoué
avec le binaire de débogage local pour la seule lecture des statuts. Pour
le refaire avec le binaire optimisé, construire avec
`cargo build --offline --locked -j1 --release --bin lanterne` puis lancer
`python3 -B tests/midi_ports_ui.py`. Aucun port réel ni logiciel vidéo externe
n’intervient.
