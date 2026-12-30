# Afficher 48 cases de pools

Le [relevé de conduite](lecture-surface.md) conserve son format à 12 cases.
Pour lire 48 cases en une seule demande, ajouter le suffixe exact ` POOLS 48`.

```text
SURFACE 61 7 0 1 42 0
SURFACE 62 7 0 1 42 0 POOLS 48
```

Le premier relevé couvre les numéros 1 à 12, le second les numéros 1 à 48.
Chaque case donne le groupe, le preset et la séquence portant le même numéro.
Les deux relevés incluent les mêmes fenêtres de 16 appareils et de 8 cues.
La lecture utilise l’instant et la révision de la demande. Elle ne déclenche
aucune commande supplémentaire, écriture du spectacle, avancée du timecode
ou consommation des départs en attente.

## Valider la page reçue

Seule la réponse étendue ajoute `pools=48` immédiatement après `cue_start`
et avant `activity`. Les lignes `P@` restent consécutives dans le même format.
Leur nombre vaut `min(largeur, 65536 − base)`. À partir de 65 488, la page
étendue contient encore 48 cases. À partir de 65 535, les deux formats
n’en contiennent qu’une. Le champ de largeur permet alors de distinguer
les réponses.

```python
from ui import surface_data

page = surface_data.parse(message, 62, 7, 0, 1, 42, 0,
                          pool_count=surface_data.WIDE_POOLS)
```

Garder la largeur de la demande avec le tag et les cinq paramètres jusqu’à
réception. Le lecteur accepte seulement les entiers 12 et 48. Il vérifie
aussi le nombre de cases, les numéros successifs et la cohérence des cues
lorsque la séquence de la feuille figure dans la page. Une réponse incomplète,
associée à une autre demande ou d’une autre largeur lève `ValueError`.

La requête canonique la plus longue occupe 67 octets avant sa fin de ligne.
Le frontal texte conserve sa normalisation habituelle de la casse et des
espaces extérieurs. Le moteur vérifie la forme canonique reçue. Un suffixe
`POOLS 12`, une largeur différente, des chiffres non canoniques, un champ
de trop ou une commande accolée sont refusés. Pour demander 12 cases, omettre
le suffixe et conserver l’appel historique du lecteur.

## Budget physique

Les réponses sont ASCII, y compris les noms UTF-8 transmis en hexadécimal.
Le calcul inclut le préfixe de succès, chaque espace et une fin de ligne CRLF.

| Partie | Quantité | Octets par élément | Total |
|---|---:|---:|---:|
| En-tête avec `OK`, marqueurs et programmeur | 1 | 503 | 503 |
| Appareil avec 7 niveaux de 5 chiffres | 16 | 67 | 1 072 |
| Case avec `REL:TILTSPEED` et valeur −65 535 | 48 | 47 | 2 256 |
| Cue avec nom de 80 octets, trois durées et repère vidéo | 8 | 208 | 1 664 |
| Fin de ligne | 1 | 2 | 2 |
| **Maximum majoré** | | | **5 497** |

Cette borne additionne des largeurs indépendantes. Un début de page à cinq
chiffres exclut des appareils dans un univers de 512 adresses. La forme
synthétique maximale acceptée par le lecteur atteint 5 495 octets avec
un début à trois chiffres. Le spectacle dense du test Rust produit 5 020
octets, avec 48 séquences actives. Le moteur refuse toute réponse qui
atteindrait 8 192 octets au lieu d’en couper la fin.

## Contrôles locaux

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0 PYTHONDONTWRITEBYTECODE=1
cargo build -j1 --offline --locked --bin lanterne
cargo test -j1 --offline --locked --test surface_data --test surface_layers \
  --test programmer_activity --test program_clock -- --nocapture --test-threads=1
python3 -B tests/surface_data.py -v
```

Le banc Python choisit le binaire optimisé s’il existe, sinon celui de
développement. Il vérifie une série de 128 lectures mélangées, les réponses
denses du moteur par flux standard et les lecteurs de rattachement avec
des fragments en mémoire de 347 octets. Aucun port de sortie n’est armé.
Ces doubles de transport ne constituent pas un essai de rattachement
sur un second système.
