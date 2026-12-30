# Comparer une proposition d’invité avant la décision

Un invité prépare un [modèle paramétré](modeles-equipe.md) et propose les lignes résolues. Le maître peut désormais comparer les valeurs DMX du lot reçu sans le recopier dans son atelier. Cette lecture reste privée. Elle ne définit aucune macro, ne lance aucune cue sur le plateau et ne renouvelle aucun droit.

## Parcours de répétition

1. Donner le droit **Édition** au poste chargé de la feuille. Sur ce poste, lire la page contenant la cue 1:1. Dans **Modèle JSON**, vérifier un modèle qui résout `CUE_TIME 1:1 1000 0` puis `FOLLOW 1:1 2500`. Relire les deux lignes et confirmer **Proposer…**.
2. Sur le maître, ouvrir **Travail partagé**, **Lire la liste** et **Examiner le lot**. Vérifier notamment la valeur antérieure du fondu et l’enchaînement automatique. Cliquer sur **Comparer DMX…**. L’ouverture prépare la première adresse de cue repérée dans la feuille. Vérifier l’adresse et choisir l’univers, puis saisir 500 ms et cliquer sur **Comparer**.
3. Sur un gradateur 16 bits aux canaux 1 et 2, une cue à 40 000 avec un fondu initial nul donne 156 et 64. Avec le fondu proposé, à 500 ms depuis le départ isolé, on lit 78 et 32, soit 20 000. Les valeurs de cet exemple supposent une montée linéaire depuis zéro, sans autre correction. Refaire la comparaison à un autre instant si nécessaire.
4. Fermer la comparaison pour retrouver **Appliquer…**. L’examen reste valable au plus 60 secondes et s’arrête au plus tard à l’échéance du bail vérifié, même si le poste le renouvelle ensuite. Un retrait, une reconnexion ou un changement du spectacle impose de relire le contexte. Une proposition périmée exige un nouvel envoi. **Écarter l’aperçu** laisse le lot en attente. **Refuser** le termine.
5. Une confirmation du maître applique le lot entier dans une seule entrée de l’historique. **Annuler** et **Rétablir** portent sur les deux lignes. Un reçu déjà consommé ne réapplique rien, même après une annulation. En cas de réponse perdue, consulter le reçu et vérifier la sauvegarde avant de poursuivre.

## Ce que les deux trames permettent de vérifier

Le calcul utilise les deux copies de journal et les [conventions de comparaison](impact-macros.md). Une cue est lancée sur chaque copie à 0 ms, avec suivi des valeurs mais sans enchaînement FOLLOW. La vue Programmeur lit la sortie directe isolée. Une source vidéo en cours peut masquer entièrement l’écart sur le plateau. Ni ses valeurs ni leur évolution temporelle ne sont intégrées à cette simulation. Un écart nul ne prouve donc rien sur le prochain départ réel, une autre cue ou un autre univers.

Avec le droit **Modèle**, la proposition ne touche que la saisie en aveugle autorisée. Les deux trames doivent rester identiques. Vérifier les niveaux et l’ordre des appareils dans **Avant et après**. Le droit **Lecture** ne permet aucune proposition. Aucun de ces droits ne donne accès aux trames du maître.

## Protocole du maître

```text
COLLAB DIFF 1 1 9 6 1 500 1:1
OK COLLAB DIFF #6 session=1 proposal=1 until=60012 op=BATCH id=0 steps=2 universe=1 ms=500 target=1:1 blind=1 changed=2 before=<hex> after=<hex> revision=9
```

Après `DIFF`, fournir la session, le numéro du lot, sa révision, un numéro de demande positif, l’univers, les millisecondes puis `PROGRAMMER` ou `séquence:cue`. Une ligne ASCII de 160 octets maximum, entiers décimaux canoniques, un espace entre les champs. Aucun champ d’action n’est admis. Le registre retrouve le lot examiné avec `COLLAB PREVIEW`. Les deux trames contiennent chacune 512 octets en hexadécimal. Le pupitre contrôle la demande, l’identité du lot, l’échéance `until` sur l’horloge du maître, la révision et le nombre de canaux modifiés. Une erreur `ERR COLLAB DIFF #6 REVIEW …` invalide l’examen. Une cible absente ou un univers incorrect peuvent être corrigés pendant le même examen. Après huit secondes sans réponse, le pupitre abandonne cette lecture sans renvoi.

Le registre recalcule les effets lors de la comparaison et de la décision. Une divergence terminera le lot comme périmé. Après reconstruction de la transaction, le maître revérifie la révision et l’échéance avant de demander le remplacement au moteur. Une demande de remplacement déjà engagée ne peut plus être rappelée par un retrait ultérieur.

## Reproduire hors plateau

Depuis une extraction de travail, utiliser une machine avec Python, Tk et les prérequis de génération des certificats de test du projet.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo build --offline --locked --release -j2
cargo test --offline --locked -j2 --test proposal --test collaboration --test collaboration_model
python3 tests/proposal_tls.py
python3 tests/proposal_ui.py
```

Le test TLS utilise deux invités sur 127.0.0.1 et un journal temporaire. Il injecte deux trames vidéo synthétiques via le simulateur du moteur. Il vérifie la source active, les deux projections de 512 octets, les refus, le reçu, l’obsolescence d’un lot concurrent et l’historique. Le test Tk utilise des fenêtres masquées et un transport en mémoire.
