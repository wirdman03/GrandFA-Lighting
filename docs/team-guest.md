# E7 · Utiliser le poste invité

Le poste invité est une application distincte du [pupitre maître](collaboration-ui.md). Avec le droit **Lecture** ou **Édition**, il consulte la feuille de conduite et les reçus du groupe. **Édition** permet aussi de proposer des changements de feuille. Le rôle séparé **Modèle** autorise des propositions de niveaux en aveugle. Le maître reste le seul à pouvoir appliquer les lots au spectacle.

## Se connecter

Lancer `python3 -B ui/invite.py` depuis le dossier de Lanterne sur macOS ou Linux. Sous Windows, utiliser `py -3 -B ui/invite.py`. L’ouverture de la fenêtre ne demande aucun accès et ne joint aucune machine.

1. Vérifier auprès du maître le poste accordé, le droit et l’adresse de la [liaison d’équipe](liaison-equipe.md). Entrer une adresse IPv4 numérique privée des plages `10.0.0.0/8`, `172.16.0.0/12` ou `192.168.0.0/16`. Pour un maître sur la même machine, utiliser `127.0.0.1`. Le port initial est 17 435 et la plage va de 1 024 à 65 535. Le pupitre ne recherche pas de serveur.
2. Ouvrir **Connexion** et choisir les trois fichiers du dossier de cet invité, `poste-N`. Le bouton **Autorité** correspond à `ca.pem`, **Certificat** à `identite.crt`, et **Clé privée** à `identite.key`. La clé privée reste sur le poste invité. Le maître reçoit le certificat public `poste-N.crt`. La sélection de fichier accepte aussi les noms personnalisés du transport.
3. Choisir **Se connecter…** et vérifier la destination avant de confirmer. La première requête lit le poste, son attribution, son droit, son bail et la révision du spectacle. Le panneau n’affiche ni chemin de fichier ni contenu de certificat. Il oublie les choix à la connexion, à la fermeture et lors d’un changement d’adresse ou de port.
4. Vérifier le numéro du poste et le rôle en haut de la fenêtre. **Relire les droits** met à jour l’état. **Renouveler** demande au maître une prolongation de la durée initialement accordée. Le décompte tient compte du temps écoulé depuis l’envoi de la demande. Il devient orange au cours des quinze dernières secondes. Le maître décide de la validité du bail.

Aucune prolongation automatique n’est demandée. Une attribution arrivée à échéance nécessite un nouvel accord du maître. La fermeture de cette application ne ferme pas la session d’équipe.

## Utiliser un modèle local

Dans **Modèle JSON**, le poste **Édition** prépare un lot sur la page de feuille qu’il vient de lire. Le poste **Modèle** utilise **Lire la sélection** pour obtenir les identifiants autorisés en aveugle. Choisir **Importer JSON…**, régler les paramètres et **Vérifier** le résultat local avant **Proposer…**. Le fichier reste sur ce poste. Un changement de contexte ou une déconnexion efface cette préparation. Le [guide des modèles en équipe](modeles-equipe.md) donne un exemple de fichier et les conditions d’attribution.

## Consulter et préparer

**Feuille de conduite** affiche les noms partagés, les temps de fondu et de délai en millisecondes, le passage manuel ou automatique et le suivi de la séquence. Indiquer un numéro puis **Lire la feuille**. Les flèches parcourent les pages de 64 cues. La feuille est un instantané de la révision indiquée. Les détails vidéo, les projecteurs et leurs niveaux ne font pas partie de cette lecture.

Le droit **Lecture** permet aussi de voir les propositions de feuille des autres postes. Les noms admis sont publics pour les membres ayant accès à cette feuille. Ne pas y écrire de renseignements confidentiels. Un ancien nom hors du [profil de la feuille](collaboration.md) apparaît sous la mention « Nom non partagé ».

Avec le droit **Édition**, choisir une cue pour préparer une modification. Les noms de séquences et le suivi ne nécessitent que la séquence lue. Vérifier le champ et les unités, puis choisir **Ajouter au lot**. Pour supprimer un nom, cocher **Effacer le nom**. Les parties sont numérotées de 1 à 32. Le réglage des temps peut créer une partie. Placer cette étape avant sa dénomination si la partie est nouvelle. Le maître contrôle les valeurs initiales des parties sur le spectacle.

La page **Proposition** permet de réordonner, retirer ou vider les lignes du brouillon. Relire chaque cible et chaque valeur dans l’ordre. Un passage automatique peut enchaîner la cue suivante dès l’échéance, y compris avec une attente de zéro. Le suivi modifie les valeurs héritées aux prochaines lectures.

Un lot contient de 1 à 16 changements et au plus 2 048 octets encodés. Les lignes peuvent viser plusieurs séquences lues à la même révision. **Envoyer au maître…** demande une confirmation. Un accusé de réception atteste que le maître a reçu le lot. L’application reste soumise à sa décision. Un même poste peut avoir quatre propositions en attente. Relire les droits après une décision pour actualiser ce décompte.

## Suivre ou retirer une demande

Dans **Reçus et demandes**, choisir **Relire les reçus**. Les flèches parcourent les pages de 16 lots. Le numéro de demande appartient à une attribution de poste. Le numéro de lot est celui du maître. Sélectionner une ligne puis **Examiner le lot** pour vérifier la cible, les valeurs, le poste et la révision. Cet examen n’autorise aucune application.

- Pour un lot personnel en attente, **Retirer ma proposition…** rappelle le lot, le numéro de demande, la session, le poste, l’attribution, la révision et la première modification. Vérifier le détail complet avant de confirmer. Changer de ligne pendant la question, même en revenant au lot initial, annule la confirmation. Choisir **Examiner le lot** avant de demander à nouveau son retrait. Un ancien lot du même numéro de poste attribué à un autre moment n’est pas retirable.
- Un lot **Appliqué** figure dans l’historique du maître comme une seule étape. La consultation donne sa révision de départ et sa révision appliquée.
- Une proposition **Périmée** ne peut plus être appliquée. Après une modification du spectacle, le brouillon local de l’ancienne révision peut encore être relu. Le vider puis repartir d’une feuille à jour. Le poste ne reporte jamais de lui-même des modifications sur une autre version.

## Interruption et reprise

**Déconnecter…** ferme la connexion locale et efface le brouillon. Les propositions déjà reçues peuvent rester au maître jusqu’à la fin du bail. **Quitter la session…** demande au maître de libérer le poste et de retirer les propositions de cette attribution encore en attente. Le départ demande confirmation.

Après une perte de connexion, choisir de nouveau les fichiers et confirmer la destination. Aucune commande d’édition n’est rejouée. Si une proposition, un retrait ou un départ est resté sans réponse, relever la session, le poste, l’attribution et le numéro indiqués. Les réponses tardives d’une ancienne connexion sont écartées.

1. Relire les droits puis les reçus. Comparer le numéro de demande, le lot et la révision avec le maître. Une réattribution ou un redémarrage peut empêcher de retrouver le reçu. Le registre conserve les 64 derniers reçus terminaux.
2. Vérifier le résultat avec le maître, y compris dans son historique si nécessaire. L’absence d’un reçu ne prouve pas l’échec de l’envoi.
3. Une fois le résultat établi, choisir **J’ai vérifié les reçus…**. Cette action retire le rappel local et efface le détail consulté pour la comparaison. Elle n’envoie rien. Une nouvelle proposition nécessitera une nouvelle préparation et une confirmation.

Après un redémarrage du maître, deux spectacles peuvent afficher les mêmes numéros de session, de poste, d’attribution et de lot, à la même révision. Vérifier le contenu avec le maître. Pour retirer un lot sur la connexion actuelle après avoir levé le rappel, sélectionner sa ligne puis choisir à nouveau **Examiner le lot**. Si la demande est toujours en attente et appartient au poste, le retrait redevient disponible.

Le brouillon et le rappel d’un résultat à vérifier restent en mémoire. Aucun des deux ne survit à la fermeture du programme. Le poste prévient avant d’effacer un rappel non résolu.

## Contrôle du panneau

La vue [TeamGuest](../ui/team_guest.py) délègue la connexion et les requêtes à un seul fil distinct de l’interface. Elle attend jusqu’à 13 secondes pour la connexion et la première lecture des droits, puis 8 secondes par requête. Elle traite une seule demande à la fois et refuse les réponses dépassant 32 768 caractères. Le transport vérifie les certificats et l’identité du correspondant.

Le banc local s’exécute avec `python3 -B tests/team_guest_ui.py`. Les fenêtres Tk sont masquées. Les réponses et les fichiers choisis sont fictifs. Les essais couvrent les rôles, l’ordre des éditions, les limites, les conflits, les accusés perdus ou rejoués, les échéances et les reconnexions volontaires. Ils ne lisent aucune clé et n’ouvrent aucun accès réseau. La qualification du transport entre machines est distincte.

Le banc de reprise hôte et invité se lance avec `python3 -B tests/team_route_rebind.py` après construction du moteur local. Les fenêtres masquées et le registre communiquent par files en mémoire et tubes privés. Il couvre notamment une proposition interrompue suivie du retour des mêmes numéros pour un autre lot, puis un retrait refusé malgré un ancien reçu de succès. Il ne sollicite aucun certificat ni interface réseau.
