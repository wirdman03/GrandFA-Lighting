# USB Pro et terminal binaire sous Unix

Le terminal de l’interface USB Pro doit être disponible pour Lanterne seul.
Fermer d’abord les autres applications qui utilisent ce port. Le verrou
`flock` exclusif et non bloquant protège les ouvertures qui respectent la
même convention. Il ne détecte pas un logiciel qui ignore ce verrou.
Lanterne refuse aussi une seconde garde sur le même numéro de périphérique
dans le processus, même avec un descripteur dupliqué. Si le système refuse
le verrou, l’installation s’arrête avant de modifier le terminal.

## Ouverture en ligne de commande

Les options `--dmx-pro-tx` et `--dmx-pro-rx` visent un terminal déjà préparé.
Lanterne demande le verrou non bloquant dès l’ouverture et le conserve jusqu’à
la fermeture du descripteur. Les réglages restent ceux de l’opérateur.
L’erreur **port USB occupé** invite à fermer l’autre utilisateur du port.
L’erreur **mode binaire requis** invite à vérifier le réglage ou à ouvrir
l’interface depuis le [pupitre](usb-pupitre.md).

Le contrôle vérifie la discipline standard, un débit de sortie non nul, le
format 8N1, le récepteur, l’absence de traitement de texte, de signaux,
d’écho et de contrôle de flux, `VMIN=1` et `VTIME=0`. Un drapeau de traduction
des sauts de ligne inactif lorsque `OPOST` est désactivé reste acceptable.
Le choix du débit exact pour le boîtier reste à vérifier séparément.
Une trame USB Pro normale de 518 octets peut passer à 520 si le pilote
insère deux retours de chariot devant deux octets de niveau `0A`.

Sur les deux chemins, le fil d’édition relit les réglages du descripteur
déjà ouvert avant de transmettre l’armement au rendu. En cas de refus, il
demande également le retrait d’un éventuel armement précédent. Le pupitre
doit relire l’état avant une nouvelle tentative. En cas de trame interrompue,
fermer la liaison en défaut puis la rouvrir. Le contrôle intervient à
l’ouverture et à l’armement, sans surveillance continue d’un programme tiers
qui ignorerait le verrou pendant la conduite.

## Prise et restitution

`tty::Guard::install(&file)` reçoit le terminal déjà ouvert et vérifié par
`serial::terminal`, en mode non bloquant. La garde conserve un duplicata du
fichier. Elle vérifie la discipline standard et un débit de sortie non nul,
garde les vitesses, active le récepteur et règle le format 8N1, sans écho,
traitement de ligne, traduction de caractères ni contrôle de flux. Elle fixe
`VMIN=1` et `VTIME=0`. Les octets de contrôle et le réglage de raccrochage
à la fermeture sont conservés, à l’exception des deux cases de temporisation.

La garde relit tous les champs avant de confirmer la prise. Si la modification
échoue ou si la relecture diffère, elle tente de rétablir l’état initial
avant de libérer le verrou. Elle n’effectue aucune purge ni attente de
vidage. Les octets déjà reçus peuvent rester en file. Leur traitement dépend
de la discipline de ligne et du protocole USB Pro.

La garde reste attachée à l’interface, **même en défaut**, jusqu’à sa
fermeture explicite, à la déconnexion ou à `LOAD`. La restauration a lieu
hors du fil de rendu, avant déverrouillage, même si le fichier de travail
est déjà fermé. Elle dépend de la présence du pilote et de la destruction
normale de la garde. Un retrait physique ou un arrêt forcé peut l’empêcher.
Une erreur de restauration à la destruction ne peut pas être remontée.

## Conventions système

- Sur macOS 64 bits, la structure `termios` occupe 72 octets. La garde
  emploie `tcgetattr` et `tcsetattr(TCSANOW)`.
  [En-tête Apple](https://raw.githubusercontent.com/apple-oss-distributions/xnu/main/bsd/sys/termios.h)
- Au retour en mode canonique, Darwin peut ajouter le drapeau temporaire
  `PENDIN`. Si la file était vide, la garde demande le nombre d’octets
  disponibles pour laisser le noyau terminer cette transition. Si des
  données attendent, elle laisse le lecteur suivant les traiter.
  [Traitement du terminal dans XNU](https://raw.githubusercontent.com/apple-oss-distributions/xnu/main/bsd/kern/tty.c)
- Le descripteur macOS peut garder la trace `FWASLOCKED` après libération.
  La preuve de libération se fait par une autre ouverture qui prend le verrou.
  [Drapeaux Apple](https://raw.githubusercontent.com/apple-oss-distributions/xnu/main/bsd/sys/fcntl.h)
- Sous Linux x86-64 et AArch64 GNU, la garde utilise directement `TCGETS2`
  et `TCSETS2` avec la structure noyau `termios2` de 44 octets et ses
  19 cases de contrôle. Elle préserve aussi les vitesses spécifiques
  `BOTHER`. Un pilote qui refuse cette interface fait échouer la prise.
  [Structure Linux](https://raw.githubusercontent.com/torvalds/linux/v6.12/include/uapi/asm-generic/termbits.h)
  et [requêtes Linux](https://raw.githubusercontent.com/torvalds/linux/master/include/uapi/asm-generic/ioctls.h)

## Vérification sans boîtier

```sh
cargo test --offline --locked -j1 --bin lanterne serial::tty:: -- --test-threads=1
cargo test --offline --locked -j1 --bin lanterne control::usb_link::pty::
cargo build --offline --locked --release
python3 -B tests/usb_port.py
```

Les tests ouvrent uniquement les pseudo-terminaux qu’ils viennent de créer.
Ils vérifient les 256 valeurs d’octet dans les deux sens, l’ouverture en
lecture seule, les verrous concurrents, les files en attente, la restitution
après fermeture du fichier initial et le retour arrière après échec de
relecture. Un test distinct contrôle les masques de format et de vitesse.
Ces essais ne qualifient ni le pilote USB physique ni le signal DMX.
