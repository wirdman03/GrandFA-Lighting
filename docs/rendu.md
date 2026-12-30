# Assemblage des univers et comparaison des sorties

Le calcul de chaque image parcourt les projecteurs par ID. Le moteur ouvre un curseur par séquence portant au moins une piste absolue. Les attributs physiques de chaque mode sont visités par nom, comme dans les pistes. Les valeurs sont écrites aux adresses du mode, indépendamment de l’ordre de calcul. La permutation est réutilisée seulement entre modes identiques consécutifs de la même image. Un canal manquant, une première valeur encore en délai ou une séquence ne portant que du relatif ne fournit aucune voix absolue.

Les huit premiers curseurs tiennent dans le tableau local. À partir de neuf, une table temporaire reçoit toutes les voix actives. Elle est réservée en une fois pour l’image. En cas d’échec de la réservation, la recherche par clé reste possible. Le seuil de huit ne limite pas la conduite. Aucun curseur ne traverse une édition ou un changement d’horloge.

Quand les séquences sont très dispersées, une file présente les seules voix pouvant participer à l’ID visité. Elle est utilisée au-delà de huit voix si le nombre de pistes est au plus égal au quart du produit du nombre de voix et du nombre de projecteurs. Les entrées sont triées par ID puis par position dans la table. Un attribut virtuel laissé entre deux ID doit repasser par la file avant le vote. Pour les petites tables avec au plus une piste pour deux appareils sur l’ensemble des voix, une simple borne inférieure permet d’écarter les intervalles sans piste.

Les parcours appliquent les mêmes règles de [priorité](priorites.md). Ils conservent l’ordre des séquences pour les votes complets. Pour les attributs autres que DIM, en l’absence de couche supplémentaire et de prise partielle, on peut commencer par le gagnant potentiel, puis chercher la première valeur disponible. Sans piste absolue pour un projecteur, sa base est la valeur de repos. Les fondus de retrait, les corrections relatives, le programmeur, les entrées vidéo et les autres couches conservent leur traitement. Les consultations ponctuelles, les intensités virtuelles et les parents restent calculés par clé.

Chaque table de relâchement possède une borne supérieure inclusive de sa dernière date utile. Après cette date, le moteur évite deux recherches par paramètre et par couche. Les entrées restent disponibles pour une interrogation simulée antérieure, jusqu’à leur retrait normal. Remplacer une durée longue par une durée courte peut laisser une borne trop haute, jamais trop basse. Le test individuel reste décisif tant que la borne n’a pas été dépassée.

## Vérifier à horloge commune

```sh
cargo test --offline --locked --release --lib frame_walk
cargo test --offline --locked --release --lib engine::releases
cargo test --offline --locked --release --lib frame_walk::tests::measure_alternating -- --ignored --nocapture
sh tools/compare_frames.sh
```

Les deux premiers contrôles vérifient les sorties, les permutations, les trajectoires de relâchement, les limites de l’horloge, le passage à neuf voix, les matrices, les entrées, les mouvements de masters, les profils et les changements de journal. Le troisième alterne les parcours sur une même instance. Le dernier compile deux bibliothèques distinctes, l’ancienne et la copie de travail. Il compare les réponses, les déclenchements et chaque octet de chaque univers aux mêmes instants. Les trois commandes refusées préservent le journal. Le contrôle indépendant demande aussi l’égalité des journaux à la fin de chaque scénario.

| Cas | Référence | Nouveau | Gain |
|---|---:|---:|---:|
| 1 024 RGB, 3 séquences de 4 096 pistes | 705 µs | 303 µs | 57 à 59 % |
| Après les trois arrêts avec fondu | 384 µs | 189 µs | 51 à 55 % |
| Cinq pistes actives parmi 4 096 | 191 µs | 168 µs | 12 à 14 % |
| Huit séquences, profils mélangés, Soft LTP et relatif | 215 µs | 141 µs | 29 à 34 % |

Les mesures comprennent la construction et la destruction des univers. Elles excluent le réveil du moteur et l’envoi au pilote. Les campagnes d’endurance continuaient en parallèle. Une première variante sans borne temporelle régressait de 5 à 9 % après les arrêts. Elle a été écartée. Les conditions d’[endurance](endurance.md) restent inchangées.

## Plus de huit séquences

| Cas | Avant | Avec la table étendue |
|---|---:|---:|
| 3 séquences de 4 096 pistes | 148 µs | 152 µs |
| 1 séquence sur cinq paramètres parmi 4 096 | 63 µs | 61 µs |
| 8 séquences, profils mélangés et relatif | 142 µs | 146 µs |
| 9 séquences sur les mêmes 256 RGB | 354 µs | 64 µs |
| 32 séquences sur les mêmes 256 RGB, dont Soft LTP | 1 285 µs | 396 µs |
| 8 séquences de huit RGB | 110 µs | 63 µs |
| 257 séquences de huit RGB | 12 771 µs | 217 µs |
| 257 séquences de huit RGB, dont Soft LTP | 12 693 µs | 216 µs |
| Les 257 séquences arrêtées | 3 295 µs | 62 µs |

La version à table étendue coûte autour de 4 µs de plus dans deux des cas à huit séquences ou moins de ce passage. Deux passages de développement supplémentaires donnent 214 et 215 µs à 257 séquences de huit RGB. Ce scénario ne garantit aucune capacité en nombre d’appareils ou de lectures simultanées. Les mesures de calcul seules ne certifient ni la régularité de l’horloge ni la réception des paquets.
