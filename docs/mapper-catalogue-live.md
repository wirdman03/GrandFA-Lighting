# Changer de catalogue OSCQuery pendant la conduite

**Couper puis relire** permet de travailler sur une nouvelle version du projet vidéo pendant que les lumières continuent. Cette action retire en une fois les numéros de cue et les admissions de paramètres OSC de **toutes les séquences**. Elle ferme la sortie OSC et oublie sa cible. Les lectures lumière, le journal, les plans MIDI et le serveur vidéo ne sont pas modifiés. Un paquet déjà engagé peut finir sa course. Une cue peut donc avoir transmis son numéro et seulement une partie de ses paramètres.

## Changement prévu

1. Avant de changer le projet vidéo, ouvrir la passerelle sur OSCQuery. Vérifier la cible UDP active et saisir l’adresse HTTP numérique du catalogue à lire.
2. Choisir **Couper puis relire**. Contrôler les deux destinations et confirmer dans les huit secondes. Pour une coupure immédiate sans lecture, **Arrêt total** reste disponible.
3. Attendre la confirmation de la coupure par le moteur. Même si la lecture HTTP échoue, la coupure confirmée reste en vigueur. Un doute sur l’état exige une consultation via **État**. Aucune commande ne repart automatiquement.
4. Comparer le nom, les chemins disparus, les nouvelles méthodes et leurs bornes. Deux chemins de même type ne prouvent pas un renommage. Confirmer la nouvelle cible, vérifier la cue et, si nécessaire, utiliser la [correction de chemins](mapper-remap.md) avant d’armer. Vérifier aussi la banque et la surface sélectionnées sur le poste vidéo.
5. Réautoriser séparément les numéros et les indices voulus. Seul un nouveau départ voulu les transmettra. Les anciens départs et les paramètres oubliés ne seront pas rejoués.

## Si la conduite doit rester active

**Lire** reste une consultation sans coupure. Le relevé des valeurs et le suivi de cue vérifient aussi le serveur et les anciens contrats d’écriture, même hors des lignes de la cue. Un changement de nom, d’adresse, de plage ou de méthode, une réponse non exploitable ou un échec de lecture bloquent les nouvelles commandes OSC de l’éditeur concerné. Le bandeau rappelle que les départs déjà admis par le moteur peuvent continuer. Choisir explicitement **Couper puis relire** ou **Arrêt total** pour les retirer. Une relecture de valeurs ne rend jamais les droits d’écriture. Le diagnostic reste accessible jusqu’à expiration de l’accord local de cinq minutes.

Une simple évolution de VALUE, l’ajout d’un chemin ou un écart avec la cue ne suffisent pas à invalider un contrat. La concordance d’une valeur ne prouve ni réception UDP ni rendu. Le serveur peut changer entre les deux requêtes HTTP ou juste après. Aucune authentification, détection permanente ni coupure automatique sur fermeture, expiration ou perte du serveur. Une lecture abandonnée ou rattachée à une autre session n’autorise aucune décision sur la nouvelle cible.

## Relire avant de modifier une cue

Dans **Paramètres de cue**, attendre la fin du [relevé OSCQuery](retour-mapper.md) pour ajouter, remplacer, supprimer ou activer une ligne. Ce délai inclut le traitement de la réponse par le pupitre. Pendant un suivi, chaque relevé suspend ces gestes le temps de la lecture. Un écart sur la seule valeur publiée conserve le choix en cours. Aucune opération en attente ne se déclenche à la réception du résultat.

Si le relevé échoue ou révèle une rupture de contrat, même sur un autre chemin, le pupitre vide **Choix** et signale **Catalogue à relire**. La colonne **Actif** conserve les admissions vérifiées. Une ligne peut donc porter à la fois **Oui** et **Bloqué**. Elle peut partir au prochain GO, mais le pupitre refuse de la réactiver. Les commandes de coupure restent accessibles selon l’état du moteur. Après le relevé, supprimer une ligne enregistrée reste possible sur confirmation.

Une nouvelle mesure de valeur, même concordante, ou la réouverture du volet ne lèvent pas ce blocage. Dans la passerelle, choisir **Lire**. Si le moteur s’arrête pendant la lecture ou change avant la remise du résultat, relancer la lecture dans la nouvelle séance. Vérifier les chemins, les limites et la destination dans le catalogue reçu. Une [comparaison A/B](mapper-contrats.md) encore valide peut aider avant de reprendre une correction de chemins. Redéfinir la cible puis autoriser uniquement les lignes souhaitées.

## Garde de génération

`BRIDGE OFF IF 4` demande la coupure de la seule génération 4. La réponse attendue est `OK BRIDGE OFF generation=5`, suivie d’une demande distincte `BRIDGE STATUS n` avec son propre numéro. Le pupitre exige cette même génération, l’état OFF, aucune cible, aucun GO lié et zéro admission avant d’interroger le serveur. Une génération différente, une commande mal formée, un refus ou une réponse incertaine interdisent la suite. La commande historique `BRIDGE OFF` conserve son comportement. Un ancien moteur qui ignore la forme conditionnelle la refuse. Aucun repli sur la forme inconditionnelle.

## Vérifier hors régie

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked -j2 --bin lanterne bridge::
cargo build --release --offline --locked -j2
python3 -B tests/mapper_pending.py
python3 -B tests/mapper_catalog_live.py
python3 -B tests/mapper_watch.py
python3 -B tests/mapper_rearm.py
```

Le test des réponses en attente fonctionne en mémoire avec un pupitre masqué, sans serveur ni sortie. Il simule notamment une borne abaissée de 100 à 40 entre l’ouverture d’une ligne à 42 et la demande d’ajout de 53.

Le banc catalogue en conduite emploie un moteur privé, un pupitre Tk masqué, un serveur HTTP et un témoin UDP sur 127.0.0.1. Il compare les octets du numéro 11 puis du paramètre entier 42, contrôle le maintien du niveau lumière 23 456, le silence après la coupure et le journal à l’octet près. Il teste la mutation d’un domaine hors de la cue ouverte, un renommage, une perte de réponse, un changement de moteur, les accusés périmés et l’arrêt prioritaire. L’option `--debug` emploie le binaire de développement. Aucune confrontation au catalogue d’une version réelle de MadMapper n’est revendiquée.
