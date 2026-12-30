# Situer les retards du rendu par rapport à un témoin indépendant

Sur le **même Mac et le même démarrage**, lancer le témoin indépendant et un moteur de laboratoire avec [l’historique des périodes manquées](endurance.md). Les deux programmes lisent l’horloge Mach de la machine. Le témoin ne connaît ni le moteur, ni ses échéances, ni le spectacle. Il s’endort sur sa propre grille de 5 ms. Il ne réveille aucune autre tâche et ne change aucune priorité. Ce banc ajoute sa propre charge de mesure.

Dans un répertoire de mesure neuf, depuis la racine du dépôt sur Mac avec Rust et Python 3.10 ou plus récents, après une construction optimisée du moteur, utiliser les commandes suivantes.

```sh
mkdir -p .tmp
d=$(mktemp -d "$PWD/.tmp/cadence.XXXXXX") || exit 1
rustc --edition=2021 -O tests/cadence_lab/witness.rs -o "$d/temoin" || exit 1
cp target/release/lanterne "$d/moteur" || exit 1
shasum -a 256 "$d/temoin" "$d/moteur"
"$d/temoin" 150 >"$d/temoin.log" &
observateur=$!
resultat=0
LANTERNE_LAB_WORK=1 python3 -B tests/endurance.py 120 --interval 10 \
    --engine "$d/moteur" >"$d/moteur.jsonl" || resultat=$?
wait "$observateur" || exit 1
python3 -B tests/cadence_lab/compare.py "$d/moteur.jsonl" "$d/temoin.log" || exit 1
printf 'Code de retour du moteur et du banc %s\n' "$resultat"
```

Chaque dépassement d’au moins 5 000 µs du témoin donne une ligne `gap` avec l’échantillon précédent, la lecture juste avant l’attente, la cible et l’heure réelle de reprise. Toutes les trente secondes et à la fin, un bilan contrôle le nombre d’échantillons et les périodes non observées. Le lecteur vérifie la chronologie et les sommes des deux journaux. Pendant un essai, l’option `--partial` lit le témoin jusqu’au dernier bilan cohérent. Un fichier lu au milieu d’une écriture peut devoir être relu.

Le lecteur recale chaque retard du rendu sur l’origine Mach mesurée par le moteur. La fenêtre va de l’échéance manquée au début de la nouvelle image. Pour chaque événement, lire les champs suivants.

- `coverage=outside` indique qu’une partie de la fenêtre est hors du relevé du témoin. Aucune comparaison chiffrée n’est possible.
- `common_us` et `possible_us` bornent la durée commune aux fenêtres de retard du moteur et du témoin. Les calculs tiennent compte de la largeur de la mesure de l’origine et des arrondis en microsecondes. Un zéro peut également correspondre à un retard du témoin inférieur à son seuil.
- `witness_already_late` compte les passages où le témoin a atteint sa cible avant même d’avoir pu demander une attente. Ces passages sont signalés à part.
- `unknown_ticks` indique les périodes dont les lignes détaillées ont été remplacées dans le moteur, après attente, commande et rendu. Ces périodes restent dans le verdict du moteur.
- Le champ `engine_passed` conserve le verdict de l’essai d’endurance. Une valeur `null` signale un résultat encore inconnu. Le succès de la comparaison signale uniquement que les journaux ont pu être lus.

Un recouvrement temporel ne détermine pas la cause du retard. Une perte de période reste un échec, même si le témoin est en retard au même instant. Le banc ne lit ni paquet physique ni image projetée.
