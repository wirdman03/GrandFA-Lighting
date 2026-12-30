# Reprise sélective des pixels sACN produits par OLA

Ce banc facultatif complète le [scénario Art-Net](ola-pixels.md). Deux clients persistants transmettent des niveaux synthétiques à OLA 0.10.9. Seul son greffon E1.31 émet les données. Lanterne reçoit les paquets, arbitre avec la cue 2 et rend U1 en ArtDmx. Un témoin distinct vérifie la séquence de sortie, les deux pixels 16 bits et les 500 canaux inutilisés à chaque trame.

Tout le trajet reste dans un invité Linux ARM64 jetable. [OLA adresse chaque univers à son groupe](https://github.com/OpenLightingProject/ola/blob/0.10.9/libs/acn/E131Sender.cpp#L60-L73). Deux prises rejoignent `239.255.0.11` et `239.255.0.12` sur le port 5568 de l’interface factice `dummy0`, seule avec `lo`. Aucune carte réseau externe. Le relais reçoit les datagrammes de `192.0.2.1:5568` et transmet leur contenu intact par la boucle locale vers une [entrée unicast](net-dmx.md) par univers. L’adresse de synchronisation reste à zéro [dans cet encodeur](https://github.com/OpenLightingProject/ola/blob/0.10.9/libs/acn/E131PDU.cpp#L120-L132). Le banc ne qualifie ni les groupes de synchronisation, ni une réception multicast directe par Lanterne, ni MadMapper, ni une installation physique.

## Résultats exigés

- **Arrêt et reprise** avec `restart`. Après les compteurs 0 et 1, le [retrait du port U11](https://github.com/OpenLightingProject/ola/blob/0.10.9/plugins/e131/E131Port.cpp#L75-L83) déclenche [trois fins de flux](https://github.com/OpenLightingProject/ola/blob/0.10.9/libs/acn/E131Node.cpp#L217-L224), numéros 2, 3 et 4, sans niveau. Le relais laisse passer la première puis attend au moins 55 ms avant de lire les deux suivantes. Le témoin doit déjà voir le retour sur les trois composantes. Le poids du fondu de 280 ms doit rester calculé depuis la première fin. OLA [réinitialise son compteur](https://github.com/OpenLightingProject/ola/blob/0.10.9/libs/acn/E131Node.cpp#L361-L376) au rétablissement du port. Dans cet essai rapide, les paquets 0 à 4 sont périmés. Les paquets 5 à 8 franchissent le transport mais ne reprennent pas la route terminée. Après réarmement, le paquet 9 la récupère.
- **Composante incomplète** avec `short`. OLA envoie neuf paquets valides de 510 canaux sur U11. Le bleu utilise 510 et 511. Son dernier mot complet reste en maintien pendant 320 ms puis revient en 280 ms à la cue 2. Son octet fort isolé ne renouvelle ni sa valeur ni son âge. Le rouge et le vert continuent. Seul le bleu demande un réarmement. Le paquet complet 11 arrive avant, le 12 après.
- **Dans les deux cas**, U12 conserve ses treize valeurs successives. Les renvois en boucle et les confirmations périmées ou répétées doivent échouer. Après [PIXELRESET](entrees-pixels.md), le relais injecte séparément un doublon exact, un paquet amputé d’un octet sans corriger ses longueurs et un CID différent. Ces trois sondes, distinctes des émissions OLA, doivent laisser la séquence aux commandes. Un seul nouveau paquet valide rétablit le bleu `0A 0D`. Les deux lignes partageant leur prise, chacune peut compter la même longueur invalide et le même CID étranger. Aucun écho au relais n’est admis jusqu’à la fin des 90 ms d’observation après arrêt.

## Rejouer hors ligne

Utiliser les [prérequis et le noyau du banc USB](ola-usb.md#rejouer-hors-ligne), Python 3.10 ou supérieur, les 37 archives locales vérifiées et un moteur GNU Linux ARM64 avec son SHA-256. Ajouter à l’assemblage le fichier décompressé `dummy.ko` du même noyau Debian `linux-image-6.12.117+deb13-cloud-arm64`. Son chemin dans le paquet est `usr/lib/modules/6.12.117+deb13-cloud-arm64/kernel/drivers/net/dummy.ko.xz`. L’assembleur exige le SHA-256 `1ba9e0910995f2462be8fe3b28e061b528686847251014606e2d7d22193659fb` après décompression. Le module reste réservé à l’invité.

Depuis la racine, choisir successivement `restart` et `short`, avec un dossier d’essai neuf.

```sh
CAS=restart
python3 -B tests/ola_sacn/build.py "$CAS" "$MOTEUR" "$SHA" "$ESSAIS/$CAS.cpio.gz" --debs "$PAQUETS" --module "$MODULE"
```

Démarrer chaque image seule, deux processeurs virtuels et 1 536 Mio de RAM, sans disque, partage, carte réseau ni USB. Enregistrer toute la console virtio dans `$ESSAIS/$CAS.log` et attendre l’arrêt normal. Seul l’invité exécute `init.sh`, `guest.py` et `pixels.py`. Il exige la seule interface `lo` au démarrage, ajoute `dummy0` en `192.0.2.1/32` sans route IPv4, puis exécute OLA et Lanterne sous UID et GID 1000.

```sh
python3 -B tests/ola_sacn/audit.py "$CAS" "$SHA" "$ESSAIS/$CAS.log" --extract "$ESSAIS/$CAS-traces"
python3 -B tests/ola_sacn/refusals.py "$SHA" "$ESSAIS/restart.log" "$ESSAIS/short.log"
```

La dernière commande exige les deux captures et vérifie le rejet de copies altérées en mémoire. Le lecteur compare les empreintes et reconstitue les datagrammes indépendamment du producteur. L’extraction facultative fournit `input.log` pour les paquets sACN, `events.log` pour la chronologie des commandes et des trois sondes, `output.log` pour les trames ArtDmx, ainsi que les traces d’OLA et des abonnements. Les temps du témoin sont monotones en nanosecondes. Les horloges du moteur sont en millisecondes. Le nombre de répétitions varie avec la cadence de rendu. Le lecteur exige au moins huit paliers intermédiaires distincts et vérifie les 512 canaux de chaque répétition.
