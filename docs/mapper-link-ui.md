# MadMapper · passerelle OSC

Cette fenêtre permet de consulter les paramètres d’un serveur OSCQuery, puis de piloter une destination OSC en UDP. Elle s’ouvre sur **l’état local du moteur**. Elle ne recherche aucun serveur, ne recharge aucune identité et ne déclenche aucun envoi.

**Arrêt total** coupe la passerelle et oublie sa destination, y compris si l’autorisation locale a expiré. Il ne coupe pas les projecteurs. **Couper les GO** arrête uniquement les numéros de cue MadMapper. Les [paramètres associés aux cues](mapper-bindings.md) ont une autorisation distincte. Fermer cette fenêtre ne coupe aucune sortie.

## Depuis le catalogue

1. Ouvrir la passerelle dans le menu MadMapper. Saisir l’adresse IP numérique et le port **HTTP** d’un serveur connu. Cliquer sur **Lire**. Lanterne interroge cette seule adresse. Un autre clic sur Lire actualise les données.
2. Vérifier le nom déclaré et la destination **UDP** affichée à droite. Les deux ports peuvent différer. Un serveur sans identité exploitable, en TCP ou en IPv6 reste consultable. Ce mode refuse le contrôle si l’IP OSC annoncée diffère de celle du serveur HTTP.
3. Chercher un chemin ou une partie de sa description. Les pages affichent jusqu’à 128 lignes. Cliquer sur une ligne pour consulter son type, ses bornes, ses choix et, si elle est publiée, la valeur **À la lecture**. Cette dernière peut déjà avoir changé. Elle ne remplit jamais le champ de commande.
4. Appuyer sur **Définir la cible**, vérifier l’adresse rappelée en bas, puis appuyer à nouveau dans les huit secondes. Confirmer **Armer** de la même manière. Une passerelle déjà armée nécessite un Arrêt total avant de définir une autre cible.
5. Vérifier le chemin, le type et la nouvelle valeur. **Envoyer une fois** émet un seul datagramme. L’accusé indique la taille envoyée. Il ne garantit ni la réception ni l’exécution dans MadMapper.

Modifier la saisie, sortir de la fenêtre ou appuyer sur Échap annule une confirmation en attente. Sélectionner une ligne, changer de page, ouvrir un raccourci ou entrer une valeur ne transmet aucune commande. Le filtrage qui masque le chemin sélectionné et le changement de page effacent la sélection.

### Plusieurs arguments

Pour une méthode `ff`, `fff` ou `ffff`, utiliser **Détail…**. Chaque ligne indique la valeur lue, les bornes et l’unité disponibles. Saisir les nombres dans l’ordre et cliquer sur **Reporter dans la saisie** pour préparer un message. Rien n’est émis à cette étape. Un nouveau catalogue, une autre sélection ou une modification de la saisie ferment le brouillon. Voir [les règles de vérification](osc-arguments.md).

Le détail est attaché à la sélection, à la cue et à la ligne d’origine. Une autre lecture de cette cue, un changement de catalogue, de contrat ou de moteur peut invalider le brouillon. En cas de refus, rouvrir **Détail…** depuis la ligne voulue. Le champ conserve les nombres saisis. L’aperçu indique aussi leur valeur après conversion en flottants OSC 32 bits.

Reporter les valeurs annule toute confirmation antérieure de cette ligne, même à texte identique. Une modification de cue exige une validation distincte. Le banc des arguments modifie successivement deux fois une ligne sur moteur privé, vérifie le contenu exact des deux lignes et exige zéro émission. Les accusés anciens ne doivent pas effacer la relecture la plus récente.

### Raccourcis

| Bouton | Chemin | Valeur |
|---|---|---|
| Cue… | `/cues/selected/cues/start_by_number` | Entier de 1 à 65 536 |
| Opacité… | `/surfaces/selected/opacity` | Réel de 0 à 1, par exemple `0.25` |

Les deux chemins visent la banque ou la surface **actuellement sélectionnée dans MadMapper**. Vérifier ce contexte avant tout envoi. En mode OSCQuery, la méthode doit être publiée, accessible en écriture et de type identique. Ses bornes doivent inclure la plage complète du raccourci, sans restriction à une liste de valeurs. Lanterne conserve ensuite les limites du tableau, même si le serveur accepte davantage.

### Saisie manuelle

Choisir **Manuelle** pour un récepteur connu sans OSCQuery. Saisir son IPv4 unicast et son port UDP de 1 à 65 535. Aucun nom DNS, scan, réglage implicite ou repli automatique depuis OSCQuery. L’opérateur vérifie lui-même le chemin et sa signification. Une saisie manuelle ne contrôle ni l’identité ni les droits du serveur. La définition et l’armement exigent les mêmes confirmations.

Choisir un raccourci ou taper le chemin absolu puis son type. Le chemin littéral et le texte OSC respectent les [limites du catalogue](catalogue.md#valeurs-et-contraintes). Lanterne accepte les entiers signés 32 bits, les réels 32 bits avec point décimal, les booléens, le texte ASCII imprimable et les impulsions sans argument. Le texte vide est une valeur valide. Son aperçu est `''`. Le champ reste désactivé pour une impulsion. Les listes discrètes publiées donnent un menu de choix. Les exigences de livraison garantie, les droits insuffisants et les types non pris en charge bloquent l’envoi depuis le catalogue.

## Identité, actualisation et coupure

L’accord local vaut **cinq minutes** à partir de la lecture du catalogue ou de la confirmation de la cible manuelle. Le temps restant s’affiche dans le panneau de destination. Une actualisation explicite avant expiration conserve la sélection et l’accord si l’identité et les anciens contrats d’écriture sont compatibles. L’ajout d’un chemin ou le changement d’une valeur observée ne révoquent pas l’accord.

Un changement d’hôte, le retrait d’une ancienne méthode accessible en écriture ou un changement de type, de droits, d’unité, de plage, de choix ou d’exigence de livraison imposent une nouvelle vérification. Les différences apparaissent lors de la relecture. Aucune surveillance HTTP ne s’exécute en arrière-plan entre deux demandes. Le serveur peut évoluer sans que la vue le sache. [La vérification OSCQuery](catalogue.md#identité-et-actualisation) contrôle des déclarations, sans authentification du serveur.

Une expiration, un échec de lecture ou un changement de mode ou d’adresse bloquent tout nouvel envoi depuis la vue. Si la sortie est armée, utiliser **Arrêt total**, puis relire ou ressaisir la cible, la confirmer et armer à nouveau. Une réponse tardive ne rétablit pas une autorisation abandonnée.

**Lier les GO** demande deux appuis après l’armement. Cette option transmet les cues vidéo associées aux départs lumière, par exemple après avoir lié une cue lumière à un numéro MadMapper. En mode OSCQuery, le chemin Cue doit être compatible. Le déclenchement manuel reste indépendant de cette option.

Pendant une lecture OSCQuery, les deux appuis de liaison attendent que le pupitre traite la réponse. Même une réponse déjà arrivée peut retirer la méthode Cue ou modifier la cible. Une demande bloquée ne se rejoue jamais seule. **Couper les GO** reste disponible pendant cette lecture.

**Les GO liés déjà actifs continuent après la fermeture de la fenêtre, l’expiration locale ou la détection d’un changement dans le catalogue.** Couper les GO ou utiliser Arrêt total pour les arrêter. Le moteur coupe également la liaison lors d’une déconnexion de l’opérateur, d’un changement de spectacle ou d’une erreur de transport. Une réouverture affiche l’état réel du moteur, sans rétablir le droit local d’envoyer. Aucun réarmement ni renvoi automatique.

Le bouton **État** consulte la passerelle locale et ses compteurs. Si le moteur expose le compteur de cues avec paramètres actifs, la fenêtre le signale dès qu’il est non nul. Une consultation locale se répète toutes les deux secondes tant que l’état connu est armé, sauf pendant une confirmation ou une commande. Le pupitre vérifie la génération, la destination, l’état et la taille annoncée pour les envois manuels. Une réponse absente ou incohérente impose une nouvelle vérification. La coupure a priorité sur une commande en attente.

## Banc isolé

Les règles de lecture bornée et les références OSCQuery, OSC et MadMapper figurent dans le [catalogue](catalogue.md). Deux requêtes HTTP au maximum partagent une échéance réseau de deux secondes. Une seule lecture est admise à la fois par pupitre. Une réponse non traitée après trois secondes est écartée. Le fil de lecture n’accède pas aux widgets.

`python3 -B tests/mapper_link_ui.py --double` exerce la fenêtre masquée, des réponses locales simulées et des serveurs HTTP éphémères sur `127.0.0.1`. La variante sans option ajoute un spectacle temporaire, le moteur optimisé et un témoin UDP éphémère sur cette même adresse. Les scénarios contrôlent les octets OSC, le silence avant autorisation, la séparation des GO liés, les changements d’identité, l’expiration et le journal du spectacle. Aucune instance de MadMapper, aucune sortie de scène et aucun matériel ne sont sollicités. Ces contrôles ne qualifient pas un spectacle réel.
