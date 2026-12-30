# Reprendre la conduite sur le même poste

Lancer `python3 -B ui/console.py .tmp/spectacle` depuis le dépôt après compilation, avec un dossier de spectacle existant. Sur macOS et Linux, le pupitre utilise par défaut une session locale hébergée par le moteur Rust. Le journal indique le PID du moteur. Le premier lancement démarre un spectacle vide. Aucun fichier n'est chargé automatiquement.

- **Détacher** ou `DETACH` ferme la fenêtre après confirmation en laissant la conduite et les éventuels travaux non sauvegardés en mémoire. Ne pas débrancher le volume. Une fermeture brutale du pupitre seul laisse également le moteur actif.
- Si le pupitre est resté ouvert, **Rattacher** remplace **Détacher** en cas de perte de liaison. La commande locale `RATTACHER` donne accès à la même confirmation. Si le moteur tourne encore, le pupitre ferme ses outils et ses saisies inachevées puis ouvre une vue neuve sur le spectacle. Un refus conserve la fenêtre et les saisies. L’opération ne lance jamais de nouveau moteur et ne charge aucun fichier.
- Après fermeture du pupitre, relancer le pupitre avec le même dossier. Vérifier le PID et la capture. Une deuxième interface simultanée est refusée. Si une interface semble figée, la fermer avant de reprendre. Aucune commande perdue n’est renvoyée automatiquement.
- **État** demande `STATUS`. Cette synchronisation est aussi demandée au rattachement, après LOAD, RECOVER, RESUME, RESTORE, UNDO et REDO. Les deux pistes affichent en priorité les premières séquences actives, puis les autres par numéro lors du rattachement et du chargement. Les lectures supplémentaires continuent. Le pupitre remplit numéro de cue active, priorité, mode, fader et grand master (arrondis au pourcentage), sélection et numéro de page. Le champ IDs propose 1 sans sélection. Le voyant AUTO indique une sauvegarde automatique activée. Le journal donne les valeurs exactes. Les durées, paramètres de patch et autres champs de saisie restent des propositions pour les commandes suivantes.
- Fermer normalement la fenêtre et confirmer l’arrêt pour envoyer QUIT au moteur. Sauvegarder d'abord les changements utiles. Détacher ne crée aucune sauvegarde.

## Vérifications après une coupure

1. Lire le PID dans le journal et le niveau du grand master. Sélectionner l’univers à contrôler et attendre le retour de la capture. Une capture périmée ne confirme aucun niveau.
2. Comparer la cue en cours et les impulsions. Une commande complète a pu aboutir avant la coupure, même en l’absence de reçu. Aucune saisie en attente ne repart. Vérifier la dernière action avant de la répéter.
3. Vérifier les correspondants, l’état des sources et les autorisations. Les départs vidéo et les périphériques doivent être contrôlés et réarmés séparément. Un réarmement peut avoir un effet visible.

## Contrat et limites

Pendant la durée de vie d’un pupitre, le superviseur retient l’identité du dossier, le PID et la réponse `OK LOCALID <pid> <marque>` obtenue du moteur. Le premier appel à `LOCALID` fixe un repère temporel en nanosecondes pour toute la vie de ce processus. Ce repère aide à détecter le recyclage d’un PID. Les droits d’accès restent assurés par le transport local. Ni le fichier de spectacle ni le journal de commandes ne contiennent ce repère.

Au rattachement, la vérification tourne hors de la boucle graphique. Elle exige la même identité de dossier avant et après l’accueil du moteur, le PID attendu et une réponse complète à `LOCALID`. Les images arrivant pendant le contrôle sont écartées. Un moteur ancien ou une première réponse manquante empêchent la reprise directe. Dans ce cas, fermer le pupitre et vérifier le dossier avant de le rouvrir. Fermer la fenêtre pendant la vérification annule la demande. Un résultat tardif ne peut pas rouvrir le pupitre.


Sur macOS et Linux, le moteur utilise un socket Unix dans un répertoire utilisateur privé sous `/tmp`, indépendant du volume ExFAT. Aucun port TCP, service permanent, inscription au démarrage ou installation. L'identité de session repose sur le périphérique et l'inode du dossier. Un verrou local hérité par le moteur limite le lancement à un moteur lancé par le pupitre par dossier et par utilisateur. Le fichier de verrou vide peut rester après fermeture, il ne contient aucune donnée du spectacle. Ne pas supprimer le dossier temporaire pendant l'exploitation.

Le calcul et le témoin continuent sans opérateur. Un fil dédié évacue les trames de contrôle. Une trame d’affichage peut être ignorée pendant une réponse. Un échec d’écriture, notamment après 250 ms de blocage d’un appel, ferme la connexion. Le moteur relâche alors les impulsions et désarme la capture des faders. Les niveaux des lectures en cours restent en place. Les réponses à ses dernières commandes ne sont pas remises au nouveau client. Une commande interrompue avant le saut de ligne est abandonnée. Une commande déjà complète peut aboutir après la déconnexion. Vérifier l'état avant de réessayer.

Si le moteur s'arrête, le pupitre affiche la perte de liaison. Il faut le rouvrir et choisir explicitement la sauvegarde à charger. La session ne dépend plus d’un processus intermédiaire. Le moteur conserve le verrou même quand la fenêtre disparaît. Si la socket locale est supprimée pendant la conduite, le verrou empêche une seconde instance via le pupitre, mais la liaison nécessite alors un diagnostic manuel. Aucun transfert entre machines, aucun basculement automatique. Le lancement direct du binaire Rust et les tests de liaison directe ne passent pas par le superviseur. Ne pas les utiliser dans le même dossier qu'une session active. Sur Linux ARM64, les douze rattachements au même processus ont été vérifiés en machine virtuelle Debian. Le [transport Windows](reconnexion-windows.md) ouvre un canal nommé local par dossier, sous le compte de l’opérateur. Le superviseur a été exercé sur Windows 11 avec un pair Python. Le parcours complet avec le moteur nécessite encore une vérification native.

Le détachement explicite et la perte de l’interface désarment les ports MIDI, les liaisons Art-Net et sACN configurées par NET et la passerelle MadMapper. Les autorisations de sortie doivent être rétablies après reconnexion. Les niveaux d’une route en entrée suivent son maintien puis le fondu de retour. Réarmer une liaison n’efface pas une expiration de route, qui exige son propre réarmement.

## Reproduction

Après `cargo build --offline --locked --release`, exécuter `python3 -B tests/reconnect.py`. Le test lance un vrai client dans un dossier d’essai temporaire, provoque sa sortie brutale pendant un fondu, rattache un pupitre Tk masqué au même moteur, contrôle le refus d’un second client, les valeurs de sortie, les champs de lecture et la resynchronisation après annulation, rétablissement et chargement. Il vérifie aussi le détachement volontaire puis termine le moteur par QUIT. Le rendu visuel et le tactile ne sont pas évalués.

L’interface révoque le lecteur et ferme les deux flux au détachement. Garder un lecteur créé par [`socket.makefile`](https://docs.python.org/3.13/library/socket.html#socket.socket.close) peut retenir le descripteur de la connexion. Si une lecture est en cours, la fermeture du canal la réveille. Le lecteur abandonne les réponses déjà en mémoire et les fins de ligne incomplètes. L’interface n’attend pas la fin d’une mise à jour d’affichage.

`python3 -B tests/unix_detach.py` couvre la fermeture avec une commande tronquée et un échec simulé de `shutdown`, une réponse incomplète pendant une lecture et un affichage temporairement bloqué. Les trois cas sont vérifiés sur macOS et Debian ARM. Un contrôle complémentaire refuse un autre PID, un dossier remplacé et les accueils mal formés. Sur Mac, 320 séries sur dossiers temporaires distincts ont également passé le scénario des douze coupures, soit 3 840 reprises.

Le test `python3 -B tests/reattach_ui.py` simule aussi un changement de repère avec réemploi du PID, un arrêt pendant la connexion et l’absence du moteur. Deux coupures en cours de FLASH sont effectuées sur un vrai processus avec une saisie et une écriture partielles. Trois pupitres masqués successifs vérifient le retour au niveau de lecture et un seul départ vidéo. Une pression commencée sur **Détacher** ne doit pas déclencher **Rattacher** au relâchement.

Le test complémentaire `python3 -B tests/local.py` rattache douze fois le pupitre au même processus, vérifie le verrou hérité, coupe une commande avant son saut de ligne et confirme la fin d’une impulsion au détachement.

## Rattacher juste après la fermeture d’une liaison

Le moteur peut encore libérer les commandes tenues et retirer les répliques au moment où le pupitre revient. Sur Mac et Linux, le rattachement qui connaît le PID et le dossier d’origine accorde jusqu’à 350 ms au moteur qui répond exactement qu’il est déjà piloté ou en cours d’arrêt. Chaque tentative ferme le flux précédent et vérifie de nouveau le dossier. L’ouverture ordinaire et une réponse inattendue ne déclenchent aucune nouvelle tentative. Une perte du moteur attendu ne provoque aucun démarrage. Le contrôle de l’identité de session reste obligatoire avant la première action.

Le banc `tests/unix_detach.py` garde les connexions refusées sous observation et vérifie qu’elles n’ont reçu aucune commande. Il simule aussi le changement de dossier et une occupation persistante. Le délai de libération est indépendant des critères d’acceptation d’une lecture de répétition.
