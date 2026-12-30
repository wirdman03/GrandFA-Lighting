# Retrouver les recettes liées sur plusieurs pages

Après avoir modifié un groupe, comment retrouver les autres cues qui utilisent les mêmes groupes et presets ? Le [bilan du lot](recettes-lots-ui.md) compte les effets par cue. **Dépendances…** permet de suivre le chemin entre les lignes et de garder les choix des autres pages.

## Examiner les lignes avant de choisir

1. Ouvrir **Programmeur → Recettes de cue… → Lot de cues…**. Sélectionner une cue puis **Dépendances…** avant de prévisualiser le lot.
2. Choisir de 1 à 8 pages consécutives et appuyer sur **Lire**. Les pages contiennent jusqu’à 32 cues, dans leur ordre réel. Le numéro d’une cue peut être très différent de son rang.
3. Saisir par exemple `C5` pour partir de toutes les lignes de la cue 5, `G8` pour le groupe 8 ou `P7` pour le preset 7. Utiliser **Rechercher** ou Entrée. Une fois les pages chargées, changer le point de départ ou le filtre ne demande aucune lecture au moteur.
4. Choisir une cue dans la table, puis une ligne en bas à gauche. À droite, le chemin indique pour chaque étape la page, la cue et la ligne. **Directe** signifie qu’au moins une ligne mentionne le point de départ. **Cascade** indique un lien indirect par un ou plusieurs groupes et presets partagés.
5. **Voir la cue** ramène à la bonne page du bilan. Utiliser **Détail des liens…** pour contrôler les appareils, attributs et couches avant toute décision. **Retour au bilan** puis **Dépendances…** retrouve la recherche.

**Liées** compte uniquement les lignes trouvées. Les ajouts, modifications, retraits et masquages portent sur la cue entière. Le filtre **Masquées** repère une proposition sous une saisie manuelle. Une saisie peut aussi cacher le retrait d’un ancien lien. Le détail distingue ces deux situations. Chaque ligne retenue indique son décalage et sa couche absolue ou relative.

## Exemple sur trois pages

| Page | Cue et ligne | Règle | Chemin depuis G8 |
|---|---|---|---|
| 1 | C5 L1 | G8 et P7 | G8 → P7 |
| 2 | C105 L2 | G9 et P7 | P7 → G9 |
| 3 | C205 L3 | G9 et P10 | G9 → P10 |
| 3 | C205 L7 | G12 et P11 | Aucun par cette ligne |
| 3 | C206 L9 | G12 et P11 | Hors de cette recherche |

Le chemin décrit une dépendance possible. Il ne prouve ni la cause d’un changement ni sa propagation au rendu. Deux lignes présentes dans la même cue ne sont pas reliées pour cette seule raison. Dans le banc en conduite privée, C205 a une saisie qui masque P11. La recherche depuis G8 retrouve C205 via P10. Attribuer son masquage à P10 serait une erreur. En repartant de C205, les deux lignes deviennent des points de départ et C206 apparaît aussi.

La recherche utilise les lignes actuelles des pages lues. Les anciennes règles supprimées, les liens figés sans ligne, les valeurs héritées par tracking, les saisies isolées et la lecture en cours ne créent aucun chemin. Le bilan indique le nombre de cues figées sans ligne dans le périmètre. Une autre page peut relier des composantes séparées ici.

## Composer et vérifier le lot

**Cocher / retirer** modifie uniquement le choix local d’une cue à recalculer. **À cocher** permet de retrouver celles qui restent disponibles et **Cochées** celles déjà retenues parmi les résultats. Le compteur du lot inclut les choix extérieurs à la recherche. Il reste limité à 32 cues. **Arrêter** interrompt la lecture, **Fermer** quitte la recherche. Les deux conservent les choix valides.

**Prévisualiser le lot** ferme les dépendances et exige le contrôle habituel des numéros et de la révision avant confirmation. Seule la fusion explicite écrit au journal. Elle préserve les saisies manuelles et désarme les plans MIDI de cues. Une annulation couvre le lot entier.

## Contrôles et limites

La lecture utilise uniquement `COOKPAGE` puis `RECIPES` par tranches de 128 lignes et contrôle une nouvelle fois la première page demandée avant affichage. Une seule requête attend une réponse à la fois. Limites de 256 cues et de 8 192 lignes cumulées. Si la limite de lignes est dépassée, réduire le périmètre. Aucune liste partielle n’est publiée. Le délai est de 8 secondes par réponse et de 45 secondes pour la lecture complète.

Une édition, y compris un changement de profil ou une annulation, une révision incohérente, un délai expiré ou un moteur remplacé imposent de relire la séquence. Aucun calcul de fusion ni départ automatique. Les vérifications utilisent Tk masqué, des données synthétiques et le moteur privé optimisé sur tubes.

```sh
export TMPDIR="$PWD/.tmp"
python3 -B tests/recipe_dependencies_ui.py -v
python3 -B tests/recipe_dependencies_live.py -v
```
