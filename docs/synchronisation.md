# Mesure de la synchronisation lumière et vidéo

Le module Rust `sync_meter.rs` associe deux horodatages monotones du même processus à un identifiant de déclenchement. L’écart signé vaut **réception vidéo moins réception lumière** en microsecondes. Ainsi, −8 000 signifie que la vidéo a été reçue 8 ms avant la lumière. Un signe positif indique une vidéo reçue plus tard.

Le banc mesure les retours logiciels observés aux deux extrémités locales. Une trame reçue après le GO peut encore contenir le niveau précédent pendant un délai de cue. La date du premier changement de valeur, la projection d’une image, le temps de réponse d’un appareil et la lumière effectivement émise restent des mesures distinctes.

Pour une mesure directe des deux sorties UDP avec export CSV et lecture des écarts repère par repère, ouvrir le [banc de l’accueil](banc-av.md).

## Utilisation sur le banc

Avec le spectacle Prisme chargé et les lectures arrêtées, envoyer les commandes suivantes une par une dans le pupitre. Laisser passer au moins une trame entre deux lancements et avant la lecture des statistiques. À 40 Hz, un intervalle de 100 ms donne quatre périodes nominales.

```text
MM SYNC RESET
MM GO 1:1 14
MM GO 1:1 18
MM SYNC
```

Le cas nominal produit `samples=2` et `pending=0`. Deux lancements de la même séquence avant la prochaine trame peuvent se substituer l’un à l’autre. Le premier est alors compté comme perdu. Pour distinguer la durée de la transaction et le décalage de réception, conserver aussi la réponse de chaque [commande MM GO](madmapper.md).

## Contrat du compteur

1. Attribuer un nouvel identifiant `u64` croissant à chaque déclenchement couplé. Ne jamais utiliser le numéro de cue comme identifiant, car il peut être rejoué.
2. Partager `Meter::default()` par clonage. Signaler la première trame lumière validée avec `light(id, instant)` et la réception vidéo validée avec `video(id, instant)`. Prendre l’horodatage au point de réception. L’ordre des deux appels est libre. Le premier appel de chaque côté fait foi.
3. Lorsqu’une mesure est impossible, appeler `miss(id)`. Une perte déclarée clôt la mesure. Une paire complète reste acquise. Il n’y a pas d’expiration automatique fondée sur le temps.
4. Lire `stats()` pour obtenir une ligne de mesures. Le tri et la construction de la réponse travaillent sur une copie locale, après libération du verrou. Le compteur prend brièvement un verrou commun pour actualiser ou copier son état. Aucun engagement de temps réel strict.
5. Utiliser `reset()` entre deux campagnes. Les compteurs et les observations sont réinitialisés. Les identifiants jusqu’au plus grand déjà vu restent écartés. Garder le compteur d’identifiants croissant. Pour séparer deux campagnes, attendre aussi que les déclenchements précédents soient traités ou déclarés perdus, car un identifiant jamais observé ne peut pas être daté par le compteur.

## Interprétation

La fenêtre conserve les 4 096 plus grands identifiants observés, y compris les pertes et les observations incomplètes. Elle couvre environ 102 secondes à 40 déclenchements par seconde ou 68 minutes à un déclenchement par seconde. Ne pas confondre fréquence des trames et fréquence des déclenchements. Pour une campagne de 30 minutes à haute fréquence, conserver les relevés intermédiaires et le nombre de mesures couvertes. Une médiane de médianes ne permet pas de reconstituer le percentile global.

| Champ | Interprétation |
|---|---|
| `samples`, `pending` | Paires complètes et observations attendant leur seconde réception dans la fenêtre. |
| `p50_us`, `p95_us` | Médiane des écarts signés et valeur de rang supérieur ou égal à 95 % de l’effectif trié. Pour un effectif pair, la médiane est la moyenne des deux valeurs centrales tronquée vers zéro. |
| `min_us`, `max_us` | Plus petit et plus grand écarts signés. Si la vidéo est systématiquement précoce, les deux peuvent être négatifs. |
| `abs_p50_us`, `abs_p95_us`, `abs_max_us` | Même calcul sur les magnitudes. Utiliser ces valeurs pour vérifier une tolérance indépendante du sens. |
| `drift_us` | Écart de la dernière paire moins celui de la première, dans l’ordre des identifiants. Cet indicateur est sensible aux valeurs extrêmes et ne mesure pas une pente d’horloge. |
| `matched`, `missed` | Totaux des paires achevées et des pertes explicites depuis la dernière remise à zéro. |
| `duplicates`, `stale`, `evicted` | Retours redondants ou après clôture, retours trop anciens déjà exclus, observations incomplètes sorties de la fenêtre. |

Les mesures de temps sont nulles par convention sans paire complète. Vérifier `samples` avant toute conclusion. La dérive exige au moins deux paires. Une perte n’ajoute jamais un écart artificiel de zéro dans la distribution.
