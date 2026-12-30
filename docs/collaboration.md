# E7 · Propositions d’édition partagées

Un poste maître garde l’écriture du spectacle. Un autre poste peut consulter la feuille ou proposer un ensemble d’éditions. L’acceptation exige un aperçu du maître, une confirmation explicite et une révision toujours identique. Le moteur applique alors un seul [lot](extensions.md), annulable et rétablissable en une opération.

Le [registre](../src/collaboration.rs) fonctionne en mémoire avec une horloge fournie par le maître. Il n’ouvre aucun fichier, socket ou fil d’exécution. Il ne distribue ni autorité de sortie DMX ni contrôle du pupitre. Les numéros de session, de poste et de génération permettent de repérer les demandes anciennes. Ils n’authentifient personne. Le transport doit identifier le poste et n’accepter que le triplet qui lui a été accordé. Les commandes du maître et celles d’un poste invité ont des points d’entrée distincts.

## Exemple de répétition

Le spectacle de cet exemple possède déjà la cue 3 de la séquence 2, en révision 11. Les numéros réels de session, de génération et de proposition viennent des réponses du maître.

~~~text
COLLAB OPEN
COLLAB GRANT 1 7 EDIT 120000
COLLAB PEER 1 7 1 SHEET 2 0 44
COLLAB PEER 1 7 1 SUBMIT 9 11 LABEL CUE 2:3 4D696469 ; CUE_TIME 2:3 500 50
COLLAB LIST 1 0
COLLAB PREVIEW 1 1 11
COLLAB ACCEPT 1 1 11 CONFIRM
~~~

Le poste 7 propose le nom « Midi », un fondu de 500 ms et un délai de 50 ms. Le maître relit l’avant et l’après de chaque champ avant d’autoriser le lot. L’aperçu expire au bout de 60 secondes au maximum et au plus tard à l’expiration du bail qui était en vigueur lors du contrôle. Une simple consultation SHOW par un invité ne donne jamais cette autorisation.

Le droit **Modèle** donne accès à un [profil séparé de propositions en aveugle](modeles-equipe.md). Le maître autorise une sélection ordonnée sur une seule révision. Les droits Lecture et Édition conservent le périmètre de feuille décrit ci-dessous.

## Ce que les postes peuvent modifier sur la feuille

| Édition | Cible | Valeur |
| --- | --- | --- |
| `LABEL SEQ` | Numéro de séquence | Nom |
| `LABEL CUE` | `séquence:cue` | Nom |
| `LABEL PART` | `séquence:cue` puis numéro de partie de 1 à 32 | Nom |
| `CUE_TIME` | `séquence:cue` | Fondu puis délai, en ms |
| `PARTTIME` | `séquence:cue` puis numéro de partie | Fondu puis délai, en ms. Crée la partie si nécessaire. |
| `FOLLOW` | `séquence:cue` | `OFF` ou attente en ms |
| `TRACKING` | Numéro de séquence | `ON` ou `OFF` |

Les numéros de séquence et de cue vont de 1 à 65 535. Les temps sont des entiers non signés de 32 bits. Un nom est une chaîne UTF-8 de 1 à 80 octets en hexadécimal. Le signe `-` l’efface. Le profil admet les lettres et chiffres, les espaces intérieurs et les signes `- _ . , ' ’ ( ) + #`. Les marges et deux points consécutifs sont refusés. Les noms existants hors de ce profil apparaissent sous la forme `HIDDEN`. **Les noms partagés sont des informations publiques de la session.** Ne jamais y inscrire des identifiants privés ou des secrets. Un alphabet restreint ne permet pas de reconnaître tous les renseignements confidentiels.

Ces opérations ne lancent aucune cue à la demande d’un poste invité. Le maître doit tenir compte de la lecture en cours. **FOLLOW peut provoquer un enchaînement automatique** si l’échéance de la cue est déjà atteinte. TRACKING change les valeurs héritées lors des lectures suivantes. Une nouvelle durée de partie peut concerner plusieurs attributs. L’aperçu décrit les champs modifiés et leur ordre. Il ne prédit pas les sorties physiques.

Les affectations liées à une sélection, les niveaux, les presets, les masters, les calibrations et les liens vidéo sont exclus. Les copies et les déplacements de cues pourraient aussi déplacer des liens ou affectations et sont donc exclus de cette première grammaire. Aucun script, accès aux fichiers, lot imbriqué ou appel de macro n’est admis.

## Raccord au moteur

Une session de travail se ferme lors d’un chargement, d’une récupération de fichier, d’une déconnexion du pupitre ou de `RELEASE`. Une annulation ou un rétablissement modifie la révision et rend périmées les propositions en cours. Ces deux commandes conservent les accès accordés. Après une panne de sauvegarde automatique, un lot déjà accepté garde son reçu et sa révision. La demande répétée retourne ce reçu et ne crée aucune seconde modification.

Le transport transmet `COLLAB REQUEST numéro S X G opération…` au moteur local. La réponse reprend le numéro de requête avant la réponse du registre. Cette entrée ne permet que les opérations de poste. Le maître choisit le triplet S X G après authentification. L’invité ne fournit que l’opération. Les réponses `MEMBER` et `RENEW` indiquent l’heure monotone `now` du maître en millisecondes. Le temps restant est au plus `expires − now` diminué du temps d’acheminement. Le bail est vérifié par le maître à chaque commande.

## Contrat du registre

Les lignes sont en ASCII imprimable, avec des espaces, dans la limite de 2 304 octets. Le registre rend la casse des mots-clés indifférente et normalise les entiers décimaux. Le corps d’une proposition contient de 1 à 16 éditions. Il est limité à 2 048 octets avant et après normalisation. Les éditions sont séparées par ` ; `. Chaque édition est reconstruite à partir de champs typés, puis contrôlée par le moteur sur une copie privée du spectacle. Une édition peut utiliser le résultat d’une étape précédente, par exemple nommer une partie qui vient d’être créée.

S désigne la session, X le poste, G la génération du bail, P la proposition et R la révision du spectacle. Les temps de bail sont exprimés en millisecondes sur l’horloge monotone du maître. Un poste porte un numéro de 1 à 65 535. Les autres compteurs sont non signés sur 64 bits.

| Commande du maître, après `COLLAB` | Effet |
| --- | --- |
| `STATUS` | État, session, horloge, membres et nombre de propositions en attente. |
| `OPEN`, `CLOSE S` | Ouvrir ou fermer la session. Une fermeture inconditionnelle retire tous les droits, propositions et reçus. |
| `CLOSE S IF R P N …` | Fermer seulement si la révision R, le total P de propositions en attente, le nombre N de postes et les N lignes de poste sont toujours ceux de la confirmation. |
| `GRANT S X READ\|EDIT durée` | Attribuer un bail de 1 000 à 300 000 ms. Jusqu’à 16 membres. |
| `SCOPE S` | Lire les 1 à 16 identifiants ordonnés de la sélection en aveugle avec leur révision. |
| `GRANT S X MODEL durée R liste` | Autoriser le poste à proposer des niveaux sur cette seule sélection aveugle à la révision R. Les identifiants sont séparés par des virgules. |
| `REVOKE S X G` | Retirer l’autorisation et les propositions en attente de cette génération. |
| `LIST S début` | Jusqu’à 16 propositions et reçus, par numéro croissant, index à partir de zéro. |
| `PREVIEW S P R` | Reconstituer l’aperçu du maître sans modifier le spectacle. |
| `ACCEPT S P R CONFIRM` | Demander une unique transaction sous contrôle de révision. |
| `REJECT S P` | Refuser la proposition. |

Au pupitre, une fermeture confirmée reprend le numéro de session, la révision du spectacle, le total en attente et les lignes des membres de `STATUS` ou `CHECK` dans l’ordre croissant des postes. La ligne `COLLAB CLOSE 1 IF 5 1 1 7@1@EDIT@60000@1@1` décrit une session avec le seul poste 7 et un lot en attente. La date courante du relevé n’est pas comparée. Le moteur traite d’abord les échéances. Puis, sans accepter d’autre ordre avant la fermeture, il compare la demande à l’état présent. Un bail renouvelé, un nouveau dépôt même à total égal, un changement d’accès ou de révision impose de relire puis de confirmer à nouveau. Un échec n’entraîne jamais une fermeture inconditionnelle du pupitre. Le contrôle ne porte pas sur le contenu des reçus terminés ni sur les passages entre attente et aperçu d’un même lot.

Un invité commence toujours par `COLLAB PEER S X G`. READ et EDIT donnent accès à `STATUS`, `RENEW`, `LEAVE`, `LIST début`, `SHOW P` et `SHEET séquence début tag`. EDIT permet aussi `SUBMIT nonce R corps` et `WITHDRAW P` sur ses propres propositions. Le renouvellement repart de l’heure courante pour la durée initiale. Un bail expiré exige une nouvelle attribution. La génération change même si le numéro du poste reste le même.

MODEL admet STATUS, STATUS MODEL pour le périmètre, RENEW, LEAVE, LIST, SHOW de ses propres lots, SUBMIT avec le préfixe MODEL BLIND et WITHDRAW. Les autres rôles n’ont pas accès au détail des lots en aveugle. Après une révision, même si les anciennes valeurs sont restaurées, le droit Modèle ne permet plus de renouveler, de consulter la sélection ni de soumettre de nouveau lot.

- STATUS du maître présente chaque membre sous la forme `poste@génération@rôle@expiration@attentes@dernier_nonce`. STATUS invité retourne `COLLAB MEMBER`.
- LIST indique `session start total next` puis `id@poste@génération@nonce@base@état@étapes@révision_appliquée`. Le tiret indique une absence. Une page située au-delà du total est vide.
- SHOW et PREVIEW présentent `session id station generation nonce base state steps until` et un élément `champ@cible@avant@après` par étape. Les champs de nom utilisent `LABEL_SEQ`, `LABEL_CUE` ou `LABEL_PART`. Les parties sont repérées par `séquence:cue:partie` et les temps par `fondu:délai`.
- SHEET retourne `#tag session seq name tracking start total next` et au plus 64 éléments `cue@fondu@délai@suivi@nom`. La projection exclut les valeurs de projecteurs, adresses d’équipements, identifiants vidéo, liaisons, états de lecture et commandes du journal.
- Les reçus indiquent `session id station generation nonce base state steps committed replay`. Les réponses se terminent par la révision courante. Une réponse marquée `replay=1` ne doit déclencher aucune nouvelle écriture.

## Perte d’accusé, concurrence et interruption

Chaque génération utilise des numéros de demande `nonce` strictement croissants à partir de 1. Quatre propositions peuvent rester ouvertes par poste. Tant que la demande figure dans le registre, la répéter avec la même révision et le même contenu normalisé rend son état actuel. Réutiliser le numéro pour une autre demande échoue. Le registre retient les 64 derniers reçus terminaux. Même après éviction, un ancien numéro reste refusé pour cette génération.

Une proposition passe de `PENDING` à `VIEWED` sous contrôle du maître. Après expiration de l’aperçu, un nouveau contrôle est nécessaire. Une modification du spectacle rend toutes les propositions de l’ancienne révision `STALE`, sans fusion implicite. Un retrait volontaire donne `WITHDRAWN`, une révocation `REVOKED`, une expiration `EXPIRED` et un refus du maître `REJECTED`. Un recul de l’horloge ou de la révision ferme la session.

Le rédacteur traite séquentiellement `Registry::master` et `Registry::peer`. Seul le premier peut produire `Reply::Apply`. Il transmet alors `Ticket::command()` une fois à l’éditeur ordinaire et appelle immédiatement `Registry::finish` avec la révision constatée, y compris après une erreur. Une hausse d’une révision indique `APPLIED`, une révision inchangée `FAILED` et toute autre évolution `UNCERTAIN`. Un avertissement de sauvegarde après application exige une vérification du fichier. Il ne justifie pas un second envoi du lot. Le registre bloque les autres demandes pendant cette remise au rédacteur.

Appeler `Registry::reset` lors d’un remplacement de spectacle, d’une perte du maître ou d’une fermeture. Les compteurs de session et de génération demeurent croissants pendant la vie du registre. Après redémarrage du processus, le transport doit abandonner toutes les anciennes connexions et obtenir de nouveaux droits. Les reçus et les baux ne sont pas sauvegardés. Seuls les lots effectivement validés entrent dans le journal du spectacle.

## Périmètre testé

Les copies de travail se limitent à 100 000 opérations et 16 Mio de journal encodé. La consultation de la feuille et les contrôles de proposition rejouent cette copie sur le fil de commande. Le registre n’intervient pas dans la boucle de rendu.

`cargo test --offline --locked --test collaboration` vérifie les rôles, les expirations et les partitions avec une horloge simulée, l’intégrité des lots, les plafonds, les reçus et les reprises, les changements de contexte, les projections et l’annulation. La suite de tests n’utilise aucun transport réseau. Elle ne qualifie ni l’authentification d’appareils distants ni une exploitation sur plusieurs machines.

### Décisions concurrentes et reprise d’un poste

Le banc de décision utilise des fenêtres Tk masquées. Les cas simulés forcent l’ordre des réponses et les échéances sans attente du temps de bail. Ils contrôlent les retraits pendant la confirmation, les réponses tardives, le changement de processus, la réattribution d’un poste et les rappels à vérifier après interruption.

Le cas `Engine` utilise le moteur local par entrée standard et un dossier de spectacle temporaire. Deux postes proposent des temps différents pour la même cue sur la même révision, chacun avec la demande 1. Le test place les deux demandes en file avant la première réponse, fait examiner les deux lots et applique le premier sous confirmation simulée. Il retarde le reçu puis réinjecte volontairement les demandes au moteur. Il vérifie le conflit de révision, la présence d’un seul lot dans la sauvegarde, une annulation et un rétablissement, puis la perte des anciens droits après réattribution. Le pupitre ne rejoue aucune commande.

Depuis la racine du dépôt, exécute les cas simulés puis le contrôle avec moteur.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
python3 -B tests/team_decisions.py Decisions Returning Blind
cargo build --offline --locked --release -j2 --bin lanterne
python3 -B tests/team_decisions.py Engine
```

La liaison d’équipe est simulée dans ces deux commandes Python. Les [essais du transport](liaison-equipe.md) avec certificats jetables et boucle locale sont distincts. Ces vérifications ne mesurent ni la charge soutenue ni les aléas d’un réseau entre machines.
