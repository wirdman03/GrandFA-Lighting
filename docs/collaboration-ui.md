# E7 · Relire les propositions au poste maître

Le maître garde l’écriture du spectacle. Chaque poste invité reçoit un droit temporaire. Même en mode **Édition**, il soumet des propositions que le maître peut relire, refuser ou appliquer. Les limites et le détail des champs partagés figurent dans le [guide du registre](collaboration.md).

## Accorder et retirer un accès

1. Dans **Sauvegardes → Travail partagé…**, ouvrir le panneau **Poste maître**. Son ouverture demande seulement l’état courant. Si une session existe déjà, les droits et la durée restante apparaissent à gauche.
2. Si nécessaire, choisir **Ouvrir une session…** et confirmer. Cette opération n’accorde encore aucun droit. Le maître autorise ensuite chaque connexion dans [Accès des postes invités](liaison-equipe.md).
3. Saisir un numéro de poste libre de 1 à 65 535, puis une durée de 1 à 300 secondes. Le réglage initial est de 60 secondes en **Lecture**. Choisir **Édition** pour autoriser aussi les propositions. Vérifier le poste, le droit et la durée avant de confirmer **Accorder…**.
4. Pour retirer immédiatement un accès, choisir la ligne puis **Révoquer le poste choisi…**. Les propositions en attente de ce poste sont retirées. Attribuer de nouveau le même numéro crée une nouvelle génération. Les anciennes demandes restent sans effet.

La session accepte jusqu’à 16 postes. Le numéro identifie l’attribution dans le registre. L’identification du correspondant dépend du transport utilisé. Le décompte du bail est local, à partir de la dernière réponse du moteur. Un invité peut avoir renouvelé son bail entre-temps. **Actualiser** relit les droits et les propositions. Le panneau n’interroge pas le moteur en continu.

Pour des niveaux d’intensité ou de couleur, choisir le rôle distinct **Modèle**. Passer en aveugle et sélectionner de 1 à 16 appareils avant **Accorder…**. Confirmer les identifiants et la révision à partager. Chaque changement de révision impose un nouveau droit. Le [guide des modèles en équipe](modeles-equipe.md) décrit la simulation appareil par appareil et les refus.

## Examiner la feuille de conduite

**Lire la liste** affiche les propositions et les reçus par pages de 16. Les flèches changent de page. Un poste peut laisser quatre propositions en attente. Chaque lot contient au plus 16 modifications. Les états *Appliquée*, *Refusée*, *Retirée*, *Périmée*, *Expirée* et *Révoquée* ne donnent plus accès à une nouvelle décision. Un reçu *Échec* ou *À vérifier* impose de contrôler l’historique du spectacle avant toute reprise.

1. Choisir un lot en attente ou déjà examiné, puis **Examiner le lot**. Le moteur recalcule les changements sur une copie privée. Le panneau de droite présente la cible et les valeurs avant et après chaque étape, dans l’ordre du lot. Faire défiler jusqu’à la dernière ligne.
2. Contrôler les noms, les temps et la lecture en cours. **FOLLOW** peut enchaîner automatiquement la cue suivante si l’échéance est atteinte, y compris avec une attente de zéro. **TRACKING** change les valeurs héritées aux prochaines lectures. Les temps d’une partie peuvent concerner plusieurs attributs. Le panneau signale aussi les créations de parties et le remplacement d’un ancien nom non partagé.
3. Choisir **Appliquer…** et confirmer le numéro du lot, le poste, le nombre de modifications et la révision. La confirmation est limitée à 60 secondes au plus, sans dépasser le bail contrôlé. Le moteur vérifie de nouveau ces conditions. Le lot entier crée une seule étape dans l’historique. La confirmation affiche le numéro du lot et la nouvelle révision, même quand son reçu se trouve sur une autre page. **Annuler** et **Rétablir** agissent sur cette étape complète.
4. **Écarter l’aperçu** ferme la relecture locale et laisse la proposition disponible. **Refuser le lot…** termine la proposition sans modifier le spectacle.

Une modification du spectacle rend les propositions de l’ancienne révision périmées. L’auteur doit repartir de la nouvelle révision. Le maître ne fusionne pas automatiquement les changements concurrents. La sélection d’un autre lot, un changement de page ou la fermeture du panneau impose une nouvelle relecture avant application. L’état *Examinée* indiqué par la liste ne suffit jamais à activer **Appliquer…**.

## Deux postes sur la même cue

Deux propositions peuvent être examinées à partir de la même révision. Quand le maître en applique une, le registre marque l’autre **Périmée**, même si elle avait déjà été examinée. Actualise la liste avant de préparer une nouvelle décision. Une annulation recrée les anciennes valeurs sous une nouvelle révision. Elle ne rend aucun ancien aperçu valable.

Si l’hôte reçoit le retrait du lot sélectionné ou constate la fin de l’attribution de son auteur, il écarte l’aperçu correspondant, y compris pendant la confirmation. Le retrait d’un autre lot laisse la relecture en cours. Si la décision est déjà partie, attends son résultat et vérifie le reçu. Le moteur tranche les demandes dans l’ordre où il les reçoit. Fermer uniquement la liaison laisse les lots reçus au maître.

La fenêtre **Accès des postes invités** attend une confirmation et un contrôle récent du moteur avant d’ouvrir l’accès. Si le bail arrive à son échéance locale pendant cette vérification, actualise les droits avant une nouvelle tentative. Pendant l’écoute, l’hôte suspend les nouveaux envois au moteur à l’échéance estimée d’un des postes associés, le temps de vérifier les renouvellements et de retirer les accès terminés. Lorsque le numéro du poste change de titulaire, sélectionne sa nouvelle ligne et associe à nouveau son certificat.

## Après une interruption

Le panneau suit une seule demande à la fois. Il attend une réponse pendant dix secondes. Une réponse incomplète, une déconnexion, un changement de processus ou une confirmation interrompue invalide la demande locale. Une opération déjà transmise peut avoir abouti. **Actualiser** puis vérifier le reçu, la révision et l’historique avant de décider de la suite. Le pupitre ne renvoie jamais de lui-même une écriture ni une confirmation.

**Fermer la fenêtre** arrête le suivi local. La session et les autorisations peuvent encore être actives. **Fermer la session…** retire les accès, les propositions et les reçus. Les modifications déjà appliquées restent dans le spectacle. À la réouverture de la fenêtre, seul l’état courant est demandé. Il faut relire la liste et redemander l’aperçu.

La confirmation de fermeture rappelle la révision, le nombre de postes et le nombre de propositions en attente. Si un invité retire puis remplace sa proposition entre la lecture et la fermeture, le total peut rester le même. Le moteur refuse quand même l’ancien relevé. Choisir **Actualiser**, relire les accès et les lots puis décider si la fermeture reste souhaitée. Un renouvellement de bail suffit aussi à imposer cette relecture.

Le panneau utilise la [fermeture conditionnelle](collaboration.md) `COLLAB CLOSE S IF R P N` suivie des postes par numéro croissant. Le moteur vérifie la session S, la révision R, le total P des propositions en attente et le nombre N de postes. Pour chaque poste, le panneau reprend exactement le numéro, la génération, le rôle, l’échéance, le nombre de propositions en attente et le dernier numéro de demande de l’invité. L’heure de lecture peut avancer. Le contrôle porte sur les droits et ces compteurs, sans comparer les textes des lots. La forme libre `COLLAB CLOSE S` reste accessible en console. Le panneau ne l’envoie jamais, même si un ancien moteur refuse la condition.

Au [poste invité](team-guest.md), un envoi sans réponse garde un rappel de sa révision de départ. Après reconnexion, relis les droits puis les reçus et vérifie le résultat avec le maître. Si les droits ou la révision ont été actualisés entre-temps, relis la page de reçus. **J’ai vérifié les reçus…** rappelle le poste et l’attribution de la demande puis ceux de la connexion actuelle. Le numéro du poste seul ne suffit pas et l’absence d’un reçu ne prouve pas un échec.

Tant que ce rappel reste ouvert, tu peux choisir **Déconnecter…**. Les nouvelles propositions, les retraits et **Quitter la session…** restent suspendus pour éviter de perdre la trace d’une seconde opération. Le rappel est local et disparaît si tu confirmes la fermeture du programme. Avec le droit **Modèle**, dès que l’invité constate une nouvelle révision pendant sa connexion, les reçus restent consultables. Le renouvellement de ce droit et la préparation d’un modèle exigent une nouvelle attribution.

### Vérifier une décision après un changement de poste

**Appliquer** et **Refuser** visent le lot qui est à l’écran au début de la confirmation. Changer de lot ou d’auteur pendant la question, même en revenant à la ligne initiale, annule cette confirmation. Relire le lot et ses valeurs. Lorsqu’une décision a déjà été transmise, changer la sélection ne renvoie aucune commande. Le pupitre attend encore le reçu. Si la liste relue le contredit, il demande une nouvelle lecture.

Le rattachement habituel reconstruit le pupitre. Après rattachement ou remplacement de la liaison, le panneau lit l’état par un contrôle numéroté `COLLAB CHECK`. Une réponse d’état sans ce numéro ne peut pas présenter une ancienne équipe à la place de l’actuelle. Une liste ou un aperçu reste en attente jusqu’à un contrôle distinct sur la même liaison ordonnée. Deux réponses pour une lecture, une révision différente ou une interruption imposent de recommencer. Le contrôle ne prolonge ni le bail ni le délai de dix secondes.

Le [reçu d’enregistrement en conduite](enregistrement-conduite.md) distingue la révision copiée de la révision courante. Si cette dernière dépasse celle du panneau, **Actualiser** avant toute décision. Une fermeture déjà transmise reste suivie. En sens inverse, une application confirmée rend caduque une ancienne prélecture de sauvegarde. Après une reconnexion, c’est le nouveau contrôle numéroté qui fait foi. Vérifier le dernier reçu avant de demander une nouvelle copie.

Le banc de reprise du maître se lance avec `python3 -B tests/team_save_rebind.py`. Deux moteurs privés successifs peuvent réutiliser les mêmes numéros. Les essais retardent des réponses et simulent aussi la perte du pupitre sur le même moteur avec `RELEASE`. Ils vérifient les droits, le journal et une nouvelle édition après rechargement. Les commandes passent par des tubes locaux.

Le banc de décisions utilise deux moteurs privés successifs, l’un avec un fondu de 456 ms et l’autre avec 999 ms pour le même numéro de lot. Il injecte la première réponse en retard, exige son rejet puis relit et applique la proposition actuelle.

## Données partagées et vérification

Les noms admis sur la feuille sont publics pour les membres de la session. Ne pas y inclure de secrets. Un ancien nom hors du profil partagé est signalé sans en afficher le contenu. Les dialogues de confirmation utilisent les numéros du lot et du poste. Le pupitre masque les réponses brutes, les propositions et les noms de ce panneau dans le journal général. Les réponses réservées au transport des invités ne valident aucun aperçu du maître. Le spectacle conserve les modifications effectivement appliquées pour permettre la sauvegarde, l’annulation et le rétablissement.

Le banc du poste maître utilise des fenêtres Tk masquées. La commande `python3 -B tests/collaboration_ui.py Parsers Simulated` vérifie les réponses, les droits et les délais sur une horloge simulée. La commande `python3 -B tests/collaboration_ui.py` inclut aussi les cas `Engine`, avec le binaire optimisé et un spectacle fictif dans `.tmp`. Ils couvrent notamment 16 postes et 128 lots répartis sur huit pages, puis la vérification d’une annulation et d’un rétablissement sur la feuille de conduite. Les commandes d’invité passent alors par l’entrée standard locale. Ce banc n’ouvre aucun accès réseau et ne qualifie aucune liaison entre deux machines.
