# Délais, pauses et changement de cible pendant la conduite

Ce contrôle associe [les temps par partie](parts.md), [l’origine des attributs](origine-cues.md), [la pause](pause-sequence.md), [la vitesse locale](vitesse-sequence.md) et [la reprise du pupitre](reconnexion.md). Les valeurs sont des codes DMX sur 16 bits. Le premier banc impose les dates au moteur. Le second lance un moteur privé et rattache le pupitre masqué au même processus.

## Deux lectures complémentaires

La feuille, les parties et les origines décrivent la version éditée du spectacle. La vue Vitesse décrit la lecture active. Une cue en pause peut donc afficher de nouveaux temps dans les parties et conserver sa progression initiale dans Vitesse.

* Chaque départ prélève séparément la valeur absolue et la correction signée sortantes à l’instant du geste. Une piste déjà présente conserve cette valeur pendant son nouveau délai. Une piste absente jusque-là n’entre dans le mélange qu’au terme du délai.
* Le temps individuel `KEY` remplace celui de la partie `PART`, qui remplace le temps commun `CUE`. La règle vaut aussi pour une valeur héritée. Les deux couches d’un même attribut partagent le même temps, mais gardent leurs origines propres. Un temps nul est prioritaire comme tout autre temps.
* Au départ, la durée de transition est le maximum des sommes délai + fondu des pistes réellement jouées. Les parties vides ne comptent pas. La modifier dans le spectacle ne reconstruit pas le fondu engagé. En revanche, le moteur relit l’attente `FOLLOW` et cherche le premier numéro supérieur au moment du départ automatique.
* La pause conserve les centièmes de milliseconde, y compris dans un délai ou dans l’attente finale. Une vitesse changée en pause s’applique à la reprise. `NEXT`, `BACK` ou `GO` réussis remplacent la cible, lèvent la pause et gardent la vitesse de la séquence. Un refus ne change rien. Les anciens jetons ne donnent plus de droit sur la nouvelle lecture.
* La consultation de la feuille, des parties, des origines ou de l’horloge et les gestes de pause et vitesse ne déclenchent aucune notification vidéo. Dans l’API Rust, un départ déjà produit reste disponible une fois pour son appelant. Dans le binaire, le moteur le prélève dès qu’il traite le départ. Un `FOLLOW` produit une seule notification à la première passe éligible.

## Cas de référence

La séquence 23 passe de la cue 10 à la cue 20. Les deux couches de DIM sont arrondies séparément. Le mot PAN a son octet fin avant l’octet fort. La partie 32 est vide, même lorsque sa durée dépasse celle de la cue.

| Attribut | Départ en cue 10 | Cible en cue 20 | Origine du temps | Délai | Fondu |
| --- | --- | --- | --- | --- | --- |
| DIM | 12 000 et −2 000 | 60 000 et −8 000 | Partie 3 | 200 ms | 1 200 ms |
| PAN | 6 000 | 46 000 | Individuel dans la partie 3 | 100 ms | 400 ms |
| TILT | 50 000 | 14 000 | Cue | 50 ms | 900 ms |

La transition prend 1 400 ms locales. À 137 %, après 249 ms réelles, le point joué est 341,13 ms. Une pause à cet instant affiche encore 1 059 ms de transition. La migration de la partie 3 vers 17, le déplacement de la cue 20 vers 22 et les annulations compatibles conservent le point. Avec une attente finale réglée à 157 ms, il reste 1 216 ms avant la suite. Après 700 ms de reprise à 157 %, le point est 1 440,13 ms. Une seconde pause permet de passer à 151 %. Le départ suivant est dû après 78 ms réelles, avec un reliquat de 0,91 ms locale. La cue 25 insérée avant 30 gagne alors la première place dans l’ordre de lecture.

Le changement de numéro d’une partie utilise un lot d’édition unique dans le spectacle synthétique. Il crée la nouvelle partie, déplace les clés concernées puis retire l’ancienne. Adapter les sélections et le libellé au contenu réel. Le changement d’adresse de la cue utilise `MOVECUE`. Une seule annulation rétablit l’ensemble des opérations réunies dans un même lot.

Les témoins d’origine vérifient aussi une insertion par copie, la matérialisation par `BLOCK` et le retour effectué par `ONLY` sur la voisine immédiate. La feuille expose les dernières expressions gagnantes, sans prétendre retrouver quelle action les a écrites. Une valeur locale égale à la valeur héritée apparaît comme une barrière. Si l’origine évolue, la même écriture peut redevenir une valeur locale. Les numéros d’origine suivent l’ordre et les adresses actuels.

Une seconde séquence prend la main sur la base DIM en HTP pendant la pause de la première. La correction signée reste portée par la séquence 23. Les deux attentes arrivent à terme à la même milliseconde réelle. Le moteur traite la séquence 7 puis la séquence 23, conserve les 0,88 ms locales de cette dernière et ne répète rien à la seconde passe au même instant.

## Reprendre la conduite

Le pupitre lit de nouveau les numéros actifs et la révision. Rouvrir la feuille de la séquence 23 pour récupérer le jeton courant, la phase locale, la vitesse, la pause et les décomptes. Choisir ensuite la cue active pour consulter ses parties et ses origines. Le détachement ne sauvegarde pas le spectacle et ne rejoue aucun geste. Une sauvegarde relue à froid restaure le spectacle à l’arrêt.

Le second banc utilise un dossier temporaire, des fenêtres masquées et le transport local du superviseur. Pour rendre la frappe indépendante de la vitesse d’affichage du pupitre, les fondus DIM et PAN durent ici 45 et 24 secondes. La cue 20 hérite du TILT et de la correction DIM de la cue 10. Le banc calcule les niveaux attendus à la position exacte observée en pause et les compare aux trames avant et après rattachement. Il contrôle la même lecture et les origines aux révisions 4 à 7.

Le simulateur vidéo interne répond sur la boucle locale IPv4. Aucune destination MadMapper n’est armée. Le banc relève les cinq accusés de départ manuel pour les liens 101, 201, 101, 201 et 251. Puis il vérifie que le départ automatique a porté le compteur à six et la cue vidéo à 301. Ce relevé ne démontre aucune réception par une application tierce.

## Reproduire

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=2
cargo test --offline --locked -j2 --test temps_conduite
cargo build --offline --locked --release -j2
python3 -B tests/temps_conduite.py
```
