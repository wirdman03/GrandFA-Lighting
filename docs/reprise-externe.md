# Reprendre la frise après plusieurs pertes de timecode

**Une étiquette tardive peut corriger la position et les niveaux sans relancer les cues.** Cette distinction vaut aussi après une modification sur plusieurs pistes. Pour prendre immédiatement les nouvelles cibles, utiliser une recherche volontaire après avoir retiré le maître éventuel.

## Conduite

1. Lire `TC STATUS` et `TC LATENCY 7`. La dernière position brute, le sens et la position extrapolée permettent de distinguer un retour tardif d’une recherche. Au bout de 250 ms sans nouvelle position, la référence externe passe en `LOST`. Une copie de la même étiquette dans le même sens ne renouvelle pas ce délai.
2. Lire les pistes avec `TCVIEW 0 0 0 8`. Pour les modifier ensemble, reprendre la révision de cette page dans `TCEDIT`. Par exemple, si la révision vaut 9, `TCEDIT 9 10 DELETE 400 1:1 ; DELETE 400 2:1 ; ADD 600 2:2` effectue les trois changements dans une seule édition. Une collision sur la dernière opération ou une révision périmée laisse la liste entière intacte.
3. Contrôler les départs par `RATEVIEW 1 11` et `RATEVIEW 2 12`. À vitesse et pause constantes, le jeton identifie la lecture en cours, y compris si une même cue est relancée. Un nouveau point de niveau agit à la position courante dès l’édition. Un repère de départ déjà franchi attend un nouveau franchissement ou une recherche.
4. Pour reprendre en interne après le retrait d’une entrée, vérifier la pause et envoyer `TC PLAY`. Si le maître reste armé, les protections du poste peuvent imposer son retrait préalable. `TC STOP` réarme la frise à zéro. Il laisse jouer les séquences en cours.

La [position compensée](latence.md) suit toujours les étiquettes valides. Par exemple, en avant, une référence de 600 ms s’immobilise à 850 ms. La suivante à 620 ms place les courbes de gain et les cycles TC à 620 ms. La frise a déjà traité les départs jusqu’à 850 ms. Le retrait de la source pendant ce rattrapage conserve cette limite en lecture interne. Un vrai saut arrière ou une recherche explicite réévalue les repères suivant les [règles de la frise](timecode.md).

## Repères en marche arrière

Pour un rendu qui passe de 810 à 795 ms, les repères franchis ont une date **strictement supérieure à 795 et inférieure ou égale à 810**. À 795 ms le repère placé à 795 s’applique encore. Il faudra descendre sous 795 pour le quitter.

- La frise évalue les points de chaque piste dans sa version courante. Si le premier repère vient d’être franchi en arrière, elle libère la lecture dont elle a la charge. Retirer ce repère ou le déplacer au-delà des deux positions ne coupe pas la séquence. Si la piste reste vide, une recherche explicite peut libérer la lecture encore confiée à la frise.
- Une pause entre deux rendus conserve le dernier déplacement arrière à traiter. Une reprise interne traite au plus un déplacement net au prochain rendu. Si une correction tardive ramène la position au-dessus de la dernière position parcourue en arrière, le passage en pause ou en lecture interne ne fabrique aucun franchissement avant. La prochaine progression interne démarre à la position corrigée.
- Une recherche explicite reste globale. À l’inverse, une dernière portion de marche arrière sans repère franchi sur la piste voisine respecte son GO manuel, sa vitesse et sa pause. Les [identités après FOLLOW](repere-follow.md) restent applicables.
- Le retrait d’un maître avant la première étiquette MTC complète laisse le démarrage à zéro disponible. Après une position complète, le retrait fige cette position et abandonne un éventuel recalage en attente. L’historique adjacent conserve le transport. La réouverture d’une copie démarre à l’arrêt.

## Témoins de régression

Le banc utilise deux gradateurs 16 bits, quatre cues et quatre liaisons vidéo simulées. Les premiers repères sont à 400 ms et les seconds à 800 ms. Une lecture arrière de 1 000 ms suivie d’une perte à 750 ms donne les mots DMX 11 001 et 22 001, avec quatre départs au total.

| Opération indépendante | Ancien résultat observé | Résultat corrigé |
| --- | --- | --- |
| Retour arrière à 960 ms puis pause au-dessus de 800 ms | Deux nouveaux départs, valeurs 11 002 et 22 002 | Quatre départs au total, valeurs 11 001 et 22 001 |
| Édition des deux pistes de l’exemple, annulation et rétablissement, reprise à 960 ms puis perte à 710 ms | La première piste s’éteint | Les deux restent allumées. Sous 600 ms, seule la seconde est libérée |
| Dernière milliseconde de 800 à 799 ms, GO manuel et pause à 157 % sur la piste voisine sans franchissement | La voisine redémarre aussi | Seule la première piste change de cue |
| Marche avant, retrait à 630 ms après avoir atteint 850 ms, repères de 800 ms modifiés | Deux départs au retour à 800 ms | Aucun départ à 800 ms. Un nouveau repère à 851 ms part une fois |
| Un quart MTC puis retrait avant la première position, deux repères à zéro | Aucun départ à la lecture | Les deux partent une fois |

### Rejouer les contrôles

Depuis une extraction de travail avec un dossier `.tmp` privé, la compilation de test fournit aussi l’exécutable local de contrôle. Sur Windows, ajouter le suffixe `.exe` au chemin fourni au scénario Python.

```sh
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked -j1 --test reprise_externe --test timing --test timeline --test latency --test follow_marker -- --test-threads=1
cargo test --offline --locked -j1 --lib timecode:: -- --test-threads=1
cargo clippy --offline --locked -j1 --test reprise_externe -- -D warnings
LANTERNE_REPRISE_EXE="$PWD/target/debug/lanterne" python3 -B tests/reprise_externe.py -v
```

Les huit essais Rust imposent les dates. Ils couvrent les sept longueurs de groupe MTC incomplet, la localisation complète, les corrections successives, les liaisons vidéo, l’historique et 96 combinaisons de bornes en marche arrière, en pause ou en reprise. Avec les régressions ciblées, 45 essais Rust ont réussi dans la copie de contrôle.

Les trois scénarios du processus privé vérifient les trames locales de 512 octets, les propriétaires, les jetons et le compteur vidéo. Deux échouaient sur le binaire initial. Tous trois passent après correction. La vérification de pause exige que la commande atteigne le moteur au-dessus de 800 ms et signale explicitement un dépassement. Les seuls échanges du banc passent par les tubes du processus. Ces contrôles ne mesurent ni un câble, ni une sortie physique, ni la réception par un logiciel vidéo.
