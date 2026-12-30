# E6 · Retrouver un enregistrement interrompu

Dans un pupitre rattaché, ouvrir **Sauvegardes** puis **Vérifier le dernier enregistrement en conduite** avant de demander une nouvelle écriture. Cette vérification est également nécessaire après avoir détaché le pupitre et rouvert le même dossier sur un moteur déjà actif. Elle ne relance pas la sauvegarde.

Si le rédacteur reste occupé, le suivi automatique s'arrête après 60 secondes. Cette limite concerne le suivi seul. Une nouvelle vérification peut encore indiquer une écriture en cours. Le relevé final porte sur le dernier ticket connu du moteur. Même une réponse favorable ne permet pas d'attribuer rétroactivement ce ticket à une demande dont l'accusé s'est perdu.

Une révision acquittée peut être antérieure au travail courant, y compris après annulation et rétablissement. En cas d'échec, vérifier le principal et la copie précédente. Une publication a pu avoir lieu avant l'erreur de confirmation. Voir [la sauvegarde en conduite](enregistrement-conduite.md).

Pour [deux coupures rapprochées](recus-deux-coupures.md), vérifie l’incertitude affichée entre les deux contrôles et la révision du dernier reçu. La fin du délai de vérification n’interrompt aucune écriture.

| Cas reproduit | Avant | Après |
|---|---|---|
| Remplacement du contenu du précédent pendant une suspension injectée après synchronisation du principal | Succès annoncé malgré le changement | Confirmation incertaine, octets maintenus pour examen |
| Réouverture du même dossier avec le PID existant | Démarrage permis sans vérification du dernier reçu | Vérification seule, aucune écriture automatique |
| Suivi expiré, contrôle manuel WRITING puis SAVED | L'avertissement d'interruption disparaissait | L'avertissement subsiste avec les deux révisions et un seul START |

Le stockage revérifie les fichiers associés après synchronisation, y compris sur une opération identique. Les verrous, les deux versions de fichier et la rotation restent inchangés. Cette relecture supplémentaire peut allonger le travail du rédacteur. Elle ne rend pas deux renommages atomiques ensemble et ne garantit pas l'absence d'écritures externes après contrôle.

Un autre test enregistre la révision 1 dans un répertoire temporaire et suspend son retour. Pendant cette attente, l'éditeur accepte deux éditions et trois opérations d'annulation ou de rétablissement. Le banc simule ensuite une confirmation perdue après publication. Le reçu reste en échec avec la révision courante 6. Une demande périmée est refusée. Après demande explicite avec ticket à jour, le principal contient la révision 6 et le précédent les octets de la révision 1.

## Rejouer

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0
cargo fmt --check
cargo build --release --locked --offline
cargo clippy --locked --offline --all-targets -- -D warnings
cargo test --offline --locked --lib storage::tests
cargo test --offline --locked --bin lanterne control::live_save::
cargo test --offline --locked --test storage
python3 -B tests/storage_incidents.py
for t in live_save_resume live_save_ui live_save_desktop live_save_protocol local_windows desk_view
do
    python3 -B "tests/$t.py" || exit 1
done
```

Sur macOS ARM64, les 33 tests Rust ciblés, les 35 interruptions et reprises du banc de stockage et les 39 essais Python exécutés passent. Huit essais natifs Windows restent à vérifier. Les suspensions sont contrôlées par des canaux dans les tests Rust ou une horloge simulée dans Tk masqué. Aucune mise en panne physique du disque.
