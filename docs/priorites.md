# R4 et R5 · Décider à qui appartient un attribut

La [référence grandMA3 2.5 sur les priorités et le Soft LTP](https://help.malighting.com/grandMA3/2.5/HTML/cue_playback.html) décrit le passage de main entre lectures et l’effet du fader. Lanterne définit ses propres règles numériques, ses propres extensions aux corrections et ses [masters de lecture](https://help.malighting.com/grandMA3/2.5/HTML/cue_sequence_settings.html). Les comportements ci-dessous sont des contrats de Lanterne, vérifiés sur des sorties synthétiques. Aucune lecture de spectacle tiers ni observation sur des projecteurs réels.

## Essai de passage de main

```text
PATCH 1 1 509 DIM=1+2,PAN=3+4
SELECT 1
SET DIM 30000
SET PAN 50000
STORE 9:1 0
SET DIM 60000
SET PAN 10000
STORE 2:1 0
CLEAR
MODE 9 LTP
MODE 2 LTP
SOFT 2 ON
FADER 2 0
GO 9:1
GO 2:1
FADER 2 32768
MIXVIEW 1 DIM 0 7
TRACE 1 PAN
```

À mi-course, DIM vaut 45 000 et PAN vaut 30 000. À zéro, la séquence 9 reprend les deux attributs avec leurs valeurs courantes. Le fader de la séquence 9 peut bouger pendant le croisement. À fond, la 2 s’impose. Les octets fins et forts proviennent toujours du même résultat 16 bits.

## Ordre de décision

Une séquence en cours propose une valeur par couple projecteur et attribut dont elle détient une piste. Une piste en attente de son premier départ ne vote pas pendant son délai. Les pistes relatives votent séparément. Un nouveau GO reçoit un numéro croissant, même à horodatage identique.

1. Une séquence en mode SUPER peut imposer un attribut devant les autres lectures, le programmeur, les entrées externes et les impulsions. En son absence, une séquence SWAP a priorité sur les niveaux DIM ordinaires. Les autres attributs d’une SWAP sont traités en LTP ordinaire. Le mode SUPER reste soumis à la correction REL, au [repérage et au maintien](reperage.md), au parent, aux masters applicables et à la calibration.
2. Dans une même classe, le plus grand rang `PRIORITY séquence 0..255` gagne. Le rang vaut 100 par défaut. À égalité, les intensités absolues HTP priment sur les LTP ordinaires. Le niveau le plus élevé gagne entre HTP. La correction relative DIM se compare en LTP.
3. À égalité entre HTP de même niveau, puis entre LTP de même rang, le GO le plus récent décide, indépendamment du numéro de séquence. Les fondus de STOP visent les couches inférieures recalculées à chaque trame. Un nouveau départ gagnant reprend la main. La restitution SUPER recalcule aussi le programmeur et la vidéo. Le départ et le retrait d’une même paire SUPER absolue et relative utilisent un seul fondu.
4. Les corrections ordinaires de la lecture s’appliquent avant les impulsions, la vidéo puis le programmeur. Une correction du programmeur remplace l’ordinaire et s’applique après la valeur absolue. Une absolue SUPER masque ces corrections ordinaires. Une relative SUPER peut agir seule sur la valeur absolue en cours. La correction de sortie REL intervient ensuite.

`MODE séquence HTP|LTP|SWAP|SUPER` agit immédiatement sur les pistes actives. Choisir `SOFT séquence ON` en LTP pour utiliser le fader et sa courbe de timecode comme poids de fondu sur tous les attributs, corrections signées comprises. La commande OFF ou la sortie du mode LTP rend le fader à son usage ordinaire. À zéro la contribution est absente. Aux positions intermédiaires, les lectures de même classe et de même rang se composent de la plus ancienne à la plus récente. Sans prédécesseur de ce rang, le point de départ est le repos, ou zéro pour la correction.

## Masters de lecture

`PLAYGROUP séquence numéro` affecte une séquence à un des 16 masters. Zéro retire l’affectation. `PLAYMASTER numéro niveau` définit un facteur de 0 à 65 535 commun à tous les DIM de ce groupe, appliqué avant la comparaison. Les positions, les couleurs et les autres attributs restent indépendants. La valeur par défaut est le plein feu.

Le fader manuel, sa courbe de timecode et le master de lecture se multiplient. En Soft LTP, la contribution DIM est atténuée par son seul master de lecture avant le mélange, et le fader avec sa courbe sert une seule fois de poids. Après le mélange, le gradateur parent, le plus strict des inhibiteurs et le grand master s’appliquent selon le patch. `EXEMPT appareil ON` ne retire que le grand master. Une intensité virtuelle atténue les canaux additifs.

## Observer et vérifier

La [vue Priorités et masters](mix-ui.md) demande `MIXVIEW appareil attribut début requête`. L’appareil 0 et l’attribut DIM affichent le tableau seul. Une page contient 32 séquences. Les colonnes par séquence indiquent son numéro, son nom ou un tiret, la cue en cours, le mode, le rang, Soft, le fader, le gain effectif, le master, les propositions absolue et relative puis l’ordre GO. `MIXEDIT révision commande` protège les changements contre un état périmé. Le journal garde la commande appliquée, jamais la consultation ni le jeton.

Les [comparaisons indépendantes](oracle-priorites.md) couvrent 3 674 images et cinq cas de continuité des paires SUPER. Les essais de `tests/priority.rs` couvrent les croisements à deux et trois lecteurs, l’ordre des départs, le mouvement de la lecture sous-jacente, les corrections, les masters, la réplique du journal, les entrées USB en mémoire et la restitution. Les essais du pupitre utilisent des captures synthétiques sur deux modes de transport.

```sh
cargo test --locked --offline --test priority --test multi --test relative --test routes
cargo build --locked --offline --release
python3 -B tests/mix_ui.py
python3 -B tests/mix_ui.py --pipes
```
