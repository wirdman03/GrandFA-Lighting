# MadMapper · revoir plusieurs cues avant la conduite

**Plusieurs cues…** compare les réglages mémorisés dans le spectacle avec le [catalogue OSCQuery](catalogue.md) déjà confirmé dans le pupitre. L’opérateur peut repérer un chemin disparu, une valeur qui change d’une cue à la suivante ou deux écritures vers la même destination.

La revue interroge uniquement le moteur local. Elle peut se faire **sortie désarmée**. Elle ne lit rien en HTTP, n’envoie rien en OSC et ne modifie ni les cues ni leurs autorisations. Une revue réussie ne confirme ni l’état actuel du serveur ni l’exécution vidéo. Le [relevé de valeurs](retour-mapper.md) est une démarche distincte.

Pour anticiper une évolution du projet vidéo, conserver une revue puis [comparer les deux catalogues](mapper-contrats.md). Un changement peut concerner une seule des valeurs d’un message OSC à plusieurs arguments.

## Préparer la liste

1. Dans **MadMapper → Liaison OSC et catalogue…**, vérifier le [catalogue et sa destination UDP](mapper-link-ui.md). Une cible OSCQuery déjà confirmée et prête convient. Si nécessaire, lire le catalogue séparément et confirmer **Définir la cible**. Laisser la sortie désarmée suffit. Une cible manuelle ne donne pas accès à la revue.
2. Ouvrir **Paramètres de cue… → Plusieurs cues…**. Ouvrir cette fenêtre ou modifier la liste ne lance aucune consultation.
3. Dans **Cues**, saisir par exemple `2:7 1:3-6,3:40`, puis choisir **Comparer** ou appuyer sur Entrée. La lecture suit exactement cet ordre.

| Saisie | Adresses étudiées |
|---|---|
| `2:7` | Séquence 2, cue 7 |
| `1:3-6` | Cues 3, 4, 5 et 6 de la séquence 1, y compris les adresses libres |
| `3:40 3:15` | Cue 40 puis cue 15, sans réordonner les deux |
| `3:1.001 3:1.002` | Deux adresses au millième, dans l’ordre saisi |

Un espace ou une virgule sépare deux éléments. Les séquences et les cues entières vont de 1 à 65 535. Énumérer séparément les [cues décimales](numeros-cues.md) de 0.001 à 9999.999, sans zéros superflus. Chaque plage numérique est réservée aux entiers croissants, bornes incluses, dans une même séquence. La liste se limite à 1 024 caractères ASCII imprimables et 64 adresses distinctes après développement. Les doublons et les plages qui se chevauchent sont refusés avant la première requête. Un numéro manquant apparaît comme **Cue absente**. La revue n’interprète ni l’ordre de la feuille ni les enchaînements automatiques.

## Lire le résultat

La barre supérieure affiche la révision du spectacle, la destination UDP, le nombre de cues et le nombre de chemins distincts. **Par chemin** réunit les réglages d’une même méthode dans l’ordre du lot, puis par numéro de ligne croissant. **Par cue** retrouve la liste initiale. Choisir un groupe puis une ligne affiche le chemin et la valeur complets dans deux champs consultables. Les textes sont montrés entre guillemets avec leurs échappements.

| Indication | Lecture |
|---|---|
| **Sans paramètre** | La cue existe et ne contient aucun réglage OSC de ce type. |
| **Sans contrat** | La ligne a été conservée en aperçu. Elle doit être recréée depuis le catalogue avant de pouvoir être admise. |
| **Autre cible** ou **Chemin absent** | La destination UDP enregistrée diffère ou le chemin ne figure plus dans le catalogue. |
| **Type modifié**, **Écriture refusée**, **Hors plage ou choix** | Vérifier le type OSC, l’accès en écriture, les exigences de livraison, les limites et les valeurs discrètes. Les raccourcis Cue et Opacité ont aussi leurs propres bornes. |
| **Contrat modifié** | La vérification complète du [contrat Q1](mapper-bindings.md) échoue, par exemple après modification du nom du serveur, du port HTTP, de la plage ou du contenu de la ligne. L’empreinte seule ne permet pas d’attribuer une cause certaine. |
| **Active à revoir** | Le moteur signale au moins une ligne encore admise qui échoue à la vérification. Contrôler les autorisations avant le prochain départ. |

**Admises** compte les indices que le moteur indique comme autorisés. **Invalides** compte les lignes dont le contrat échoue, une seule fois par ligne même avec plusieurs motifs. La colonne **Contrat** présente le premier motif. Le détail de la ligne les réunit. La revue laisse toutes les autorisations existantes en place. Pour les retirer, utiliser les commandes dédiées du [volet d’une cue](mapper-bindings.md) ou **Arrêt total** pour couper la passerelle.

**Doublons** compte toutes les lignes d’une même cue qui partagent un chemin, y compris la première. Trois écritures de la même valeur comptent donc pour trois lignes. Un **Conflit interne** indique des arguments ou types différents pour ce même chemin dans une cue. Les alertes de contrat prennent la priorité dans le diagnostic du groupe.

**Reprises** et **Variations** comparent chaque réglage à la dernière occurrence du même chemin dans une cue antérieure de la liste. Si cette cue contient plusieurs lignes concernées, la ligne au numéro le plus élevé sert de référence. Une cue intermédiaire sans ce chemin laisse la référence intacte. Le détail donne la cue et le numéro de la ligne de comparaison. Les comparaisons portent sur le type et l’argument encodé, y compris le signe du zéro des flottants 32 bits. Elles incluent les lignes incompatibles ou non admises. Une impulsion répétée reste indiquée comme telle et ne compte pas comme une simple reprise de valeur.

**Alertes seules** conserve les groupes comportant une absence, une incompatibilité ou des écritures multiples. Le détail est filtré sur les lignes concernées. Les totaux des groupes et la synthèse conservent les chiffres de la revue complète. **Tout afficher** rétablit les autres lignes.

## Corriger une cue

Choisir la ligne puis **Ouvrir dans Paramètres**, double-cliquer dessus ou appuyer sur Entrée dans le tableau du bas. La cue est relue entièrement. Si elle correspond encore à la revue, la ligne est mise en évidence et le choix des futures activations reste vide. Une cue existante sans paramètre peut aussi être ouverte. Une adresse libre doit d’abord être créée dans le pupitre.

Le [volet unitaire](mapper-bindings.md) permet de corriger une ligne à la fois. Si un chemin a disparu à la suite d’un renommage, ouvrir [**Corriger un chemin…**](mapper-remap.md) pour examiner toutes ses occurrences avant une édition groupée. Refaire la comparaison après toute correction. La revue elle-même reste en lecture seule.

## Durée et interruptions

- **Annuler**, Échap, la modification de la liste, le masquage pendant la lecture ou la fermeture interrompent la revue. Une réponse tardive ne relance aucune consultation.
- Le pupitre contrôle le catalogue en mémoire, sa date, la cible confirmée, le processus moteur et la génération de la passerelle. Une autre lecture de catalogue, une coupure ou un changement observé de révision ou d’autorisation invalide la revue. L’autorisation de cinq minutes accordée par la lecture OSCQuery initiale ne se prolonge pas.
- La dernière situation vérifiée reste un instantané. La dernière lecture vérifie ensemble la révision du spectacle et la génération de la passerelle. Un changement reste possible après ce contrôle. Aucune interrogation périodique supplémentaire n’est lancée par cette vue. En cas de doute, actualiser **État** dans la passerelle et recommencer.
- Chaque requête dispose de trois secondes. Le lot entier dispose de 45 secondes. Une erreur, une incohérence ou un dépassement efface les résultats sans produire de bilan partiel ni réessayer automatiquement.

## Périmètre technique et vérification

Une seule demande de revue reste en vol. Chaque adresse utilise une à quatre pages `MAPVIEW` de huit réglages puis une lecture `BRIDGE MAPPED`, y compris si la cue est absente. Les pages doivent posséder la même révision. L’identité de cue, le nombre, les indices et la génération sont contrôlés. Au terme du lot, `MAPVIEW s:c 0 ticket IFBRIDGE génération` doit retrouver la première page à l’identique. L’éditeur contrôle la génération de la passerelle avant et après cette lecture. Le format de réponse reste celui de `MAPVIEW`. En cas de refus ou d’absence de réponse corrélée, vérifier que le moteur et le pupitre sont à jour, relire l’état de la passerelle et recommencer. Le pupitre ne tente aucune lecture de remplacement sans cette protection. Les limites sont de 32 réglages par cue, 2 048 réglages et 321 lectures locales pour une revue complète. Ouvrir une cue demande une relecture unitaire séparée.

Avec le moteur optimisé présent dans `target/release`, lancer `python3 -B tests/mapper_plan.py`. Les scénarios isolés utilisent des réponses fictives puis un spectacle temporaire dans `.tmp` et un catalogue synthétique. Ils vérifient les limites, les motifs d’incompatibilité, les comparaisons, les pages tardives, l’annulation, les changements de session et de révision, la révocation et la relecture unitaire. L’essai sur le moteur configure une cible de boucle locale qui reste désarmée. Le journal sauvegardé est comparé octet par octet et le compteur d’envois doit rester nul. Ces essais n’ouvrent ni serveur HTTP ni récepteur OSC.
