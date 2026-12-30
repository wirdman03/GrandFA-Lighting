# MadMapper · corriger un chemin dans plusieurs cues

**Corriger un chemin…** remplace un chemin OSC disparu dans une liste précise de cues. La correction garde le numéro de chaque ligne, son type et les octets de sa valeur. Une seule annulation rétablit le lot complet. Aucun départ, armement, envoi OSC ou accès HTTP ne part de cette fenêtre.

Exemple fictif. Après un renommage dans le projet vidéo, le chemin `/atelier/Alpha` devient `/plateau/Brume`. Les cues `2:7` et `1:3` mémorisent respectivement 0,25 et 0,8. Si les deux contrats correspondent, chacune garde sa propre valeur sur le nouveau chemin. Une cue absente de la liste garde l’ancien chemin.

## Préparer et confirmer

1. Dans **MadMapper → Liaison OSC et catalogue…**, lire le [catalogue](mapper-link-ui.md) à la demande et vérifier le serveur, le projet et la destination UDP. Confirmer **Définir la cible** en laissant la sortie désarmée. Si la passerelle est déjà armée, l’aperçu reste consultable. **Arrêt total** coupe aussi les GO liés et les autres admissions. Ne l’utiliser qu’au moment voulu, puis confirmer à nouveau la cible et reprendre la revue.
2. Dans **Paramètres de cue… → Plusieurs cues…**, indiquer les cues concernées et lancer **Comparer**. Les [règles de revue](mapper-plan.md) s’appliquent. Le lot couvre jusqu’à 64 adresses distinctes. Retirer de la liste les adresses libres et relire la sélection.
3. Ouvrir **Corriger un chemin…**. Choisir **Ancien · revue** dans les lignes du spectacle, puis **Nouveau · catalogue** dans les méthodes du serveur. Chaque champ permet de filtrer la liste, limitée aux 100 premiers résultats, ou de saisir le chemin exact. Respecter la casse. Aucun choix n’est prérempli.
4. Choisir **Vérifier les lignes**. Contrôler la destination, les propriétés publiées, les cues, les numéros de ligne et les valeurs. Le champ **Valeur initiale** permet d’examiner la valeur entière de la ligne choisie. Les textes apparaissent entre guillemets. Une impulsion conserve sa balise sans argument. En cas de doute, ouvrir [Conflits](mapper-conflits.md) pour voir les répétitions, les collisions et le numéro de chaque argument refusé.
5. S’assurer que la nouvelle méthode commande bien la même fonction. Fermer le relevé OSCQuery d’une cue s’il est ouvert et attendre les autres opérations. Choisir **Préparer la correction**, puis **Confirmer** dans les huit secondes. Toute modification de champ, perte de focus de la fenêtre, expiration ou fermeture annule cette confirmation avant envoi.
6. Après l’accusé, refaire **Comparer** et ouvrir au besoin une cue pour contrôler ses valeurs. Sauvegarder le spectacle. Toute activation ultérieure exige une démarche séparée dans le [volet unitaire](mapper-bindings.md).

Le tableau couvre **toutes les occurrences de l’ancien chemin dans la revue**, y compris celles masquées par un filtre. Le compteur de cues sans ce chemin distingue les cues laissées intactes. L’outil ne recherche rien dans le reste du spectacle. Un refus sur une seule ligne bloque le lot entier. Les corrections unitaires restent disponibles.

## Si le catalogue change pendant la préparation

Une ancienne adresse peut réapparaître, même en lecture seule, dans un relevé OSCQuery consulté pour une autre cue. Si cette adresse est celle à remplacer, Lanterne annule la préparation. **Voir la passerelle** remet la fenêtre existante au premier plan sans lancer de requête. Choisis **Lire**, vérifie la destination, puis **Comparer**. Une méthode sans rapport apparue sur le serveur ne révoque pas les autres autorisations.

La lecture d’une cue et la comparaison du lot doivent aussi donner les mêmes données à révision égale. Si la cue, son identité ou ses lignes divergent, actualise la cue puis relance la comparaison. Un ancien geste ne peut pas servir après une reconnexion. Ces situations sont rejouées avec un catalogue simulé.

Une nouvelle lecture peut afficher le même chemin et les mêmes valeurs tout en révélant un changement de contrat. Par exemple, si le deuxième argument reçoit une nouvelle borne de 0,8, sa valeur de 0,75 reste admise mais le lot est bloqué. Vérifie les bornes dans **Contrats A/B**. Revenir au port initial ou à la même liste de cues ne rétablit pas un geste interrompu. Si le contexte change pendant la fermeture de la confirmation, le pupitre contrôle encore la destination et le lot avant de transmettre la correction.

## Motifs de refus

| Situation | Conduite à tenir |
|---|---|
| Chemin d’origine encore présent, deux chemins identiques ou raccourci réservé Cue ou Opacité | Vérifier la fonction dans le projet vidéo. Utiliser l’éditeur unitaire. |
| Ancien chemin répété ou nouveau déjà utilisé dans la même cue | Examiner l’ordre des écritures et résoudre le doublon, même si les valeurs sont identiques. |
| Ligne sans contrat Q1, destination différente, type incompatible, écriture interdite ou valeur hors limites | Contrôler la méthode et recréer la ligne individuellement si nécessaire. |
| Identité, contrat ou valeur modifiés | Vérifier notamment le nom du serveur, les deux ports, l’accès, les unités, les bornes et les choix discrets. Un simple changement de plage bloque la correction même si la valeur reste admise. |
| Cible, autorisation, révision, fenêtre ou session modifiées | Relire la situation et reprendre la revue. L’accord OSCQuery reste limité à cinq minutes depuis la lecture. La correction ne renouvelle aucun accord. |

Le pupitre vérifie le [contrat Q1](mapper-bindings.md#identifiant-de-contrat-q1) de chaque ligne en associant les propriétés du nouveau chemin à l’ancien nom. Il calcule ensuite le nouvel identifiant sans reprendre la valeur publiée par le serveur. Le contrôle conserve le signe du zéro flottant et les espaces dans les chaînes. Il accepte les deux déclarations de type booléen prévues par Q1. Description et valeur observée restent hors du contrat.

**Une correspondance Q1 ne prouve ni l’identité réelle du serveur ni le sens artistique de la commande.** Une autre méthode peut publier les mêmes propriétés. Une modification du projet vidéo après la lecture du catalogue reste invisible jusqu’à la prochaine interrogation volontaire.

## Sécurité et reprise

Pendant la demande d’édition, les opérations concurrentes du volet sont bloquées. **Arrêt total** reste prioritaire. Une commande déjà transmise peut avoir été appliquée. Après un refus ou en l’absence d’un accusé cohérent sous trois secondes, l’accord local est retiré. Contrôler l’état de la passerelle et du spectacle puis relire les cues. Aucun envoi n’est répété automatiquement.

Une suspension de sauvegarde peut provenir d’une autre édition ayant pris la même révision. Si le pupitre affiche **Correction non confirmée**, vérifie le stockage, sauvegarde manuellement et relis le lot avec **Comparer** avant de décider d’une nouvelle correction. Le chemin d’origine ou le nouveau peut déjà figurer dans le spectacle. **Correction appliquée** avec sauvegarde suspendue signifie que le moteur a attribué l’édition au lot en attente. Vérifie aussi le stockage et sauvegarde manuellement. Une modification du spectacle ou un changement de moteur retire le précédent reçu de la revue.

La correction publie uniquement les lignes OSC. Les horloges, les lectures lumière, les maintiens PARK et le repérage HIGHLIGHT restent en place. Les règles générales d’une édition du spectacle s’appliquent aux validations liées à sa révision, notamment aux autorisations MIDI de cues. Une annulation ou un rétablissement suit les règles générales de reconstruction du spectacle et ne redonne aucun droit d’émission.

## Commande et journal

```text
MAPCHANGE R G tag MAPRENAME ancien_hex nouveau_hex N s:c@identité@index@Q1ancien@Q1nouveau …
OK MAPCHANGE #tag count=N revision=R+1
ERR MAPCHANGE #tag motif
ERR commande appliquée revision=R+1 mais AUTOSAVE suspendu : motif [MAPCHANGE #tag]
```

Le dernier message attribue la correction seulement si le suffixe final, le ticket, la révision et le contexte du lot concordent dans le délai prévu. Avec un moteur antérieur qui ne précise pas le ticket sur cette alerte, le résultat de la correction reste à vérifier.

Le pupitre envoie une ligne d’au plus 20 000 octets, pour 1 à 64 cues distinctes et un index de 1 à 32 par cue. Le moteur vérifie la révision R, la génération G, l’état `READY` sans lien GO ni admission et l’adresse UDP des contrats. L’éditeur prépare les paquets hors du rendu. Le moteur vérifie toutes les identités et toutes les lignes d’origine avant d’échanger les tableaux de paramètres. Un changement à la dernière cue ne publie aucune des précédentes.

Les contrôles du catalogue et la confirmation appartiennent au pupitre. Le moteur traite les empreintes comme des identifiants opaques et ne peut pas certifier un client local qui forge ses propres contrats. L’accusé et la liste de l’historique ne contiennent ni chemin ni valeur. Le journal du spectacle conserve une seule instruction `MAPRENAME` avec les deux chemins en hexadécimal, les adresses de cues et les contrats. Protéger ce fichier comme le reste du spectacle.

La relecture locale et le nœud passif valident la substitution sans exiger de passerelle. Ils n’activent aucune sortie. La commande brute est refusée sur la console de conduite, dans les macros, les propositions d’équipe et les ordres de restitution du nœud. Les deux machines doivent comprendre `MAPRENAME`. Conserver une copie antérieure si une ancienne version du logiciel doit encore relire le spectacle.

## Vérifications reproductibles

Sur les sources, avec Rust, Python et Tk disponibles, depuis le dossier du projet sous macOS ou Linux.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo build --locked --offline --release -j2
cargo test --locked --offline -j2 --test mapper_remap
python3 -B tests/mapper_remap.py -v
python3 -B tests/mapper_conflicts.py -v
python3 -B tests/mapper_remap_receipts.py -v
```

Le contrôle des reçus utilise des catalogues simulés, Tk masqué et des processus privés par tubes. Il compare les valeurs et les journaux sur deux moteurs de même révision, y compris après une édition concurrente et une erreur de sauvegarde. La passerelle reste désarmée.

Les deux premiers essais Python utilisent des spectacles fictifs, des fenêtres Tk masquées, un serveur HTTP éphémère et un témoin UDP sur `127.0.0.1`. Le cas de refus en présence d’une autorisation préexistante arme explicitement cette seule destination de test, sans lancer de cue. Le contrôle binaire compare les paquets en mémoire. Aucun projet MadMapper réel ni matériel de scène n’est vérifié par cette procédure.
