# Distinguer un quart MTC en retard d’un refus du pilote

Dans **Position vidéo · MTC**, ouvre **Diagnostic…** avant de reprendre ou
d’arrêter la sortie. Si la sortie est perdue avec le défaut `OUTPUT`, la
fenêtre demande aussi le constat local du pilote. Pendant cette perte,
**Relire** effectue une seule consultation. Ce diagnostic ne réarme aucun
port et ne transmet aucun message MIDI.

## Lire les deux numéros

Au stade `LEASE`, la ligne **Générateur** indique le dernier quart admis
dans la file locale. Le pic, la durée de remise et la jauge restent ceux du
générateur. Le cadre rouge et le texte **Pilote** identifient la partie
concernée par le défaut de sortie. La file peut avoir admis des quarts plus
récents. Les numéros de partie 0 à 7 reviennent à chaque cycle.

Par exemple, à 25 images/s, le générateur peut avoir admis la partie 2 avec
300 µs de retard alors que le contrôle du pilote a relevé 5 000 µs de retard
sur la partie 7. Cette partie a atteint la limite. Le pilote n’a pas été
appelé pour ce quart. La partie 2 admise n’atteste aucune réception
matérielle ou vidéo.

| Constat | Signification pour ce quart |
|---|---|
| `EXPIRED` | Limite atteinte ou dépassée au contrôle. Aucun appel du pilote. |
| `FUTURE` | Contrôle avant l’échéance. Aucun appel du pilote. Aucun retard affiché. |
| `BUSY` | Le pilote a refusé l’appel non bloquant. |
| `INTERRUPTED` | L’appel a été interrompu. |
| `IO` | Le pilote a signalé une erreur d’entrée/sortie. |

Le retard affiché dans ce détail est mesuré **avant** l’appel éventuel.
La durée de l’appel et la réception par MadMapper restent inconnues.
Sans constat disponible, la fenêtre conserve le point de perte connu.
Vérifie le port avant de décider d’une reprise.

## Rejouer le contrôle

À la racine des sources, avec Tk et le moteur de même version dans
`target/release`, lance `python3 -X utf8 -B tests/mtc_report.py`.
Les situations de perte du pilote sont simulées. La consultation réelle
s’effectue sans port ouvert.

La fenêtre demande `MTCOUT DIAG n DRIVER` uniquement en état `LOST` avec
le défaut `OUTPUT`. Cette requête attend les trois champs supplémentaires
`driver`, `driver_part`, `driver_age_us` dans cet ordre. Trois tirets
signalent l’absence de constat. Si le moteur refuse la requête ou retourne
un relevé incomplet ou d’un autre segment, la fenêtre retire le détail affiché.
Elle utilise la [lecture historique](mtc-protocole.md) `MTCOUT DIAG n`
dans les autres états.
