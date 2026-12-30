# Retrouver les mêmes niveaux après un changement de profil

**Une lecture ne peut traverser une annulation que si ses attributs existent encore.** Enlever par annulation le mode qui avait ajouté PAN arrête la séquence qui utilisait ce PAN. Les autres séquences compatibles continuent. Rétablir le mode ou remettre le même projecteur sur une autre adresse ne relance aucune cue. Un GO ou un départ programmé reste nécessaire.

## Ce qui suit le projecteur

- L’identité d’une valeur est le numéro du projecteur, l’attribut logique et la couche absolue ou relative. Le changement de mode peut déplacer ou inverser les octets fort et fin, et modifier la résolution si le patch et les entrées le permettent. Le moteur conserve les niveaux logiques et la sélection, y compris son ordre et sa grille. Les contrôles habituels de collision, d’entrée, de géométrie et de compatibilité restent applicables.
- Une [palette](palettes.md) rappelée par `APPLYPALETTE 9` dépose des références aux presets et leurs décalages. Avec `COPY`, elle dépose les nombres déjà résolus. Une correction relative copiée reste une correction. Elle s’ajoute à la base qui lui est fournie. La copie ne suit plus les modifications du preset.
- Une [recette figée](recettes.md) conserve les couples projecteur et preset avec leur décalage. Modifier la valeur d’un preset atteint ses références, y compris en lecture. Changer un groupe rend le calcul périmé si les liens produits changent. La [fusion du lot](recettes-lots.md) renouvelle les liens figés des seules cues indiquées. Elle garde les valeurs manuelles des deux couches, même si elles cachent un lien. Elle ne reprogramme pas la cible déjà lancée.
- `TRACKVIEW` décrit les expressions de la feuille pour une prochaine lecture. `REFS` distingue les liens des lignes, ceux qui sont figés, ceux des saisies et ceux de la lecture en cours. Pour deux pistes dirigées vers un même preset par une édition, `UNDO` retrouve le lien de chaque piste avant cette édition. Si un nouveau GO est intervenu, sa capture fait foi. Elle peut avoir démarré directement sur le preset de destination.
- Le changement de profil, l’édition de presets et la fusion possèdent des confirmations distinctes. Après changement de révision, il faut refaire la revue. Remplacer le numéro de révision dans une ancienne commande ne réhabilite pas le ticket. Un seul `UNDO` couvre la fusion de tout le lot.

## Cas témoin sur quatre appareils

Le scénario Rust écrit deux journaux successifs puis relit la version précédente `show.journal.bak` sans toucher à la plus récente. Les appareils 1 et 3 partent tous deux de la même palette. Le 1 est lié et le 3 a reçu une copie locale. La recette figée de 4:5 utilisait le groupe 7 dans l’ordre 3, 2. Le groupe est maintenant dans l’ordre 4, 3. La position des appareils dans la grille fait partie du contrôle.

| Appareil | Univers | DIM fort, fin | PAN fort, fin |
| --- | --- | --- | --- |
| 1 | 3 | 505, 511 | 506, 512 |
| 2 | 9 | 511, 508 | 506, 512 |
| 3 | 3 | 19, 16 | 21, 18 |
| 4 | 9 | 2, 6 | 8, 4 |

Les adresses sont numérotées à partir de 1. Les deux trames de 512 octets sont comparées en totalité, y compris les trous. Les couples ci-dessous expriment DIM puis PAN après correction relative, en codes 16 bits. Le test n’active ni calibration ni réduction de master.

| Étape | Appareil 1 | Appareil 2 | Appareil 3 | Appareil 4 |
| --- | --- | --- | --- | --- |
| GO 4:5 avant et après changement de mode | 21 010, 9 300 | 20 990, 9 360 | 21 010, 9 300 | 19 000, 30 600 |
| P1 vers P3, P2 vers P4 et P8 à 41 000 | 41 010, 30 600 | 40 990, 30 660 | 21 010, 9 300 | 19 000, 30 600 |
| Fusion des cues 4:9 et 4:5, sans relance | 41 010, 30 600 | 40 990, 30 660 | 21 010, 9 300 | 19 000, 30 600 |
| Nouveau GO 4:5 ou GO 4:9 sur la copie rouverte | 41 010, 30 600 | 7 000, 6 490 | 21 010, 9 300 | 40 990, 30 660 |
| GO 4:12, exclue du lot | 41 010, 30 600 | 40 990, 30 660 | 21 010, 9 300 | 40 990, 30 660 |

Le preset PAN absolu P1 vaut 10 000 et le relatif P2 vaut −800. Pour la copie locale du 3, les décalages de palette donnent 10 120 et −820. La somme reste 9 300. Pour une nouvelle cible de recette après réaffectation, P3 vaut 30 000 avec un décalage de 200 et P4 vaut 500 avec un décalage de −40. On obtient 30 660. Le projecteur 2 retiré du groupe retrouve les 6 400 et +90 de 4:2 par tracking. En 4:12 ses anciennes lignes figées s’imposent à nouveau, tandis que le 4 hérite de 4:9.

## Pourquoi contrôler la présence de chaque attribut

Le défaut apparaît quand une ancienne cue DIM existe avant un enrichissement du mode. Un preset PAN préexistant est ajouté à la cue par une recette puis lancé. Une première annulation enlève l’édition de la cue. Le moteur garde légitimement la cible live, puisque le PAN existe encore. L’annulation suivante retire PAN du profil. L’ancien contrôle de transfert ne vérifiait que le numéro du projecteur. Un nouvel ajout de PAN faisait alors réapparaître le niveau capturé sans lancement.

Le transfert vérifie désormais la présence de chaque attribut demandé, en tenant compte du gradateur virtuel. Comme pour un preset disparu, une seule cible absente empêche de transférer la **lecture entière de cette séquence**, y compris son DIM. Pour un `STOP` progressif déjà enregistré, les enveloppes de retrait sont indépendantes. Seules celles dont la clé ou la séquence n’existe plus sont abandonnées. Ainsi DIM peut poursuivre son fondu sans faire ressortir PAN au retour du profil. Ce contrôle porte uniquement sur le transfert du direct entre éditions. Le format du journal et les règles du GO restent inchangés.

## Vérifier sur données synthétiques

Depuis la racine du projet, avec un dossier temporaire local au projet et les outils Rust déjà installés, lancer les commandes suivantes.

~~~sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=2
cargo test --offline --locked -j2 --test recettes_profils --test recipes --test recipe_batch --test profile_exchange --test palettes --test preset_refs --test preset_batch --test tracking_view
cargo build --offline --locked -j2 --release
python3 -B tests/recettes_profils.py
~~~

Les essais Rust comparent également l’horloge d’un retrait de 1 000 ms et le retour à une résolution différente avec un gradateur virtuel. Le scénario du pupitre exerce le processus privé par ses tubes, avec `RECOVERY CHECK`, `RECOVERY APPLY`, `PATCHEDIT`, `REFEDIT`, `COOKPLAN` et `COOKMERGE`. Il vérifie le point de retour, les confirmations périmées, les trames et les déclenchements du simulateur. Aucun équipement, logiciel vidéo ou protocole de sortie n’est requis.
