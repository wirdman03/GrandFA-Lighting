# Recettes par cue

Chaque ligne associe un groupe à un preset absolu ou relatif. L’attribut vient du preset. Les lignes sont lues par numéro croissant. Si deux lignes visent la même couche du même attribut d’un appareil, celle dont le numéro est le plus grand l’emporte. Une saisie manuelle de cette couche masque le calcul. L’autre couche reste indépendante.

## Préparer et lancer une cue lumière

```text
PATCHSET 1:1:1:DIM16 2:1:3:DIM16 3:1:5:DIM16
SELECT 1 2
STOREGROUP 7
PRESET 1 DIM 35000
PRESET 2 REL DIM -500
ROW 4:5 10 7 1 OFFSET 200
ROW 4:5 20 7 2
SELECT 2
SET DIM 10000
UPDATE 4:5
CLEAR
GO 4:5
```

DIM vaut 34 700 pour 1 et 9 500 pour 2. La saisie 10 000 de l’appareil 2 masque seulement l’absolu. L’ancien raccourci `RECIPE 4:5 7 1` définit la ligne 1. `UNROW 4:5 20` retire la ligne 20. Le retrait de la dernière ligne est refusé si aucune valeur manuelle ne peut maintenir la cue.

## Calcul et contrôle des pertes

| Opération | Effet sur la prochaine lecture |
|---|---|
| `COOK 4:5 MERGE` | Fige les affectations de groupe à preset. Conserve toutes les saisies manuelles. |
| `COOK 4:5 REPLACE CONFIRM` | Fige ces affectations et supprime les absolus et relatifs saisis dans cette cue, y compris ceux qui ne rencontrent aucune ligne. Conserve les autres cues et les réglages de temps de celle-ci. |
| `COOK 4:5 AUTO` | Rétablit le calcul des lignes à chaque GO. Les saisies manuelles actuelles sont conservées. |
| `BLOCK 4:5` | Inscrit la totalité de l’état suivi dans la cue et retire les lignes et le calcul figé. Les références de presets restent actives. |

Le calcul figé mémorise les couples appareil et référence. Il suit les modifications de la **valeur** des presets. Une redéfinition des groupes, une nouvelle ligne ou son retrait ne change ces couples qu’au prochain calcul. `RECIPES 4:5` affiche les lignes actuelles et `stale=1` lorsque leur calcul diffère du résultat figé. Une modification de ligne invisible car recouverte par une autre ligne peut donc laisser `stale=0`. Une seule commande d’annulation rétablit l’intégralité de l’opération.

Consulter `COOKCHECK 4:5 MERGE` ou `COOKCHECK 4:5 REPLACE` avant de valider. La liste porte sur les données propres à la cue. Une suppression peut révéler une valeur héritée du tracking. `DETAILS 4:5` indique l’état suivi des deux couches. La prévisualisation et le calcul conservent la lecture en cours. Utiliser un nouveau GO pour rappeler les affectations calculées.

- KEEP garde la saisie manuelle. ERASE la supprime, même si le calcul prévoit une référence à sa place.
- DROP retire une ancienne affectation calculée. ADD et UPDATE installent ou modifient une référence. SAME reconduit la référence.
- `collisions` compte les cibles de la proposition qui ont déjà une saisie manuelle dans la même couche. `erased` et `dropped` comptent ERASE et DROP sur toutes les pages.

Les consultations acceptent deux arguments optionnels groupés, index de départ et numéro de requête. Une page contient au plus 128 lignes. L’éditeur applique `RECEDIT révision commande` avec une des commandes ROW, UNROW et COOK. Une révision modifiée entre aperçu et écriture empêche la validation.

## Revoir plusieurs calculs

La [revue par séquence](recettes-lots.md) repère les calculs figés que les lignes ou les groupes ont rendus périmés. Sur un lot explicite de 1 à 32 cues, elle permet une fusion unique en conservant toutes les saisies manuelles. La révision, la liste ordonnée et la confirmation sont contrôlées avant le premier changement.

## Essais

`cargo test --locked --offline --test recipes --test sheet --test relative` couvre les deux couches, l’ordre de résolution, le refus d’un type absent, la modification d’un groupe, les modes de recalcul, la répétition sans dérive, le retrait de la dernière ligne, la reprise, les collisions et le retour dynamique.
