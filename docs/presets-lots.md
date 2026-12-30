# Modifier plusieurs presets liés en une opération

Un lot peut relever plusieurs intensités, reprendre des valeurs du programmeur et remplacer des presets devenus inutiles. La prévisualisation indique les liens touchés, les valeurs avant et après et les éventuelles saturations. En cas de conflit, tous les presets, leurs liens et l’historique restent inchangés. Un seul `UNDO` annule le lot entier.

**Contrôler les pistes en cours avant de confirmer.** Un changement de cible ou de niveau peut modifier la sortie dès la trame suivante. Le mode direct est obligatoire pour préparer ou appliquer le lot, y compris lorsque les liens concernent uniquement le programmeur en aveugle.

## Exemple depuis un spectacle vide

Cette préparation crée un projecteur 16 bits, une cue à deux couches et une nouvelle intensité dans le programmeur direct.

~~~text
PATCH 1 1 1 DIM16
PRESET 1 DIM 10000
PRESET 2 REL DIM -1000
PRESET 3 REL DIM 4000
SELECT 1
USE 1 OFFSET 400
USE 2 OFFSET 10
STORE 1 0
CLEAR
GO 1
SELECT 1
SET DIM 20000
~~~

Demander au pupitre la reprise du niveau du projecteur 1 dans le preset 1 et le remplacement du preset 2 par le 3.

~~~text
REFPLAN 0 11 TAKE:1:1 RELINK:2:3
~~~

Le processus renvoie une ligne avec deux presets, deux liens de cue et deux liens en lecture.

~~~text
OK REFPLAN #11 start=0 total=4 live=2 count=2 plan=V:1:ABS:DIM:10000:20000,R:2:REL:DIM:-1000:3:4000 stats=1@0@0@1@0@0@1@2@0,2@0@0@1@0@0@1@2@0 1@MANUAL@1:1@1@400@10400@20400 2@MANUAL@1:1@1@10@-990@4010 1@LIVE@1:1@1@400@10400@20400 2@LIVE@1:1@1@10@-990@4010 playback=1:1 revision=11
~~~

Après vérification, recopier la révision, le repère de lecture et le contenu exact du champ `plan` dans la commande de confirmation.

~~~text
REFEDIT 11 1:1 PRESETLOT V:1:ABS:DIM:10000:20000,R:2:REL:DIM:-1000:3:4000
~~~

Le succès renvoie `OK PRESETLOT` suivi du même plan. Le programmeur conserve sa valeur fixe. Dans cet exemple, `CLEAR` la retire et révèle une intensité de 24 410, soit 20 400 en absolu et +4 010 en relatif. `CLEAR` constitue sa propre étape d’historique.

## Construire le lot

`REFPLAN début tag opération…` accepte de 1 à 32 opérations séparées par des espaces. Les identifiants sont compris entre 1 et 65 535. Chaque preset source doit déjà exister et ne peut apparaître qu’une fois.

| Opération | Sens |
| --- | --- |
| `SET:preset:valeur` | Conserver le numéro et modifier la définition. La valeur brute va de 0 à 65 535 en absolu ou de −65 535 à +65 535 en relatif. |
| `TAKE:preset:projecteur` | Lire sur un projecteur sélectionné la valeur fixe de l’attribut et de la couche du preset. Les autres projecteurs sélectionnés peuvent avoir des valeurs différentes. |
| `TAKE:preset:ALL` | Lire tous les projecteurs sélectionnés. La sélection doit être non vide et toutes les valeurs doivent être présentes, fixes et identiques. |
| `RELINK:preset:cible` | Transférer tous les liens vers le preset cible existant puis retirer la définition source. La cible doit avoir la même couche et le même attribut. |

`TAKE` lit la valeur saisie avec `SET` ou `ADJUST`, ou une valeur fixée par `USE … COPY`. Un zéro explicite est valable. Un lien vers un preset, un phaser, un cycle, une valeur absente ou la seule correction temporaire `REL` ne suffisent pas. La capture exclut les faders, la calibration, les autres corrections de sortie et les autres couches. Elle ne modifie ni la sélection ni les valeurs fixes du programmeur.

**La capture est figée à la prévisualisation.** Avant confirmation, le moteur vérifie de nouveau que les données capturées restent disponibles et identiques. Le journal enregistre uniquement le résultat numérique. La relecture et le rétablissement ne relisent jamais le programmeur pour reconstruire cette capture.

Une mise à jour à valeur inchangée est refusée. Le remplacement d’une source par une cible de même valeur reste possible. Les liens désignent ensuite la cible. Plusieurs sources peuvent converger sur une cible commune. Une cible ne peut elle-même figurer parmi les sources modifiées. Cette règle exclut les chaînes, les cycles, les remplacements sur soi-même et les changements simultanés du niveau de destination.

Pour un changement isolé, les commandes `PRESET`, [`REFS` et `UNPRESET`](references-presets.md) restent disponibles. `BATCH` permet d’exécuter plusieurs éditions ordinaires. Le lot de presets ajoute une prévisualisation des usages actifs, une capture sélective et des remplacements simultanés sur des cibles stables. Ni `BATCH` ni les macros ne peuvent contenir `REFPLAN`, `REFEDIT` ou `PRESETLOT`.

## Lire et vérifier une revue

`début` est l’index du premier lien, à partir de zéro. `tag` identifie la requête. Ce sont des entiers décimaux non signés sur 64 bits. Le processus répond sous la forme suivante.

~~~text
OK REFPLAN #tag start=N total=T live=L count=C plan=… stats=… [liens…] playback=S:C revision=R
~~~

- `count` donne le nombre de presets source. `total` compte tous les liens concernés. `live` compte les liens en lecture déjà compris dans ce total.
- `plan` contient les opérations séparées par des virgules, dans l’ordre numérique des sources. `V:id:couche:attribut:avant:après` décrit une mise à jour ou une capture. `R:id:couche:attribut:avant:cible:après` décrit un remplacement. Les couches sont `ABS` et `REL`. Les nombres du plan sont les valeurs des définitions.
- `stats` contient une entrée `id@direct@blind@manual@row@cooked@live@changés@saturés` par source, dans le même ordre. Si au moins un membre de [palette](palettes.md) est concerné, la forme devient `id@direct@blind@palette@manual@row@cooked@live@changés@saturés` pour toutes les sources du lot. Les six ou sept premiers compteurs répartissent les liens par origine. Leur somme sur tous les presets vaut `total`. Les compteurs portent sur toutes les pages.
- Chaque lien suit la forme `id@origine@adresse@objet@décalage@avant@après`. L’adresse et l’objet suivent la convention de [`REFS`](references-presets.md). Le direct et l’aveugle viennent d’abord. Les liens de palettes suivent par numéro de palette puis numéro de preset source. Viennent ensuite pour chaque cue les valeurs manuelles, les lignes de recette et les résultats de cuisson. Les pistes en lecture ferment la liste. L’ordre des liens dépend de leur emplacement.
- `playback=S:C` indique le numéro d’ordre du dernier lancement et le nombre de séquences actives, y compris celles qui ne font pas référence aux presets du lot. `revision` identifie l’édition courante du spectacle.

Les valeurs d’un lien incluent son décalage signé, avec limitation aux bornes de sa couche. `changés` compte les liens dont le résultat ainsi limité varie. `saturés` compte ceux dont le résultat futur dépasse une borne avant limitation, y compris ceux déjà saturés. Un lien peut être compté dans les deux colonnes ou dans aucune. Un remplacement entre deux valeurs identiques déplace bien les liens, même quand `changés` vaut zéro. Les valeurs affichées décrivent les cibles avant fusion des couches, interpolation, priorités, masters et corrections. Pour connaître l’effet sur une trame, tenir compte du mélangeur et du patch.

Une entrée `PALETTE` désigne un membre P direct. Le lot conserve son décalage en cas de remplacement du preset. Les parents indirects suivront la nouvelle définition à leur prochain rappel. Ils ne multiplient pas le nombre de liens. `PALETTEVIEW` indique leur liste complète pour chaque palette concernée.

Une ligne `ROW` compte une fois, même si elle est masquée ou si le groupe contient de nombreux projecteurs. Chaque lien `COOKED` figé compte séparément. Les copies fixes ne changent jamais avec la définition source. Une piste `LIVE` peut encore référencer une ancienne cible après une modification de cue. Les futures commandes littérales des macros ne sont ni comptées ni réécrites.

### Pagination et confirmation

1. Commencer par `REFPLAN 0 tag …`. Une nouvelle première page remplace la revue précédente sur cette connexion. Une page comporte au plus 64 liens. Un index dépassant le total donne une page sans lien.
2. Pour les pages suivantes, conserver les mêmes opérations dans le même ordre et incrémenter l’index de 64. Choisir un nouveau tag. Vérifier le plan, les compteurs, la révision et le repère de lecture sur chaque réponse.
3. Envoyer `REFEDIT R S:C PRESETLOT plan` lorsque la revue convient. Le moteur refuse la saisie directe de `PRESETLOT` sur la connexion du pupitre. Une première page est obligatoire. Il reste possible de confirmer après consultation des seules pages utiles.
4. En cas de `ERR REFPLAN #tag …` ou `ERR REFEDIT …`, reprendre à la page zéro. Un lancement, un arrêt modifiant le repère de lecture, une édition du spectacle, une nouvelle capture différente, une déconnexion ou un remplacement du moteur rendent la revue précédente inutilisable. Ne pas réutiliser une confirmation après une reconnexion.
5. Après `OK PRESETLOT plan`, actualiser les listes de presets et les usages avec les numéros conservés ou les nouvelles cibles. Pour revenir en arrière, employer `UNDO` puis, au besoin, `REDO`.

Le moteur vérifie le contexte, refait la première lecture et la compare à la revue, puis vérifie les définitions et destinations du plan canonique. Ces opérations se suivent sans traitement d’une autre commande entre elles. Les validations précèdent toute modification. Les pistes gardent leur origine, leur horaire et leurs décalages. La confirmation ne déclenche aucun `GO`. Les générations de presets permettent de retrouver séparément les origines lors d’une annulation, y compris si plusieurs sources ont convergé et si un numéro a été réutilisé.

## Journal, limites et essais

Le journal contient une seule ligne `PRESETLOT plan` et l’historique une seule opération. Le stockage garde les formats existants. Les journaux v1 et v2 antérieurs se relisent avec leurs anciennes commandes. Il faut une version de Lanterne comprenant `PRESETLOT` pour ouvrir un spectacle comportant cette nouvelle ligne. Une ouverture à froid ne relance aucune piste.

L’API Rust `Session` renvoie les champs à partir de `REFPLAN` jusqu’au dernier lien. Elle accepte directement la ligne canonique pour la relecture. Les vérifications de la revue, du repère et de la connexion reviennent au processus du pupitre. La session vérifie elle-même les types, les sources et destinations, les anciennes valeurs et la forme canonique.

Les requêtes de prévisualisation sont limitées à 4 096 octets, chaque opération à 96 octets. L’action interne confirmée est limitée à 4 096 octets. Chaque paire couche/attribut demandée par `TAKE:…:ALL` est lue une fois, pour un maximum cumulé de 131 070 valeurs par requête. Au-delà, choisir un projecteur précis ou réduire la sélection. La revue parcourt les collections concernées et ne formate que les liens de la page. Le coût dépend du nombre total de liens et de valeurs, y compris pour les pages suivantes.

~~~sh
cargo test --release --offline --locked --test preset_batch --test preset_refs --test recipes --test relative --test parts --test macro_history -- --nocapture
cargo test --offline --locked --bin lanterne control::preset_batch
~~~

Les essais couvrent les trames internes de 16 bits, les liens masqués, les captures, les conflits tardifs, les fondus, la pagination, les anciennes sauvegardes et les gardes du pupitre. L’essai optimisé utilise aussi 65 535 projecteurs RGB simulés et mesure une prévisualisation de trois captures sur deux attributs. Ces contrôles ne sollicitent aucune interface DMX physique.
