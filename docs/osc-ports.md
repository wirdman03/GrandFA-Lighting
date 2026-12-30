# Ports OSC et ArtTimeCode

Ouvre **Sorties locales → OSC et ArtTimeCode…**. Le pupitre consulte le moteur. Il ne recherche aucun équipement, n’ouvre aucun port et n’envoie aucun retour OSC à l’ouverture ou au rappel d’un espace de travail.

**Une entrée OSC armée peut lancer une cue. Un maître ArtTimeCode peut franchir des repères de conduite.** Utilise un réseau de confiance et vérifie les affectations avant d’armer une ligne. Le filtrage du pair porte sur son adresse et son port UDP.

## Couper les liaisons

- **Couper la ligne** désarme une ligne en service ou en défaut. Sa configuration et les compteurs de sa dernière activation restent consultables.
- **Tout couper** demande immédiatement l’arrêt et le retrait de toutes les lignes OSC et ArtTimeCode. La commande reste disponible pendant une confirmation ou une attente. Elle vise les huit lignes de cette vue. Les ports MIDI et les liaisons DMX réseau ont leurs propres commandes d’arrêt.
- **Fermer la fenêtre laisse les ports dans leur état actuel.** Pour vérifier la coupure, attends le relevé du moteur. Si sa liaison est perdue, le pupitre ne peut pas confirmer l’arrêt.

Couper une entrée ne remet pas les séquences déjà lancées à zéro. Une fois désarmée, une ligne peut être corrigée ou supprimée avec **Retirer…**. La configuration des ports reste dans la session du moteur. Elle ne fait pas partie de la sauvegarde du spectacle.

## Préparer une ligne

1. Dans **Configuration**, choisis **Nouvelle ligne** et un numéro de 1 à 8.
2. Choisis **OSC** ou **ArtTimeCode**. Indique une source de 1 à 65 535, distincte pour chaque ligne. Pour OSC, ce numéro doit correspondre à celui utilisé dans [Télécommandes MIDI et OSC](telecommandes-ui.md). Pour ArtTimeCode, ajoute le numéro **Flux ART** de 0 à 255.
3. Indique l’adresse IPv4 de l’interface locale, le préfixe de son sous-réseau et le port d’écoute. Saisis aussi l’adresse et le port du pair distant. Aucun champ d’adresse ou de port n’est prérempli.
4. Choisis **Enregistrer la ligne**. Le moteur valide la configuration. La ligne reste **Prête**, sans écoute. Remplacer une ligne existante demande une confirmation distincte.

Les deux adresses sont des IPv4 unicast du même sous-réseau. Le préfixe va de 1 à 30, les ports de 1 à 65 535. Les noms de machine, adresses de réseau ou de diffusion et adresses multicast sont refusés. Une même adresse locale conserve le même préfixe. Une combinaison adresse et port locaux n’est attribuée qu’à une seule ligne. Un pair ne peut pas reprendre l’adresse d’une interface locale déclarée. Pour un essai en bouclage, utiliser deux adresses de bouclage avec des points distincts.

La validation locale détecte les conflits entre les lignes de cette vue. La disponibilité du port sur le système sera vérifiée lors de l’armement.

## Vérifier la source et armer

Pour une ligne OSC déjà enregistrée, ouvre **Retour OSC** puis **Lire les liaisons**. Le pupitre affiche uniquement les liaisons OSC de cette source. Choisis une liaison pour vérifier son chemin, son type et la commande qu’elle peut déclencher. Cette consultation fonctionne avant l’armement, en lecture seule.

Sélectionne la ligne puis choisis **Préparer l’armement…**. Le pupitre relit les ports. Vérifie le numéro de source, le sens de la flèche et les adresses puis confirme avec **Armer nº …** dans les dix secondes. Un changement de sélection, une saisie, un changement d’onglet ou Échap annulent la demande. Une révision périmée ou une perte du moteur la rendent aussi inutilisable.

Une ligne en défaut exige une coupure explicite avant de pouvoir être réarmée. Il n’y a aucune réactivation automatique à la reprise.

### Maître ArtTimeCode

Un seul maître ArtTimeCode est admis. Il réserve la référence temporelle jusqu’à sa coupure, même en défaut. Arrête le lecteur de [timecode](timecode.md) et retire le maître des [ports MIDI](ports-midi-ui.md) avant l’armement. Le moteur vérifie ces conditions. Les commandes `TC STOP` et `STOP ALL` désarment également la ligne ArtTimeCode maître.

Seuls les paquets ArtTimeCode du pair et du flux indiqués sont admis. La colonne **Position reçue** donne la dernière position reçue en heures, minutes, secondes et millisecondes. Pour connaître le mode du lecteur et sa position de lecture effective, consulte **Scène et timecode**.

## Envoyer un retour OSC

1. Sélectionne une ligne OSC **Armée** et ouvre **Retour OSC**.
2. Choisis **Lire les liaisons** puis sélectionne le chemin souhaité. Le menu présente le numéro de liaison et le chemin littéral. Vérifie aussi le type et l’action affichés sous la liste.
3. Choisis **Préparer le retour…**. Le pupitre vérifie à nouveau le port et la liaison. Confirme le chemin et le destinataire avec **Envoyer nº …**.

Un envoi transmet **un seul message**, construit par le moteur à partir de l’état courant de la liaison choisie. Le pair configuré pour la ligne est aussi le destinataire du retour. Aucun message reçu n’est renvoyé automatiquement. Le moteur vérifie la révision des ports, celle du spectacle et le numéro de source avant de transmettre. Une réaffectation de la liaison pendant la confirmation rend la demande obsolète.

Une erreur ou une réponse tardive ne déclenche aucune nouvelle tentative. Vérifie le compteur **Émis** avant de préparer un autre envoi. Il indique une émission acceptée localement. La réception sur le pair reste à contrôler séparément.

## Lire les compteurs

L’onglet **Trafic et horloge** montre les compteurs de la ligne sélectionnée et un débit estimé entre deux relevés de la même activation. Les lignes armées ou en défaut sont relues environ deux fois par seconde.

| Indication | Interprétation |
| --- | --- |
| Âge | Temps écoulé depuis le dernier message admis en entrée. Un tiret indique l’absence d’échantillon. |
| Reçus, appliqués, refusés | Messages admis, puis acceptés ou refusés par le moteur. En cas de refus OSC, vérifier la source, le chemin, le type et l’action. |
| Invalides, étrangers | Format incorrect ou message provenant d’un autre pair ou flux. |
| Doublons, échos | Répétitions filtrées et retours OSC identiques reçus en écho. Ces compteurs restent distincts des alertes. |
| Périmés, écartés, erreurs | Retards de traitement, paquets abandonnés ou incident de port. Les alertes comprennent également les refus, les messages invalides et les messages étrangers. |
| Défaut | Erreur d’entrée ou de sortie, commande OSC périmée ou file OSC saturée. Vérifier la source et la cadence puis couper la ligne avant de reprendre. |

## Banc de vérification

Le test de la vue exerce les huit lignes et les 64 liaisons, les conflits de ports et de maîtres, les confirmations, les modifications concurrentes, les retours tardifs et la fermeture répétée. Les armements, les coupures et les envois utilisent un moteur simulé. Le vrai pupitre Tk masqué consulte le binaire optimisé dans un dossier temporaire. Un filtre limite les commandes à `SOCKET STATUS` et `SOCKET BINDINGS` avant l’arrêt du processus. Le test vérifie aussi l’absence d’adresses et de chemins OSC dans le journal de cette vue. Il ne qualifie aucune liaison physique.

```sh
TMPDIR="$PWD/.tmp" python3 -B tests/osc_ports_ui.py
```
