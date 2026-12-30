# Sauvegardes, lecture et réparation

Un dossier de travail contient le spectacle courant `show.journal` et, après une deuxième sauvegarde différente, la version précédente `show.journal.bak`. Chaque fichier est autonome. Une sauvegarde identique à la version v2 présente laisse la copie précédente intacte. Ces fichiers de laboratoire contiennent du texte en clair. Utiliser uniquement des spectacles d'essai fictifs dans ce dossier.

Pour conserver une sauvegarde ou essayer une ancienne version dans un dossier distinct, utilise [Dupliquer… à l’accueil](copie-spectacle.md).

Les aperçus de [calibration](calibration-lots.md) et de [réattribution MIDI](reattribution-midi.md) dépendent de la révision en cours. Une édition annule les deux. Un arrêt général, une libération ou le détachement du pupitre les annulent aussi, même si la révision reste inchangée. Après rattachement, relis les données avant toute confirmation. Une sauvegarde seule conserve la révision.

## Compatibilité

Le moteur lit les journaux historiques `LANTERNE 1` et conserve le format v1 en mémoire. À la prochaine sauvegarde, il écrit la version 2 et conserve les octets du fichier historique dans la copie précédente. Pour garder la source de référence intacte, commencer par travailler sur un duplicata dans un dossier distinct. Les anciennes versions du moteur ne lisent pas la v2.

Sur disque, seule la première ligne change. Elle vaut `LANTERNE 2 CRC32 HHHHHHHH`, où les huit caractères hexadécimaux majuscules donnent le CRC‑32/ISO‑HDLC du texte v1 complet en UTF‑8, en-tête v1 et saut de ligne final compris. À la lecture, le moteur reconstruit le texte v1, vérifie le CRC puis contrôle le nombre et la validité des commandes en les rejouant. Le contrôle signale notamment une modification accidentelle de longueur identique. Il ne protège ni la confidentialité ni l'authenticité du spectacle.

## Transaction d'écriture

1. Valider la nouvelle édition en mémoire, puis verrouiller le dossier de destination entre rédacteurs coopératifs. En cas de conflit, l'opération échoue sans attendre. Le verrou système est libéré à la fermeture du descripteur, même si le processus s'arrête.
2. Valider tout journal principal présent. S'il est illisible, refuser la rotation afin de préserver la copie précédente.
3. Créer un temporaire neuf dans le même dossier. Écrire, synchroniser puis relire et comparer tous ses octets. Vérifier de la même manière la copie de l'ancien principal.
4. Renommer d'abord la copie précédente, puis le nouveau principal. Sous Unix, synchroniser le répertoire après chaque renommage. Une erreur de synchronisation après un renommage signifie que la publication peut déjà avoir eu lieu. Relire les deux fichiers avant de recommencer.

Un échec ordinaire nettoie les temporaires de cette transaction. Une terminaison brutale peut laisser des fichiers suffixés `.tmp`. Le moteur n'en charge et n'en efface aucun automatiquement. Une interruption entre les deux renommages peut laisser deux exemplaires valides de l'ancienne version. La séquence complète ne constitue pas une transaction atomique entre les deux noms.

## Reprise

`RECOVER` permet d'examiner la copie précédente en mémoire. Pour une réparation explicite du disque, la fonction `storage::restore` valide la copie précédente et produit un nouveau principal v2. Si le principal existant est différent, elle conserve d'abord ses octets dans `show.journal.<pid>.<n>.preserved`, même en présence de données binaires illisibles. Elle laisse la copie précédente inchangée. Une copie absente ou invalide bloque la réparation.

## Vérifications

Depuis le dépôt, après création du dossier de travail temporaire, exécuter les tests du module et ceux des transactions.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --locked --offline --lib storage::tests
cargo test --locked --offline --test storage
```

Les scénarios couvrent le vecteur CRC standard, le verrou concurrent, les troncatures, la migration v1 vers v2 avec comparaison des canaux, les commandes invalides, la corruption à longueur constante, l'échec de rotation, le maintien d'un ancien temporaire et la préservation d'un original illisible. Le verrou Unix utilise le répertoire plutôt que le fichier remplacé. La branche Windows utilise un fichier de verrou à ouverture exclusive et reste à vérifier. Le comportement après coupure électrique, les volumes distants et le remplacement par un programme qui ignore le verrou restent hors qualification.

## Commandes du pupitre et récupération

Le menu **Sauvegardes** est accessible sur le pupitre. Une nouvelle session démarre avec la sauvegarde automatique désactivée. Les fichiers restent en clair. Ces essais sont réservés à des données fictives.

| Commande | Effet |
|---|---|
| SAVE | Enregistre une révision complète dans show.journal. Le voyant du journal indique la révision confirmée. |
| AUTOSAVE ON | Enregistre chaque modification suivante dans autosave.journal et conserve la version précédente dans autosave.journal.bak. Ce choix dure jusqu'à la fermeture du moteur ou AUTOSAVE OFF. |
| RESUME | Charge autosave.journal en mémoire. Le spectacle principal reste intact. |
| LOAD | Charge show.journal. |
| RECOVER | Charge show.journal.bak en mémoire. |
| RESTORE | Répare show.journal depuis sa copie précédente, préserve le contenu original et charge la version vérifiée pendant la réparation. |
| STANDBY | Charge la dernière copie reçue dans standby.journal. |

Quand tu cliques sur **Charger** ou choisis un chargement dans le menu,
le moteur vérifie la copie pendant que le pupitre reste disponible. La boîte
indique le nom du fichier, sa taille vérifiée, la révision du travail en
cours et l’état de la sauvegarde automatique. **Non** est proposé par défaut.
Confirmer arrête les lectures et peut changer les niveaux.

Le moteur conserve en mémoire les octets exacts à charger. Pour **RESTORE**,
il mémorise aussi le contenu du fichier principal, même illisible, ou son
absence. Il ne garde aucun verrou pendant la question. Une deuxième console
peut encore sauvegarder. Si le dossier, l’un des fichiers, la liaison ou
l’édition change, reprends le contrôle depuis le début. Si le dossier a été
remplacé, rouvre-le depuis l’accueil. Une confirmation expire après deux
minutes. Le moteur vérifie de nouveau les octets avant de les accepter,
même si la taille et la date de modification sont restées identiques.

Le chargement direct remplace le travail en mémoire sans créer de point
de retour. Pour en conserver un, passe par
[Comparer les sauvegardes](choix-reprise.md). En cas de perte de liaison
après validation, vérifie d’abord le spectacle et les reçus du moteur avant
de recommencer.

Pour **RESTORE**, le moteur réutilise le spectacle validé sous le verrou
d’écriture. Si une seconde sauvegarde a lieu aussitôt après la réparation,
elle reste sur disque. La restitution reçoit la version réparée, même si le
chemin contient depuis une nouvelle sauvegarde. Aucun fichier n’est relu
entre la fin de la transaction et la remise au moteur.

Après arrêt forcé, choisir RESUME pour examiner les dernières modifications, puis SAVE pour les adopter. En cas de corruption du principal, examiner d'abord RECOVER. Utiliser RESTORE uniquement pour réparer le disque. Les commandes de chargement remplacent l'édition courante et arrêtent les lectures. Si la sauvegarde automatique est active, un chargement autre que RESUME met aussi à jour le journal de secours. Une erreur de sauvegarde automatique est signalée après application de la commande, suspend les sauvegardes suivantes et laisse le rendu en cours. Ne pas rejouer l'édition par réflexe.

### Vérification entre le pupitre et le moteur

La ligne de commande historique du moteur accepte toujours les cinq verbes
directs. Le pupitre utilise en interne un dialogue en deux temps. Les chemins
sont fixés par le moteur. Une demande ne contient aucun chemin libre.

```text
FILECHECK LOAD 81
OK FILECHECK #81 LOAD revision=5 autosave=off ticket=7132 bytes=94
FILEAPPLY LOAD 5 7132 81
OK LOAD lecture arrêtée revision=6
```

Le ticket sert à rapprocher deux messages dans la même session. Il est
consommé à la tentative correspondante, y compris si le fichier a changé.
Les confirmations de l’historique, de la comparaison et du chargement
direct partagent un seul emplacement. Une nouvelle vérification peut donc
rendre la précédente caduque. Le moteur libère les données périmées à la
commande suivante. Une erreur avant application porte le préfixe
`ERR FILECHECK` ou `ERR FILEAPPLY`. Une erreur de sauvegarde automatique
après remplacement garde le reçu d’édition appliquée décrit ci-dessous.

Les essais de protocole lancent deux
moteurs dans le même dossier temporaire. Le test du pupitre
intercale une écriture après le dernier contrôle de la fenêtre. Les
tests des boîtes de dialogue isolent les
réponses tardives, les annulations et la perte de connexion.

## Modifications appliquées avant un échec de sauvegarde

Le message `ERR commande appliquée revision=… mais AUTOSAVE suspendu` signale une modification déjà effectuée. Une autre commande peut avoir atteint le moteur juste avant celle du pupitre. Le numéro de révision seul ne permet donc pas d’identifier la modification. Vérifier l’état du spectacle et effectuer une sauvegarde manuelle avant de poursuivre. Ne jamais relancer une édition à la seule lecture de cette alerte.

Pour `CALIBCOPY`, `COOKMERGE`, `MAPCHANGE`, `MCCHANGE`, `PALCHANGE`, `PATCHEDIT` et `PIXELEDIT`, l’alerte se termine par le nom de l’opération et son numéro entre crochets, par exemple `[MAPCHANGE #47]`. Le pupitre doit encore vérifier le processus, la demande, la révision et le délai. Un autre ticket, une ancienne session ou une alerte sans signature de commande laisse la modification en attente de vérification. La suspension de la sauvegarde s’applique à tout le spectacle. La sauvegarde manuelle et la reprise du mode automatique sont deux opérations distinctes.

Le témoin des éditions concurrentes provoque un échec sur un dossier temporaire identique pour six types de commandes au même numéro et à la même révision, puis sur une sélection sans numéro. Il vérifie le refus d’un renvoi périmé, la conservation de la dernière sauvegarde et les octets après sauvegarde manuelle, annulation et rétablissement. La réattribution vidéo est contrôlée dans le parcours OSC.

## Annulation et rétablissement

Le fil de commande conserve le journal des seules éditions validées. Il reconstruit une révision candidate sans interrompre le moteur. Au début de la trame suivante, le moteur vérifie la révision attendue avant échange et renvoie l'ancienne instance au fil de commande pour destruction. Un résultat périmé est rejeté. Le moteur transfère les lectures dont la cue et les références restent disponibles, leurs temps de départ, les sorties progressives compatibles, les échantillons des routes identiques, la phase des effets inchangés et la page active. Les impulsions temporaires sont relâchées. Retirer une cue active coupe sa séquence. REDO ne la relance pas. Une nouvelle édition invalide la pile REDO. L'annulation d'un CLEAR peut réactiver des valeurs du programmeur.

La file de commandes reste séquentielle. Une relecture volumineuse ou une écriture ordinaire lente peut retarder la prochaine commande, même si l'horloge continue. Pour garder les commandes disponibles pendant les opérations disque, le menu **Sauvegardes** propose aussi [Enregistrer en conduite](enregistrement-conduite.md) avec suivi de la révision qui a été écrite. Le transfert des pistes à la frontière de trame vérifie leurs références, donc son coût dépend du spectacle. Le numéro de révision est propre à la durée de vie du moteur. Il ne remplace pas une gestion des conflits de fichiers modifiés par un autre programme.

## Copie de secours et plan de scène

Le menu Sauvegardes donne accès à une [copie vérifiée par un second processus](replication.md). STANDBY remplace le spectacle en mémoire après confirmation dans le pupitre. Les placements et les modifications POSITION de la [vue 3D](scene3d.md) sont enregistrés dans le journal. Le fichier facultatif `lanterne-scene-v1.json` reste un repli pour les plans hérités. Si ce fichier existe, conserver aussi une copie avec le dossier du spectacle.

## Budget mémoire à la sauvegarde

Le journal local est limité à 128 Mio, en-tête et contrôle CRC compris. Avant une sauvegarde, un point de retour ou une comparaison de reprise, Lanterne additionne les longueurs en octets, les séparateurs et la ligne finale avec le nombre exact d’éditions. La pile de rétablissement reste en mémoire et ne compte pas dans cette mesure. Le moteur refuse la publication si l’enveloppe ne tiendrait pas sur le support au format v2. Il réserve ensuite un seul tampon pour le texte v1 au lieu de le dupliquer pour ajouter la dernière ligne. La relecture d’un texte v1 déjà en mémoire emprunte son contenu.

Le seuil limite la taille du fichier. La reconstruction du spectacle, le calcul du contrôle et la vérification des sauvegardes antérieures demandent de la mémoire supplémentaire. Si l’encodage automatique échoue après une édition, l’édition reste effective et le mode automatique se suspend. Vérifier le journal et la destination avant une nouvelle sauvegarde.
