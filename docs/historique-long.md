# Sauvegarder et reprendre un historique long

**Avant de revenir en arrière, crée un point de retour si tu veux conserver les deux versions.** La sauvegarde contient le travail validé au moment où tu la demandes. Tu peux encore rétablir les opérations annulées tant que tu restes dans la session et que tu ne crées aucune nouvelle édition. À la réouverture du fichier, la pile de rétablissement est vide.

Dans [Historique et points de retour](historique-ui.md), sélectionne la dernière opération à inclure et contrôle le nombre affiché. Une annulation groupée reconstruit une seule fois le spectacle visé. Un lot validé compte pour une opération, y compris quand il provient d’une macro. Modifier la macro change ses prochains appels. Les appels déjà enregistrés gardent les actions de l’époque.

**Regarde les niveaux avant de valider.** Annuler un changement de preset peut agir sur la cue en cours. Retirer la cue arrête sa lecture. La rétablir ne donne aucun nouvel ordre de départ. Après chargement, les valeurs du programmeur peuvent déjà être présentes, même sans lecture active.

## Si le moteur refuse une opération

- Au-delà de 64 actions ou de 4 096 octets de corps, y compris après normalisation, scinde le lot. Chaque nouveau lot validé aura sa propre entrée dans l’historique. Si une action du lot échoue, l’ensemble est refusé et la pile de rétablissement reste disponible.
- La limite du journal local est de 128 Mio, en-tête et fin inclus. Le nombre d’opérations seul ne donne pas la taille. Si une sauvegarde automatique est suspendue après application, vérifie le travail en mémoire et le fichier avant toute nouvelle décision. Évite de rejouer une édition déjà appliquée.
- En cas d’erreur de lecture, préserve le dossier et [compare les sauvegardes](choix-reprise.md). Une copie précédente invalide bloque la réparation. Avec une copie valide, la [réparation explicite](stockage.md) préserve un principal différent dans un fichier `.preserved`. Deux historiques différents peuvent avoir exactement la même taille et le même nombre d’opérations.

## Vérification reproductible

Le test Rust construit d’abord les commandes attendues et les niveaux à chaque étape. Il compare ensuite les deux trames complètes de 512 octets en mémoire. L’univers 42 reçoit le DIM et le PAN 16 bits du programmeur, octets fins avant les octets forts dans les quatre derniers canaux. L’univers 32 768 reçoit le DIM16 d’une cue liée au preset 77. Le test vérifie aussi la sélection, le détail de la cue, le preset, le corps courant de la macro et le texte complet du journal. Le calcul du CRC32 de référence traite les bits un par un sans appeler le code de mise en fichier du moteur.

Le contrôle ordinaire exerce 2 056 opérations, quatre annulations, quatre rétablissements et une relecture. Deux tests supplémentaires s’exécutent sur demande. Le premier fait jouer 8 200 opérations, dont 16 appels de macro et 16 lots de 64 actions.

1. Annuler 4 098 opérations. Vérifier les pages de 64 entrées dans les deux sens, créer un point et enregistrer une copie de secours. Refuser l’écrasement du point, le lot en erreur à la dernière action et les dépassements.
2. Rétablir 4 097 opérations. Remplacer le dernier lot par un autre de même taille. Vérifier la perte du dernier rétablissement, la rotation et l’absence de nouvelle rotation lors d’une sauvegarde identique.
3. Tout annuler, puis tout rétablir. Vérifier l’arrêt de la lecture et son redémarrage uniquement sur ordre explicite.
4. Refuser une dernière action invalide malgré un CRC correct. Altérer un chiffre du principal, tronquer la copie précédente et vérifier le refus de réparation sans perte supplémentaire. Remettre les octets valides de la copie précédente dans le dossier fictif. Vérifier la réparation, la conservation exacte des octets endommagés et la stabilité du point et des deux générations de secours.

Ces commandes partent de la racine du projet. Les fichiers des essais étendus restent dans des dossiers temporaires propres au test, supprimés à sa fermeture normale.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked -j2 --test history_long
cargo test --offline --locked -j2 --release --test history_long -- --include-ignored --nocapture --test-threads=1
cargo clippy --offline --locked -j2 --test history_long -- -D warnings
```
