# Enregistrer en conduite

Dans le menu **Sauvegardes**, choisir **Enregistrer en conduite**. Cette commande enregistre le même spectacle principal que **Enregistrer**. Elle laisse le moteur traiter les commandes suivantes pendant l’écriture. Le pupitre annonce l’état, puis la révision enregistrée. **Une écriture en cours n’est jamais un reçu.** Après une interruption, [vérifier le dernier enregistrement](recus-apres-coupure.md) avant de lancer une nouvelle écriture.

S’il y a d’autres changements après la demande, l’inscription « À sauvegarder » reste justifiée même après une écriture réussie. Relancer volontairement l’opération pour inclure ces changements. Le logiciel ne crée pas de seconde demande en attente. Le dernier reçu concerne exclusivement un enregistrement en conduite dans le même processus. Une sauvegarde ordinaire ou un chargement ultérieur peut avoir modifié le contenu du disque.

La sauvegarde automatique conserve son fonctionnement propre. Quand elle est active, le moteur refuse le démarrage d’un enregistrement en conduite. Suspendre explicitement l’automatique dans le menu pour utiliser ce mode. Les deux fonctions ne modifient jamais le choix de l’autre.

## Depuis la surface

Dans cette version, **Quick Save**,
la disquette de la ligne de commande et **Backup → Save Show** utilisent
l’enregistrement en conduite quand la sauvegarde automatique est coupée.
Le bandeau de la 07 utilise encore SAVE. Le menu **Sauvegardes** de la
fenêtre classique donne accès à l’enregistrement en conduite dans les
deux versions.

- **Checking…** puis **Saving…** signalent la préparation et l’écriture.
  La touche de la barre affiche des points. Un autre appui pendant cette
  période ne programme aucune sauvegarde supplémentaire.
- **Show saved** et le numéro de révision confirment la fin d’une écriture
  demandée ici, si la dernière révision connue est bien celle enregistrée.
  Le réglage des confirmations visuelles commande cet avis. Une lecture
  seule ou un reçu pour une révision déjà dépassée ne l’affichent pas.
- Après une coupure, la disquette peut être remplacée par **?** et la
  commande du menu par **Verify Save**. Touche-la pour consulter le reçu.
  Un nouvel appui volontaire sur **Quick Save** sera nécessaire pour
  enregistrer une nouvelle version. Aucun renvoi automatique.
- Si le pupitre confirme que la sauvegarde automatique est active, la
  disquette conserve la sauvegarde manuelle classique. Le disque peut
  alors retarder la commande suivante. Un refus ou un reçu tardif ne
  déclenche jamais un second essai par l’autre méthode.

## Déroulement

1. Le pupitre consulte la révision et le numéro du dernier reçu. Un nouveau clic ne peut pas remplacer une écriture déjà acceptée. Un changement de spectacle entre la lecture et la demande annule le démarrage.
2. Le fil d’édition prépare une version complète du journal en mémoire. Il peut encore retarder brièvement la commande suivante, en particulier pour un grand journal. Un seul rédacteur dédié effectue les opérations de fichier suivant les [contrôles de publication](stockage-incidents.md). Le rendu n’attend pas le rédacteur.
3. Les séquences, les exécuteurs, les modifications du programmeur, l’annulation et le rétablissement restent utilisables. La reprise, les opérations de fichier sur les points, un enregistrement ordinaire, le démarrage de la sauvegarde automatique et la création d’une copie de secours sont refusés tant que l’écriture n’est pas terminée.
4. Le dernier résultat reste consultable par le pupitre qui se rattache au même moteur. Quand le reçu manque, utiliser la commande de vérification du menu. Le pupitre ne répète pas la demande de sauvegarde. Un autre processus ne peut pas attester l’issue du précédent.

**Si une autre écriture démarre entre la prélecture et la demande du menu**, le pupitre affiche « à vérifier » et maintient l’avertissement à la fermeture. Laisse le moteur en marche et choisis **Vérifier le dernier enregistrement en conduite**. Le reçu précédent ne suffit plus, même si la révision est identique. Le pupitre indique le résultat de l’autre écriture et rappelle que la demande locale a été refusée. Un nouvel enregistrement reste un geste volontaire.

Un arrêt forcé, un arrêt du moteur ou une panne de machine peut interrompre l’écriture. Attendre le reçu avant de quitter normalement. En cas d’échec ou d’arrêt sans reçu, comparer le journal principal et le précédent avant de reprendre. Des octets présents après une erreur de synchronisation ne prouvent pas la réussite de l’opération. Un pilote de disque bloqué peut maintenir l’écriture en attente jusqu’à son retour. Aucune seconde écriture ne vient alors concurrencer la première.

Si la file des réponses déborde, le pupitre signale les
[retours incomplets](interface.md#architecture-et-limites). Une vérification
ou une écriture en cours passe à **à vérifier**. Même si l’ancien accusé
arrive ensuite, aucun nouvel enregistrement ne part. Choisis **Vérifier le
dernier enregistrement en conduite** pour identifier le résultat.

## Protocole local

```text
LIVESAVE 1 STATUS 41
OK LIVESAVE #41 ticket=930 state=IDLE revision=0 current=7
LIVESAVE 1 START 42 930 7
OK LIVESAVE #42 ticket=931 state=WRITING revision=7 current=7
LIVESAVE 1 STATUS 43
OK LIVESAVE #43 ticket=931 state=SAVED revision=7 current=8
```

Les numéros de requête et de reçu sont des entiers décimaux positifs sur 64 bits, sans zéros de tête. La révision zéro est valide. Les valeurs d’exemple illustrent l’ordre des échanges. Il faut relire le numéro renvoyé, sans en déduire le suivant. Le ticket est une corrélation de session. Le moteur conserve uniquement le dernier enregistrement demandé, y compris son échec éventuel.

Les états sont `IDLE`, `WRITING`, `SAVED` et `FAILED`. La réponse au démarrage annonce toujours `WRITING`. `revision` désigne le journal figé, `current` le travail courant. En cas de refus, le moteur répond `ERR LIVESAVE #42` suivi d’un motif. Le numéro zéro est réservé à une demande incompréhensible. La demande ne figure jamais dans le journal du spectacle.
