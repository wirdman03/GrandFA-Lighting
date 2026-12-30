# Voir le plateau depuis le pupitre

Dans le panneau **Stage 3D**, choisis **Orbite** pour situer les projecteurs
en perspective, **Face** pour comparer les hauteurs ou **Dessus** pour lire
les taches au sol. Le changement de caméra reste local. Clique sur une tête
pour demander sa sélection au pupitre. Un cercle jaune indique la sélection
reçue. Quand plusieurs projecteurs se superposent, le plus proche passe devant.
Change d’angle pour atteindre les autres ou passe par la feuille des appareils.

Clique sur le fond ou sur le titre pour ouvrir la [scène 3D](scene3d.md)
et régler les positions. Le plateau mesure 16 × 10 m. Chaque case fait un
mètre. Les marques jaunes indiquent le côté public. Le pont et les montants
servent de repères graphiques, sans décrire l’accroche du spectacle.

## Lire la visée du premier ID

Le trait pointillé part du **premier ID de la sélection**, même dans un
groupe. Les autres appareils sélectionnés gardent leur anneau et leur cible
de clic. Si le premier ID est hors page, hors scène ou sur une tête commune
M5, le panneau le précise et ne trace aucun autre axe à sa place.

- Une **croix** indique où l’axe rejoint le sol. À incidence oblique, le
  centre de l’ellipse peut se trouver ailleurs. En vue de dessus, une tête
  verticale et sa croix se superposent.
- Un **losange rouge** marque la sortie de l’axe par un côté du volume de
  scène. Les coordonnées X et Y en mètres et la portée oblique indiquent
  où le rayon poursuivi en ligne droite atteindrait le plan du sol.
- Le **champ** désigne ici la partie géométrique du cône qui tient sur le
  plateau. En orbite et de dessus, un contour pointillé en marque les limites
  visibles si la vue est assez grande. Avec **champ partiel**, un axe hors
  plateau peut encore donner une tache au bord. Les repères restent visibles
  à intensité nulle et ne prouvent aucune émission lumineuse.
- L’orange signale un champ partiel ou une orientation indicative. Un axe
  hors plateau reste rouge. **Tilt limité** indique que la somme de la pose
  et de l’inclinaison dépasse la course de dessin de ±55°. Une orientation
  importée au-delà de 45° reste [indicative](optique-mesures.md).

Le bandeau adapte le détail à la largeur disponible. Survole le fond pour
lire le détail de la visée. Un grand panneau donne aussi les codes physiques
de l’ID et leur maximum. Par exemple, **TILT 128/255** correspond à un seul
octet. Quand il manque de la place, le bandeau privilégie PAN, TILT et ZOOM.
Il n’ajoute aucun canal DIM virtuel. En aveugle, les valeurs et le rayon
restent ceux du **direct**. La visée reste une simulation locale. Pour les
réglages de mesure et les limites de l’appareil, ouvre la scène détaillée.

## Ce que tu vois

- **16 ID/42** signifie que la page courante contient 16 des 42 identifiants
  de cet univers, dans l’ordre des adresses DMX. La page inclut aussi les
  [têtes communes](scene-tete.md) et les appareils hors scène. Seuls les
  pixels de la page contribuent à la lumière d’une tête commune.
- **Indicatif** signale une position par défaut, une orientation importée
  approximative ou un angle limité par le modèle. Une pose absente reprend
  le placement automatique de la scène, par blocs de 32 dans l’ordre du
  patch. Un appareil déclaré **hors scène** reste compté et sans dessin.
- **En attente de la scène** suspend les faisceaux et les sélections du
  panneau. Le plan et la [page du pupitre](lecture-surface.md) doivent
  correspondre au même univers et à la même révision. Après reconnexion,
  il faut de nouveau ces deux relevés. Une page vide est signalée séparément.

L’aperçu utilise jusqu’à huit attributs du direct, même en aveugle.
Il suit DIM, PAN, TILT, R, G, B, W et ZOOM selon le mode. La [lecture
RGBW](lecture-surface.md#lecture-du-blanc-dédié) ajoute le blanc aux
trois primaires avec saturation. Un PAR réglé sur W seul produit ainsi
un faisceau blanc dans la simulation. Les valeurs sur
16 bits incluent déjà les corrections du moteur. Pour un canal sur un octet,
le panneau applique la même conversion que le moteur, la division entière de
`(niveau + 128) / 257`. Il conserve le mot entier sur deux octets, y compris
lorsque les adresses sont séparées. Ainsi, un TILT à 32 768 sur une course
de −35° à +35° donne 128 sur un octet. Depuis la verticale, à 5 m de
hauteur, le décalage vaut environ 12 mm. Sur un pixel à gradateur
virtuel, les couleurs reçues incluent son gain. Sur un appareil à gradateur
physique, la simulation applique DIM une fois à la lentille. Les faisceaux
se mélangent par addition dans les limites du plateau.

Les autres couleurs, filtres, roues, obturateurs et gobos ne sont pas lus
par ce panneau. Un gradateur sans canaux additifs donne un faisceau neutre.
Une source additive dépourvue de R, G, B et W reste sombre. Une lentille noire
ne suffit donc pas à conclure qu’un appareil est éteint. La projection
utilise l’optique standard de chaque mode. Les corrections locales, les
[réglages optiques](optique.md) et les mesures sont à consulter dans la
scène détaillée. Vérifie séparément l’état réel du plateau.

## Vérification locale

Le panneau reçoit les réponses du contrôleur et ne lance aucune commande.
Le dessin reste en mémoire, avec au plus deux cadrages en cache. Le banc
utilise des réponses synthétiques et un canevas Tk masqué. Depuis la racine,
lance `python3 -B tests/surface_stage.py -v` avec Python et Tk disponibles.

Avec le binaire de test dans `target/release`, lance aussi
`python3 -B tests/stage_axes.py -v`. Ce second essai compare les angles,
les trames simulées de 512 octets, les changements de sélection et les
limites du plateau. Le moteur privé communique par tubes dans un dossier
temporaire. Les projections et les clics sont vérifiés sur canevas masqué.
