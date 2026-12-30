# Cadence des sorties DMX réseau

Ouvre **Sorties locales → Art-Net et sACN**, puis **Cadence** pour vérifier le passage des images du rendu au pilote réseau. L’onglet reprend le numéro et le protocole de chaque sortie, y compris les sorties coupées et celles en défaut. Les entrées restent dans [Flux et univers](net-dmx-ui.md).

**La sélection du tableau supérieur détermine la ligne que coupe le bouton Couper la ligne.** Cliquer dans Cadence affiche uniquement un diagnostic. Cette sélection laisse intactes la ligne de travail et les saisies en cours. **Tout couper** reste prioritaire pendant une mesure.

## Comparer deux relevés

1. Choisis **Lire**. L’onglet interroge le moteur local sans armer de ligne ni émettre de paquet. Il ne lance aucune lecture de cadence à l’ouverture.
2. Choisis une sortie dans le tableau de Cadence. Le détail affiche les nombres complets si le tableau les abrège. Les flèches et la barre de défilement permettent de consulter les lignes supplémentaires.
3. Choisis **Prendre référence** pour retenir le relevé affiché de toutes les sorties. Les compteurs indiquent alors les écarts depuis ce relevé. Le maximum d’âge reste absolu.
4. Choisis de nouveau **Lire**, ou **Suivre 60 s** pour une courte observation. L’en-tête indique le temps écoulé entre les réceptions des deux relevés lorsqu’une référence existe. Tu peux choisir une nouvelle référence entre deux lectures.
5. **Totaux** retire la référence locale et réaffiche les nombres cumulés. Aucune de ces opérations ne remet les compteurs du moteur à zéro.

Un lot contient les niveaux de tous les univers concernés par une sortie pour un même rendu. Les nombres de lots et de datagrammes peuvent donc différer.

| Mesure | Interprétation |
|---|---|
| **Génér.** | Révision réseau au moment de l’armement. La valeur zéro indique une configuration encore jamais armée. |
| **Max µs** | Plus grand délai observé du début du rendu à la prise d’un lot frais par le pilote, en microsecondes. Un tiret apparaît avant la première prise observée. |
| **Dépôts** | Lots publiés par le rendu pour cette ligne. |
| **Prises** | Lots frais pris en compte par le pilote, même si les niveaux inchangés n’entraînent aucun nouvel envoi. |
| **Occupé** | Le rendu a trouvé la boîte de transfert de la ligne occupée. Il continue sans attendre. |
| **Remplacés** | Un dépôt plus récent a remplacé un ancien lot encore en attente. |
| **Pile UDP** | Tentatives d’écriture momentanément indisponibles ou interrompues. Ici, l’unité est le datagramme. |
| **Rejets** | Somme des trois causes précédentes, correspondant à `dropped` pour cette sortie. Les trois lectures peuvent encadrer une mise à jour. |
| **Périmés** | Lots ou dates de rendu écartés par le contrôle de fraîcheur, compteur `stale`. Les dates en recul et les lots âgés d’au moins 100 ms en font partie. |
| **Passages ignorés** | Passages où la liste commune des liaisons était occupée, compteur `skipped`. Un seul nombre pour le processus entier apparaît dans l’en-tête. |

Les rejets mélangent des événements de transfert et des tentatives d’écriture. Ils ne mesurent pas les pertes du réseau. Les périmés et les passages ignorés sont indépendants des rejets. Une image peut également être encore en attente au moment de la lecture. La différence entre dépôts et prises n’est donc pas une mesure de pertes.

**Exemple.** Depuis la référence, une sortie affiche deux remplacements, aucune concurrence, aucun blocage UDP et trois lots périmés. Elle a deux rejets et trois périmés. Si l’en-tête signale quatre passages ignorés, ces quatre passages concernent le processus, sans attribution à une sortie. Un maximum passé de 7 864 à 9 900 µs signifie que le nouveau record vaut 9,9 ms. Si le maximum ne progresse pas, on ne peut pas en déduire le maximum de la seule période observée.

Le maximum exclut les lots périmés. Il s’arrête avant la transmission UDP et ne renseigne pas sur le délai d’affichage du projecteur ou de la vidéo. Les compteurs sont saturants sur 64 bits. La mention **saturé** signale qu’un total ou un écart exact n’est plus disponible.

## Interpréter sACN

Une sortie sACN continue à prendre des lots lorsque les niveaux restent stables. Après trois répétitions de l’image inchangée, le pilote espace les rappels jusqu’au premier rendu disponible à partir de 900 ms. Un nombre de datagrammes **Émis** inférieur au nombre de **Prises** est donc normal dans ce cas. Vérifie séparément les rejets, les périmés, l’état de la ligne et les défauts dans la [fenêtre réseau](net-dmx-ui.md). Les seuils et les règles de terminaison sont détaillés dans le [contrat du pilote](net-dmx.md).

## Interruption et validité

- Le suivi volontaire s’arrête après une minute ou 60 requêtes. Deux demandes automatiques sont espacées d’au moins une seconde. Une seule lecture de cadence est en attente et aucun rattrapage en rafale n’est lancé.
- **Arrêter**, **Annuler**, Échap, le changement d’onglet, le masquage ou une intervention sur les sorties interrompent la lecture. Un résultat déjà reçu peut rester visible comme instantané. Une réponse tardive ne le remplace pas.
- Une lecture sans réponse sous trois secondes, un message incohérent, un recul de compteur ou la perte du moteur invalident le suivi et sa référence. Actualise les liaisons si nécessaire, puis demande une nouvelle lecture.
- Chaque réponse `NET TIMING` doit correspondre à la révision du dernier `NET STATUS`, aux sorties dans leur ordre numérique et à leur génération. Un changement de configuration interrompt le suivi. La référence reste comparable après une coupure ciblée si les mêmes sorties conservent leur configuration et leur génération. Un nouvel armement, le remplacement du processus, le chargement d’un autre spectacle ou une coupure générale invalident la comparaison.
- Une sortie coupée conserve ses compteurs jusqu’au prochain armement ou à sa suppression. Le compteur global des passages ignorés appartient au processus. Fermer la fenêtre retire la référence du pupitre et laisse les flux réseau dans leur état courant.

## Reproduire les contrôles

`python3 -B tests/net_timing.py --double` utilise une fenêtre Tk masquée, des horloges simulées et des réponses synthétiques, sans ouvrir de socket. Les scénarios couvrent notamment seize sorties, les compteurs saturés, les trois causes de rejet, les changements de génération et de processus, l’expiration, les annulations et la priorité des coupures.

`python3 -B tests/net_timing.py` ajoute le moteur optimisé de `target/release` avec un spectacle temporaire dans `.tmp`. Le banc réserve ses propres ports sur `127.0.0.1`, reçoit de l’Art-Net et du sACN unicast, vérifie les valeurs transmises, compare les prises aux émissions à niveau stable, puis contrôle la coupure ciblée et générale. Il compare les octets du journal sauvegardé avant et après cet essai. Le multicast est couvert par des réponses simulées dans ce banc.

L’essai `python3 -B tests/net_watch.py` lance le pupitre complet avec un moteur éphémère, une sauvegarde synthétique, les deux récepteurs locaux et le [mur de huit univers](mur-dmx.md). Ajouter `--minute` pour observer le suivi jusqu’à son arrêt automatique et vérifier les deux coupures. Les récepteurs comptent également les trames arrivées pendant la préparation de la fenêtre. Le dernier relevé précède l’arrêt. Le nombre de trames reçues et le nombre de lots pris en charge couvrent donc des intervalles différents.
