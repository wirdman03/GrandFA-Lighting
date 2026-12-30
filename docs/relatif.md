# Programmeur et couches des cues

Lanterne distingue une valeur absolue, un décalage enregistrable et la correction directe `REL`. Les décalages sont des codes signés de −65 535 à 65 535. Chaque addition est saturée sur les 16 bits de l’attribut. L’exemple ci-dessous part d’un spectacle vide.

```text
PATCH 1 1 1 DIM=1+2,PAN=3+4
SELECT 1
SET DIM 30000
SET PAN 35000
STORE 1:1 0
CLEAR
GO 1:1
BLIND ON
SELECT 1
PRESET 10 REL PAN -4000
USE 10
ADJUST DIM 5000
STORE 2:1 1000
CLEAR
BLIND OFF
GO 2:1
TRACE 1 PAN
STOP 2 1000
```

Une seconde après le deuxième GO, on lit 35 000 en DIM et 31 000 en PAN. La première séquence reste propriétaire des valeurs absolues. La seconde tient les décalages. La libération d’une seconde suit à chaque instant la correction qui reprendrait la main, ou zéro s’il n’en reste aucune.

## Saisie

| Commande | Effet sur le programmeur actif |
|---|---|
| `SET PAN 25000 THRU 45000` | Écrit la couche absolue selon la [répartition](grille.md) de la sélection. |
| `ADJUST PAN -2000 THRU 2000` | Écrit la couche relative sur la même répartition. Les demis sont arrondis en s’éloignant de zéro. Les deux commandes acceptent aussi une seule valeur. |
| `RESET PAN` | Retire uniquement l’absolu de la sélection. |
| `ADJUST PAN OFF` | Retire le décalage du programmeur. La correction de la séquence redevient active. |
| `ADJUST PAN 0` | Écrit un décalage neutre qui masque les corrections héritées. |
| `REL PAN -25` | Corrige en direct, après les autres couches. Zéro retire cette correction. Elle est journalisée avec le travail en cours, mais STORE ne la copie pas dans la cue. Refus en aveugle. |
| `CLEAR` | Vide les deux couches et la sélection du programmeur actif. En direct, retire aussi la correction REL. |

Les deux programmeurs ont des sélections, grilles et valeurs indépendantes. `BLIND ON` permet de préparer une cue sans faire apparaître sa saisie. Un GO explicite peut toujours lancer la cue, même en aveugle. Les objets partagés du spectacle (presets, patch, masters, séquences) sont globaux. Pour protéger le direct, l’éditeur graphique refuse de remplacer un preset existant en aveugle. La commande brute PRESET conserve l’effet global des journaux antérieurs.

## Presets

`PRESET 4 PAN 28000` crée un absolu. `PRESET 5 REL PAN -4000` crée un relatif. Un identifiant correspond à un seul type et un seul attribut. `USE 5 OFFSET 30` garde la référence. Modifier le preset actualise aussi une lecture en cours, y compris pendant un fondu. `USE 5 COPY OFFSET 30` copie immédiatement −3 970 sans lien. Le mot OFFSET et son entier sont facultatifs pour les deux types. Chaque preset stocke un seul nombre, donc les références entre presets et les cycles sont impossibles.

`PRESETS`, `PROGRAMMER` et `DETAILS 2:1` consultent les presets, les saisies actives et les valeurs suivies d’une cue. On peut ajouter un décalage de départ (index de ligne à partir de zéro) et un numéro de requête. Chaque page compte 128 lignes au maximum. Les lignes de valeurs indiquent ID, attribut, absolu, relatif et REL, séparés par des @. Un tiret indique l’absence, `P10:-3` une référence avec correction. Ces consultations conservent l’historique. L’interface reçoit la révision dans la réponse numérotée et peut utiliser `PROGEDIT révision commande` pour refuser une écriture en conflit.

## Restitution

- STORE accepte une cue purement relative. UPDATE fusionne chaque couche indépendamment. ONLY protège le prochain état suivi, en posant zéro pour une correction auparavant absente. BLOCK copie les valeurs suivies en conservant les références. Les temps individuels de TIME s’appliquent aux deux couches d’un même attribut. FOLLOW attend la fin de la plus longue transition.
- Les absolus suivent les règles [HTP et LTP](conduite.md). Les corrections des séquences utilisent toujours le dernier GO à la plus haute priorité relative. Une seule correction de séquence est retenue. Le fader de séquence et le gain timecode multiplient les corrections DIM, avec leur signe. Une fois libéré, le propriétaire revient à la source encore active. Une valeur explicitement nulle reste propriétaire.
- La correction de séquence se combine à l’absolu de séquence ou à la valeur de repos avant une impulsion, la délégation vidéo ou un absolu direct. L’impulsion FLASH ou SOLO exige un DIM absolu et utilise la correction propre à sa cue. Une correction du programmeur direct remplace la correction des séquences et s’ajoute après les autres propriétaires absolus. REL passe ensuite. Le parent, les masters et la calibration conservent leur place dans le [calcul de sortie](personnalites.md).
- TRACE sépare la source absolue, sa base, la valeur finale, la correction programmée ou de séquence, son propriétaire, son éventuelle libération et la correction REL. Une source d’intensité déléguée ou un absolu au programmeur peut masquer la base et sa correction.
- Un GO tardif, une annulation compatible ou un changement de référence n’impose pas le redémarrage du temps. Le changement d’une cue déjà en lecture nécessite un nouveau GO pour recharger ses saisies. Les modifications des presets liés se propagent immédiatement.

## Vérification

`cargo test --locked --offline --test relative` vérifie les codes fins, délais, fondus, saturation, changements de priorité et de fader, correction héritée, neutralisation, interruption, impulsions, aveugle, annulation en lecture, sauvegarde et pagination. Cas simulés dans le moteur Rust.
