# Gestes du programmeur

Le module de saisie complète les [commandes de surface](commandes-surface.md). Il transforme une expression en une commande Lanterne. Les exemples supposent des projecteurs patchés avec un dimmer. **En direct, une correction ou un vidage du programmeur peut changer immédiatement la lumière.**

## Blind et Preview

Sur le pupitre, **Blind** ou la commande `Blind On` masque en sortie les valeurs absolues, corrections et effets du programmeur. La sélection reste en place. Modifie les valeurs, vérifie les saisies et quitte avec **Blind**, `Blind Off` ou `Off Blind`. La sortie reprend le programmeur modifié, au point atteint par ses effets et fondus. Les cues continuent pendant Blind. Les valeurs affichées dans la commande et la sortie peuvent donc différer. Ce geste suit le principe [Blind en 2.5](https://help.malighting.com/grandMA3/2.5/HTML/keyword_blind.html).

**Blind ne coupe ni les sorties ni les autres sources.** Une cue, une entrée et un canal forcé peuvent rester visibles. Évite de modifier des objets partagés avec une conduite en cours pendant la préparation.

Pour retrouver l’ancienne seconde mémoire indépendante de Lanterne, utilise `Preview On` puis `Preview Off` sur le pupitre. Elle garde sa propre sélection et ses valeurs. Le programmeur direct continue à sortir. Les deux modes sont exclusifs. Le protocole moteur conserve `BLIND ON` et `BLIND OFF` pour cette seconde mémoire et les anciens journaux. Le nouveau geste passe par `PROGEDIT <révision> PROGMUTE ON|OFF`. Les journaux qui le contiennent exigent un moteur compatible. Les anciens programmes sur le tube de commande conservent le comportement historique.

## Effacer par étapes

Sur la ligne de commande du pupitre, `Clear` et `Cl` correspondent tous deux à un appui court, quelle que soit la casse. Le moteur choisit l’étape à la réception de `CLEAR STEP`. Utiliser `ClearAll` ou maintenir la touche pour tout vider. Le protocole natif et les journaux antérieurs conservent le sens immédiat de `CLEAR`.

| État au moment du geste | Effet de `Clear` ou `Cl` | Commande explicite de même effet |
| --- | --- | --- |
| Des appareils sont sélectionnés | Relâche la sélection et sa grille. Les valeurs restent disponibles. | `ClearSelection`, `CS`, `Clears` |
| Sélection vide et valeurs actives | Désactive les valeurs en conservant leur rendu. | `ClearActive`, `Ca`, `Clearac` |
| Il reste des valeurs inactives ou une correction directe | Vide le programmeur courant. Les autres sources reprennent selon le mixage Lanterne. | `ClearAll`, `Cleara` |
| Programmeur vide | Refuse le geste sans ajouter d’entrée à l’historique. | |

`ClearActive` conserve la sélection, même si elle est encore présente. Sans aucune valeur active, cette commande est refusée. `At 0` écrit un niveau actif à zéro. La désactivation conserve les liens aux presets et les effets en mouvement. Modifier ensuite un niveau réactive uniquement l’attribut et la couche touchés. Un changement du preset lié garde l’activité existante.

Cette progression et le maintien pour vider correspondent aux [gestes documentés en 2.5](https://help.malighting.com/grandMA3/2.5/HTML/qsg_control_fixtures.html). Les formes abrégées suivent [Clear](https://help.malighting.com/grandMA3/2.5/HTML/keyword_clear.html), [ClearSelection](https://help.malighting.com/grandMA3/2.5/HTML/keyword_clear_selection.html), [ClearActive](https://help.malighting.com/grandMA3/2.5/HTML/keyword_clear_active.html) et [ClearAll](https://help.malighting.com/grandMA3/2.5/HTML/keyword_clear_all.html). Le [manuel du programmeur](https://help.malighting.com/grandMA3/2.5/HTML/operate_programmer.html) distingue l’activité pour le stockage et la contribution à la sortie. Lanterne conserve ses règles existantes de priorité et de mixage.

## Sélection et corrections

| Saisie | Effet dans Lanterne |
| --- | --- |
| `4+2+1+3 A 20 T 80` | Dans cet ordre, répartit 20, 40, 60 puis 80 % sur les quatre dimmers. |
| `Fi 4 T 1 - 2 + 2 + 4` | Obtient 4, 3, 1, 2. Le retrait puis l’ajout déplace 2 à la fin. Le doublon 4 garde sa place. |
| `+ Fixture 5 Thru 7` ou `- F 5 T 7` | Ajoute ou retire ces numéros de la sélection actuelle. |
| `Group 1 - Fixture 3 At + 5` | Rappelle le groupe, retire 3 et augmente les niveaux restants de 5 points. |
| `A - 10`, `At +` | Retire 10 points ou ajoute 1 point. |
| `1+3 Fu`, `A 0` | Met 1 et 3 à 100 %, puis la sélection à 0 % si les deux saisies sont exécutées dans cet ordre. |

Le numéro initial désigne toujours un projecteur. Les raccourcis suivent [Fixture](https://help.malighting.com/grandMA3/2.5/HTML/keyword_fixture.html) (`F`, `Fi`), [Group](https://help.malighting.com/grandMA3/2.5/HTML/keyword_group.html) (`G`), [Thru](https://help.malighting.com/grandMA3/2.5/HTML/keyword_thru.html) (`T`), [At](https://help.malighting.com/grandMA3/2.5/HTML/keyword_at.html) (`A`) et [Full](https://help.malighting.com/grandMA3/2.5/HTML/keyword_full.html) (`Fu`). Les exemples de listes et de corrections suivent les signes [plus](https://help.malighting.com/grandMA3/2.5/HTML/keyword_plus.html) et [moins](https://help.malighting.com/grandMA3/2.5/HTML/keyword_minus.html).

- Saisir les numéros de 1 à 65535. Utiliser les deux bornes d’une plage. Les numéros peuvent être hors ordre, les plages descendantes ou les listes superposées. Un groupe seul rappelle sa grille. L’ajout ou le retrait d’appareils reconstruit une grille linéaire. Après un groupe, écrire explicitement `Fixture` ou `F` avant le premier numéro ajouté ou retiré. La combinaison de plusieurs groupes et les sous-projecteurs ne sont pas pris en charge.
- Séparer le signe du nombre pour une correction. `At -10` a un sens absolu dans la syntaxe de référence. Les formes compactes `At -10`, `At +5` et la correction incomplète `At -` sont refusées ici. La valeur va de 0 à 100 avec trois décimales au plus. Chaque pas est arrondi en 16 bits au plus proche, égalité vers le haut, puis appliqué séparément à chaque dimmer avec saturation entre 0 et 65535. Les arrondis se cumulent.
- Chaque appareil doit déjà avoir un **DIM absolu fixe dans le programmeur courant**. Une valeur désactivée peut être réutilisée. Si un niveau manque, reste lié ou est animé, toute la saisie est refusée. Un niveau de lecture seul ne fournit aucune base. Utiliser explicitement `At 40` ou la copie native `USE 2 COPY` pour un preset de dimmer avant la correction. Ces règles évitent de figer un effet ou de dépendre d’un instant de lecture lors de la réouverture.
- `At + 5` produit `SET DIM BY 3277`. La couche relative native `ADJUST` et la correction directe `REL` restent indépendantes. La somme finale des contributions peut donc différer du niveau absolu édité.

## Vérifier ce qui sera enregistré

`PROGRAMMER` continue à afficher les valeurs actives et inactives. `PROGRAMMER ACTIVE` donne le mode aveugle, la taille de la sélection, les nombres de couches absolues et relatives actives, le total des couches inactives et le prochain geste (`SELECTION`, `ACTIVE`, `ALL` ou `EMPTY`).

`PROGRAMMER CAPTURE` affiche les valeurs actives susceptibles d’être écrites par `STORE`, `UPDATE` et `ONLY`. La lecture se fait par pages de 128 lignes au plus. `PROGRAMMER CAPTURE 128 7` demande la page suivante avec le repère `#7`. Les colonnes suivent le format de `PROGRAMMER`. La correction directe `REL` est exclue. La vue décrit les couches que le programmeur fournira à la cue. Elle ne réserve aucune révision et ne prédit ni le tracking ni la sortie finale. Relire après une autre modification.

Une cue ne peut être enregistrée sans valeur active. `ONLY` protège la cue suivante pour les seules couches touchées. Le journal restitue les sélections, corrections et désactivations. La pile de rétablissement reste propre à la session en cours. Les nouvelles commandes du journal exigent un moteur qui les reconnaît sur chaque poste de relecture.

## Intégration et vérification

Appeler `translate_programmer(text, sequence)` de `ui/surface_programmer.py` avant `surface_commands.translate`. Sur `None`, transmettre le texte original au traducteur suivant, puis au contrôleur natif si nécessaire. Sur `ValueError`, afficher le refus et arrêter. Ne retraduire aucune sortie. Les commandes natives `CLEAR STEP`, `CLEAR ACTIVE`, `GROUP n`, `SELECT`, `SET`, `STORE` et les commandes de conduite restent sur leur trajet existant. La touche courte peut envoyer la constante `CLEAR_STEP`, le maintien une seule commande `CLEAR`. Le module ne gère ni les événements de touche ni le délai de maintien.

La saisie tient sur une ligne ASCII de 4096 caractères au maximum. La sélection cumulée est bornée à 131070 numéros avant dédoublonnage. Une saisie composée devient un seul `BATCH` d’au plus 64 opérations et 4096 caractères. Les séparateurs de commandes saisis, adresses externes et retours à la ligne sont refusés dans les expressions traduites. L’échec d’une opération conserve la sélection, les valeurs et les rétablissements antérieurs.

```sh
cargo test --locked --offline -j1 --test programmer_activity
python3 -I -S -B -X utf8 tests/surface_programmer.py --engine target/debug/lanterne
```

Le test Python utilise le binaire de production local par défaut sans `--engine`. Sous Windows, préciser le chemin du fichier `lanterne.exe` pour une autre compilation. Les tests utilisent des spectacles synthétiques et les flux standard du moteur. Ils relisent le journal et comparent les 512 octets des univers 3 et 9 avec des valeurs attendues fixées indépendamment. Ils ne sollicitent ni matériel, ni logiciel tiers, ni interface graphique.

## Révision des gestes traduits

La validation de la ligne de commande transforme les gestes de sélection, de niveau, de groupe et de cue en une commande `SURFEDIT <révision> <commande>`. Une confirmation d’enregistrement conserve la révision initiale. Si quelqu’un change la sélection ou le spectacle pendant la confirmation, l’enregistrement est annulé. Relire la feuille avant de valider une nouvelle demande. La surface ne rejoue pas automatiquement un enregistrement refusé.

Le propriétaire du journal accepte `SELECT`, `GROUP`, `SET`, `CLEAR`, `STOREGROUP`, `STORE` et les lots composés exclusivement de sélections et de niveaux (`SELECT`, `GROUP`, `SET`). Il contrôle le numéro affiché avant de traiter le geste. Le journal ne mémorise que la commande intérieure. La révision concerne les éditions du spectacle. L’avancement d’une lecture ne la change pas à lui seul. Les commandes natives saisies directement gardent leur traitement habituel.

Le test `python3 -B tests/surface_revision.py` force des changements entre lecture et validation, un lot partiellement invalide et une réouverture. Il compare les 512 octets des univers simulés 3 et 9.
