# USB DMX depuis le pupitre

Ouvre **Menu → USB DMX**, en haut à côté de **Configure Display**. F2 ouvre le menu. Si les touches de fonction du Mac règlent l’écran, utilise **fn + F2**. La première version d’essai utilise **F2 → Connector Configuration → USB DMX**. Le même panneau est accessible par **DMX Protocols → USB DMX** ou par **Sorties locales → USB DMX** dans la vue classique.

**Tu ne connais pas le modèle ?** Appuie sur **Quel profil ?** ou **F1** dans la fenêtre USB DMX. Compare l’étiquette et la notice du boîtier avec le guide. Si le doute persiste, laisse le port fermé et utilise **Simulation locale** sur un spectacle d’essai sans autres sorties actives.

| Ce que tu as | Choix |
|---|---|
| Aucun matériel | **Simulation locale** montre les 512 canaux en mémoire pour l’un ou l’autre profil. |
| DMX USB Pro, par exemple ENTTEC 70304 | **USB Pro** en entrée ou en sortie. En sortie, le boîtier produit la cadence DMX. |
| Open DMX USB, par exemple ENTTEC 70303 | **Open DMX** en sortie seule. L’ordinateur produit la cadence et le pilote doit gérer 250 000 bit/s, 8N2 et BREAK. |
| Autre interface | Vérifie son protocole ou sa prise en charge par la passerelle **OLA**. Pour un récepteur réseau, utilise **Art-Net / sACN**. |

Le [comparatif ENTTEC](https://support.enttec.com/dmx/usbdmx/usbdmx-compare-enttecs-dmx-usb-devices) confirme les deux références. Les essais locaux portent sur les profils simulés. Chaque boîtier physique reste à vérifier.

**Retour**, **Échap** ou **F1** ramènent au panneau. L’aide ne recherche ni n’ouvre de port, ne choisit aucun profil et n’arme aucune sortie. F1 annule la saisie ou la confirmation en cours. Une commande déjà envoyée reste suivie et les lectures habituelles continuent. Reviens au panneau pour relire manuellement avec F5. **Couper USB** garde sa place, y compris si le verrouillage intervient pendant la consultation. Cette coupure ne garantit pas le noir.

Aucun équipement ne débloque de fonction. Tu peux travailler entièrement sur ordinateur, utiliser une [sortie réseau Art-Net ou sACN](net-dmx-ui.md) ou raccorder une interface série compatible avec le [protocole USB Pro](usb-dmx.md) ou la [sortie directe Open DMX](usb-direct.md). Ces choix restent indépendants. Une seule liaison USB est disponible à la fois. Un port affiché indique que le système lui a donné un nom. Il ne permet pas d’identifier le modèle du boîtier.

Avant toute recherche, le bouton **Passerelle OLA…** donne accès à la
[préparation d’une ligne Art-Net locale](passerelle-ola.md#préparer-la-ligne-au-pupitre).
Tu peux aussi y accéder par **Art-Net / sACN**. La passerelle est facultative.
Un Open DMX USB et un DMX USB Pro ont des pilotes différents.
**Couper USB** ne coupe pas un flux Art-Net. Utilise **Couper la ligne**
dans **DMX réseau** pour ce flux.

## Répéter sans équipement

1. Dans un spectacle d’essai, affecte au moins un projecteur à un univers. Pour observer les deux extrémités d’un univers vide, utilise la commande `PATCH 1 1 1 DIM=1+512` dans un spectacle neuf, puis `SELECT 1` et `SET DIM 32487`.
2. Ouvre **USB DMX**, sélectionne **USB Pro** ou **Open DMX**, choisis **Simulation locale** puis l’univers 1. Choisir cette simulation n’ouvre aucun port série.
3. Appuie sur **Simuler cet univers** et confirme. Le moniteur affiche les 512 valeurs du dernier envoi calculé en mémoire. Dans cet exemple le canal 1 vaut 126 et le canal 512 vaut 231. Sélectionne une case pour lire sa valeur exacte. Le moniteur échantillonne le flux et ne montre donc pas chaque image.
4. Choisis **Poser un repère** ou tape **R**. Dans le spectacle, saisis `SET DIM 4660`. Au prochain échantillon avec ce niveau, le moniteur indique **2 écarts**. Le canal 1 passe de 126 à 18 et le canal 512 de 231 à 52.
5. Annule le changement de niveau pour retrouver **0 écart**, puis rétablis-le. Termine par **Couper USB** et **Quitter la simulation**.

### Comparer les 512 canaux

Le repère mémorise la dernière trame **affichée** en simulation. Son numéro
figure en bas, celui de la trame courante en haut à côté de l’univers.
Quand la place manque en haut, l’intitulé « Moniteur USB » s’efface pour
conserver l’univers et le numéro de trame en entier.
Un liseré cyan signale les canaux différents. Clique sur une case pour la
lire. Les boutons **←** et **→** et les mêmes touches du clavier permettent
de parcourir les écarts en boucle. Le canal sélectionné a un cadre blanc. Lis en
bas sa valeur au repère puis sa valeur actuelle, en octets de 0 à 255.
Le pourcentage et l’hexadécimal décrivent la valeur actuelle.

**Reprendre** ou **R** remplace le repère par la trame affichée. **Effacer**,
**Suppr** ou **Retour arrière** le retire. Ces gestes restent dans la fenêtre.
Ils n’envoient aucune commande, n’arment aucune sortie et ne modifient pas le
spectacle. Si une nouvelle trame arrive pendant un appui sur un bouton de
comparaison, relâche puis recommence sur la nouvelle image.

Le repère suit les éditions sur la même simulation active. Il disparaît à
la fermeture de la fenêtre, à la coupure USB, au changement de moteur ou
de liaison, et dès qu’une lecture signale un désarmement ou une incohérence.
Après un autre choix de profil ou d’univers, pose un nouveau repère.
Si la simulation Open DMX prépare un échantillon au moment de la lecture,
le moniteur masque la comparaison jusqu’au prochain relevé valide.

Le moniteur ne confirme aucune réception par un boîtier. La simulation USB laisse en place les autres sorties déjà configurées. Utilise un spectacle local avec les sorties de terrain désarmées pour travailler sans émission.

## Première connexion

L’ouverture du panneau ne lance aucune recherche. **Relire F5** vérifie la liaison en cours.
Après un branchement ou un changement de câble, clique sur **Rechercher les ports**.
Le choix d’un port expire après une minute. Dans ce cas relance la recherche.

- **Aucun port série USB reconnu** indique que la liste reçue est vide. Vérifie le câble
  de données, le connecteur et le hub. Ferme tout autre logiciel qui utilise le boîtier.
  Si tu as un DMX USB Pro, [ENTTEC explique les vérifications sur Mac](https://support.enttec.com/dmx/usbdmx-dmx-usb-pro-70304/macos-software-not-recognizing-dmx-usb-pro).
- **Vérifier l’USB du Mac** apparaît après une recherche vide. Pour un équipement au repos,
  compare deux lectures de part et d’autre d’un branchement. Le bouton lit les noms de
  l’arbre USB local en dehors du fil d’affichage. Il ne lit pas les propriétés détaillées,
  ne lance aucune commande moteur et ne choisit aucune interface. Un nom peut être
  générique. Un autre branchement peut également expliquer le changement observé.
  Les identifiants temporaires restent en mémoire dans la fenêtre. La lecture du bus ne
  garantit ni la publication d’un port série, ni la prise en charge du modèle.
- En cas de **port occupé**, ferme l’application qui le contrôle et relance la recherche.
  Un inventaire incomplet doit être relu. Le motif d’un refus d’ouverture reste affiché
  lors de la lecture suivante.

### Univers sans appareil

L’ouverture du port ne suffit pas à produire une trame. L’univers choisi doit contenir
un projecteur. **Ouvrir le patch…** permet de l’ajouter ou de vérifier l’adressage.
Si un plan est déjà ouvert, sa cible est préservée. Vérifie l’univers cible.

Pour tester le boîtier seul, laisse son câble DMX débranché. Dans un spectacle neuf,
ouvre le port en sortie. **Préparer un test…** affiche la proposition. **Ajouter le
gradateur** crée le FID 1 à l’adresse 001 sur l’univers choisi. Il occupe un canal DIM.
Cet ajout est annulable et figure dans le spectacle. L’armement reste séparé. Un
changement de liaison ou une édition du spectacle invalide la proposition. Aucun
ajout ne se produit à l’ouverture du port, lors d’un rebranchement ou à la suite
d’un refus d’armement.

Vérifie d’abord les niveaux. Après confirmation de l’armement, surveille **Envoyées**
puis choisis **Couper USB** et attends **Désarmé**. Avant de passer au projecteur réel,
annule l’ajout de test s’il reste la dernière édition ou ouvre un autre spectacle.
Un profil incorrect peut affecter d’autres paramètres à la même adresse.

Le banc [USB sur pseudo-terminaux](../src/control/usb_link/pty.rs) couvre le refus
d’un univers vide, le maintien du port, l’édition vérifiée, les 512 niveaux à zéro
après armement, la coupure, l’annulation et le rétablissement. La suite du
pupitre couvre les noms fictifs, le diagnostic à la demande et
les refus qui restent lisibles.

## Contrôler la liaison avant l’armement

Après avoir ouvert le port en **USB Pro → Sortie**, laisse la sortie
désarmée. **Vérifier le boîtier** permet de savoir si le boîtier répond et
quelles fonctions il déclare. Un modèle en DMX seul peut faire fonctionner
un projecteur entré dans la bibliothèque. La [lecture du firmware](rdm-protocole.md)
reste facultative pour armer la sortie. Le pilote d’une autre famille de
boîtiers peut exposer un port série sans répondre au protocole USB Pro.

## Lire la dernière trame USB Pro

Avec un port USB Pro ouvert en **Sortie** depuis le pupitre et la liaison armée, le moniteur affiche la dernière trame complète acceptée par le pilote local. Touche une case pour lire la valeur décimale du canal. **Poser un repère** puis modifier un niveau permet de comparer les deux images. **Couper USB** retire cet affichage et le repère. La première trame du nouvel armement doit être terminée avant tout affichage.

Le moniteur affiche aussi l’âge au relevé. Par exemple, **17 ms au relevé** indique qu’au moment de la lecture, le moteur avait terminé de remettre cette trame au pilote 17 ms plus tôt. Si le dernier envoi complet remonte à une seconde ou davantage, le pupitre le signale dès la première lecture. Ce délai sert de repère pour examiner la liaison. Il ne marque ni une perte de paquet ni une confirmation de réception par le projecteur. Une nouvelle lecture, même après un changement du spectacle, conserve l’instant de l’envoi précédent tant qu’aucune nouvelle trame n’a été remise au pilote.

Le compteur **Au pilote** indique un cumul. La ligne **Pilote USB** donne la progression depuis l’armement effectué dans cette fenêtre. Si la fenêtre s’ouvre en cours de conduite, la progression se mesure depuis la première lecture. Quand le numéro de la trame complète n’avance plus, le pupitre indique depuis combien de secondes son observation reste identique. Cela peut aussi arriver si le pupitre a cessé de relire les trames.

Une valeur dans **DMX Sheet** est calculée par le moteur. Une valeur dans le **Moniteur USB** avec la mention « Pilote USB » est issue de l’écriture série. Le câble, l’adresse et le mode du projecteur restent à vérifier. Un port Open DMX physique et une entrée ne proposent pas cette lecture.

Sur le banc MacBook, un essai à l’adresse 1.010 a donné 209 envois annoncés sans allumage visible du SHEHDS. Le mode physique 4 ou 8 canaux n’a pas été confirmé. Pour le profil 8 canaux de la bibliothèque, un rouge pur à 10 % donne 26 sur le canal 10 et 255 sur le 11. Pour le profil 4 canaux, il donne 26 sur le 10 et zéro sur les trois canaux suivants. Ces deux trames ont été vérifiées sur un pseudo-terminal. Avec une autre fiche, le profil personnel Flat PAR 6 canaux, le banc 08 a ensuite donné quatre couleurs visibles. Voir le [détail du banc](validation.md).

## Diagnostiquer un projecteur

Dans **USB DMX**, touche **Diagnostic** ou presse **F3**. La page reprend le premier
projecteur sélectionné si la sélection est à jour. Pour en examiner un autre, touche
**FID**, saisis son numéro dans le patch puis valide avec **Lire le projecteur**
ou **Entrée**. Tu peux aussi taper le numéro au clavier. Le choix reste local à
cette page. **Échap** annule la saisie puis revient au moniteur. **Couper USB**
reste disponible.

1. Lis l’univers et la première adresse affichés à côté du FID. Vérifie sur le
   projecteur son adresse et son mode. Le numéro du projecteur et l’adresse DMX
   sont deux nombres indépendants. Si le patch contient une identité de
   bibliothèque complète, **Patch** affiche le fabricant, le modèle et le mode
   au bas du tableau. Ils proviennent du spectacle. Vérifie ces trois champs
   sur l’appareil. Lanterne ne les déduit jamais du nombre de canaux.
2. Sans ouvrir de port, regarde **Calcul**. Cette colonne donne la sortie du
   moteur en direct, y compris pendant un travail en **Blind**. Un gradateur
   virtuel module les émetteurs sans occuper de canal. Un gradateur physique a
   sa propre ligne. Son pourcentage correspond au code DMX calculé. Vérifie
   aussi le grand master, les couleurs et les éventuels canaux de fermeture.
3. Dans la **Simulation**, compare les octets à ceux de la sortie en mémoire.
   Sur une liaison USB Pro déjà armée en sortie, la colonne **Pilote** lit la
   dernière trame complète remise au pilote. Le numéro et l’âge indiquent
   précisément quel relevé est affiché. Les différences apparaissent en orange.
   Pour les paramètres 16 bits, les deux adresses et les deux octets sont
   présentés dans l’ordre fort puis fin, même si les adresses ne se suivent pas.
   La dernière colonne indique le pourcentage calculé en 8 bits. Si le mode
   comporte un paramètre fin, elle présente le code entier de chaque attribut.
4. Compare sur un état stable. Le moteur et la sortie sont lus à deux instants
   différents. Un écart pendant un fondu est possible. Le verdict porte sur
   toute l’étendue DMX du projecteur, y compris les canaux réservés.
   **Octets identiques** ne confirme ni la transmission XLR ni l’allumage.

Les tirets signifient que la comparaison est indisponible. Un univers différent,
un changement de révision, une trame sans âge ou vieille d’au moins une seconde
suspendent la comparaison. Le pupitre compte aussi le temps écoulé depuis la
demande. Un port physique Open DMX fournit seulement ses compteurs.
La lecture du projecteur ne lance ni recherche de port, ni ouverture, ni armement.
Elle fonctionne sans activer le [serveur MCP](mcp-protocole.md#comprendre-un-projecteur-éteint).

## Raccorder un boîtier compatible

Le profil **USB Pro** vise le [DMX USB Pro 70304](https://www.enttec.com/product/dmx-usb-interfaces/dmx-usb-pro-professional-1u-usb-to-dmx512-converter/) en mode port série virtuel. Vérifie la référence, le pilote et le protocole annoncé avant toute ouverture. Pour un **Open DMX USB**, choisis **Open DMX** dans la colonne de gauche avant de sélectionner un port. Ce mode est réservé à la sortie. Le pilote doit accepter 250 000 bit/s et générer les coupures de synchronisation à la demande. Les extensions à deux ports du Mk2 ne sont pas implémentées. Voir la [comparaison du constructeur](https://support.enttec.com/dmx/usbdmx/usbdmx-compare-enttecs-dmx-usb-devices) et la [piste OLA](passerelle-ola.md) pour d’autres interfaces.

| Système | Noms proposés par la recherche |
|---|---|
| macOS | `/dev/cu.usbserial…` et `/dev/cu.usbmodem…` |
| Linux ARM64 et x86-64 | `/dev/ttyUSBn` et `/dev/ttyACMn` |
| Windows | `COM1` à `COM4096`, sous réserve de la correspondance système |

1. Ferme les autres logiciels qui utilisent le port. **Rechercher les ports** lit les noms sans ouvrir de liaison. Sélectionne le port identifié, puis, en profil **USB Pro**, **Sortie** ou **Entrée**. Une liste de plus de 64 ports ou ambiguë est refusée.
2. Choisis **Ouvrir le port** et confirme le nom et le sens. La sélection expire après 60 secondes. Le moteur revérifie l’identité présentée par le système. Deux adaptateurs successifs peuvent partager la même identité système. En cas de doute, annule et contrôle le branchement.
3. L’ouverture configure le port et peut modifier les lignes de contrôle. L’envoi des trames reste désarmé. Pour une sortie, choisis un univers déjà patché. Pour une entrée, prépare une [route USB](routes-ui.md) et choisis la même source logique et le même univers. Les plages sont de 1 à 32 768 pour l’univers et de 1 à 65 535 pour la source.
4. Vérifie les niveaux du spectacle. **Armer la liaison** puis la confirmation autorisent l’utilisation du port. Une modification du spectacle ou de la liaison pendant la confirmation impose une relecture. La réception applique les priorités et délais de la route.
5. **Couper USB** arrête cette liaison seule. Une coupure ne garantit aucun noir. Les appareils peuvent conserver les dernières valeurs et les routes d’entrée gardent leur maintien et leur repli. Vérifie la réponse du moteur, puis choisis **Fermer le port** pour changer de sens ou d’interface.

**Fermer la fenêtre laisse la liaison active.** Une confirmation expire après 12 secondes et s’annule si la fenêtre disparaît ou perd le focus. Échap annule le geste, F5 relit l’état et F9 verrouille la surface lorsqu’elle est active. La barre rouge du pupitre conserve la commande de coupure USB après fermeture du panneau et pendant le verrouillage. Elle affiche `?` pendant la vérification. `STOP ALL` arrête les séquences et laisse les transports en place. En l’absence de reçu, n’interprète pas l’écran comme une preuve d’arrêt. Relis l’état et vérifie le transport.

En cas de retrait ou de défaut, ferme la liaison, vérifie le pilote puis relance la recherche. Le logiciel ne choisit ni ne réarme seul une interface de remplacement. Le spectacle et le journal conservent les routes. Le choix physique et l’armement restent locaux et temporaires. Un port choisi par les options de démarrage se gère séparément, selon les [commandes USB](usb-dmx.md#transport-de-la-console).

## Couper depuis le pupitre

Sur un écran standard avec ligne de commande, **USB … · Couper** se place à gauche de **Blind**. L’armement conserve la position des cases de preset, des fenêtres et des touches de lecture. Le libellé **Sim** indique une simulation locale. Un point d’interrogation indique que l’état est encore à confirmer. Le bouton reste accessible dans **Patch** et **Network**. Sur un affichage très étroit, quand la ligne de commande est masquée ou sous verrou, cherche la coupure en haut de l’écran. L’arrêt des séquences **Stop All** et la coupure de la liaison sont deux commandes distinctes.

## Changement de contexte

Une fenêtre masquée ou verrouillée ne valide plus une ouverture ou un armement.
Déplacer la fenêtre ou changer sa taille pendant un appui interrompt cet appui,
même si le bouton revient à sa position initiale. Une révision du spectacle
plus récente que celle de l'état USB impose une nouvelle lecture avant la
confirmation. La coupure reste accessible sous verrou.

Le panneau affiche **En attente** après une demande d’ouverture,
d’armement, de coupure ou de fermeture. La ligne d’état précise la demande.
Attends la réponse du moteur avant de considérer la sortie comme coupée.
Une réponse tardive impose de relire l’état. La commande **Couper USB**
reste disponible pendant l’attente, y compris si l’armement vient de partir.

Une nouvelle recherche invalide la ligne sélectionnée au clavier.
Sélectionne à nouveau le port, même si son nom n’a pas changé. Si une
simulation ou un autre boîtier remplace la liaison, Entrée ne peut pas
reprendre la commande Fermer de l’ancienne liaison. Les
dix essais du panneau simulent les changements
de liste et de page, les ordres croisés et les réponses tardives.

La lecture d’une ligne déjà armée affiche **Couper** sur le pupitre principal.
Fermer le panneau USB conserve cette commande. Un point d’interrogation
signale un état incertain. La commande reste accessible jusqu’à ce qu’une
nouvelle lecture confirme la coupure.

Un changement de patch peut désarmer la liaison sans changer son numéro de
génération. Dans ce cas, les anciens échantillons disparaissent. Vérifie
l’univers avant de réarmer et attends la première nouvelle trame. Le nombre
cumulé d’envois ne suffit pas à identifier cette trame.

Une autre commande USB de la console annule la revue et les réponses en vol
du panneau. Une ancienne trame ne doit plus réafficher la simulation après
une coupure. Après un changement de moteur, le témoin et le panneau attendent
une nouvelle réponse. Un retour reçu à trois secondes ou au-delà est périmé.

**Couper USB** peut toujours être demandé sans relevé valide. L’appui reste pris en compte si la réponse d’armement arrive avant le relâchement, y compris lorsque le pupitre est verrouillé. Une déconnexion, un changement de session ou un masquage interrompt le geste. Relâche puis appuie de nouveau une fois le lien rétabli. Tant que le moteur ne confirme pas la coupure, l’état de la sortie reste inconnu.

Les douze parcours de changement de profil couvrent ces cas et le passage de Pro à Open DMX et retour. En simulation, les 512 octets d’un univers ont été relus à chaque changement. Une lecture contradictoire de même génération ne peut pas réattribuer une ancienne image à un autre boîtier ou univers.

Les 21 scénarios sur flux mémoire couvrent
la fenêtre, la barre rouge, les commandes saisies et le retour d'une liaison.
Les essais utilisent Tk retiré et les gestionnaires du vrai pupitre. Ils ne
mesurent pas le comportement d'un port physique ou d'une dalle tactile.

## Noir puis couper

Le panneau **USB DMX** et
**Diagnostic** proposent deux actions quand la sortie USB Pro du pupitre
ou sa simulation est armée.

- **Noir puis couper** reprend la dernière trame complète de cet univers
  et met à zéro les intensités et les émetteurs additifs déclarés dans le
  patch. Deux remises au pilote sont vérifiées avant le désarmement. En
  simulation, la vérification se fait en mémoire. Les autres paramètres
  comme la position, les programmes et l’obturateur gardent leur valeur.
  Le spectacle et les sorties réseau continuent indépendamment.
- **Couper USB** désarme directement sans trame finale. Ce bouton reste
  disponible même si le dernier relevé est absent ou la console verrouillée.

Un effet interne, une mauvaise personnalité ou une perte de liaison
peuvent laisser un appareil actif. [L’ENTTEC USB Pro peut répéter la dernière
trame](https://support.enttec.com/dmx/usbdmx/latency-on-usb-to-dmx-product).
Vérifie l’état réel. En cas de flash imprévu, interromps l’essai et laisse la
liaison désarmée. Un niveau affiché à zéro ne suffit pas à confirmer le noir.
Avant tout réarmement, contrôle aussi les niveaux du spectacle qui ont pu
continuer à évoluer.

## Contrat local

Le diagnostic local demande `AIFIXTURE <tag> <fid> LIBRARY`. Le moteur ajoute le champ `library=` avant la révision et renvoie les données L1 du patch, ou `-`. Le tableau associe donc les octets et le modèle au même instant de calcul. Une entrée qui ne conserve que le nom après changement de mode ne donne plus de modèle. Avec un ancien moteur qui refuse ce suffixe, le pupitre reprend la lecture simple sans identité. La requête ordinaire du serveur MCP conserve son format.

Chaque requête `USBLINK N …` reçoit `OK USBLINK #N …` ou `ERR USBLINK #N …`. Le numéro décimal non nul sert uniquement à associer une réponse à une demande. Une réponse réussie contient la génération de liaison `G`, la révision de spectacle `R`, le périphérique et les ports candidats avant la partie `USB STATUS` ou `USB SAMPLE`. Les noms de ports sont codés en hexadécimal ASCII. Le panneau refuse les champs incohérents, les messages hors délai et les anciennes réponses.

| Suffixe | Portée |
|---|---|
| `STATUS` | Lire l’état courant sans lancer la recherche |
| `SCAN` | Remplacer la liste temporaire en l’absence de port ouvert |
| `LAB G` ou `LAB G RAW` | Affecter le témoin en mémoire sans l’armer. Le mode renvoyé est `LAB` pour Pro et `LABRAW` pour Open DMX |
| `OPEN G I IN`, `OPEN G I OUT` ou `OPEN G I RAW` | Consommer la liste et ouvrir le port d’indice I à partir de 1 |
| `ARM G R OUT U`, `ARM G R RAW U` ou `ARM G R IN S U` | Contrôler l’état et l’affectation avant d’armer |
| `SAMPLE G` | Lire une trame du seul témoin en mémoire |
| `LAST G` | Lire le dernier envoi USB Pro complet accepté par le pilote pour cet armement, au format 518 octets |
| `SAMPLE G AGE` ou `LAST G AGE` | Lire aussi `age_ms`, le temps écoulé en millisecondes entières depuis la fin de l’écriture ou la mise en mémoire |
| `DARK G` | Mettre à zéro les intensités USB Pro du pupitre ou du simulateur, puis désarmer. Après validation de la génération et de la sortie, le désarmement est demandé même si les deux remises ne sont pas confirmées sous 200 ms. |
| `OFF` | Désarmer en priorité, même pendant une autre demande |
| `CLOSE G` | Retirer la liaison gérée par ce panneau |

### Contrôler la sortie après un arrêt

Dès que le moteur traite `STOP ALL` ou `RELEASE`, il invalide la génération USB précédente, même si la suite de l’arrêt échoue. Pour contrôler la sortie d’une session isolée, marque la tentative d’arrêt avant l’envoi afin que le nettoyage ne la répète pas. Relis `STATUS` après l’arrêt. Si c’est le seul changement, attends exactement une génération de plus. Vérifie le périphérique, le mode, l’univers, l’armement et l’absence de défaut avant de demander `LAST G AGE` ou `DARK G` avec cette nouvelle génération. En cas d’écart, interromps le contrôle. Un refus ne confirme aucun noir.

Sur ta propre sortie, `OFF` reste le repli direct sans génération. Vérifie l’état désarmé avant `CLOSE G`. Le noir ne garantit pas l’immobilité d’une lyre. La fermeture du logiciel ne garantit pas l’arrêt de la [répétition des trames par l’ENTTEC](https://cdn.enttec.com/pdf/assets/70304/70304_DMX_USB_PRO_API.pdf#page=4). Contrôle le résultat visible.

### Lire les échantillons

`SAMPLE` fournit les 512 canaux précédés de `00` en mode `LABRAW`. En mode `LAB`, ils sont précédés de `7E 06 01 02 00` et suivis de `E7`. Les octets sont codés en hexadécimal continu. Le pupitre attend le premier échantillon disponible après armement. Il ignore un ancien numéro d’envoi après la réception d’une image plus récente sur la même liaison.

Les réponses étendues contiennent `universe=U sent=N age_ms=M packet=…`, dans cet ordre. L’âge utilise l’horloge monotone du moteur. Les formes sans `AGE` conservent leurs trois champs historiques. À numéro identique, le moniteur refuse une trame dont les octets changent ou dont l’âge recule. Désarmer efface l’échantillon. L’âge ne date ni la construction du rendu ni une réponse du projecteur.

Le moteur n’accepte aucun chemin saisi par cette commande. Une requête de démarrage en ligne de commande reste indépendante et exclut toute deuxième sélection. Le canal de rafraîchissement automatique autorise uniquement `STATUS` et `SAMPLE`. Un rattachement repart sans sélection automatique. La garde du [terminal Unix](usb-terminal.md) ou du [port COM](usb-windows.md) est libérée hors du rendu.

## Vérifications reproductibles

Depuis le dépôt avec Python, Tk et Rust disponibles, sans périphérique et sans OLA. Les tests Tk nécessitent un écran ou un serveur X privé sous Linux.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --locked --offline -j1 --bin lanterne -- --test-threads=1 control::usb_link::pty serial::
cargo test --locked --offline -j1 --test usb_dmx --test routes -- --test-threads=1
cargo build --release --locked --offline
python3 -B tests/usb_link.py
python3 -B tests/usb_direct.py
python3 -B tests/direct_ftdi_checks.py
python3 -B tests/usb_link_context.py
python3 -B tests/usb_choice.py
python3 -B tests/usb_reference.py
python3 -B tests/usb_pending.py
python3 -B tests/usb_link_switch.py
python3 -B tests/usb_profile_changes.py
python3 -B tests/usb_link_ui.py
python3 -B tests/port_overview.py
python3 -B tests/usb_ola.py
```

Les essais Unix injectent uniquement des pseudo-terminaux dans le binaire de test. Ils couvrent le remplacement d’un candidat, la saturation, le retrait en pleine lecture et l’échange de toutes les valeurs de 0 à 255. Le scénario Windows contrôle le protocole et les doubles de pilotes. Il reste à mesurer sur chaque boîtier la cadence réelle, le comportement en cas de retrait et le signal électrique avant qualification terrain.
