# Reprendre une trajectoire point par point

**Reprendre la paire** récupère les points et, quand les deux affectations sont cohérentes sur la sélection, la phase de départ, l’écart par rang et l’horloge. Ce sont les réglages de la trajectoire. La phase instantanée du groupe, la position du timecode et l’origine d’une lecture libre ne font pas partie du brouillon.

## Contrat de consultation

`PATTERNVIEW motif requête` conserve son format. La variante de consultation pour Trajectoires ajoute le rôle explicite du motif.

```text
PATTERNVIEW 9 41 MOTION PAN
PATTERNVIEW 10 42 MOTION TILT
GRIDVIEW 0 43
```

Le numéro de motif est compris entre 1 et 65 535 et la requête entre 0 et 4 294 967 295. Après les pas et avant le champ `revision`, la réponse de chaque axe reçoit un seul champ supplémentaire.

| Exemple | Signification |
| --- | --- |
| `affectation=PAN:359:37:SYNC16` | Pour chaque ID sélectionné, le motif demandé est affecté au PAN dans sa couche, avec un départ à 359°, un écart de 37° par rang et l’horloge SYNC16. |
| `affectation=TILT:NONE` | Aucun TILT de la sélection ne reprend ce motif dans cette couche, ou bien le motif ou la sélection est absent. |
| `affectation=PAN:MIXED` | Affectation partielle, réglages incompatibles, rangs incompatibles avec les phases programmées ou origine libre indépendante. |

Les angles sont exprimés en degrés entiers modulo 360, de 0 à 359. Les sources admises sont `FREE`, `TC` et `SYNC1` à `SYNC16`. Chaque consultation lit le programmeur courant, direct ou aveugle. Un motif réutilisé ailleurs, par exemple dans une cue en cours, ne fournit aucune valeur de substitution. Les réponses doivent porter la même révision, la même sélection et les mêmes vitesses. L’éditeur conserve la chronologie commune de `POINTS`, avec des phases identiques sur PAN et TILT. Il refuse la reprise d’une paire partiellement affectée, désynchronisée ou dont les pas ne coïncident pas.

Deux anciennes réponses sans ce champ, ou deux champs `NONE`, permettent seulement la copie des pas avec avertissement. La saisie locale de phase, d’écart et d’horloge reste inchangée. Une réponse ancienne et une réponse enrichie ne peuvent pas constituer un relevé vérifié. Le pupitre qui utilise la variante `MOTION` nécessite un moteur qui accepte cette requête.

## Relecture au pupitre

Cette procédure précise le passage sur **Reprendre la paire** du [guide des trajectoires](trajectoires.md).

1. Dans **Trajectoires Pan / Tilt**, choisir les deux numéros et **Relire motifs et grille**. Vérifier le programmeur actif, l’ordre et le nombre d’appareils. Cette consultation laisse les champs locaux en place.
2. Choisir **Points libres…** puis **Reprendre la paire**. Le message indique les réglages trouvés. Un refus laisse les points et l’historique du brouillon en place. Une ellipse dont TILT est déphasé de 90° n’est pas une paire de points en phase. Utiliser la forme géométrique adaptée pour la reprendre.
3. **Annuler** et **Rétablir** dans cette fenêtre rappellent les points et leur provenance ensemble, même si seuls les réglages changent. Le choix d’un nouveau carré retire la provenance. Une édition de point la conserve. La sonde de cette fenêtre parcourt toujours la géométrie à 100 %, sans phase.
4. **Garder le tracé** reporte les points et les réglages trouvés dans **Trajectoires**. Si le spectacle, la connexion ou la saisie de phase, d’écart ou d’horloge a changé entre les deux actions, vérifier la source avant de recommencer. Après une perte de liaison, fermer le brouillon et relire les deux motifs. Aucune de ces actions ne programme le spectacle.
5. Vérifier dans la vue principale les phases et les positions par rang. La sonde utilise les réglages récupérés et la vitesse du groupe relue. Elle simule un temps écoulé depuis l’origine. La couche relative fournit des corrections, dont l’addition à la base peut saturer. Les mentions « mêmes pas », « affectation mixte » et « réglage différent » permettent de distinguer ces cas d’une affectation identique.
6. Seuls **Préparer…** et **Confirmer** suivis d’une vérification réussie autorisent l’écriture. La confirmation relit la grille et les deux affectations avant l’envoi. L’accusé d’écriture est suivi d’une nouvelle lecture. Un décalage de révision, de rangs, de pas, d’horloge, de phase ou d’écart est signalé. Aucun renvoi automatique n’a lieu.

Une modification validée utilise toujours un unique lot `PATTERNEDIT … MOTION … POINTS`. Le journal conserve ses quatre commandes dans le même `BATCH`. Une annulation du spectacle retire le lot. **Sauvegarder** puis **Charger** reconstitue les affectations depuis les commandes du journal. Aucun brouillon de fenêtre ni donnée annexe n’est enregistré.

## Règles du moteur

Chaque affectation de cycle contient la phase résolue et les deux paramètres saisis. Pour un rang `r`, la phase résolue vaut `(départ + écart × r) modulo 360`. Les anciens ordres `CYCLE` acceptent un écart jusqu’à 65 535°, ramené modulo 360 pour la consultation. Ainsi 65 535° donne 15°. Sur un seul appareil de rang 0, un écart de 357° et un écart de 1° produisent le même niveau. La lecture restitue celui du journal même dans ce cas.

Le moteur vérifie l’ID du motif, l’axe, la couche et les paramètres de tous les appareils sélectionnés. Il recalcule les angles avec leurs rangs actuels, y compris blocs, répétitions, ailes, décalage et inversion. Une sélection partielle ou une translation peut rester compatible si les paramètres initiaux produisent exactement les phases affectées sur toute la sélection consultée. Il n’y a aucune déduction d’un écart de substitution. Une grille qui changerait les angles donne `MIXED`.

En direct, une paire `FREE` doit aussi avoir été coordonnée par le lot canonique des deux motifs puis des deux cycles. Réaffecter un seul axe en `FREE` rompt cette coordination. Deux origines indépendantes ayant momentanément le même angle ne suffisent pas. En aveugle, il n’existe pas d’origine de lecture libre du programmeur à comparer. La reprise conserve la phase programmée et la source, sans tenter d’imiter l’instant de départ d’une lecture en cours.

Les deux paramètres suivent la valeur dans le programmeur. Ainsi un remplacement, une suppression, `CLEAR`, une permutation direct/aveugle ou une reconstruction n’entretient aucun cache séparé. La comparaison pour la continuité de lecture reste celle de la phase résolue. Modifier seulement l’écart sur un rang nul ne redémarre pas le mouvement. La lecture n’émet pas d’ordre de lecture et ne retire pas les notifications de départ en attente.

La phase enrichie occupe six octets. Sur l’architecture macOS vérifiée, la taille de chacune des deux variantes de valeur reste de 24 octets. Le relevé parcourt au maximum 65 535 rangs sans allouer de tableau supplémentaire de sélection. Les motifs restent bornés à 64 pas. Le relevé `PATTERNVIEW` garde la limite de 8 192 caractères du pupitre.

## Vérification sans appareil

Les essais du moteur utilisent une horloge simulée. Les tests du pupitre emploient des fenêtres Tk masquées. La comparaison DMX passe par une réplique sur tubes, sans sortie physique. Le test de relecture enregistre les quatre commandes, les rouvre, reconstitue l’aperçu depuis les trois réponses de consultation puis compare les mots de 16 bits avec les trames. Les cas couvrent notamment l’arrêt d’un groupe de vitesse, un groupe à 137 %, la lecture libre et la frise en marche.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=2
cargo test --offline --locked -j2 --lib -- engine::motion::tests --nocapture
cargo test --offline --locked -j2 --bin lanterne -- control::motion::tests
cargo test --offline --locked -j2 --test motion_recall --test motion_pair --test cycles --test relative_cycles --test grid --test grid_transforms
cargo build --offline --locked -j2 --release
python3 -B tests/motion_points_ui.py
python3 -B tests/motion_points_live.py
python3 -B tests/motion_ui.py
python3 -B tests/motion_protocol.py
python3 -B tests/workspaces.py
```
