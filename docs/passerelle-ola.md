# Open DMX USB via une passerelle OLA

Pour produire le signal depuis Lanterne, sans passerelle, consulter le
[profil de sortie directe Open DMX](usb-direct.md). Choisir une seule méthode
par port et conserver le bon bouton de coupure à portée de main.

Le banc Linux ARM64 a validé **ArtDmx en unicast sur la boucle locale**
entre Lanterne et le logiciel Open Lighting Architecture (OLA).
Pour l’univers 1 de Lanterne, viser l’entrée Art-Net d’OLA avec Net 0,
Sub-Net 0 et univers interne **16**. Un enregistreur OLA peut observer les
512 niveaux sans nœud physique. La [sortie FTDI en invité](ola-ftdi.md) a utilisé
ce même univers avec un contrôleur USB virtuel. Le modèle **Open DMX USB** requiert que l’hôte produise le
flux DMX. Le dialogue [USB Pro](usb-dmx.md) de Lanterne vise d’autres appareils.
[Greffon FTDI d’OLA](https://docs.openlighting.org/ola/conf/ola-ftdidmx.conf.html)

Sur l’univers 17, la coupure après la deuxième cue n’a inscrit aucune image
au noir. La troisième cue, demandée ligne désarmée, apparaît après le
réarmement explicite. L’endurance et le signal électrique
restent à vérifier. Le [banc de reprise sACN](reprise-sacn.md)
a vérifié séparément le cas E1.31 avec perte des trois paquets de fin.
Le [banc de liaison USB](ola-usb.md) complète cette mesure avec les greffons OLA et des terminaux USB Pro simulés. Les [deux essais FTDI](ola-ftdi.md) confirment que la dernière image peut être répétée après la coupure du flux.
Lanterne n’installe et ne lance aucun service OLA.

## Couper la liaison

**La coupure réseau ne garantit pas le noir.** Le pupitre le rappelle
sur la passerelle et sur la revue des lignes Art-Net dirigées vers
`127.0.0.1:6454`. Cette adresse suggère une passerelle sans prouver la
présence d’OLA. Une interface peut continuer à transmettre le dernier
niveau après l’arrêt. L’accusé de coupure générale confirme le retrait des
lignes et du CID dans Lanterne. Il ne mesure aucune sortie électrique.

La coupure est immédiate, sans étape de confirmation ajoutée ni trame de
noir implicite. Si tu veux aussi éteindre les projecteurs, prépare et vérifie
le noir prévu par le spectacle tant que la chaîne est active. Contrôle
ensuite le résultat sur place.

## Préparer la ligne au pupitre

1. Dans **DMX réseau → Configuration**, ouvre **Vers OLA…**.
   Depuis **USB DMX**, avant une recherche de port, **Passerelle OLA…**
   reprend l’univers affiché. Aucune détection de périphérique ne démarre.
2. Entre l’univers Lanterne avec les chiffres ou le pavé. Les exemples
   U1, U2, U17, U4661 et U32768 reprennent les adresses vérifiées en
   laboratoire. Pour U17, choisis Net 0, Sub-Net 1 et l’univers interne
   16 dans OLA. Le libellé de l’entrée dans `ola_dev_info` 0.10.9 est
   `0:1:16`. Le troisième nombre inclut le Sub-Net.
3. **Préparer la ligne** ou **Entrée** remplit une nouvelle sortie Art-Net
   vers `127.0.0.1:6454`. Le port source proposé commence à 16454.
   Le pupitre évite les ports déjà indiqués dans le relevé de Lanterne.
   Il ne sonde aucun service. Vérifie que le port est disponible sur le
   poste, qu’OLA écoute bien cette adresse et que ses affectations
   correspondent. **Échap** ferme le calcul sans modifier la saisie.
4. Vérifie la destination dans **DMX réseau**. **Enregistrer la ligne**
   demande sa création désarmée. **Annuler la saisie** abandonne le
   brouillon. L’activation demande encore une revue et une confirmation
   depuis **DMX réseau**. Elle peut piloter une sortie physique d’OLA.
   Pour interrompre ce flux, utilise **Couper la ligne**. L’arrêt des
   paquets ne garantit aucun noir.

Le calcul reste visible en présence d’une modification en cours, d’une
révision indisponible ou d’un pupitre verrouillé. La préparation attend
un relevé disponible et une saisie libre. Deux lignes locales qui visent
la même entrée sont refusées. Pour ce modèle à un nœud, les lignes vers
cette adresse partagent Net et Sub-Net. Le formulaire général reste
disponible pour les autres matériels et destinations.

Le test du pupitre recalcule les 32 768 adresses,
vérifie les conflits, une révision modifiée entre pression et relâchement
et l’état prêt de la ligne enregistrée dans le moteur. Il interdit tout
ordre d’armement avant de transmettre une commande au moteur.

## Vérifier la sortie de Lanterne seule

Depuis la racine disposant du moteur dans `target/release`, lancer
`python3 -B tests/usb_ola.py`. Le témoin ne prend ni cible réseau ni chemin
de périphérique. Il crée un spectacle temporaire, une seule sortie à la
fois et ses propres récepteurs UDP sur `127.0.0.1` avec ports éphémères.
Le script écarte les lignes `FRAME` et recalcule indépendamment les octets.

- Dans les 256 projecteurs DIM16, la cue 1 va de 255 à 65 280 par pas de 255.
  Pour le projecteur de rang `i` à partir de zéro, les deux octets valent
  `i` et `255-i`. La cue 2 les inverse sur toute la ligne. En hexadécimal,
  le début passe de `00 FF 01 FE` à `FF 00 FE 01`. La cue 3 donne 512 zéros.
- Le témoin contrôle l’adresse, les longueurs, la séquence, chaque image et
  les compteurs après coupure. Il exige le silence avant armement et après
  retrait, le refus d’une ancienne révision et celui d’une entrée de retour
  sur le même univers. Les paramètres réseau doivent rester hors du journal.
- Sur l’univers 1, le test commande le noir avant la coupure. Sur les autres,
  la dernière image ordinaire reste celle de la cue 2. ArtDmx cesse d’émettre.
  En sACN, le témoin distingue les trois paquets `Stream_Terminated` à
  données nulles d’une image active au noir. Voir [DMX réseau](net-dmx.md).

## Calculer l’adresse

Pour l’univers Lanterne `U` de 1 à 32 768, le champ ArtDmx vaut `A = U - 1`.
Dans OLA, régler `net = A >> 8`, `subnet = (A >> 4) & 15` et choisir un
univers interne dont le reste modulo 16 vaut `A & 15`. L’ID du port d’entrée
dans le périphérique OLA est un autre nombre. [Adressage OLA](https://docs.openlighting.org/ola/conf/ola-artnet.conf.html)
et [affectation de l’entrée en 0.10.9](https://github.com/OpenLightingProject/ola/blob/0.10.9/plugins/artnet/ArtNetPort.cpp#L39-L52).

| U Lanterne | A ArtDmx | Net | Sub-Net | 4 bits bas | Univers OLA testé |
|---:|---:|---:|---:|---:|---:|
| 1 | 0 | 0 | 0 | 0 | 16 |
| 2 | 1 | 0 | 0 | 1 | 1 |
| 17 | 16 | 0 | 1 | 0 | 16 |
| 4 661 | 4 660 | 18 | 3 | 4 | 4 |
| 32 768 | 32 767 | 127 | 15 | 15 | 15 |

Ces lignes correspondent à **cinq essais indépendants**. Net et Sub-Net
sont communs au périphérique OLA. Dans un même couple, les univers internes
0 et 16 visent la même adresse ArtDmx. Pour cet essai, n’en affecter qu’un.
L’univers 16 permet de garder un ID positif pour le premier cas.
[FAQ OLA](https://www.openlighting.org/ola/get-help/ola-faq/)

Attention au libellé de `ola_dev_info` 0.10.9. Le dernier nombre de la
description d’une entrée Art-Net inclut aussi les quatre bits du Sub-Net.
L’outil affiche ainsi `0:1:16` pour U17 et `18:3:52` pour U4 661.
Les quatre bits bas valent respectivement 0 et 4. Conserver les valeurs
du tableau pour le patch. [Description de l’entrée](https://github.com/OpenLightingProject/ola/blob/0.10.9/plugins/artnet/ArtNetPort.cpp#L83-L93)
et [octet renvoyé](https://github.com/OpenLightingProject/ola/blob/0.10.9/plugins/artnet/ArtNetNode.cpp#L422-L440).

En sACN, Lanterne transmet directement `U`. Le témoin contrôle 1, 4 661 et
32 768, la priorité, le CID de test et le code initial nul. Le greffon
E1.31 d’OLA utilise directement l’univers interne. Dans la version 0.10.9,
le sélecteur exclut par défaut la boucle locale et la déclaration d’une
entrée demande une adhésion multicast. Une adresse unicast côté Lanterne
ne suffit donc pas pour garantir une réception OLA sur un invité limité à
la boucle. [Entrée E1.31](https://github.com/OpenLightingProject/ola/blob/0.10.9/plugins/e131/E131Port.cpp#L54-L64),
[choix de l’interface](https://github.com/OpenLightingProject/ola/blob/0.10.9/libs/acn/E131Node.cpp#L151-L172),
[valeurs par défaut](https://github.com/OpenLightingProject/ola/blob/0.10.9/include/ola/network/InterfacePicker.h#L49-L62)
et [adhésion](https://github.com/OpenLightingProject/ola/blob/0.10.9/libs/acn/E131Node.cpp#L321-L337).

## Rejouer le cas U1 dans un Linux isolé

Cette procédure distincte nécessite OLA et ses ports habituels. La réserver
à un invité sans interface externe, sans USB transmis, avec la seule boucle
locale active, sans autre émetteur ni service OLA. Sur OLA 0.10.9,
`use_loopback` rend cette interface éligible. Le choix peut se rabattre sur
une autre interface et le greffon ouvre une écoute IPv4 générique avec
diffusion autorisée. Le journal montre aussi une demande ArtTod automatique
au moment de l’affectation. La configuration IP seule n’assure donc pas
l’isolement. [Découverte au patch](https://github.com/OpenLightingProject/ola/blob/0.10.9/plugins/artnet/ArtNetPort.cpp#L68-L72),
[choix du greffon](https://github.com/OpenLightingProject/ola/blob/0.10.9/plugins/artnet/ArtNetDevice.cpp#L82-L113),
[repli](https://github.com/OpenLightingProject/ola/blob/0.10.9/common/network/InterfacePicker.cpp#L47-L86)
et [socket Art-Net](https://github.com/OpenLightingProject/ola/blob/0.10.9/plugins/artnet/ArtNetNode.cpp#L1548-L1564).

1. Prévoir hors ligne le moteur Linux, Python 3.10 ou ultérieur, `olad`,
   le greffon Art-Net, `ola_dev_info`, `ola_patch` et `ola_recorder` avec
   leurs bibliothèques. Relever la version exacte. Préparer un dossier de
   configuration privé neuf, avec tous les autres greffons désactivés
   avant démarrage. Un dossier vide n’assure pas ce résultat. Pour Open
   Pixel Control, la version Debian testée lit `ola-openpixelcontrol.conf`.
   Vérifier dans le journal de démarrage que seul ArtNet est actif. Les
   affectations d’OLA peuvent persister. [Configuration OLA](https://www.openlighting.org/ola/advanced-topics/patch-persistency/)
2. Dans `ola-artnet.conf` de cet invité, préparer les valeurs suivantes.
   Le code 0.10.9 accepte zéro sortie Art-Net et conserve ses entrées.
   [Contrôle du nombre de sorties](https://github.com/OpenLightingProject/ola/blob/0.10.9/plugins/artnet/ArtNetPlugin.cpp#L161-L174).

   ```ini
   enabled = true
   ip = 127.0.0.1
   use_loopback = true
   net = 0
   subnet = 0
   output_ports = 0
   always_broadcast = false
   use_limited_broadcast = false
   ```

3. Lancer dans l’invité au premier plan, avec un compte ordinaire,
   `olad -l 4 -c DOSSIER --no-http --no-register-with-dns-sd`. Vérifier
   la seule interface attendue et les ports avec `ola_dev_info`.
   Lier uniquement l’entrée Art-Net identifiée à l’univers 16 avec
   `ola_patch -d ID -p PORT -i -u 16`. L’option `-i` est nécessaire.
   [Démon](https://docs.openlighting.org/ola/man/man1/olad.1.html),
   [inventaire](https://docs.openlighting.org/ola/man/man1/ola_dev_info.1.html)
   et [sens du patch](https://docs.openlighting.org/ola/man/man1/ola_patch.1.html).
4. `python3 -B tests/usb_ola.py --preparation` imprime uniquement les deux
   commandes de création du spectacle synthétique. Les soumettre à un moteur
   neuf dans le même invité. Jouer `GO 1` avant l’armement. Préparer une
   seule ligne **OUT ARTNET**, univers 1 à 1, locale `127.0.0.1/8` avec
   port source libre distinct, pair `127.0.0.1:6454`. Le récepteur examiné
   traite l’IP source sans exiger ici le même port source. [Réception](https://github.com/OpenLightingProject/ola/blob/0.10.9/plugins/artnet/ArtNetNode.cpp#L794-L806)
   et [port OLA](https://github.com/OpenLightingProject/ola/blob/0.10.9/plugins/artnet/ArtNetNode.h#L587-L589).
5. Enregistrer sur un fichier neuf avec `ola_recorder -l 4 -r capture.ola -u 16`.
   Après le message `Register completed`, confirmer l’armement de la
   ligne. Au banc, chaque cue dure 350 ms. Pour une reprise manuelle,
   attendre la première image, puis espacer `GO 2` et `GO 3` d’une
   seconde chacun. Le nombre de répétitions peut varier. Constater le noir,
   désarmer la ligne, arrêter l’enregistreur puis le démon du banc.
   [Enregistreur OLA](https://docs.openlighting.org/ola/man/man1/ola_recorder.1.html)
6. Contrôler sans réseau avec `python3 -B tests/usb_ola.py --ola16 < capture.ola`.
   Le lecteur accepte jusqu’à 2 048 images au format texte `OLA Show`,
   uniquement l’univers 16 et les trois états complets dans l’ordre, avec
   répétitions consécutives possibles. Il refuse les images étrangères ou
   tronquées. Cette lecture contrôle le contenu fourni. Elle n’authentifie
   ni sa provenance ni sa cadence. [Écriture OLA](https://github.com/OpenLightingProject/ola/blob/0.10.9/examples/ShowSaver.cpp#L53-L89)
   et [représentation des niveaux](https://github.com/OpenLightingProject/ola/blob/0.10.9/common/utils/DmxBuffer.cpp#L300-L314).

## Limites avant un branchement réel

- **Boucles et extinction.** Garder une seule source. Éviter toute sortie
  Art-Net ou sACN de retour sur cet univers. Les conversions d’autres
  logiciels échappent à Lanterne. Déclarer les renvois connus avec
  [FORWARD](routes.md). Pour demander un noir, le transmettre comme des
  niveaux ordinaires et le vérifier en aval avant la coupure. Le fil FTDI
  peut répéter le contenu de son tampon. Le silence réseau ou une fin de
  flux ne garantit aucune extinction. [Émission FTDI](https://github.com/OpenLightingProject/ola/blob/0.10.9/plugins/ftdidmx/FtdiDmxThread.cpp#L62-L124)
- **Linux et macOS.** Pour l’Open DMX USB, envisager séparément une sortie
  `ftdidmx` reliée à l’univers 16 avec une construction OLA incluant
  libftdi. Éviter les pilotes concurrents. Le greffon distinct `opendmx`
  dépend du module Linux `dmx_usb`. La détection FTDI dépend aussi des
  identifiants et du fabricant déclaré. Une puce FTDI seule ne prouve
  aucune compatibilité. Il reste à vérifier modèle, droits, conflits,
  cadence physique, débranchement et reprise. [Options du projet](https://www.openlighting.org/ola/getting-started/device-specific-configuration/)
  et [détection 0.10.9](https://github.com/OpenLightingProject/ola/blob/0.10.9/plugins/ftdidmx/FtdiWidget.cpp).
- **Windows.** La matrice OLA mentionne Art-Net et la sortie Open DMX USB
  sous Windows. Le guide de distribution oriente vers un invité et la
  documentation évoque un portage partiel. Ne pas promettre de chaîne
  Windows native sans identifier et éprouver une version précise.
  [Matrice](https://www.openlighting.org/ola/), [distribution](https://www.openlighting.org/ola/getting-started/downloads/)
  et [historique du portage](https://www.openlighting.org/openlightingproject/get-involved/gsoc/).
