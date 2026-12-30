# Retrait d’une sortie MIDI de cue

Une cue peut adresser un changement de programme, un contrôleur ou une paire de notes à un destinataire comme MadMapper. Le destinataire reste celui du plan confirmé. Lanterne refuse temporairement une réaffectation de la même clé physique lorsqu’un ancien groupe est encore retenu.

## Indication au pupitre

« Retrait de cue MIDI en cours, attendre puis réessayer » signifie qu’un ancien plan a été retiré et que sa sortie termine une transmission ou vide sa file. La demande refusée n’est jamais mise en attente. Les autres clés restent utilisables dans les limites du nombre de ports. Une autre sortie logique portant exactement la même clé ne permet pas de contourner le retrait.

1. Si le plan a été retiré avec `MCLIVE OFF`, laisser la sortie ouverte et vérifier son état sur la page MIDI.
2. Si le port a été fermé ou marqué en défaut, vérifier le câblage et la destination. Après fermeture, demander de nouveau l’inventaire et choisir explicitement le port à ouvrir.
3. Pour un nouvel armement, relire le plan, contrôler la destination et les messages, puis confirmer. Le bouton d’actualisation ne relance aucune demande refusée. Un changement de génération, de clé, de cue ou de révision exige une nouvelle vérification.

Le retrait d’un plan coupe immédiatement son autorisation. Le retour de la commande ne prouve ni la réception par le logiciel vidéo ni la fin d’un appel déjà engagé dans le pilote. Les formats des commandes, des erreurs et de `MIDI STATUS` restent identiques. Un état de port sain peut donc coexister brièvement avec un refus de réarmement.

## Chemin d’un groupe

- Le producteur associe un témoin au groupe avant une dernière lecture du numéro de bail. Le témoin subsiste pendant l’admission, le séjour dans la file FIFO et la remise au pilote. L’échange de bail et le contrôle du nombre de témoins avant et après cet échange empêchent un producteur suspendu de réutiliser un ancien droit.
- Le fil de sortie vérifie le bail avant de commencer chaque nouveau message. Une révocation prime sur l’âge. Un groupe annulé, même arrivé à la limite de 100 ms, est écarté sans rendre la sortie défaillante. Un message encore autorisé est exigé à un âge positif ou nul strictement inférieur à 100 ms.
- Après une tentative de note ON, la tentative OFF associée reste prioritaire et immédiate, y compris après un échec ou un retrait. Aucun envoi manuel ne s’intercale dans la paire. Le reste non commencé du groupe annulé est abandonné.
- Avec le MIDI brut Linux, un refus temporaire sans aucun octet accepté fait revérifier l’âge et le droit avant la tentative suivante. Après acceptation d’un préfixe, seule la fin du message est tentée. La borne reste de douze appels d’écriture par message. Ce traitement concerne les groupes de cue. Les chemins dédiés du tempo et du MIDI Time Code gardent leurs propres délais.
- Le témoin est rendu à la fin de chaque groupe, y compris après un refus d’admission, une erreur ou la destruction de la file. Une fois le dernier témoin retiré, un port encore ouvert et sain peut obtenir un nouveau bail. La clé de sortie reste réservée jusqu’à la fermeture effective du pilote lorsqu’on ferme le port.

## File et compteurs

La file garde 256 places et au plus 16 messages par groupe. Pendant un retrait, une demande manuelle conserve sa place FIFO si elle est admise. Si la file est alors pleine, le message est refusé immédiatement et compte pour un abandon. Ce refus temporaire laisse la sortie saine. La saturation d’un plan actif garde son traitement habituel de mise en défaut. Les messages déjà confiés au pilote sont comptés individuellement et les messages délaissés incrémentent `dropped`.

Exemple reproductible avec une file pleine de 256 groupes de trois messages révoqués. Une nouvelle demande de bail échoue sans envoi. Une impulsion manuelle refusée ajoute un abandon. Au bout de 255 groupes éliminés, la clé reste occupée. Après le dernier, un nouveau bail explicite admet le contrôleur demandé. Le bilan exact du test est de 769 abandons, zéro erreur et un message de trois octets accepté.

Le rendu ajoute au groupe une référence vers l’état du port et effectue des opérations atomiques. Il n’ajoute ni temporisation ni attente du pilote. Le registre des sorties est borné à 256 clés par processus. Son verrou est consulté aux ouvertures et aux fermetures, en dehors du rendu et des appels natifs. Une entrée de clé identique est protégée même si la sortie a déjà disparu du pupitre.

## Limites

Un échec du pilote ou un débranchement peut empêcher l’extinction physique. Si un appel natif ne revient jamais, le détecteur de blocage signale un défaut lors d’un contrôle après une seconde sans progrès. Aucune minuterie ne peut réattribuer sans risque une clé dont le pilote détient encore une écriture. Les autres clés restent indépendantes. Les alias matériels, le câblage externe et les messages déjà tamponnés par un autre logiciel restent hors de cette protection locale. Voir [Transport des cues MIDI](midi-cues-transport.md).

## Vérification sur doublures

Les six scénarios du module `retirement` sur une cible Unix pilotent directement la file native et son consommateur avec des dates imposées. Le cas spécifique aux écritures brutes Linux utilise un faux flux, y compris lorsqu’il est compilé sous macOS. Les autres cas couvrent l’échec d’une note, le débranchement, la coupure générale, l’abandon de la file, le changement de bail et les demandes manuelles concurrentes.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=1
cargo test --offline --locked -j1 --lib -- midi_native::worker::retirement:: --test-threads=1
cargo test --offline --locked -j1 --lib -- midi_native:: --test-threads=1
cargo test --offline --locked -j1 --bin lanterne -- midi_hub:: control::cue_outputs:: --test-threads=1
cargo test --offline --locked -j1 --test midi_native --test midi_cues --test midi_remap --test remote -- --test-threads=1
cargo clippy --offline --locked -j1 --lib --bin lanterne --tests -- -D warnings
```

Les scénarios `cue_retirement` des deux tests Tk injectent le refus du moteur et vérifient le texte, la suppression de la sélection confirmée et l’absence de relance après actualisation. Pour exécuter aussi les consultations sur un binaire local déjà construit, lancer `python3 -B tests/mapper_midi_ui.py` et `python3 -B tests/midi_ports_ui.py`. Leurs scénarios de consultation utilisent des répertoires temporaires et se limitent aux statuts, sans inventaire ni ouverture de port.
