# Estimer l’éclairement sur l’axe au sol

Dans **Vues → Scène 3D en direct**, choisis un appareil puis **Optique… → Lux…**. La fiche estime la contribution de ce seul appareil au point où son axe atteint le sol horizontal. Elle utilise la trame déjà présente dans la scène. Elle ne demande aucun mouvement, aucun changement de niveau et aucun accès à un appareil.

**Si tu ignores les conditions de mesure, laisse la référence vide.** Le rendu 3D et sa luminosité à l’écran ne servent jamais à calculer des lux. Pour valider l’éclairage réel, mesure sur le plateau.

## Préparer une référence

1. Vérifie l’ID, l’univers, la première adresse et la pose affichée. Sur une tête mobile, vérifie les courses de pan et de tilt dans la [fiche optique](optique.md) puis enregistre-les. Les essais 0, 32 768 et 65 535 de son diagramme restent indépendants.
2. Pour le faisceau choisi à pleine puissance, saisis soit **l’intensité axiale en cd**, soit **l’éclairement mesuré en lx et la distance de mesure en mètres**. Dans le second cas, le capteur doit être centré sur l’axe et perpendiculaire à celui-ci. Utilise la distance depuis l’origine photométrique indiquée pour le projecteur. Isole sa contribution de la lumière ambiante.
3. Indique l’**ouverture totale** du même faisceau en degrés. Prends l’angle entre les directions à 50 % de l’intensité axiale. Évite de confondre cet angle avec un demi-angle, un angle de champ à 10 % ou le bord visible d’une tache. La fiche suppose une section circulaire face au faisceau. [Définition de l’angle par la CIE](https://cie.co.at/eilvterm/17-27-077) et [détermination de l’axe et de l’intensité centrale, CIE TN 010:2019](https://files.cie.co.at/Pubs/TN/CIE_TN_010_2019.pdf).
4. Indique la **portée minimale** à partir de laquelle tu as vérifié l’approximation de source ponctuelle, d’après une fiche photométrique ou des mesures concordantes à plusieurs distances. Pour le vérifier, compare les produits de l’éclairement normal par le carré de la distance, à réglages identiques. Un seul relevé ne permet pas de déterminer cette limite.
5. Pour estimer aussi l’effet du DIM sur un mode comportant des réglages supplémentaires, choisis **Figer les codes…**. Vérifie que les valeurs affichées correspondent aux conditions de la mesure, notamment le zoom, la couleur, les roues et l’obturateur. Cette action conserve un témoin dans le brouillon. Elle n’exige jamais de pousser le DIM à fond.
6. **Enregistrer l’ID** conserve la référence et son témoin éventuel pour cet appareil. Le remplacement et le retrait demandent confirmation. **Annuler** restaure la situation précédant la dernière écriture photométrique de la fiche. **Relire l’ID** recharge la référence depuis le disque et abandonne le brouillon et l’annulation locale.

La saisie accepte la virgule ou le point, avec quatre décimales au plus. Les bornes de calcul sont de 1 à 60° pour l’ouverture, de 0,1 à 1 000 m pour les distances, de 0,0001 à 100 millions de lx et de 0,0001 à 10 milliards de cd pour l’intensité saisie ou déduite. La distance de mesure doit atteindre la portée minimale.

## Lire les deux résultats

| Affichage | Interprétation |
|---|---|
| **Référence à 100 % sur l’axe** | Ce que donnerait le faisceau de référence à pleine puissance avec la pose et la direction actuelles. Cette comparaison reste disponible si la couleur ou le zoom de la trame diffèrent. |
| **Hypothèse de DIM linéaire** | La référence multipliée par le code physique du DIM divisé par 65 535. Un octet est étendu par multiplication par 257. Une valeur nulle correspond ici à un DIM nul. |
| **Indisponible** | Il manque une donnée fiable ou la trame ne correspond pas à la référence. La fiche en indique la raison. |
| **Croix et cercle** | La croix désigne le point de calcul sur l’axe. Le cercle repère le centre de l’ellipse quand il est sur le plateau. Ces deux points peuvent différer dès que le faisceau s’incline. |
| **Diamètres de référence** | Grand et petit diamètres de l’ellipse du cône mesuré sur un sol illimité, avant découpe. Le plan dessiné est limité au plateau de 16 × 10 m. Le contour décrit des directions d’émission, sans garantir une même valeur en lux sur son pourtour. |

Sans pose renseignée, avec une pose MVR hors plateau ou un [axe MVR indicatif](optique-mesures.md), sans trame, au-delà des 55° d’inclinaison du modèle, hors plateau ou en deçà de la portée minimale, la fiche retire les deux estimations. Une nouvelle sélection ou une reconnexion impose de vérifier l’appareil dans **Optique…**, puis de choisir **Relire l’ID** dans **Lux…**.

Pour le calcul lié au DIM, l’ouverture du modèle doit correspondre à celle de la mesure à 0,05° près. Cette tolérance de comparaison ne donne aucune garantie de précision optique. Un zoom exige une course enregistrée. Le calcul est suspendu si l’iris ou la diffusion ont un code non nul, si toutes les composantes additives sont nulles ou si le mode n’a aucun DIM physique. Aucun niveau de gradateur n’est déduit d’un mélange RGB ou d’un DIM virtuel.

Tous les codes déclarés dans le mode, sauf DIM, PAN et TILT, doivent correspondre exactement au témoin, octets fins compris. Un écart affiche le premier code différent. Une modification de la mesure efface le témoin du brouillon. **Effacer le témoin** conserve les valeurs de référence. Les confirmations expirent après 30 secondes et un changement de codes pendant leur capture impose une nouvelle vérification.

## Exemple et calcul

Un capteur face au faisceau relève **400 lx à 5 m**. L’intensité déduite vaut **10 000 cd**. Avec la tête à 4 m de hauteur et un déport horizontal de 3 m, la portée oblique vaut encore 5 m. L’incidence sur le sol est de 36,87°. La référence donne **320 lx** au sol. Un DIM physique à 128 sur 255 donne environ **161 lx** dans l’hypothèse linéaire. À 20° d’ouverture totale, les diamètres valent environ **2,24 × 1,78 m**.

Pour une intensité axiale `I`, la portée oblique `d` et l’angle `a` entre l’axe et la verticale, la fiche calcule `E = I × cos(a) / d²`. Une mesure normale `E₀` à distance `d₀` donne `I = E₀ × d₀²`. Cette loi suppose une source ponctuelle ou assez éloignée pour cette approximation. [Loi photométrique de la distance, CIE S 017:2020, 17-25-104](https://cie.co.at/eilvterm/17-25-104).

L’ellipse provient de l’intersection du cône et du sol. Pour la hauteur `z`, la pente `t = tan(ouverture / 2)` et `q = cos²(a) − t² sin²(a)`, le grand diamètre vaut `2zt / q` et le petit `2zt / √q`.

La fiche ne déduit aucune intensité des lumens et ne corrige aucun rendement selon le zoom. Elle ignore les obstacles, la brume, les réflexions, les autres projecteurs, la dérive thermique, les variations temporelles d’un effet ou d’un obturateur et la réponse réelle du gradateur. Une correspondance de codes ne prouve ni la position réelle du faisceau ni l’état de l’appareil. Un calibrage ne s’étend ni aux cellules voisines ni au bloc parent d’une matrice.

## Conservation et vérification

Le fichier local `lanterne-photometrie-v1.json` reste à côté des profils optiques. Une écriture vérifie le contenu temporaire, compare la version initiale sous un verrou indépendant puis remplace le fichier de façon atomique. Un format illisible ou une écriture concurrente bloque le remplacement. Limites de 2 Mio et 4 096 références. Aucune copie groupée des optiques, sauvegarde du spectacle ou export MVR n’inclut ces données.

La clé est formée de l’univers, de l’ID, de la première adresse et du mode exact. La scène ne fournit aucun numéro de série. **Un autre appareil réutilisant la même clé dans le même dossier retrouvera la référence précédente.** Vérifie-la après tout remplacement ou changement d’optique.

Pour exécuter les calculs et le parcours de la fiche avec une scène fictive et des fenêtres masquées, depuis la racine du projet, utilise les commandes suivantes.

```sh
mkdir -p .tmp
TMPDIR="$PWD/.tmp" python3 -B tests/scene_photometry_ui.py
```
