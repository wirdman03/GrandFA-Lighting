# Deux heures de conduite simulée

Le test long_play.rs fait avancer le moteur à des dates imposées. Il vérifie les départs de cue et les valeurs 16 bits des trames en mémoire. Les deux heures sont deux scénarios indépendants. Il n’y a ni attente entre les trames ni émission vers un projecteur.

## Première heure · une trame toutes les 25 ms

Deux séquences avancent ensemble sur 360 pas de dix secondes. Le spectacle est construit par commandes, encodé puis relu avant le départ. Les numéros de cue sont espacés afin de détecter un mauvais choix du successeur.

| Séquence | Départs | Temps et suivi |
|---|---|---|
| 23 | Premier repère à zéro, puis 359 enchaînements `FOLLOW` | Le panoramique hérite sur huit cues du lien au preset 23. Sa partie attend 500 ms puis évolue sur 6 000 ms. L’attente de 3 500 ms termine chaque pas. |
| 5 | 360 repères de timecode, premier à zéro | La partie du panoramique commande ensemble la valeur absolue et la correction signée. La correction est réécrite toutes les trois cues. |

Le [temps individuel](parts.md) du tilt de la séquence 23 est prioritaire sur une partie de 17 secondes. Son délai de 207 ms et son fondu de 1 901 ms ne doivent donc jamais retarder le départ suivant. La partie du panoramique reste déterminante même quand la valeur est [héritée](origine-cues.md).

Les deux premiers appareils possèdent chacun trois attributs. Le troisième reçoit les deux intensités en HTP. L’essai contrôle les sept mots de l’univers 42 sur les canaux 499 à 512, dont un panoramique avec l’octet fin placé avant l’octet fort. Les 498 premiers canaux doivent rester à zéro.

Le calcul attendu part des cibles synthétiques et du numéro de pas. Chaque transition effective finit avant le pas suivant. Son départ peut ainsi être déduit de la destination précédente, sans relire les sorties du moteur. Le calcul utilise une pente signée et le reste de la division entière, avec arrondi des demi-unités en s’éloignant de zéro. Les deux couches sont arrondies séparément, puis additionnées et bornées. L’intensité commune est le maximum des deux fondus.

Le preset 23 change à 902 150 puis à 2 722 125 ms. Le premier changement sature la cible à 65 535. Le second intervient pendant une cue qui a hérité de la référence. Chaque changement agit sur la destination du fondu en cours. La dernière cue a gardé un décalage de −4 231. Son panoramique passe de 5 269 à 47 769 lors de `UNDO`, puis revient à 5 269 avec `REDO`. Les deux lectures restent actives, sans nouveau départ.

Entre 0 et 3 600 000 ms inclus, le test vérifie **144 001 trames, 1 008 007 mots et 720 départs**. Il contrôle aussi les adresses actives, les temps restants, l’absence de double départ à date égale et la fin sans retour au début. Une seconde relecture du journal doit retrouver le spectacle à l’arrêt. Un `GO 23:6110` suivi d’une édition du preset confirme que le lien est toujours actif.

## Seconde heure · fractions de milliseconde

Chaque cycle dure 4 999 ms de lecture puis 1 ms de pause du timecode. Le [tempo](tempo.md) alterne entre 121 et 119 BPM pendant 720 cycles. Chaque paire fait avancer la position de 9 998 ms exactement. Le calcul attendu conserve les fractions en cent-vingtièmes de milliseconde.

La première séquence alterne deux cues toutes les 4 999 ms de transport. La seconde reçoit une courbe `TC LEVEL` de 65 535 à zéro sur toute la durée. Les contrôles portent sur le dernier instant avant chaque repère, son franchissement et chaque pause. Le scénario attend 722 départs, premier instant inclus, et une position finale de **3 599 280 ms**. `TC STOP` retire le gain de la courbe et conserve les cues actives. `STOP ALL` rend les deux intensités nulles.

## Trois scénarios de rupture

- Une [pause locale](pause-sequence.md) de 1 450 ms décale le `FOLLOW`. Une pause du [timecode](timecode.md) de 2 000 ms laisse les fondus avancer. À 3 000 ms un repère prime sur un `FOLLOW` simultané et un autre remplace une cue suspendue. L’ancien jeton est refusé. Une pause exactement sur le repère suivant conserve ce départ pour le premier rendu disponible.
- La référence `TC SYNC` se perd au bout de 250 ms. Un échantillon reçu en retard conserve les repères déjà joués. Sa répétition ne prolonge pas l’échéance. Un saut franchit plusieurs cues et ne retient que le dernier repère de chaque piste. Une recherche arrière réarme les repères. Un GO manuel préserve sa séquence lors d’une recherche avant le premier repère.
- Une interruption de dix secondes laisse passer plusieurs échéances. Chaque séquence n’avance que d’une cue à la reprise. Les départs suivent les échéances puis les numéros de séquence à égalité. Un arrêt progressif [LTP](priorites.md) sur une seconde rejoint la contribution encore mobile de la séquence restante.

## Reproduire

Depuis la racine d’une copie de travail avec Cargo et Rust 1.85 ou ultérieur, exécuter les commandes suivantes.

```sh
cargo test --offline --locked --test long_play -- --nocapture
cargo test --offline --locked --release --test long_play -- --nocapture
cargo clippy --offline --locked --lib --test long_play -- -Dwarnings
```

Le contrôle porte sur les instants échantillonnés et sur les données du journal en mémoire. L’écriture sur disque, les délais du système, le réseau et les équipements physiques restent hors du banc. La tenue réelle des échéances dépend des [essais d’endurance](endurance.md).
