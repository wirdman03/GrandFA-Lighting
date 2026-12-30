# Changer de preset pendant un fondu

Les règles suivantes décrivent Lanterne. Elles complètent les [références de presets](references-presets.md), les [priorités](priorites.md) et [Prog Time](temps-prog.md).

## Ce qui reste en mouvement

La commande `UNPRESET 1 RELINK 2` redirige les liens vers le preset 2. Les copies restent fixes. Un lien absolu avec un décalage de +5 000 donne 65 535 avec les définitions 62 000 et 63 000. Le même remplacement avec −5 000 déplace la cible de 57 000 à 58 000. La comparaison se fait donc par projecteur, attribut et couche, avant mélange et master. L’absolu est borné à 0…65 535, le relatif à −65 535…65 535.

- En direct, un remplacement recalcule le niveau à l’avancement courant. Une différence de cible peut changer la sortie immédiatement. Cette règle vaut aussi pour un lot `PRESETLOT`.
- Sur le programmeur, annuler ou rétablir le remplacement à cible identique conserve le départ, le délai et le fondu, même si Prog Time a depuis été désactivé. Quand le changement de lien modifie la cible, l’historique reprend au niveau atteint selon les temps de saisie en vigueur. Modifier seulement la valeur du même preset conserve son horaire.
- Choisir explicitement un autre preset par `USE` est une nouvelle saisie, même à valeur égale. À la réutilisation d’un numéro supprimé, le moteur distingue le nouveau preset de l’ancien. Il garde la première origine des liens directs redirigés jusqu’au remplacement ou au retrait de la saisie. Le rejeu reconstruit cette information avec les commandes existantes.
- La piste d’une séquence garde son horloge de GO pendant une reliaison, y compris si la cue a hérité du lien. `HOLDSEQ` fige l’avancement local. `STOP` capture le point de départ du retrait et continue de recalculer la destination sous-jacente. Un GO en cours de retrait repart du niveau repris et des liens alors disponibles.

## Repères de contrôle

À égalité de rang sur DIM, la séquence 11 en HTP conserve l’absolu face à la 21 en LTP. La correction signée revient au GO le plus récent. Le scénario reprend la cue 21:1.5 qui hérite des deux liens de 21:1, face à un deuxième projecteur en copie et à un troisième sans lien. À 300 ms, le GO pendant le retrait conserve 18 887, 18 887 et 11 475. Après une annulation groupée, `REFS` peut présenter un lien enregistré sur 21:1 et un lien actif différent sur 21:1.5.

Le banc de fusion calcule séparément les niveaux et corrections avec arrondi au plus proche, les demi-codes à l’écart de zéro. Il compare 14 126 trames complètes de 512 octets, avec les deux ordres d’octets sur 16 bits. Il vérifie aussi la réouverture en mémoire des images de sauvegarde avec et sans enveloppe CRC, sans reprendre les GO ni les fondus temporaires. Il utilise une horloge simulée, y compris un saut à la limite du compteur. Il ne mesure aucune liaison matérielle.

~~~sh
cargo test --locked --offline -j1 --test merge_presets --test merge_oracle --test preset_refs --test preset_batch --test prog_time --test time_sources -- --test-threads=1
~~~
