# Scène 3D en direct

Ouvre **Vues → Scène 3D en direct**. La fenêtre suit l’univers du témoin DMX du pupitre. Elle permet de repérer un appareil, d’examiner son faisceau et de placer sa tête dans le spectacle. Parcourir la scène ne change ni la sélection du programmeur, ni les niveaux, ni la lecture des cues.

Le bouton **Optique…** ouvre la [fiche de réglage du faisceau](optique.md). Tu peux régler les courses de pan et de tilt, calculer une ouverture à partir d’un diamètre à distance connue puis comparer les empreintes sur le plateau. Les réglages restent locaux au dossier du spectacle.

Sur les appareils à [tête commune et pixels](scene-tete.md), la tête sert de repère de montage. Elle reste sélectionnable. Les faisceaux correspondent aux pixels de l’univers affiché. Aucune relation de gradation ou de mouvement entre tête et pixels n’est déduite des adresses.

## Se repérer

Le plateau mesure 16 × 10 m. Le quadrillage fait un mètre. Depuis le public, le bord vert est au premier plan. L’origine est au centre du sol. X augmente vers la droite, Y vers le fond et Z vers le haut.

| Geste ou commande | Résultat |
|---|---|
| **Face** ou **Dessus** | Projection orthogonale pour comparer les hauteurs ou les positions au sol |
| **Plan au sol** | Vue de dessus sans les têtes, les ponts ni les volumes. Décoche pour retrouver le cadrage précédent |
| **Orbite** | Retour à la perspective initiale |
| Glisser avec le bouton gauche ou le doigt | Rotation en perspective, déplacement dans le plan au sol |
| Glisser avec le bouton droit, celui du milieu ou Ctrl + gauche | Déplacement de la vue |
| Molette, **+**, **−** | Zoom de 0,55 à 3 fois. La molette conserve le point visé sauf en butée |
| **Cadrer** | Plateau entier sans changer l’angle |
| **Cibler** | Cadrage sur la tête sélectionnée et son axe actuel. En plan au sol, cadrage sur l’empreinte visible |

Survole une tête pour lire son ID, son adresse et son mode. Clique sur la tête ou son étiquette pour la sélectionner. Plusieurs têtes peuvent se confondre, surtout de face. Des clics successifs au même endroit parcourent leurs ID. La bague jaune et le trait pointillé identifient la sélection. Une croix rouge marque la sortie de son axe hors du plateau.

**Trouver** ou **Entrée** dans le champ ID cherche dans tout l’univers et centre l’appareil. Les flèches parcourent les pages de 32 lignes du patch. Seule la page visible contribue au rendu.

## Lire les empreintes

1. Choisis **Plan au sol** pour comparer les taches sans les volumes. Touche une tache éclairée ou son numéro. Des appuis au même endroit parcourent les appareils dont les empreintes se recouvrent. **Trouver** reste accessible pour une tête éteinte ou entièrement hors du plateau.
2. Active **Isoler** pour n’afficher que la contribution lumineuse choisie. Dans les autres vues, les têtes restent accessibles. **Faisceaux** permet aussi de garder le point de vue en perspective tout en masquant les volumes. Ce réglage reste en mémoire pendant le passage au plan au sol.
3. Avec **Visée**, la croix donne la direction de l’axe. Le contour de l’empreinte est vert si elle tient entièrement sur le plateau, jaune si elle est découpée et gris pointillé quand le niveau est nul. Une croix rouge marque l’endroit où l’axe sort du volume de scène. **ID** masque les étiquettes secondaires. Décoche aussi **Visée** pour retirer le numéro sélectionné et les aides de visée.
4. Utilise **Cibler** pour inspecter le bord. **Cadrer** retrouve le plateau entier. Décoche **Plan au sol** pour rétablir l’angle, le zoom et le décalage précédents. **Face**, **Dessus** ou **Orbite** sortent du plan en choisissant directement la nouvelle vue.

Le bandeau précise le grand et le petit diamètre de l’ellipse sur un sol théorique illimité. En incidence oblique, le centre de l’ellipse se décale par rapport à l’axe. **Axe hors plateau** peut donc coexister avec une tache visible sur le bord. La portée théorique va de la tête au point où l’axe atteindrait le sol, même au-delà de la scène.

Le pourcentage porte sur la **surface géométrique** qui reste sur le plateau. Ainsi, une empreinte circulaire centrée sur un coin et assez petite pour ne rencontrer aucun autre bord affiche 25 %. La répartition lumineuse dans cette surface varie selon les niveaux et la pénombre. Les chiffres restent disponibles à niveau nul pour préparer une visée. En vue de face le sol apparaît de profil, les taches ne sont pas sélectionnables.

## Essayer des gobos fictifs

**Gobos fictifs** est désactivé à l’ouverture. Active cette option avec **Plan au sol**, **Isoler** et **Cibler** pour examiner une découpe. Le bandeau donne le code de chaque roue et le motif d’essai associé. Ce choix reste dans la fenêtre. Il ne commande aucune roue et n’est pas enregistré dans le spectacle.

La convention d’essai partage chaque canal `GOBO` ou `GOBO2` en huit secteurs. Les dessins sont propres à la vue. Ils ne prédisent ni les images ni les plages de la roue physique.

| Code 8 bits | Code 16 bits | Passage simulé |
|---|---|---|
| 0 à 31 | 0 à 8 191 | Ouvert |
| 32 à 63 | 8 192 à 16 383 | Flèche |
| 64 à 95 | 16 384 à 24 575 | Stores |
| 96 à 127 | 24 576 à 32 767 | Croisée |
| 128 à 159 | 32 768 à 40 959 | Couronne |
| 160 à 191 | 40 960 à 49 151 | Éventail |
| 192 à 223 | 49 152 à 57 343 | Éclats |
| 224 à 255 | 57 344 à 65 535 | Inconnu, laissé ouvert |

Chaque roue ne laisse passer que ses ouvertures. Quand deux motifs sont présents, la lumière au sol traverse leurs ouvertures communes. Une roue absente, ouverte ou inconnue laisse l’autre inchangée. Seule la position absolue de `GOBOROT` ou `GOBOROT2` est illustrée, sur un tour de 0 à 360°. Un canal de rotation absent laisse le motif dans son orientation initiale. Il n’y a ni interprétation de vitesse ni rotation automatique.

Les deux vignettes correspondent à G1 et G2 dans cet ordre. Un disque plein indique le passage libre, un tiret l’absence de roue et un point d’interrogation un secteur inconnu. Les motifs y sont vus de face avant projection. **Bords simplifiés** indique que la charge du rendu a limité la diffusion d’au moins une découpe. Isole le projecteur et laisse le dessin se stabiliser pour retrouver plus de détails.

À la verticale avec azimut et pan nuls, la flèche pointe vers la droite. Un quart de tour la dirige vers le public. Le motif tourne autour de l’axe optique. L’inclinaison agrandit davantage le côté éloigné. La diffusion et une mise au point moins nette adoucissent la découpe. Les contours, le pourcentage, le volume et la sélection restent ceux du cône entier, même en touchant une partie sombre du motif.

## Régler une position

| Champ | Plage |
|---|---|
| X | −8 à 8 m |
| Y | −5 à 5 m |
| Z | 0,5 à 7 m |
| Azimut | −360 à 360°. 0° vers le public, 90° vers la droite |
| Inclinaison | 0° à la verticale descendante, jusqu’à 45° |

Les décimales acceptent la virgule et le point. Le formulaire décrit le montage mécanique. Le pan et l’inclinaison affichés au-dessus tiennent compte de la trame courante. À la verticale, le pan seul n’altère pas l’axe.

**Enregistrer** ou **Entrée** dans une coordonnée envoie la position au moteur. **Position initiale** retire le placement manuel et fait réapparaître la position importée ou son repli. Sauvegarde le spectacle pour retrouver l’implantation au prochain chargement.

**Relire** remplace les champs par le dernier relevé disponible. Utilise-le après avoir vérifié une alerte de révision. Un changement de sélection ou de page abandonne aussi la saisie en cours. Après une modification concurrente, le formulaire conserve les valeurs tapées tant que l’appareil et le patch restent affichés. L’enregistrement attend une relecture.

**Annuler la position** restaure le placement précédant la dernière modification confirmée dans cette fenêtre. Il faut retrouver le même appareil, la même révision du spectacle et un formulaire sans saisie en cours. Cette action écrit la pose précédente, sans annuler une commande d’une autre fenêtre.

## Interpréter l’aperçu

Le bandeau indique l’univers, la présence d’une trame, l’ID, le profil, la plage DMX, l’origine de la pose et les niveaux estimés. Sans trame valide, les faisceaux s’éteignent à l’écran, l’axe indique le montage et le calcul d’empreinte est suspendu. Une pose MVR hors plateau utilise une position de repli indicative. Vérifie cette position avant de te fier à la visée.

Les taches colorées se mélangent. L’angle, la hauteur, l’ouverture, l’iris, la diffusion et la mise au point modifient l’aperçu selon les attributs disponibles. Le dessin ne fournit aucune mesure en lux. Les masques constructeur, l’obturation, le stroboscope et les obstacles ne sont pas simulés. Une couleur affichée ne prouve donc pas qu’un projecteur éclaire réellement le sol.

Sur une scène dense, le rendu allège les dégradés et la résolution pendant les mouvements. Une petite empreinte peut occuper moins d’un pixel de ce rendu. Son contour et la sélection restent calculés dans les coordonnées de la fenêtre. Approche-toi avec le zoom et **Isoler** pour examiner la pénombre.

Voir les [règles du rendu et de sauvegarde](stage.md), les [personnalités](personnalites.md) et les [échanges MVR](formats.md).
