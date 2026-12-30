# Contrôler le pointage d’une scène MVR avant import

Dans **Projecteurs → Importer un patch GDTF ou MVR…**, choisis une scène MVR puis ouvre **Pointage MVR…**. L’appareil sélectionné dans l’aperçu est repris dans le bilan. La fenêtre indique si l’axe simulé de chaque appareil peut atteindre son point de visée dans la tolérance choisie.

Le calcul se fait sur la copie déjà inspectée. Il ne lit ni le fichier à nouveau, ni la trame du spectacle, ni les profils optiques du dossier. **Calculer** ne change aucun canal. Les hypothèses et les résultats disparaissent à la fermeture. Pour prendre en compte un fichier modifié sur disque, ferme l’aperçu d’import et rouvre le fichier.

Un axe nul ou un repère dégénéré sur le point ou un parent retire la cible du calcul. Pour un point contenu dans un écran ou un vidéoprojecteur, compare le diagnostic avec les [repères vidéo MVR](reperes-video-mvr.md).

## Choisir les hypothèses

La première analyse démarre avec **Bornes GDTF** et un seuil de **10 mm**. Le seuil est une tolérance géométrique de travail, réglable de 0,1 à 1 000 mm. Il ne décrit pas la précision du projecteur.

| Choix | Interprétation pour toute la scène |
|---|---|
| **Bornes GDTF** | Utilise les extrémités en degrés déclarées pour les axes présents. Si l’une manque, la ligne reste à vérifier. |
| **Modèle standard** | Remplace les bornes du fichier par un pan de −135 à +135° et un tilt de −35 à +35° sur les axes disponibles. |
| **Courses saisies** | Remplace les bornes du fichier par tes deux angles de pan et tes deux angles de tilt. La première valeur correspond à l’octet ou au mot nul. La seconde correspond au maximum, 255 ou 65 535. Une course décroissante est acceptée. |

**Modèle standard** et **Courses saisies** sont des hypothèses communes à tous les appareils, y compris ceux qui disposent déjà de bornes GDTF. Pour une scène hétérogène, vérifie que l’hypothèse concerne bien l’appareil consulté. Les limites sont celles de la [fiche optique](optique.md), avec quatre décimales au plus. Le pan accepte des extrémités de −540 à +540° pour une course totale maximale de 720°. Le tilt accepte des extrémités de −135 à +135°.

Un changement de paramètres ou d’affectation des ID dans la fenêtre d’import retire l’ancien bilan. Clique sur **Calculer** pour relancer l’analyse. La fermeture ou l’annulation d’un calcul empêche une réponse tardive de réafficher des données périmées.

## Lire le bilan

Chaque ligne correspond à un appareil du MVR. Les [cellules d’un appareil](gdtf-cells.md) ne gonflent pas le total. La recherche accepte un ID prévu, y compris celui d’une cellule, un ID source, un nom d’appareil, de mode ou de cible, une adresse comme `U2.10`, un UUID cible ou un mot de l’explication. Le filtre permet d’isoler une catégorie. Les compteurs restent ceux de la scène entière.

| Bilan | Ce que la ligne permet de conclure |
|---|---|
| **Dans le seuil** | Au moins une solution place l’axe à l’intérieur du plateau et à la distance demandée ou plus près, après arrondi DMX. |
| **Écart** | Une orientation continue existe. Aucun des couples de codes proposés ne respecte à la fois le seuil et les bords du plateau. |
| **Hors course** | La demande sort du domaine du modèle. Le détail précise la limite de position, d’incidence ou de course. |
| **À vérifier** | Les informations sont insuffisantes, la pose ne se représente pas fidèlement ou la préparation du lot est bloquée. Les codes restent masqués. |
| **Sans cible** | Le fichier ne fournit aucun lien de visée pour cet appareil. |

Les flèches **‹** et **›** comparent les solutions d’un appareil. Le libellé au-dessus du plan qualifie l’orientation affichée. Le bilan de gauche résume toutes les orientations. En l’absence de trame dans une inspection de fichier, l’aperçu privilégie les impacts intérieurs, puis le plus petit écart à la cible. En cas d’égalité, il privilégie la course la plus courte depuis le milieu représentable.

Sur le plan horizontal à hauteur de cible, la croix est le point demandé et le cercle est l’impact de l’axe. Le carré blanc représente la tête. Le bleu indique la course théorique. Le vert représente un cône d’ouverture standard avec zoom au milieu si disponible, iris ouvert et sans diffusion. La couleur du cône ne détermine pas le bilan. Celui-ci utilise la distance entre la croix et le centre de visée, indépendamment du diamètre de la tache lumineuse.

Le détail indique le code sur 16 bits et les adresses des octets. Par exemple, **gros 054 → 127** et **fin 053 → 255** signifient que le canal 54 porte l’octet fort et le 53 l’octet fin du mot 32 767. Un axe sur un seul octet n’a pas de canal fin. Le détail défile horizontalement et verticalement pour montrer la pose, les courses retenues, les noms, les identifiants d’origine et le bloc physique éventuel.

## Contrôles et limites

- La résolution du [lien Focus](mvr-visees.md) conserve l’origine mondiale du point. Son orientation n’intervient pas. Les angles géographiques du premier aperçu, mesurés depuis +X, sont indépendants des angles de montage de Lanterne.
- Le contrôle recompose le corps et ses parents MVR en millimètres avant de convertir l’origine en mètres. Il applique ensuite la transformation locale du bloc GDTF en mètres et la compare à la pose prévue par le lot. Une section commune en fin de patch peut donc avoir une adresse différente de l’adresse du corps. Un appareil sans section commune peut avoir un bloc de commande décalé par rapport au corps.
- Il faut un unique bloc physique porteur de tous les axes mobiles de l’appareil. Une répétition de têtes ou une séparation des axes entre deux ID ne permet pas d’attribuer la visée à une tête unique. Un axe absent reste fixé au montage. Si les deux manquent, aucun code de mouvement n’est proposé.
- Pour les GDTF 1.0 à 1.2 lus par l’importateur, le mode **Bornes GDTF** exige une définition unique de chaque axe présent, `PhysicalUnit="Angle"`, une fonction unique, deux valeurs explicites `PhysicalFrom` et `PhysicalTo` distinctes et aucune restriction supplémentaire de la course. Les anciens fichiers et les exports génériques peuvent omettre ces informations. Le nom commercial, la résolution et les valeurs DMX par défaut ne suffisent pas à en déduire des angles. Le panneau écarte aussi les axes à plages multiples ou à roue, même en simulation personnalisée.
- Comme la [scène 3D](scene3d.md), le calcul prend le vecteur local −Z pour axe de référence. Si `w` est le vecteur +Z du montage mondial, l’azimut vaut `atan2(−wx, wy)` et l’inclinaison vaut `atan2(hypot(wx, wy), wz)`. L’azimut de montage est nul à la verticale. Le calcul ne remplace pas une pose absente ou hors plateau par une pose indicative.
- La scène en direct ramène l’inclinaison de montage à 45° et ne représente pas le roulis. Ici, une inclinaison supérieure à 45°, une échelle, un cisaillement, un reflet ou une orientation impossible à restituer avec les deux angles rendent le pointage indisponible. Les contrôles des vecteurs et de la base reconstruite admettent une tolérance numérique de 0,00001. Une rotation autour d’un axe parfaitement vertical peut ainsi être refusée même si la matrice est une rotation valide.
- Le [solveur de pointage](pointage.md) applique les mêmes limites de plateau, d’incidence absolue de 55°, de course et de résolution. Il vérifie les couples de codes par projection. L’interpolation des angles est linéaire. Les centres de rotation, les déports mécaniques internes, les obstacles et la photométrie du constructeur ne sont pas déduits du fichier. Une solution géométrique ne constitue jamais une qualification du montage réel.

Le bilan réutilise la préparation locale du lot d’import. Une collision dans le fichier ou un plan d’ID invalide bloque le calcul du lot entier. Seul le moteur pourra vérifier les conflits avec le spectacle chargé lors d’un ajout explicite. Les refus de pointage ne modifient ni l’autorisation d’import existante, ni les données d’un appareil. **Ajouter le patch** continue d’importer le lot inspecté en entier, sans les cibles, les courses de simulation et les codes proposés.

## Vérification locale

Depuis la racine du projet, les essais suivants utilisent des données synthétiques et des fenêtres masquées.

```sh
TMPDIR="$PWD/.tmp" python3 -B tests/mvr_aim.py -v
TMPDIR="$PWD/.tmp" python3 -B tests/mvr_focus.py -v
TMPDIR="$PWD/.tmp" python3 -B tests/scene_aim.py
```

Le banc compare notamment un appareil incliné de 30° tourné de 90° par un groupe, une cible portée par un autre calque, des canaux fins précédant les octets forts et un bloc décalé. Il annule une analyse en cours et vérifie qu’un changement d’ID ne réutilise pas sa réponse. Une scène de 1 024 appareils et 5 120 orientations exerce le traitement hors du fil d’interface. Les essais de lecture des différentes versions GDTF portent sur le sous-ensemble compris par Lanterne.
