# Vérifier la pose et le zoom en prévisualisation

Dans **Scène 3D → Optique**, compare **Trame** et **32 768** avec l’iris ouvert et la diffusion à zéro. La seconde commande ne touche qu’au diagramme. Pour un mode avec pan sur deux octets et tilt et zoom sur un octet chacun, la comparaison attend les octets 128 et 0 du pan, 128 du tilt et 128 du zoom. Les adresses fines peuvent être séparées.

**Ø normal** désigne le diamètre du cône dessiné sur un écran perpendiculaire à son axe, placé à la portée axiale indiquée. Avec une portée de 5 m et une ouverture totale de 20°, il vaut 2 × 5 × tan(10°), soit 1,76 m. Sur un sol oblique par rapport à l’axe, lis séparément les deux dimensions de l’ellipse. À la limite de rendu, ces grandeurs suivent le cône plafonné.

## Trois contrôles calculables

Ces valeurs sont des simulations avec des profils fictifs.

- **Tilt et zoom.** L’octet 128 se décode en 32 896 sur 65 535. Pour une course de −35° à +35°, la fraction 128/255 donne +0,137255°. Depuis la verticale à 5 m de hauteur, le décalage est de 11,98 mm. Utiliser directement 32 768 donnerait 0,047 mm. Au zoom standard, le diamètre normal à 5 m passe de 0,72 à 2,88 m. L’interpolation sur le diamètre donne 1,8042 m à l’octet 128, soit 20,455° d’ouverture totale. L’essai conserve 32 768 sur les canaux à deux octets.
- **Distance et incidence.** Une tête à 3 m inclinée de 45° vise à 3 m du pied. La portée vaut 3√2 m. Une référence à plein feu de 800 lx relevée sur un écran normal à 3 m donne 7 200 cd. L’éclairement axial sur le sol vaut alors 7 200 × cos(45°) / 18, soit environ 283 lx. Avec un DIM linéaire seul à 85/255, on obtient environ 94 lx. Doubler la portée à incidence identique divise les lux par quatre.
- **Plafonnement.** Le dessin limite l’inclinaison mécanique importée à 45°, puis la somme avec le tilt à ±55°. Le dépassement de cette seconde limite est signalé avec ou sans profil local. Une tête à 3 m inclinée à 60° vise à 5,20 m du pied et sa portée vaut 6 m. Assimiler ce montage à 45° déplacerait la visée de 2,20 m et ferait passer une estimation à 10 000 cd de 139 à 393 lx.

## Axe MVR indicatif

Quand le vecteur local −Z transformé est nul ou incliné de plus de 45° par rapport à la verticale descendante, la position reste visible. L’orientation du dessin et du pointage hors ligne sert de repère. **Lux** retire les estimations. Vérifie physiquement la pose avant de la régler dans le spectacle. Une saisie manuelle à 45° reste valide. Réinitialiser cette saisie restitue le diagnostic MVR.

Le moteur dérive ce signal à la lecture des matrices, avec une tolérance angulaire de 10⁻¹⁰ degré à la borne. Les réponses locales `POSES` et `SCENE` distinguent `MVRLIMIT` et `MVRLIMIT5` pour les [blocs M5](scene-tete.md). Une position hors plateau garde la priorité. Le journal et les matrices originales restent inchangés. Mets à jour moteur et interface ensemble. Une ancienne interface refuse les nouveaux marqueurs, et un ancien moteur omet l’avertissement.

## Validation restante

Sur scène, relève la hauteur réelle du centre optique, l’orientation du montage, le sens et le zéro des axes. Mesure le diamètre aux extrémités et à plusieurs points intermédiaires à distance connue avec le même critère de bord. Contrôle ensuite les lux au centre à plusieurs distances et niveaux de DIM, en conservant zoom, couleur et accessoires identiques. La courbe du zoom, la réponse du gradateur, la répartition lumineuse et la correspondance entre l’axe local −Z et la sortie optique restent à établir pour chaque appareil. Voir la [fiche photométrique](photometrie.md).

Depuis la racine d’une copie de travail, le test utilise un moteur privé sur tubes et des fenêtres Tk masquées.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp"
CARGO_INCREMENTAL=0 cargo build --release --offline --locked -j1
python3 -B tests/scene_measures.py
```
