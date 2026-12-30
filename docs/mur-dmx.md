# Contrôler plusieurs univers DMX

Dans **Vues → Mur DMX…**, suis jusqu’à huit univers sur un même relevé du moteur. Le mur est en lecture seule. Il laisse l’univers du moniteur principal, la scène 3D, les lectures et les sorties inchangés. Il ne demande aucune nouvelle connexion.

**Le mur montre des témoins locaux sous-échantillonnés.** Une valeur visible ici ne prouve ni l’émission d’un paquet sur le réseau ni sa réception par un appareil. Une impulsion brève peut passer entre deux relevés. Pour examiner l’état des ports et les compteurs réseau, ouvre [Art-Net et sACN](net-dmx-ui.md).

## Repérer un canal

1. Le mur s’ouvre sur l’univers 1. Dans **Univers**, saisis par exemple `8, 1-4, 12`, puis touche **Suivre**. L’ordre de saisie fixe l’ordre des grilles. Indique de un à huit numéros distincts entre 1 et 32 768. Les plages croissantes incluent leurs deux extrémités. En cas de refus, le suivi existant continue.
2. Chaque grille présente les 512 adresses de gauche à droite, par lignes de 32. La première adresse se trouve en haut à gauche, la dernière en bas à droite. Le fond sombre correspond à zéro. Le vert s’éclaircit avec le niveau. Le compteur indique le nombre d’octets non nuls.
3. Touche la zone voulue dans la grille, puis choisis précisément une case dans la bande agrandie de 16 adresses. Les chevrons parcourent les blocs voisins. Avec une souris, un survol affiche aussi l’adresse et son code. Pour changer seulement d’univers, touche le titre de sa grille.
4. Pour une saisie exacte, indique **U** et **Adresse**, laisse **Fin** vide et touche **Voir** ou valide par Entrée. La lecture 8 bits indique la valeur de 0 à 255, le code hexadécimal et le pourcentage de la pleine échelle. Les champs en cours de saisie ne changent pas à chaque relevé. Le rappel à droite de **8 bits** indique l’adresse effectivement suivie.

Lorsque la grille ou la bande a le focus, les flèches gauche et droite avancent d’un canal. Haut et bas changent de ligne de 32 dans la grille ou de bloc de 16 dans la bande. Début et Fin vont aux adresses 1 et 512. Page précédente et Page suivante changent d’univers en conservant les adresses.

## Lire une paire 16 bits

Renseigne l’adresse de poids fort dans **Adresse**, celle de poids faible dans **Fin**, puis touche **Voir**. Utilise **Fin +1** si le canal fin suit immédiatement le gros, ou Maj + clic sur une case du même univers pour choisir le fin. Le contour blanc de la grille indique le poids fort et le contour orange le poids faible.

Les deux adresses doivent être distinctes et appartenir au même univers. Le canal fin peut précéder le gros ou en être éloigné. Par exemple, avec `18` à l’adresse 512 et `52` à la première, **Adresse 512** et **Fin 1** donnent `18 × 256 + 52 = 4 660`, soit `0x1234`. Le détail conserve les deux octets et leurs pourcentages. Vérifie leur ordre dans le mode du projecteur. Le mur ne devine pas l’affectation de ces canaux.

Touche **8 bits** pour ne garder que le gros. Sélectionner une nouvelle case sans Maj ou changer d’adresse par les flèches revient aussi à une lecture sur un octet.

## Repérer les écarts d’une cue à l’autre

- Sur un état stable, touche **Capturer la réf.** Le mur copie la dernière série complète et récente de tous les univers affichés. La capture suivante remplace la référence. La conduite reste indépendante.
- Observe le changement d’état. L’orange indique une hausse, le bleu une baisse, y compris une baisse vers zéro. Les compteurs par grille distinguent les hausses et les baisses. Le total indique le nombre d’octets différents, même pendant une lecture sur 16 bits.
- Utilise **Écart suivant** pour parcourir les octets différents, après l’adresse courante, dans l’ordre des grilles puis des adresses. Le parcours reprend au début après le dernier écart. Un canal de la paire peut monter tandis que l’autre baisse. Dans le détail sur 16 bits, `Δ` compare les deux valeurs combinées.
- **Effacer** retire seulement la référence. Une autre liste d’univers, un changement d’ordre ou la fermeture du mur retirent la référence et l’historique. Les [espaces de travail](workspaces.md) mémorisent la géométrie de la fenêtre. Ils n’enregistrent ni les niveaux, ni la liste des univers.

La référence compare des **adresses**. Après un changement de patch ou de spectacle, vérifie les affectations et reprends une référence adaptée.

## Interpréter l’historique et les coupures

Le graphe concerne l’adresse ou la paire choisie. Il repart au changement de sélection et conserve au maximum 128 relevés sur les dix dernières secondes du temps moteur. La droite correspond au dernier relevé. Les extrema portent uniquement sur les points conservés. Le trait discontinu horizontal indique la référence. Un trou de plus de 350 ms dans le temps moteur ou entre les arrivées locales sépare les tracés.

Le mur consulte le dernier ensemble disponible environ toutes les 80 ms. Tous les univers demandés doivent porter **le même instant moteur**. L’âge affiché est celui du premier univers reçu dans cet ensemble. Relire un instant déjà vu ne rajeunit pas la série. Aucune fusion avec un ancien univers n’est faite.

- **En attente** ou **Série absente** signifie qu’il manque une série complète. Vérifie que chacun des univers demandés est présent dans le patch. Essaie de suivre un seul univers pour localiser l’absence.
- **Signal perdu** apparaît au premier contrôle après 650 ms sans série fraîche. Le délai visible dépend aussi de la disponibilité du pupitre. Les grilles et la lecture actuelle se vident, l’historique se fige et la référence reste disponible. Un code nul est une mesure valide, distincte de l’absence de mesure.
- Une série incomplète, antérieure ou contradictoire est écartée. Une nouvelle série cohérente rétablit automatiquement la lecture. Si la vue indique **Lecture interrompue**, utilise **Suivre** pour reprendre un abonnement. Si le moteur est déconnecté ou remplacé, la fenêtre se ferme et libère son abonnement.

## Vérifier la vue sans matériel

Depuis les sources, lance `python3 -B tests/dmx_wall.py -v` dans une session graphique. Les données sont synthétiques, les fenêtres restent masquées et le test n’ouvre aucun port. Il vérifie la correspondance des 512 cases par grille, les paires disjointes, la comparaison, les interruptions, le changement d’abonnement, les redimensionnements et les fermetures répétées.

Le test affiche le coût médian et le 95ᵉ centile des traitements Python et des commandes Tk pour huit univers à niveaux stables puis pour 4 096 octets en mouvement. Les grilles réutilisent les images inchangées et limitent l’ensemble des images agrandies à deux millions de pixels. Ces chiffres excluent la présentation sur un écran physique et le temps de transport des trames.

Le banc `python3 -B tests/dmx_wall_live.py` contrôle l’intégration avec un moteur isolé. Il vérifie la variation du seul octet fin en fin du huitième univers, la fusion HTP et LTP, le parcours des écarts dans les deux sens du bouclage, le redémarrage de la fenêtre et la fin de liaison. `python3 -B tests/dmx_feed.py` vérifie l’assemblage et l’arrêt des abonnements indépendants. Le [banc des sorties](cadence-dmx.md) compare les témoins aux observations de deux récepteurs locaux.
