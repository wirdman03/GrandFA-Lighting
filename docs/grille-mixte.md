# Reprojeter les seuls ID actifs, têtes et appareils simples compris

Le parcours **Mixte** reprend les ID du programmeur direct ou aveugle dans leur ordre actuel. Il peut réunir la tête d’un appareil, certains pixels d’autres appareils et des projecteurs simples. Un seul pixel actif reste seul. Les lignes omises gardent leurs niveaux.

## Préparer un autre plan

1. Dans **Programmeur → Grille de sélection et groupes…**, préparer une sélection ou rappeler un groupe. Vérifier l’ordre et le mode direct ou aveugle. Terminer ou annuler le tracé en attente.
2. Dans **Cellules…**, choisir **Parcours → Mixte**. Les champs d’ancres disparaissent. Le filtre vérifie chaque ID actif. Un seul ID incompatible bloque tout l’aperçu. **DIM** inclut un gradateur virtuel sur les profils additifs. **Tous** permet d’implanter des appareils qui n’ont aucun attribut commun.
3. Choisir le **Plan** local XY, XZ ou YZ, les pas et la tolérance en millimètres. **Estimer** se fonde sur les matrices entières. Si les positions se confondent, essayer **Ordre du fichier** et indiquer sa largeur. Régler les inversions, **Blocs par rangée** et **Écart**.
4. Laisser **Z cible** vide pour garder chaque ID sur son plan de grille actuel. Saisir un nombre de 0 à 65 535 pour tout réunir sur ce plan. Le Z d’une projection XZ ou YZ sert à calculer la rangée à partir des positions physiques locales. **Z cible** choisit indépendamment le plan de la grille logique.
5. Choisir **Aperçu**. Le dessin superpose les plans Z. Les cases individuelles ont une bordure dorée quand la place le permet. La liste donne l’ordre, l’ancre, l’ID, le rang du pixel ou le rôle, puis X, Y et Z. Les ID simples ont leur propre numéro comme repère. Un clic sur une case non vide rejoint son ID quel que soit son Z.
6. **Sélectionner…** demande confirmation. La commande unique `GRID MAP` remplace les positions et remet la répartition sur **Ordre**. Elle ne règle aucun niveau. **Annuler** dans l’historique retrouve l’ancienne grille et sa répartition. Utiliser **Z occupé** dans la grille pour passer d’un plan à l’autre.
7. Contrôler les valeurs proposées, choisir au besoin X, Y ou Z puis **Répartir**. Les extrêmes occupés déterminent la plage de l’axe, les trous intérieurs conservent leur place. **Appliquer le dégradé** peut modifier la lumière en direct. Le moteur refuse l’ensemble si un ID ne possède pas l’attribut. Pour retrouver la grille et sa répartition après réouverture, mémoriser un groupe et sauvegarder le spectacle.

## Ce qui détermine les cases

Chaque matrice dont au moins un pixel est actif réserve un rectangle complet. Chaque tête M5, commun M2 ou appareil simple actif réserve une case indépendante, sans position physique déduite. Une tête seule ne crée aucun rectangle de pixels. Les blocs suivent leur première apparition dans la sélection. Les pixels d’une même matrice retrouvent leur rectangle même si leurs ID sont entrecoupés d’autres appareils.

L’ordre du programmeur reste indépendant des coordonnées. L’inversion retourne les pixels dans leur rectangle complet. Les pixels omis réservent leur case même au bord ou quand ils ne possèdent pas l’attribut choisi. Une collision dans ce rectangle bloque la projection, y compris entre des plans Z distincts. Les autres parcours de [projection des cellules](grille-cellules.md) gardent leur fonctionnement, avec exclusion des commandes communes.

## Exemple vérifié

Deux [matrices M5](grille-tete.md) ont chacune trois pixels. Les ID 1 et 99 sont des appareils simples. La projection XY utilise des pas de 250 mm, une tolérance nulle, trois blocs par rangée et une case d’écart. Le champ **Z cible** reste vide.

| Ordre | ID | Rôle | X | Y | Z | DIM proposé sur X |
|---:|---:|---|---:|---:|---:|---:|
| 1 | 44 | Pixel 3 de 41 | 3 | 0 | 4 | 18 257 |
| 2 | 64 | Tête | 7 | 0 | 9 | 42 257 |
| 3 | 1 | Simple DIM16 | 9 | 0 | 4 | 54 257 |
| 4 | 67 | Pixel 3 de 64 | 3 | 2 | 8 | 18 257 |
| 5 | 41 | Tête | 7 | 2 | 0 | 42 257 |
| 6 | 42 | Pixel 1 de 41 | 0 | 0 | 9 | 257 |
| 7 | 99 | Simple PIXEL, DIM virtuel | 9 | 2 | 4 | 54 257 |

Avec les bornes 257 et 54 257 sur X, le pas est de 6 000 codes. Les pixels 43, 65 et 66 sont absents de la commande. Le pixel 43 garde sa programmation indépendante. Réunir ensuite les sept ID sur Z 65 535 laisse leurs niveaux inchangés.

## Limites et vérifications

Les lectures `SCENEGET` réutilisent les contrôles de [réadressage](grille-repatch.md). Pour inclure un départ M3 indépendant, cocher [Départs M3 isolés](grille-departs.md). Un ID absent, répété ou incompatible, une empreinte incohérente ou une case hors limites bloque le lot. La limite est de 1 024 ID actifs et de 1 024 emplacements de blocs à projeter, pixels omis compris. Les trous géométriques ne consomment aucun ID. Les liens CELL ne fournissent aucune position.

L’aperçu et les changements de plan restent locaux. La confirmation vérifie la sélection, les réglages, les appareils concernés, la session et la révision avant un seul envoi. Une écriture refusée ne se répète pas. Le banc synthétique compare les 512 octets des univers 2, 3 et 9 au même instant sur le témoin du moteur privé. Il exerce également le retour d’aveugle, la concurrence, les six thèmes Tk masqués et la collision entre deux pages de patch.

```sh
export TMPDIR="$PWD/.tmp"
python3 -B tests/grille_mixte.py -v
```
