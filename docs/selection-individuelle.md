# Parcourir une sélection avec Previous, Next et Set

Sur la surface, les touches isolées `Previous` ou `Prev`, `Next` ou `N` et `Set` concernent les projecteurs. **`NEXT 2` conserve sa fonction de conduite et avance la séquence 2.** Les ordres natifs `SET DIM 32768`, `SET PAN 0 THRU 65535` et `SET DIM BY 100` restent des éditions de niveaux.

## Essai avec quatre projecteurs

Avec les appareils 1 à 4 patchés, envoyer chaque ligne séparément.

| Saisie | Appareils sélectionnés | Résultat |
| --- | --- | --- |
| `4 + 2 + 1 + 3` | 4, 2, 1, 3 | Mémorise l’ordre de travail. |
| `Next` | 4 | Commence par le premier de la liste. |
| `At 40` | 4 | Écrit 40 % sur 4. |
| `Prev` | 3 | Revient au dernier en bouclant. |
| `At 75` | 3 | Écrit 75 % sur 3. |
| `Set` | 4, 2, 1, 3 | Rétablit la sélection complète en gardant les niveaux. |
| `Set` | 3 | Réactive le dernier rang. |
| `Next` | 4 | Reprend le parcours. |

Le geste de référence est décrit par les touches [Prev](https://help.malighting.com/grandMA3/2.5/HTML/key_prev.html), [Next](https://help.malighting.com/grandMA3/2.5/HTML/key_next.html) et [Set](https://help.malighting.com/grandMA3/2.5/HTML/key_set.html). Le manuel 2.5 illustre le retour à la sélection complète puis la réactivation du rang dans [MAtricks and Shuffle](https://help.malighting.com/grandMA3/2.5/HTML/matricks.html). La saisie locale `Set` seule reprend ici le geste de la touche physique. L’édition générale de propriétés du [mot-clé Set](https://help.malighting.com/grandMA3/2.5/HTML/keyword_set.html) est hors périmètre.

## Choix de parcours dans Lanterne

- Sans sélection, [Next](https://help.malighting.com/grandMA3/2.5/HTML/keyword_next.html) prend le plus petit identifiant patché et [Previous](https://help.malighting.com/grandMA3/2.5/HTML/keyword_previous.html) le plus grand. Un appareil sélectionné seul, en dehors d’un parcours mémorisé, conduit à l’identifiant suivant ou précédent dans tout le patch. Les numéros absents sont sautés.
- Sur une sélection multiple, le moteur parcourt les rangs occupés de la [grille de sélection](grille.md). La première pression de Next va au premier rang, celle de Previous au dernier. Le parcours boucle aux deux extrémités. Un seul appareil dans un rang reste lié à sa sélection d’origine.
- `Set` alterne entre le rang et la sélection complète. Une flèche pendant que la sélection complète est rétablie repart du rang conservé, un pas plus loin. Les gestes n’écrivent aucun niveau et ne lancent aucune cue. Comme pour tout changement de sélection, une identification temporaire `HIGHLIGHT` est relâchée si les appareils ou leur ordre changent. Elle ne se réactive pas automatiquement.
- Un patch vide, un seul appareil déjà sélectionné dans un patch à un appareil ou une distribution sans deuxième rang empêchent le déplacement. Sans parcours mémorisé, `Set` est refusé. Ces refus ne créent aucune entrée dans l’historique.

## Travailler par rang

L’ordre de sélection définit les rangs par défaut. Pour travailler par colonnes, utiliser une distribution explicite.

```text
GRID MAP 4:0:3 2:0:5 1:10:0 3:10:1
DISTRIBUTE X
Next
Next
Set
```

Les deux appuis sélectionnent d’abord 4 et 2, puis 1 et 3. Le déplacement ignore les neuf colonnes vides. La grille entière conserve ses écarts pour les rampes de valeurs. Les coordonnées explicites des appareils restent présentes dans le rang isolé. Sa répartition locale suit l’ordre des membres. Au retour, `Set` restitue exactement la grille, les positions, l’ordre et la distribution d’origine.

Les axes X, Y et Z, les blocs, les groupes, les ailes, le décalage et l’inversion suivent les calculs de `DISTRIBUTE`. Les appareils d’un même rang gardent leur ordre relatif. Il s’agit du modèle de répartition de Lanterne. Les autres options MAtricks, les temps et la navigation dans les étapes d’un phaser ne sont pas repris.

Le direct et l’aveugle mémorisent chacun leur parcours. Un rappel de groupe, une sélection explicite, une transformation de grille, une nouvelle distribution ou un effacement de sélection réussis abandonnent la mémoire du mode courant. Une consultation, une édition de niveau, un refus de commande ou `ClearActive` la conservent. `STOREGROUP` enregistre la sélection visible au moment du geste. Utiliser `Set` avant cet ordre pour mémoriser la sélection complète si un rang est actif.

## Intégration et suivi

Le module pur `ui/surface_individual.py` expose `individual_key(key, revision)` pour les touches et `translate_individual(text, revision)` pour une saisie. Seul `None` relaie la ligne originale au traducteur suivant. Une `ValueError` arrête la saisie. La révision entière provient de la dernière vue `SURFACE` valide de la connexion actuelle.

La surface envoie `GRIDEDIT rév SELECT INDIVIDUAL NEXT`, `PREVIOUS` ou `TOGGLE` en dernier mot. Après un refus de révision, actualiser et attendre un nouveau geste. Une reconnexion ne doit pas répéter une pression. Le moteur répond avec la commande `SELECT INDIVIDUAL …` réellement appliquée. Le journal enregistre cette commande sans la garde de révision. L’annulation, le rétablissement et la réouverture reconstruisent le parcours. Tous les postes qui relisent un tel journal doivent connaître cette syntaxe.

La consultation `PROGRAMMER INDIVIDUAL` restitue le mode `blind`, l’état du parcours `active`, la position mémorisée `index` à partir de 1, le nombre de rangs occupés `count`, le nombre d’appareils actuellement sélectionnés `selected` et la taille complète `total`. Sans mémoire, `index` et `count` valent 0. Cette activation concerne le parcours. L’activité des valeurs à enregistrer reste consultable avec [PROGRAMMER ACTIVE](gestes-programmeur.md).

## Vérifications locales

```sh
cargo test --offline --locked -j1 --test individual
python3 -I -S -B -X utf8 tests/surface_individual.py --engine target/debug/lanterne
```

Le test Python utilise par défaut le binaire sous `target/release`, avec le suffixe `.exe` sous Windows. Il envoie les gestes au moteur par ses flux standard, relit les vues et le journal complet et compare les 512 octets de deux univers avant et après les changements de sélection. Ces essais locaux n’exercent ni le bouton physique, ni l’interface graphique, ni le matériel de sortie.
