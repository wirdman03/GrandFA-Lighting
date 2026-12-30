# Retrouver le spectacle après installation

Le témoin de mise à jour permet de vérifier le spectacle avec chaque installation, y compris après retrait du logiciel. Il reprend le [parcours de tournée](tournee.md). Il ne modifie ni les paquets ni les spectacles de l’opérateur.

## Préparer deux versions

Utiliser deux machines Debian 13 jetables, une par architecture. Préparer Python, Tk et un affichage privé, les [paquets Linux](paquet-linux.md), leurs relevés de contrôle et une copie des tests. Aucun matériel de spectacle n’est requis. Garder le répertoire personnel du compte de test entre les étapes. Utiliser uniquement des archives locales vérifiées. Le compte de test est sans privilèges.

Depuis le dépôt de la nouvelle version, poser `ancien` et `nouveau` sur les chemins absolus des deux paquets DEB. Vérifier le nom, l’architecture et le sens du changement avant d’installer quoi que ce soit.

~~~sh
set -eu
for paquet in "$ancien" "$nouveau"
do
    test "$(dpkg-deb -f "$paquet" Package)" = lanterne
    test "$(dpkg-deb -f "$paquet" Architecture)" = "$(dpkg --print-architecture)"
done
dpkg --compare-versions "$(dpkg-deb -f "$ancien" Version)" lt "$(dpkg-deb -f "$nouveau" Version)"
base=$(mktemp -d "$HOME/Parcours.XXXXXXXX")
spectacle="$base/Tournée de nuit"
temoin_lanterne() {
    python3 -I -B -S tests/upgrade_show.py --engine /usr/bin/lanterne "--$1" "$spectacle"
}
~~~

## Répéter dans les machines jetables

Le responsable de la machine effectue les installations et le retrait avec le gestionnaire de paquets de la machine jetable. Toutes les autres opérations ont lieu sous le compte de test, dans le même terminal.

1. Installer l’ancien paquet. Vérifier la version installée et les contrôles ci-dessous, puis lancer `temoin_lanterne prepare`. Le dossier du spectacle doit être absent. Le moteur produit le journal courant et sa sauvegarde, puis les ferme.
2. Installer la nouvelle version sans retrait préalable. Refaire les contrôles et lancer `temoin_lanterne resume`. Le banc compare les deux fichiers attendus octet par octet avant toute lecture par le moteur. Il charge la version courante, reprend sur la sauvegarde et recharge la version courante. Il vérifie aussi l’annulation et le rétablissement, les deux cues vidéo internes et les 512 canaux de chacun des univers 3 et 9.
3. Purger uniquement Lanterne dans la machine jetable. Vérifier l’absence des lanceurs, des modules et de la documentation installés. Lancer `temoin_lanterne preserved` sans le moteur. Les deux fichiers doivent être identiques à ceux de l’étape 1.
4. Réinstaller la nouvelle version, refaire les contrôles et lancer `temoin_lanterne resume`. Finir par `dpkg --audit`. Ne garder aucun résidu d’installation incomplète.

À chaque installation, `dpkg-query -W lanterne` doit donner la version attendue et `dpkg --verify lanterne` une sortie vide. Dans `/usr`, exécuter `sha256sum --check share/doc/lanterne/SHA256SUMS`. Contrôler les indications du fichier `build.json`, puis les commandes `lanterne-diagnostic --json` et `lanterne-diagnostic --repetition --json`. Le second diagnostic doit annoncer sept contrôles réussis. Voir la [documentation de dpkg](https://manpages.debian.org/trixie/dpkg/dpkg.1.en.html).

Pour vérifier seulement le témoin avec une construction locale, exécuter `python3 -I -B -S tests/upgrade_show.py`. Ce mode emploie un dossier temporaire, refuse une seconde création et rejette une autre révision, une troncature et une altération de chaque journal. Il n’éprouve aucune installation.
