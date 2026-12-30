# Open DMX USB · observer la sortie FTDI d’OLA

**Une coupure du flux Art-Net peut laisser les derniers niveaux actifs.**
Au banc, le [greffon FTDI d’OLA](https://docs.openlighting.org/ola/conf/ola-ftdidmx.conf.html)
continue à remettre la dernière image à son port pendant la demi-seconde
où Lanterne a cessé d'émettre. Si tu veux le noir, prépare-le dans le
spectacle et vérifie qu'il est parvenu à la sortie avant de couper la ligne.
Les lois d'extinction dépendent du projecteur et de son mode. Un canal à zéro
ne signifie pas toujours une extinction.

La [passerelle locale](passerelle-ola.md) est facultative. Ici, un seul ordinateur
exécute Lanterne et OLA avec les deux greffons Art-Net et FTDI. Lanterne
utilise sa sortie Art-Net. Aucun nœud, port série, adaptateur ni service
sur la machine hôte. La preuve concerne le logiciel de sortie OLA 0.10.9
sur Linux ARM64. Le [DMX USB Pro](usb-dmx.md) a son propre protocole.
La référence et le pilote d'un appareil réel restent à qualifier.

## Adressage et observations

La démonstration comprend 256 gradateurs DIM16 sur l'univers 1. La cue 1
met le premier gradateur à 255, le dernier à 65 280, par pas de 255.
La cue 2 inverse la rampe. La cue 3 ramène les 512 canaux à zéro.
La sortie Lanterne part de `127.0.0.1:16454` vers `127.0.0.1:6454`,
adresse ArtDmx 0. Dans l'invité, l'entrée Art-Net 0 et la sortie FTDI 1
partagent l'univers OLA 16. Ces numéros de ports sont ceux de cet inventaire.

1. L'enregistreur OLA reçoit chaque image publiée, avec le numéro d'univers,
   les niveaux et le délai jusqu'à l'image suivante. Le témoin compare le
   décompte à celui de Lanterne à chaque arrêt.
2. Un second lecteur, sous un autre utilisateur dans l'invité, observe les
   requêtes USB et chaque transfert. Le [pilote OLA](https://github.com/OpenLightingProject/ola/blob/0.10.9/plugins/ftdidmx/FtdiWidget.cpp#L354-L395)
   ouvre la sortie. Le témoin retrouve le réglage de
   [250 000 bit/s](https://github.com/OpenLightingProject/ola/blob/0.10.9/plugins/ftdidmx/FtdiWidget.h#L201),
   le diviseur 12, les huit bits, les deux bits d'arrêt, la parité désactivée,
   la purge et les changements du signal BREAK. Le lecteur contrôle les mots
   de [configuration de ligne](https://www.intra2net.com/en/developer/libftdi/documentation/ftdi_8c_source.html#l01513)
   avant de comparer le code de départ nul et chacun des 512 octets.
3. Le profil `hold` coupe la ligne après la cue 2. Il rappelle le noir hors
   ligne, puis vérifie les deux valeurs extrêmes dans `TRACE`. La sortie
   virtuelle doit continuer à donner la rampe inverse. Le profil `black`
   envoie le noir avant de couper. Il rappelle la rampe hors ligne.
   La sortie virtuelle doit continuer à donner le noir. Dans les deux cas,
   une commande périmée échoue. Seul un nouvel armement volontaire doit
   faire passer au port la cue rappelée hors ligne.

Le témoin admet le code de départ seul pendant l'initialisation. Dès la
première image complète, tout transfert court ou long échoue. Les seuils du
test exigent au moins quatre observations par étape, chaque changement
dans les 200 ms suivant l'acquittement, au moins huit groupes USB complets
sur 350 ms ou plus à l'intérieur de la coupure, puis trois après l'arrêt
final. Ces marges servent à distinguer un état stable d'un dernier groupe
en vol. La [répétition par le pilote](https://github.com/OpenLightingProject/ola/blob/0.10.9/plugins/ftdidmx/FtdiDmxThread.cpp#L75-L147)
ne suit pas le compteur de publication. Les mesures de temps concernent des
lectures logicielles. Elles ne mesurent ni les fronts du BREAK, ni la durée
du marquage sur RS-485, ni un débit électrique, ni la lumière émise.

## Refaire le banc

Les huit contrôles hors ligne se lancent
avec `python3 -B tests/ola_ftdi_checks.py`. Ils éprouvent entre autres chaque
octet d'une image, la suppression successive de chaque événement et les
deux ordres de rappel. Ils ne lancent aucun invité.

Pour la recette complète, utiliser le [noyau et le format d'invité du banc MIDI](midi-retrait-alsa.md#reproduire-hors-ligne)
et les paquets du banc OLA. L'assembleur
contrôle les empreintes avant inclusion. Il ne charge rien sur l'hôte.
Le contrôleur Linux
[dummy_hcd](https://github.com/torvalds/linux/blob/v6.12/drivers/usb/gadget/udc/Kconfig)
relie les deux côtés du bus à l'intérieur de l'invité. Le modèle
`Lanterne Virtual DMX` est une fonction de test
[FunctionFS](https://docs.kernel.org/usb/functionfs.html)
déclarée par [configfs](https://docs.kernel.org/usb/gadget_configfs.html).
L'initialisation refuse un contrôleur préexistant, un réseau extérieur,
une autre machine ou un autre bus. Le système invité est jetable et
dépourvu de disque, de partage hôte et de tout raccordement USB.
Ne jamais exécuter `init.sh` ou `guest.py` sur l'hôte.

Dans une copie de travail, renseigner les chemins du paquet du noyau, des
archives Debian et du moteur ARM64 ainsi que son empreinte de construction.
Choisir un dossier d'essai neuf. Répéter `--debs` si les paquets occupent
plusieurs dossiers.

```sh
B=tests/ola_ftdi
python3 -B "$B/image.py" extract "$DEB_NOYAU" "$ESSAIS/kernel"
for profil in hold black
do
    python3 -B "$B/image.py" image "$profil" "$MOTEUR" "$SHA" "$ESSAIS/$profil.gz" --kernel "$ESSAIS/kernel" --debs "$PAQUETS"
done
```

Démarrer chaque image séparément avec le noyau extrait, deux processeurs
virtuels, 1 536 Mio et `console=hvc0 loglevel=4 panic=1 quiet rdinit=/init`.
Conserver la console complète dans les fichiers indiqués ci-dessous, avec
les mentions `Guest started` et `Guest stopped` du lanceur. Attendre l'arrêt
de chaque invité. L'audit exige les scripts exacts de la construction.

```sh
python3 -B "$B/audit.py" hold "$SHA" "$ESSAIS/hold.log"
python3 -B "$B/audit.py" black "$SHA" "$ESSAIS/black.log"
python3 -B "$B/refusals.py" "$SHA" "$ESSAIS/hold.log" "$ESSAIS/black.log"
```
