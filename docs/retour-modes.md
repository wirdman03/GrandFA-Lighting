# Retrouver les canaux fins après retour sur copie

**Enregistrer un profil en 8 bits ne tronque pas les niveaux du spectacle.** Un attribut programmé reste sur 16 bits. Seul l’octet de sortie est quantifié. Si la calibration et les autres réglages sont conservés, retrouver un mode 16 bits et relancer la même conduite au même instant local doit retrouver chaque octet fin.

Pour contrôler un changement de mode sur une copie sans sortie armée, commencer par [le plan de patch](patch-lots.md). Vérifier les offsets fort et fin avec `PERSONALITY 65535`, puis le repos, les bornes et la courbe avec `CALIBRATION 65535 PAN`. Lire `TRACE 65535 PAN` pour distinguer la base, la correction signée, leurs propriétaires et la valeur finale. La dernière valeur reste sur 16 bits même dans un mode de sortie 8 bits.

Un [remplacement](remplacement.md) conserve les ID et leurs liens. Il peut réordonner les octets et ajouter des attributs. Il doit conserver les attributs existants, le caractère physique ou virtuel du gradateur et la largeur de chaque attribut relié à une entrée. Un [appareil M5](gdtf-tete-pixels.md) garde sa description importée. Pour le déplacer, inclure la tête et tous les pixels dans le même `MOVESET`.

## 52 attributs à l’adresse maximale

Le banc Rust crée un projecteur 65 535 et une sonde 1. La sonde au repos donne le code 4 660. Ses deux octets `12 34` deviennent `34 12` quand le mode inverse les offsets. L’autre appareil possède les 52 attributs de Lanterne. Le premier parcours distribue ses pistes sur huit séquences, le deuxième sur neuf. Cela couvre le rendu par parcours ordonné et celui par recherche individuelle. Pour chaque attribut, deux séquences différentes possèdent la base et la correction signée. Les 104 pistes sont liées à des presets.

| Date imposée | Édition | ID 65 535 | Sonde 1 |
|---:|---|---|---|
| 0 ms | Départs vers les cibles en 1 201 ms | U32 768, 1 à 512, 16 bits | U17, 511 et 512 |
| 232 ms | PROFILESET | U17, 410 à 512, 8 bits | U32 768, 511 et 512 |
| 301 ms | MOVESET puis première sauvegarde | U17, 3 à 105, 8 bits | U17, 1 et 2 |
| 545 ms | PROFILESET avec nouvel ordre des canaux | U17, 1 à 512, 16 bits | U32 768, 511 et 512 inversés |
| 638 ms | MOVESET puis seconde sauvegarde | U32 768, 1 à 512, 16 bits | U17, 511 et 512 inversés |
| 711 à 718 ms | Quatre UNDO puis quatre REDO | Toutes les dispositions | Mêmes permutations |
| 1 300 ms | STOP des lectures sur 997 ms | Retour aux repos | Position inchangée |
| 1 662 à 1 669 ms | Quatre UNDO puis quatre REDO | Retour toujours en cours | Mêmes permutations |

Les courbes et les bornes inversées s’appliquent avant l’encodage. Le gradateur subit aussi le grand master et l’inhibition du groupe. Les colonnes de droite permettent de contrôler les premières valeurs après relecture de la copie 8 bits. Les canaux sont numérotés à partir de 1, octet fort puis fin.

| Attribut | À 545 ms sur 16 bits | Octet sur la copie 8 bits | Nouveaux canaux 16 bits | À 1 201 ms |
|---|---:|---:|---|---:|
| PAN | 28 292 | 110 | 458 puis 82 | 20 869 |
| DIM | 942 | 4 | 424 puis 133 | 2 075 |
| LIME | 42 007 | 163 | 512 puis 1 | 37 873 |

Après la seconde sauvegarde, la copie `show.journal.bak` porte le mode 8 bits. Le test la rouvre sans activer de lecture. Il redonne les GO, refait les deux dernières éditions ensemble à 545 ms et enregistre un troisième fichier par création exclusive. Le fichier obtenu est identique octet par octet à la seconde sauvegarde. Les anciennes données restent présentes. Une fois cette nouvelle copie rouverte et relancée, modifier les presets PAN 104 et 204 donne 31 000 et −1 700 sans nouveau départ. Deux annulations retrouvent les niveaux du tableau.

## Deux têtes communes et leurs cellules

Quatre lectures alimentent les gradateurs, les corrections, les panoramiques et les couleurs à des vitesses différentes. Les chaînes `CELL` sont explicites, du parent vers le dernier pixel. Elles relient 2, 101, 102, 103 d’un côté et 3, 201, 202, 203 de l’autre. Chaque tête M5 partage le premier départ avec un pixel à gradateur physique. L’autre départ porte un pixel à gradateur virtuel dans l’univers voisin.

Les appareils indépendants 2 et 3 occupent d’abord les adresses 505 à 507 entre les profils de la tête et du premier pixel. Les trous **dans** un profil sont réservés. Ceux **entre** deux profils distincts restent utilisables par un autre appareil dans le moteur. Le parcours contrôle ces deux cas puis exécute les opérations suivantes à 78 et 149 ms.

~~~text
PROFILESET 2:4:7:DIM=6+2,PAN=1+4,TILT=5 3:3:7:R=6+2,G=1+4,B=5,W=7
MOVESET 103:3:1 2:3:494 202:3:508 101:4:500 203:4:1 201:3:500 3:4:493 102:4:508
~~~

La courbe de sortie du 2 ramène son propre gradateur à zéro. Ses enfants restent commandés par son intensité brute. L’exemption du 203 retire le grand master et laisse active son inhibition. Le [calcul des parents](fixtures.md) commence par le plus proche. Les valeurs sont arrondies après chaque multiplication.

| Univers après échange, à 1 000 ms | Canaux 1 à 5 | Canaux 500 à 512 |
|---|---|---|
| 3 | `08 00 1D 0E 7E` | `A7 7F 00 40 C6 00 00 00 52 7F 00 32 C6` |
| 4 | `72 10 08 0C 23` | `F4 7F 00 40 C6 00 00 00 6E 80 00 6A 6A` |

Deux annulations puis deux rétablissements traversent les quatre lectures. Entre les deux annulations, des essais de déplacement incomplet, de break décalé, de profil importé remplacé, de perte d’attribut, de changement de gradateur virtuel, de collision et de cycle sont refusés. Le test compare les deux piles d’historique, le journal, la scène et les trames. Une [copie de calibration](calibration-lots.md) entre tête et pixel ou entre deux sources différentes est refusée malgré des canaux PAN identiques.

## Rouge additif et filtres soustractifs

Une trame ArtDmx construite en mémoire donne à 10 ms les quatre octets `32 17 CA FE` sur les canaux 509 à 512 de l’univers 31. Le cyan C lit les deux premiers et le gradateur parent les deux suivants. Le changement de mode déplace les sorties tout en conservant ces adresses d’entrée. Il porte Y de 8 à 16 bits et ajoute un canal M sans programmation. Le rouge suit le gradateur virtuel, tandis que les filtres C et Y restent indépendants de ce gradateur. La calibration inverse C.

| Date | Intervention ou état | DIM parent brut | Rouge final | Cyan final |
|---:|---|---:|---:|---:|
| 209 ms | Changement de mode pendant le maintien | 51 966 | 19 359 | 52 712 |
| 410 ms | Milieu du retour à la conduite | 26 969 | 10 047 | 38 018 |
| 609 ms | Dernier rétablissement du patch | 2 096 | 781 | 23 397 |
| 610 ms | Fin de la restitution | 1 971 | 734 | 23 324 |

Le niveau de Y vaut 26 494. Les deux routes restent identiques pendant les annulations et les rétablissements. Au chargement à froid, leurs réglages reviennent sans le paquet. Une fois la route C retirée, le lien de gradateur suffit encore à refuser un déplacement sur l’univers 9 déclaré en renvoi vers 31.

## Rejouer sans périphérique

~~~sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked -j1 --test retour_modes -- --test-threads=1
cargo clippy --offline --locked -j1 --test retour_modes -- -D warnings
cargo test --offline --locked -j1 --test personalities --test fixtures --test profile_exchange --test head_pixels --test matrix_breaks --test grille_repatch --test recettes_profils --test routes -- --test-threads=1
~~~

Les trois parcours comparent 3 416 trames entières de 512 octets à 1 716 étapes, y compris les consultations à une même date avant et après édition. Le calcul de référence utilise ses propres arrondis et reconstruit l’ordre des octets depuis la sortie. Il vérifie aussi les indices annoncés par chaque lecture, même lorsque les octets valent zéro.

Le scénario vérifie les blocs M5 déjà décrits au moteur. Il ne valide pas l’import de fonctions conditionnelles GDTF, les poses imbriquées d’un fichier constructeur, une transmission réseau ou les mouvements d’un appareil physique. Aucun envoi vidéo ne résulte des liens de cue du banc.
