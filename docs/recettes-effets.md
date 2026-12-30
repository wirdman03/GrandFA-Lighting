# Comparer les effets locaux et hérités d’une recette

Lorsqu’un lien figé disparaît, une valeur préparée plus tôt peut redevenir visible. Deux postes ayant le même nombre de liens peuvent alors retrouver des effets différents. Le [partage de recettes](recettes-equipe.md) compare les programmes déjà présents avant chaque cue et ceux qui y sont écrits directement. Une saisie qui masque un lien reste dans le contrôle, tout comme le lien lui-même.

**Une cue contenant un phaser ou un motif local exige au minimum le lecteur `lanterne-recettes` version 5.** Utiliser l’interface et le moteur de la même livraison sur chaque poste. Un lecteur plus ancien refuse une version de fichier qu’il ne reconnaît pas.

| Contenu du lot | Format écrit et version minimale du lecteur |
| --- | --- |
| Aucun programme temporel sur les cibles vérifiées | 3 |
| Effets hérités uniquement | 4 |
| Au moins un effet local, avec ou sans héritage | 5 |
| Cues ou origines fractionnaires, ou page nécessitant des cues intercalées | 6 |
| [Simulation de fondu](recettes-fondu.md) incluse par **Exporter v7…** | 7 |

Le numéro de version le plus élevé applicable au lot détermine le format. Sans simulation, les fichiers des versions 3 à 6 restent identiques à ceux des versions précédentes. Les versions 1 et 2 restent refusées.

## Vérifier une proposition

1. Sur le poste source, prévisualiser les cues à recalculer et choisir **Exporter…**.
2. Sur le second poste, lire la même séquence, laisser le lot vide et choisir **Ouvrir un lot…**. Un écart sur une seule cue bloque tout le lot avant l’aperçu local. Le lecteur indique le numéro concerné.
3. Si les programmes concordent, vérifier le rendu séparément. Choisir **Retenir ce lot** puis **Prévisualiser le lot** avant toute confirmation de fusion. Ouvrir le fichier ne coche aucune cue.

Par exemple, la cue 107 lance un motif relatif sur DIM. La cue 205 doit perdre un lien absolu. Le poste destinataire conserve le même numéro de motif et remplace une rampe par une courbe sinusoïdale. Lanterne refuse la proposition pour la cue 205, même si la cue 5 du même lot concorde. Vérifier les pas du motif et son affectation en cue 107 avant de refaire le partage.

## Ce que Lanterne relit

Pour chaque couple appareil et attribut déjà couvert par le bilan, Lanterne retrouve la dernière écriture absolue et la dernière correction relative **avant** la cue choisie. La recherche suit le tracking de la séquence. Une valeur remplacée entre-temps ou située hors de ces cibles ne participe pas au contrôle. En mode isolé, aucune écriture antérieure n’est retenue.

Le contrôle local couvre aussi les saisies sans lien de recette sur la cue sélectionnée. Il reste actif en mode isolé.

| Programme local ou hérité | Données comparées |
| --- | --- |
| Phaser absolu | Deux niveaux, période en millisecondes, phase effective de l’appareil, largeur et mode CHASE ou SMOOTH |
| Motif absolu ou relatif | Numéro, couche, phase effective, départ, décalage entre rangs modulo 360°, horloge FREE, TC ou SYNC1 à SYNC16 |
| Pas du motif | Ordre, niveau ou correction signée, maintien, fondu et courbe |
| Horloge partagée | Groupe SYNC et vitesse programmée en pourcentage, y compris une vitesse nulle |

Le phaser conserve sa phase par appareil. Son ancien ordre de sélection ne peut pas en être déduit.

## Lire une collision

Dans la cue 205, l’appareil 2 possède un phaser absolu et un motif relatif sur DIM. Une recette propose un preset pour chacune des deux couches. **Détail des liens…** indique deux saisies conservées (`KEEP`) et le bilan compte deux collisions. Un changement de preset masqué, de courbe du motif ou de largeur du phaser suffit à refuser le lot.

La fusion du lot (`COOK … MERGE`) actualise les seuls liens figés. Les deux programmes restent en place. Un remplacement volontaire (`COOK … REPLACE CONFIRM`) effacerait toutes les saisies de cette cue, y compris celles qui ne masquent aucun lien. Le parcours de partage ne propose jamais cette commande.

La comparaison des programmes porte sur les données enregistrées. Elle ignore le temps écoulé, le départ réel d’un motif FREE, la position du timecode, la phase courante d’un groupe SYNC, les fondus en cours et les sorties. Elle ne prédit ni le niveau joué ni la synchronisation des postes. Le bouton **Fondu…** permet en complément de [comparer trois instants simulés](recettes-fondu.md).

## Lecture locale et limites

À partir de la version 4, le champ `effects` de chaque cue contient l’empreinte SHA-256 des programmes hérités. La version 5 y ajoute `direct` pour les programmes locaux. Chacun vaut `null` en l’absence de programme de cette catégorie sur la cue. Les empreintes prennent en compte l’appareil, l’attribut, la couche, l’affectation et les pas des motifs. Le champ `proof` couvre les anciennes et nouvelles liaisons, y compris sous les saisies. Le champ `tracking` garde l’origine des deux couches. Les pas restent sur les postes. Une empreinte ne prouve pas l’identité de l’auteur.

Le moteur lit une copie du journal à la révision locale. Les commandes privées conservent les paramètres de [COOKPROOF](recettes-equipe.md#relevé-des-valeurs).

- `CONTEXT` conserve son comportement antérieur et refuse un héritage temporel.
- `CONTEXTFX` ajoute les descriptions des effets aux mêmes pages de 32 cibles. Le préfixe `H` indique un phaser et `X` un motif.
- `STEPS <numéro>` demande les 2 à 64 pas d’un motif hérité sur la page courante. La réponse répète la révision, la cue, le début de page et le numéro du motif. Le décompte des champs inclut le marqueur `REL` s’il est présent.
- `LOCAL` reprend les pages de 64 règles et valeurs en autorisant les phasers et motifs dans la colonne des saisies. `LOCAL STEPS <numéro>` vérifie que le motif est écrit sur cette page.
- `INCOMING` lit les deux couches antérieures d’une cue qui comporte aussi des programmes locaux. `INCOMING STEPS <numéro>` limite la lecture des pas aux motifs hérités sur cette page. Les anciennes requêtes refusent encore une cue contenant un effet local.

Une lecture complète demande chaque motif distinct une seule fois, toutes cues, pages et origines confondues. Au-delà de **128 demandes supplémentaires**, réduire le lot. Une réponse incorrecte, une page manquante ou un changement de moteur ou de révision interrompt la lecture. Aucun ticket de fusion ne circule dans le fichier. Le journal du spectacle reste au même format.

## Vérifier hors plateau

Depuis la racine, avec Python et Tk disponibles, utiliser des moteurs privés et des fenêtres masquées.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo build --release --offline --locked -j1
cargo test --offline --locked -j1 --test recipe_direct --test recipe_effects --test recipe_proof --test recipe_batch
python3 -B tests/recipe_effects.py -v
python3 -B tests/recipe_direct.py -v
```
