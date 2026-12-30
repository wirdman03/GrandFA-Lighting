# Repérer un retard du moteur pendant la conduite

Ouvre **Sorties locales → Cadence du moteur** ou **Ports → Cadence** sur la surface. Une première lecture affiche les valeurs depuis le démarrage du moteur. La fenêtre reste utilisable sans appareil, avec un spectacle vide ou pendant une lecture.

- **Relire** ou **F5** demande une nouvelle mesure. **Suivre 60 s** relit les compteurs une fois par seconde, avec une seule demande en vol. Masquer la fenêtre, l’arrêter ou la fermer met fin au suivi.
- **Poser un repère** prend la dernière réponse de moins de huit secondes pour origine. Les quatre nombres du haut et les deux lignes de répartition montrent la différence depuis ce repère. Utilise **Relire** pour observer la suite. **Retirer le repère** réaffiche les totaux. Aucun de ces boutons ne remet les compteurs du moteur à zéro.
- Le pic et la borne du 99ᵉ centile restent calculés depuis le démarrage. Le tableau affiche d’abord les huit départs les plus récents ayant sauté au moins une période. Choisis une ligne pour connaître le nombre de périodes et sa position par rapport au repère. Un incident de 67 ms représente deux périodes de 25 ms sautées.
- Les colonnes **Garde** et **Au-delà** séparent la part imposée par l’espacement des images et le dépassement de l’heure réellement demandée. Par exemple, si le départ attendu sur la grille est à 75 ms et que l’image précédente a commencé à 67 ms, le moteur attend au moins 90 ms. Un départ à 100 ms affiche alors 25 ms de retard, dont 15 de garde et 10 au-delà. La période de la grille reste comptée.
- **Pertes du témoin** concerne les échanges à l’intérieur de l’ordinateur. Pour vérifier les transmissions, ouvre [Art-Net et sACN → Cadence](cadence-dmx.md) ou le [moniteur USB](usb-pupitre.md). La réception par l’appareil reste un contrôle séparé.

Après huit secondes sans mesure, la fenêtre signale un ancien relevé. Si la mesure est refusée, incohérente ou sans réponse au bout de trois secondes, la fenêtre efface les valeurs et le repère, puis arrête le suivi. Une rupture du lien a le même effet. À la reconnexion, pose un repère après une nouvelle lecture. Une réponse de l’ancienne fenêtre reste sans effet.

## Retrouver un incident antérieur

Au-delà de huit incidents, utilise **Plus anciens** et **Plus récents** ou **Alt + ←** et **Alt + →**. Par exemple, pour 89 incidents, le tableau commence au nº 89 et descend au nº 82. **Plus anciens** affiche ensuite les nº 81 à 74. La dernière page contient le seul nº 1 si tous sont encore disponibles.

Ouvrir une page arrête le suivi. Les compteurs, le repère, l’âge et le total affiché restent ceux du relevé de départ. Les incidents survenus entre deux pages ne décalent donc pas les lignes. Pour les voir, clique sur **Relire** ou appuie sur **F5**. **Suivre 60 s** revient aussi en tête avant de reprendre les mesures.

Le moteur conserve les 256 incidents les plus récents. Même si ce nombre est atteint pendant ta consultation, le pupitre ne montre que des pages complètes. Si une page devient indisponible, tarde au moins trois secondes ou contredit le relevé, le tableau revient aux huit lignes de départ. Leur âge reste inchangé. Relis avec **F5** avant de reprendre la navigation.

## Contrat du relevé local v1

Une lecture provient du moteur déjà relié au pupitre. Elle ne démarre aucun port, ne modifie ni le spectacle ni les autorisations et ne change aucune révision. Le moteur garde les 256 derniers incidents dans un tableau de taille fixe, sans allocation à chaque image. Il n’enregistre ni nom de spectacle, ni destination, ni valeur DMX dans ce tableau.

`CADENCE STATUS <ticket>` exige un entier décimal strictement positif sur 64 bits, sans zéro initial. Aucun argument supplémentaire. Le moteur répond par `OK CADENCE STATUS #<ticket>`, puis les champs ci-dessous dans l’ordre indiqué. Une commande refusée n’a pas de variante de repli. La commande historique `STATS` reste disponible séparément.

| Champs | Mesure depuis le démarrage du moteur |
|---|---|
| `version`, `at_us`, `ticks` | Version 1, instant de départ de la dernière image en microsecondes sur l’horloge du moteur, nombre d’images calculées. |
| `missed`, `wait`, `command`, `frame` | Périodes sautées sur la grille à 40 Hz, puis répartition selon ce qui précédait le nouveau départ. |
| `gate_skipped` | Périodes entières de retard au-delà du délai réellement demandé après respect de l’espacement minimal entre images. Ce compteur n’annule aucune perte sur la grille. |
| `p99_us`, `peak_us` | Borne supérieure du 99ᵉ centile et pic du retard depuis le démarrage, arrondis par excès. La borne d’une tranche de l’histogramme peut dépasser le pic constaté. |
| `episodes`, `recent` | Nombre de départs ayant sauté au moins une période. Les huit derniers figurent du plus récent au plus ancien. Un tiret indique une liste vide. |
| `packets`, `queue_lost`, `udp_lost`, `ui_drops` | Paquets du témoin local, pertes dans sa file, pertes sur sa boucle UDP et rejets d’affichage. Les compteurs du témoin sont relevés indépendamment du calcul. Ils ne prouvent pas qu’un projecteur a reçu quoi que ce soit. |

Une entrée de `recent` contient `instant@retard@espacement@dépassement@phase`. Les durées sont tronquées en microsecondes. Les entrées sont séparées par des virgules. Diviser le retard par 25 000 et garder la partie entière pour compter les périodes sautées. L’espacement est la part du retard correspondant à la garde des 23 ms. Le dépassement est mesuré directement après cette garde. La troncature des durées peut faire perdre une microseconde quand on additionne les deux parties. La phase vaut 0 après une attente, 1 après une commande et 2 après une image. Cette phase situe un incident. Elle ne désigne pas sa cause.

`CADENCE PAGE <ticket> <fin>` demande les incidents depuis le numéro `fin` inclus jusqu’au numéro `max(1, fin − 7)` inclus, en ordre décroissant. Les deux arguments sont des entiers décimaux positifs sans zéro initial. Le pupitre prend `fin` dans les limites du relevé de départ. La réponse `OK CADENCE PAGE #<ticket> version=1 end=<fin> total=<T> recent=<liste>` reprend le format des incidents de `STATUS`. Le compteur `T` au moment de la réponse peut avoir augmenté. Il ne peut ni être inférieur au total de départ, ni régresser en cours de consultation. Si la mémoire du moteur ne contient plus la page entière, la lecture est refusée par `ERR CADENCE PAGE #<ticket> <motif>`.

Les compteurs et incidents durent le temps du processus. Un nouveau pupitre rattaché peut donc retrouver un incident survenu avant sa connexion. Le lancement d’un nouveau moteur commence avec de nouveaux compteurs. Voir aussi les [seuils de l’endurance](endurance.md) et le [suivi par sortie réseau](cadence-dmx.md).
