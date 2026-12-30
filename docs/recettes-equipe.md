# Partager une proposition de recettes hors ligne

Le fichier permet de retrouver un choix de cues sur un autre exemplaire du spectacle et de comparer les calculs proposés sur les deux postes. Il ne contient aucun ordre de fusion. **Seul le poste destinataire peut décider de retenir les cues et de confirmer une fusion locale.**

## Préparer le fichier

1. Ouvrir **Programmeur → Recettes de cue… → Lot de cues…** et lire la séquence. Cocher de 1 à 32 cues à recalculer sur une ou plusieurs pages. La fenêtre [Dépendances…](recettes-dependances.md) permet de retrouver les recettes qui partagent des groupes et presets.
2. Choisir **Prévisualiser le lot**. Examiner les effets et les saisies conservées. Si un détail est ouvert, revenir au bilan.
3. Choisir **Exporter…** et fournir un nouveau nom de fichier JSON. Lanterne relit les pages concernées, le patch, les règles, les anciens et nouveaux liens, les valeurs manuelles, les temps et les deux couches héritées puis redemande un aperçu local. Un fichier existant reste intact. Une fois la proposition créée, toute fusion sur ce poste exige un nouvel aperçu.

   Pour vérifier aussi les octets DMX de trois instants, choisir [**Fondu…**](recettes-fondu.md), puis **Simuler le lot** et **Exporter v7…** à la place de l’export ordinaire.
4. Transmettre le fichier par le moyen convenu avec l’équipe. Lanterne ne l’envoie à aucun poste.

## Comparer puis décider

1. Sur le poste destinataire, ouvrir le spectacle, lire la même séquence et laisser le lot vide. Utiliser **Vider le lot** si nécessaire.
2. Choisir **Ouvrir un lot…**. Les numéros et pages du fichier servent à retrouver les cues dans la séquence locale. Le lecteur contrôle les données à la révision de ce poste. Les deux postes peuvent avoir des numéros de révision différents.
3. Dans **Comparaison locale**, relire le bilan de chaque cue et, au besoin, **Détail des liens…**. À ce stade, aucune cue n’est cochée. Le fichier peut être fermé ou déplacé. **Annuler** abandonne la proposition.
4. Choisir **Retenir ce lot** pour cocher les cues locales. Il est encore possible de modifier les coches. **Prévisualiser le lot** est obligatoire, même si la sélection reste identique. Seule cette nouvelle revue donne accès à **Vérifier la fusion…**, puis à **Confirmer la fusion** dans les 20 secondes. Les [règles de fusion et d’annulation](recettes-lots-ui.md) restent les mêmes.

Si le contrôle échoue, aucune partie du fichier ne peut former un lot. Relire la séquence et examiner les écarts avant de préparer une nouvelle proposition. Une interruption, un changement de moteur ou de révision invalide la comparaison.

## Interpréter le résultat

| Contrôle | Ce qui peut bloquer la comparaison |
| --- | --- |
| Séquence et pages | Cue absente, passée sur une autre page ou qui ne nécessite plus de calcul |
| Patch complet | ID, univers, adresse ou profil différent, même hors des cues choisies. Une inversion des octets d’un profil 16 bits suffit. |
| Règles | Changement du numéro de ligne, groupe, preset, décalage, attribut ou couche |
| Liens proposés | Autres appareils, actions, couches ou références proposées. Un groupe qui passe de l’ID 2 à l’ID 3 peut garder les mêmes compteurs et produire des liens différents. |
| Presets | Valeurs de base, décalages ou résultats différents, y compris pour une règle masquée par une autre ou un résultat plafonné |
| Anciens liens | Référence figée retirée, remplacée ou masquée par une saisie, même si les compteurs et le nouvel appareil restent identiques |
| Saisies | Valeurs manuelles absolues ou relatives, y compris leurs références aux presets et les saisies indépendantes des règles |
| Temps | Fondu, délai ou FOLLOW de la cue différents. Une modification de partie ou du temps individuel d’une cible suffit aussi. |
| Tracking | Mode isolé, dernière cue d’origine, source, liaison, base ou correction signée différente sur une cible concernée |
| Effets locaux ou hérités | Phaser, phase, motif, courbe, horloge ou vitesse de groupe différents sur une cible du lot |
| Simulation v7 | Octet différent à l’un des trois instants avant ou après fusion, sur l’univers retenu |
| Bilan | Différence de nombres de lignes, de liens, d’ajouts, de modifications, de retraits, de saisies ou de masquages |

Les [phasers et motifs](recettes-effets.md) sont comparés à leur origine et dans la cue choisie, y compris sous une saisie qui masque un lien. La fusion garde les programmes locaux. La comparaison des programmes ne prélève aucun échantillon d’effet. La mesure facultative du fondu porte sur des copies séparées. Une valeur relative indique une correction signée avant son addition au niveau de base. Elle ne donne pas l’intensité de sortie.

Par exemple, le retrait d’un lien sur DIM peut révéler une correction préparée trois cues auparavant. La comparaison examine aussi cette correction quand la recette ne touche que le niveau absolu. Le mode isolé ne consulte pas les cues antérieures.

Vérifier séparément les durées des cues antérieures, les cibles absentes du relevé, les liens MIDI et vidéo, les sorties et le rendu réel, même après une simulation concordante. Une modification de groupe qui laisse toutes les règles et propositions observées identiques peut passer inaperçue. La comparaison ne garantit ni l’identité des spectacles, ni l’auteur du document.

## Format et limites

**Les fichiers de versions 1 et 2 sont refusés.** Pour les remplacer, rouvrir le spectacle d’origine et réexporter la proposition. Les anciennes données ne suffisent pas à retrouver les valeurs manquantes.

Le JSON UTF-8 `lanterne-recettes` est limité à 32 Kio. Sans simulation ni numéro fractionnaire, un lot statique reste en version 3. La version 4 ajoute `effects` pour les programmes hérités. Dès qu’une cue contient un programme local, la [version 5](recettes-effets.md) ajoute aussi le champ `direct`. Il contient la séquence, les cues en ordre numérique avec leurs pages et compteurs, et les empreintes SHA-256 du patch, des règles, des liens et du relevé des valeurs. Chaque cue comporte aussi trois empreintes distinctes. Le champ `proof` couvre les valeurs locales, `timing` les temps et `tracking` le mode et les origines antérieures. Aucune valeur de preset ou de saisie supplémentaire ne figure en clair dans le fichier. Ces empreintes comparent les données disponibles. Elles ne signent pas le fichier. Aucun chemin, nom de spectacle, rôle, ticket, numéro de révision ou champ de commande n’est transmis. Les champs inconnus ou répétés, les doublons et les types inattendus sont refusés.

La version 6 représente les [cues décimales](numeros-cues.md) dans la sélection ou leurs origines héritées. Elle est aussi nécessaire quand une sélection entière a un rang qui suppose des cues fractionnaires intercalées. Un poste limité aux versions 3 à 5 doit refuser cette proposition. Les numéros sont conservés exactement et la saisie `C1.200` retrouve `C1.2`. Les groupes et presets gardent leurs numéros entiers.

La [version 7](recettes-fondu.md) ajoute à la structure v6 les réglages et six empreintes d’une simulation locale. Elle exige un lecteur compatible et la lecture privée `COOKPROOF … RENDER … CUES3`. Les versions antérieures restent disponibles par l’export ordinaire.

L’échange lit au plus 8 192 règles et liens cumulés, 128 pages de patch et 4 Mio de réponses de patch. Il utilise les consultations locales `COOKPAGE`, `SCENEGET`, `RECIPES`, `COOKCHECK`, `COOKPROOF` et `COOKPLAN`. Le ticket de comparaison est abandonné. Après le choix explicite, le [parcours habituel](recettes-lots.md) redemande un ticket local et garde le contrôle exclusif de `COOKMERGE`.

## Relevé des valeurs

La demande locale `COOKPROOF <requête> <révision> <séquence> <cue> <début>` ne crée ni ne consomme de ticket. Elle lit la copie du journal déjà utilisée pour les revues sur le fil éditeur. La révision, la cue, le début et le total sont répétés dans la réponse. Chaque page commence à un multiple de 64 et comporte au plus 64 enregistrements dans une réponse de moins de 8 Kio. Une cue qui dépasserait 65 536 associations de lignes et d’appareils avant dédoublonnage est refusée.

Les enregistrements `R` suivent l’ordre des lignes. Les enregistrements `K` suivent ensuite les cibles par ID, attribut et couche, absolue avant relative. Chaque cible indique l’ancien lien, le nouveau et la saisie éventuelle. Un tiret marque une absence, `V` une valeur fixe, `P` un preset avec son numéro, son décalage, sa base et son résultat. Le poste contrôle ces données par rapport aux règles, aux liens de fusion et aux compteurs. Il vérifie le plafonnement dans les intervalles 0 à 65 535 et −65 535 à 65 535 selon la couche. Toute page manquante ou contradictoire bloque l’échange.

## Relire les temps et les origines

Ajouter `CONTEXTFX` à la fin de la demande `COOKPROOF` ou `INCOMING` si la cue comporte un programme local. L’ancienne demande `CONTEXT` reste disponible pour les héritages statiques. Les pages comportent jusqu'à 32 couples appareil et attribut. Les deux couches partagent le même couple. Chaque page répète la révision, la cue, la position, le total des cibles, le mode de tracking, le fondu, le délai et FOLLOW en millisecondes. Un tiret indique l’absence de FOLLOW.

Chaque ligne `T` précise le temps effectif et sa provenance. Le temps individuel `KEY` prime sur la partie `PART`, qui prime sur le temps général `CUE`. Viennent ensuite le niveau et la correction qui étaient présents juste avant la cue, en suivant les mêmes écritures que GO. Par exemple, `2/M/V-300` désigne une correction manuelle de −300 en cue 2. Une origine `C` désigne un lien figé et `R5:3` la ligne 5 liée au groupe 3. Le contrôle limite le parcours à 262 144 contributions antérieures. Un dépassement interrompt la comparaison.

## Vérifier hors plateau

Depuis la racine, avec le moteur privé dans `target/release` et Tk disponible, lancer les tests masqués. Les scénarios utilisent des dossiers temporaires, notamment pour relire les cues 5 et 205 des pages 1 et 3 sur un second moteur.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo build --release --offline -j1
cargo test --offline -j1 --test recipe_proof --test recipe_batch
python3 -B tests/recipe_proof_protocol.py
python3 -B tests/recipe_share_ui.py -v
python3 -B tests/recipe_share_live.py -v
```
