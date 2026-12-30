# Remplacement de modes de projecteurs

La [commande FixtureType](https://help.malighting.com/grandMA3/2.5/HTML/keyword_fixturetype.html) de la documentation MA 2.5 décrit l’affectation d’un type à plusieurs appareils. La page [Patch and Fixture Setup](https://help.malighting.com/grandMA3/2.5/HTML/patch.html) distingue les modes et les adresses. Ces pages ne déterminent pas le devenir de chaque valeur lors d’une autre affectation. Les règles ci-dessous sont propres à Lanterne. Elles ont été éprouvées sur des spectacles synthétiques.

Depuis le pupitre, ouvrir **Plan de patch → Remplacer…**. Le [guide du remplacement](remplacement-ui.md) présente la sélection, le contrôle du lot et les baisses de résolution.

## Contrat P1

L’ID désigne le même projecteur avant et après l’opération. Un échange peut changer dans le même lot le modèle de canaux, l’univers et l’adresse. Le moteur vérifie le patch **final**, y compris les trous de chaque empreinte. Deux appareils peuvent donc permuter, ou échanger de la place pour la nouvelle adresse fine, sans déplacement provisoire. Toute erreur laisse les deux index, les valeurs, les lectures et le journal inchangés.

Les noms logiques déjà présents doivent tous rester disponibles, même sans cue ni preset connu. Les positions grossières et fines peuvent être réordonnées, séparées ou rapprochées. Le moteur conserve les niveaux internes sur 16 bits. Une résolution de sortie plus basse quantifie le résultat au dernier stade. Repasser à 16 bits retrouve les niveaux mémorisés tant qu’ils n’ont pas été modifiés. Un canal supplémentaire n’acquiert aucune programmation par analogie avec un ancien attribut. Un même code sur deux matériels différents peut correspondre à des mouvements, des couleurs ou des roues différents.

- Le statut du gradateur virtuel est stable. Un mode RGB additif sans canal DIM ne peut pas être remplacé par un mode à DIM physique dans cette opération. Le passage inverse est aussi refusé.
- Chaque attribut ayant une entrée `VIDEO` ou `ROUTE` conserve sa largeur d’entrée. Une autre adresse fine **en sortie** ne change pas les deux octets lus dans la source vidéo. Les règles habituelles de séparation des univers et de refus des boucles de renvoi restent en vigueur.
- Les relations CELL manuelles et les positions POSITION restent attachées aux ID. Un appareil portant une description importée de scène ou de matrice est refusé, afin de ne pas associer une géométrie ou une identification de mode à un autre appareil. Pour déplacer une matrice sans changer son mode, utiliser le [plan de déplacement](patch-lots.md).
- Les groupes, étalonnages, références de presets, recettes et cues conservent leurs clés. Les lectures actives gardent leurs horloges et leurs cibles. Vérifier le nouvel adressage en environnement isolé avant toute utilisation extérieure. Une émission sur les anciens canaux ou sur un univers supprimé ne peut pas être annulée rétroactivement.

## Protocole

Exemple pour un spectacle contenant les projecteurs 12 en RGB et 13 en DIM à la révision 8.

```text
PATCHCHECK 71 PROFILESET 12:1:10:RGBW 13:1:15:DIM16
OK PATCHCHECK #71 READY
PATCHEDIT 8 72 PROFILESET 12:1:10:RGBW 13:1:15:DIM16
OK PROFILESET count=2 revision=9 #72
```

`PROFILESET` accepte de 1 à 1 024 lignes distinctes sous la forme `ID:univers:adresse:mode`, au plus 60 000 octets y compris le verbe. Les modes intégrés et les définitions sur mesure suivent le [contrat des personnalités](personnalites.md). Aucune métadonnée d’import n’est acceptée. Une proposition sans aucun changement de nom de mode ni d’adresse est refusée.

Le contrôle porte sur une copie du journal. `INVALID` est suivi du motif. La validation conditionnelle relit la révision, construit à nouveau le résultat hors du fil de rendu, puis contrôle la révision au moment du remplacement. La ligne inscrite dans le journal commence par `PROFILESET`. Les étiquettes de dialogue en sont exclues. Un seul UNDO ou REDO s’applique au lot complet. Une erreur d’autosauvegarde après publication est signalée comme opération appliquée. Relire le résultat et vérifier le stockage avant toute nouvelle tentative.

## Vérification

```sh
cargo test --offline --locked --test profile_exchange
cargo build --offline --locked --release
python3 -B tests/profile_exchange_protocol.py
python3 -B tests/patch_profiles_ui.py
python3 -B tests/patch_profiles_live.py
```

Le test de protocole vérifie les octets DMX après l’échange et deux retours d’historique, une collision, une révision devenue périmée, un défaut d’autosauvegarde après publication puis un lot de 1 024 ID sur 16 univers. Les tests Rust vérifient aussi le fondu en cours et la persistance des valeurs fines.
