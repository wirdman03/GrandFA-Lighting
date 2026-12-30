# Adresses de cue sur la liaison locale

Le moteur et le pupitre de cette version traitent les [numéros au millième](numeros-cues.md) sans conversion flottante. La clé publique `CueNumber` conserve un nombre entier de millièmes. La séquence reste un entier sur 16 bits. Le couple `CueAddress` désigne un numéro à un instant donné. L’identité interne d’une cue est locale à sa séquence et survit au déplacement du numéro. Une copie de cue reçoit sa propre identité.

## Lire

Le pupitre transmet le suffixe littéral ` CUES3` à la fin des consultations ci-dessous, après les options éventuelles. La capacité vaut pour une requête. Le moteur conserve l’ordre des champs et leurs séparateurs. Un client qui omet le suffixe peut lire un résultat entier. Si les numéros nécessaires au résultat contiennent une fraction, le moteur répond par une erreur explicite. Le point d’un nom ou d’un paramètre OSC ne change pas la négociation.

| Famille | Consultations qui acceptent le suffixe |
| --- | --- |
| Pupitre | `STATUS`, `SURFACE`, `SURFLAYER`, `DESKVIEW` |
| Exécuteurs | `PLAYBACKS`, `WING` avec ou sans identifiant, `ASSIGNLIST` |
| Séquences | `SHEET`, `LOADCUE VIEW`, `HOLDVIEW`, `RATEVIEW`, `CLUSTER RATEVIEW` |
| Contenu | `TRACKVIEW`, `PARTS`, `RECIPES`, `MIXVIEW`, `COOKPAGE`, `COOKPROOF`, `REFS` |
| Temps, historique et commandes externes | `TC LIST`, `TCVIEW`, `HISTORY PAST`, `HISTORY FUTURE`, `REMOTE LIST`, `MCLIVE STATUS` |

`ASSIGNLIST` parcourt les adresses par curseur inclusif. Commencer à 1 pour les séquences et à 0.001 pour les cues d’une séquence. Suivre les curseurs indiqués par le moteur. Un numéro de cue ne représente pas un rang dans la feuille. Pour les longues listes, préférer les requêtes paginées à `STATUS` et `TC LIST`.

Un exemple de consultation de la séquence 3 suit. Chaque ligne est une requête indépendante.

```text
STATUS CUES3
SHEET 3 100 CUES3
PARTS 3:1.11 0 101 CUES3
TC LIST CUES3
```

La notation canonique emploie le point et supprime les zéros décimaux terminaux. Un marqueur à 20 ms peut se lire `20@3:1.11` et une télécommande `GO:3:1.11`. La liaison explicite associée à un geste doit contenir la destination exacte. `PREVIEW`, `PLAYTRACK` et `ACTIONDIFF` utilisent une adresse explicite sans suffixe. Le numéro externe de MadMapper reste entier. Une commande d’écriture ne reçoit jamais le suffixe. Les preuves de révision, de page et de départ restent nécessaires.

## Modifier une plage

L’éditeur peut envoyer les deux commandes suivantes sur le tube local, chacune sur une ligne de 144 octets au plus. L’exemple suppose que la révision est 14 et que les cues suivantes sont 1.2, 1.21 puis 2. Le ticket, la révision, les identités et le nom du point de retour dépendent de la session. Attendre et contrôler la première réponse avant de construire la seconde demande.

```text
RENUMPLAN 123 14 1 1.11 1.11 1.2 0.01
OK RENUMPLAN #123 revision=14 ticket=12 seq=1 first=1.11 last=1.11 start=1.2 step=0.01 count=3 shifted=2 1.11@1.2@2 1.2@1.21@3 1.21@1.22@4
RENUMEDIT 124 14 12 1 1.11 1.11 1.2 0.01
OK RENUMEDIT #124 revision=15 ticket=12 seq=1 count=3 shifted=2 back=5265746F757220313233
```

Les cinq derniers champs sont la séquence, les deux bornes incluses, le nouveau départ et le pas. Chaque triplet de l’aperçu donne ancien numéro, nouveau numéro et identité. Les lignes suivantes décalées comptent dans le maximum de 128. L’éditeur vérifie les bornes, les voisins, toutes les destinations, les identités et la révision. Un résultat inchangé est refusé.

Le ticket est valable 60 secondes. Une seule demande peut être en attente sur le poste. Une autre tentative de préparation ou d’application consomme la précédente, y compris après erreur. Déconnexion, `RELEASE`, `STOP ALL` ou changement de révision invalident la revue. Un changement de position de lecture seul reste possible. Le moteur reprend alors l’identité active à l’application.

Une sauvegarde en cours ou l’impossibilité de créer le point de retour bloquent la confirmation. Le nom de ce point figure en hexadécimal UTF-8 dans `back`. Une réponse commençant par `ERR RENUMEDIT #… commande appliquée revision=…` signale un changement déjà effectif suivi d’un problème de sauvegarde. Relire la feuille, l’historique et l’état de sauvegarde. Ne jamais réémettre automatiquement l’écriture.

## Revue facultative des macros dans l’aperçu

Le pupitre demande le contrôle des macros du spectacle avec le mot `MACROS` après la révision. La forme historique reste disponible et conserve sa réponse. Le tableau ci-dessus reste identique et la réponse enrichie ajoute le nombre de macros actives, un curseur de départ, un curseur suivant et les références rencontrées. Exemple sur une copie du même spectacle avant application.

```text
RENUMPLAN 125 14 MACROS 1 1.11 1.11 1.2 0.01
OK RENUMPLAN #125 revision=14 ticket=13 seq=1 first=1.11 last=1.11 start=1.2 step=0.01 count=3 shifted=2 1.11@1.2@2 1.2@1.21@3 1.21@1.22@4 macros=2 from=1@1 next=- refs=3 8@1@LINK@1@1.2 9@5@COPYCUE@1@1.11 9@5@COPYCUE@2@1.22
```

Chaque référence s’écrit `macro@étape@commande@position@cue`. Les étapes commencent à 1. La position 2 désigne la destination de `COPYCUE` ou `MOVECUE`. La position 1 désigne la source ou l’unique opérande de cue. L’analyse couvre ces deux commandes et `STORE BLOCK UPDATE ONLY TIME UNTIME PARTTIME PARTSET PARTDROP ROW UNROW FOLLOW CUE_TIME RECIPE COOK LINK UNLINK ASSIGN LABEL`. Pour `LABEL`, seules les formes `CUE` et `PART` visent une cue. Pour `ASSIGN`, seul l’opérande de destination est une cue. Les autres arguments et le corps du script restent hors réponse. Le moteur compare les adresses avec sa grammaire d’exécution historique, sans exécuter ni réécrire les macros.

La limite d’une réponse est de 64 références. Une étape à deux cibles reste groupée. Le travail d’une demande parcourt au plus 2 048 macros ou 512 Kio de scripts dans le journal de l’éditeur. La boucle de rendu ne parcourt aucune macro pour cet aperçu. Un curseur `next` différent de `-` demande une nouvelle lecture, même si la page ne contient aucune référence. Le pupitre poursuit les pages vides automatiquement.

Pour continuer, envoyer `RENUMPLAN nouveau_tag révision MACROPAGE ticket numéro@étape`, en reprenant exactement le curseur `next` publié. La réponse commence par `OK RENUMPLAN #nouveau_tag revision=… ticket=… seq=…` puis reprend à `macros=… from=… next=… refs=…`. L’éditeur contrôle la révision, le ticket, la position de reprise et l’échéance initiale de 60 secondes. Les réponses restent sous 8 192 octets par ligne. Une confirmation prématurée, un curseur incorrect ou un nouvel aperçu invalident le ticket précédent. Une fois `next=-` reçu, la commande de confirmation reste `RENUMEDIT` sans mot supplémentaire. Les anciens moteurs refusent la forme enrichie. Le pupitre ne se rabat pas sur un aperçu sans diagnostic.

## Relire et migrer

Le journal conserve ses enveloppes `LANTERNE 1` et `LANTERNE 2 CRC32`. Le nouvel enregistrement interne `RENUMBER` contient la règle, les identités et toutes les correspondances. Seule la relecture contrôlée l’accepte. Les commandes brutes, macros et lots ordinaires ne peuvent pas l’ajouter directement. Conserver le fichier d’origine lors d’une migration.

Dans l’API Rust, préférer `sheet_state_exact`, `sequence_clock_exact`, `has_cue_exact` et les variantes exactes des accès aux recettes et liaisons. Les anciens accesseurs entiers ne peuvent pas représenter une fraction. Une information de transport incomplète ne doit jamais être réinjectée comme destination.

Pour reproduire la comparaison, compiler en mode release, puis exécuter `python3 -B tests/cue_read_guards.py --engine target/release/lanterne --legacy chemin_vers_l_ancien_moteur`. Sans ancien moteur, omettre l’option `--legacy`. Les scénarios complémentaires figurent dans `tests/cue_numbers_protocol.py`, `tests/cue_renumber_protocol.py`, `tests/cue_desktop.py`, `tests/reattach_ui.py` et `tests/surface_renumber.py`.
