# Une case par départ M3 sélectionné

Un appareil à [départs DMX indépendants](gdtf-breaks.md) peut avoir un gradateur sur un départ, le panoramique sur un autre et les couleurs sur un troisième. Dans le parcours [Mixte](grille-mixte.md), l’option **Départs M3 isolés** permet de placer exactement les ID choisis, y compris un départ seul. **L’option est désactivée par défaut.** Sans elle, un seul ID M3 bloque l’aperçu mixte.

## Préparer la sélection

1. Dans le programmeur direct ou aveugle, sélectionner les ID voulus dans l’ordre de travail. Pour partir d’un groupe, le rappeler. Terminer ou annuler le tracé de grille en attente.
2. Ouvrir **Programmeur → Grille de sélection et groupes… → Cellules…**. Choisir **Parcours → Mixte**. La liste des matrices peut être vide. La case **Départs M3 isolés** devient disponible si la sélection contient au moins un départ M3. La cocher.
3. Choisir le filtre. **DIM** accepte le gradateur virtuel d’un profil additif. Un départ qui ne porte que PAN bloque ce filtre, même si un autre départ du même appareil possède DIM. **Tous** accepte les fonctions différentes. Un futur réglage de niveau exigera toujours l’attribut sur chaque ID.
4. Renseigner **Blocs par rangée** et **Écart** en cases. Laisser **Z cible** vide pour garder le plan de chaque ID, ou saisir un même Z de 0 à 65 535. Vérifier les réglages de projection des éventuels pixels.
5. Ouvrir **Aperçu**. La liste donne les coordonnées X, Y, Z dans l’ordre du programmeur. Le dessin superpose les plans Z. Cliquer sur une case pour vérifier son adresse et ses attributs. La mention **M3 D3/3** désigne le troisième départ GDTF sur trois. **Ancre** identifie le premier ID du corps, même si cet ID est absent de la sélection.
6. **Sélectionner…** puis confirmer remplace la grille en une seule édition et remet la répartition sur **Ordre**. Les niveaux restent inchangés. Pour programmer des niveaux, vérifier le dégradé dans la grille et l’appliquer séparément. Pour retrouver l’implantation après réouverture, enregistrer un groupe et sauvegarder le spectacle.

**Annuler** ou Échap retire la proposition. L’option se décoche aussi après un refus de confirmation, une sortie du parcours Mixte, une invalidation, une relecture ou une réouverture. Après application, une seule annulation dans l’historique retrouve les positions, l’ordre et la répartition précédents.

## Règles de placement

- Chaque ID M3 actif réserve une case à son rang d’apparition parmi les blocs. Deux départs du même corps peuvent être séparés par d’autres appareils. Les départs M3 absents de la sélection ne réservent aucune place. Le numéro de départ et la pose du fichier ne déterminent ni un rang de pixel ni un lien de gradateur. Le premier départ ne devient pas une tête.
- Chaque matrice ayant au moins un pixel actif réserve son rectangle complet. Les pixels omis laissent des trous. Une tête M5, un commun M2 et un projecteur simple sélectionnés occupent chacun une case distincte. Les plans XY, XZ et YZ, les pas en millimètres, l’inversion et **Estimer** concernent les pixels. Les positions du plateau ne changent pas.
- La sélection peut être partielle. Le patch doit rester complet. Toute famille M3 ou matrice incomplète dans le patch, toute collision ou tout dépassement de capacité bloque l’opération. Maximum de 1 024 ID actifs et de 1 024 emplacements à projeter, pixels omis inclus. Les espaces géométriques vides ne consomment aucun ID.
- Le pupitre lit toutes les pages `SCENEGET` à la révision de la grille. À la confirmation, il revérifie la séance, l’ordre des ID, les options, les matrices et les familles M3 concernées, départs omis compris. Le moteur vérifie la révision d’un unique `GRIDEDIT révision GRID MAP …`. Après un changement concurrent, attendre la grille actualisée et relire les matrices. Aucun renvoi automatique.
- Cette opération ne change ni le patch, ni les liens `CELL`, ni les poses, ni les groupes mémorisés. Un [réadressage](patch-lots.md) d’appareil à plusieurs départs exige toujours tous ses ID dans la même commande.

## Exemple contrôlé sur six univers

Sélectionner dans cet ordre les ID du tableau. Choisir XY, deux pas de 250 mm, tolérance nulle, quatre blocs par rangée, un espace d’une case, aucune inversion et **Z cible** vide. Les deux matrices M5 sont sélectionnées partiellement. Le départ PAN de l’appareil M3 reste hors sélection. Après confirmation de la grille, régler séparément une distribution sur X de 257 à 55 257.

| ID | Fonction | X | Y | Z | DIM proposé |
|---:|---|---:|---:|---:|---:|
| 65 535 | M3 D3, couleurs et DIM virtuel | 0 | 0 | 4 | 257 |
| 44 | Pixel 3 de 41 | 5 | 0 | 9 | 25 257 |
| 1 | Projecteur DIM16 | 9 | 0 | 7 | 45 257 |
| 65 533 | M3 D1, gradateur | 11 | 0 | 65 535 | 55 257 |
| 41 | Tête M5 | 0 | 2 | 0 | 257 |
| 42 | Pixel 1 de 41 | 2 | 0 | 5 | 10 257 |
| 67 | Pixel 3 de 64 | 5 | 2 | 6 | 25 257 |

Le banc règle d’abord PAN sur 4 660 pour l’ID 65 534, DIM sur 13 398 et R au maximum pour l’ID 43, et les trois couleurs au maximum pour l’ID 65 535. Seule l’application explicite du dégradé modifie les niveaux de la sélection. Les octets ci-dessous sont en hexadécimal, les autres canaux valent zéro.

| Univers | Canaux | Octets attendus après application |
|---:|---|---|
| 1 | 512 | `D7` |
| 2 | 9 à 10 | `B0 C9` |
| 3 | 10 à 12, 501, 506 à 508 | `A9 00 62`, `01`, `11 00 28` |
| 7 | 509 à 512 | `00 34 00 12` |
| 9 | 498 à 500, 506 à 508 | `A9 00 62`, `56 FF 34` |
| 32 768 | 508 à 512 | `01 00 01 00 01` |

## Essai de capacité

Le second spectacle fictif contient 32 appareils de 32 départs DIM. Chaque appareil occupe les 32 premières adresses de son propre univers. La sélection descend de l’ID 1 024 à l’ID 1. Avec 32 blocs par rangée et une case d’écart, la grille compte 63 × 63 cases. Chaque ID garde son Z. La projection seule laisse les 32 trames à zéro.

Le dégradé suivant monte de 0 à 63 736 selon X. Les adresses de chaque univers suivent l’ordre inverse de la sélection. Les 32 premiers octets décroissent donc de 248 à 0 par pas de 8. Les 480 suivants restent à zéro. Quatre abonnements au témoin local permettent de comparer les 16 384 octets au même instant moteur. Après annulation du dégradé, le banc vérifie de nouveau les 32 trames à zéro.

## Vérifier depuis les sources

Le banc de vérification compare les 3 072 octets du témoin local à un même instant moteur. Il couvre également l’aveugle, la perte de révision, un réadressage concurrent du PAN omis, l’annulation, le rétablissement et le rappel après chargement. Les contrôles utilisent des données synthétiques, des fenêtres Tk masquées et un moteur privé déjà disponible dans `target/release`. Ils ne valident aucun câblage physique.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp"
python3 -B tests/grille_departs.py -v
python3 -B tests/grille_mixte.py -v
```
