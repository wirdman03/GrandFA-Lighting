# Bienvenue dans GrandFA

Au lancement, le pupitre illustré montre les vues Scène et Preset de GrandFA. Clique sur l’image ou appuie sur une touche pour passer directement à **Mes spectacles**. Sinon, la liste apparaît après un peu plus de deux secondes. Clique sur le logo pour revoir l’image.

## Rouvrir un spectacle

1. Dans **Mes spectacles**, cherche le nom du spectacle ou celui de son dossier.
2. Appuie sur **↓** pour passer de la recherche à la liste. Choisis la ligne avec **↑** ou **↓**, puis appuie sur **Entrée**. À la souris, double-clique sur la ligne ou sélectionne-la et clique sur **Ouvrir le spectacle**.
3. Si la sauvegarde a changé, GrandFA affiche les **Versions**. Vérifie la date et choisis celle que tu veux ouvrir. Si le disque manque, reconnecte-le et appuie sur **F5**.

**Un spectacle plus ancien manque dans la liste ?** Choisis **Bibliothèque…**, indique le dossier qui contient tes spectacles, puis clique sur **Ajouter aux récents**. La commande ajoute les sauvegardes manuelles affichées sans remplacer les raccourcis déjà mémorisés. Clique sur **Retour** pour les voir. Pour un seul spectacle, **Dossier…** suffit.

La liste reste sur cet ordinateur, dans ta session macOS, Windows ou Linux. Tu peux utiliser GrandFA sans t’inscrire ni te connecter. Si plusieurs personnes utilisent des sessions différentes sur le même ordinateur, chacune retrouve sa propre liste.

**Mémoriser** est coché par défaut au premier démarrage. Après une sauvegarde manuelle confirmée depuis ce pupitre, le spectacle remonte dans la liste. Si tu avais désactivé cette option, ton choix est conservé. La liste contient jusqu’à 50 raccourcis, dans la limite de 16 Kio. **Oublier** retire le raccourci choisi. Décocher **Mémoriser** vide la liste. Dans les deux cas, les fichiers restent dans leur dossier.

Le lancement depuis les sources se fait avec `python3 -B ui/console.py` depuis la racine du projet après compilation du moteur. Sous Windows, utilise `py -3 -B ui/console.py`. Si tu indiques un dossier dans la commande, le lanceur va directement au pupitre.

## Identifier la version ouverte

L’accueil affiche le numéro de version. Le menu du pupitre indique aussi les premiers caractères de la révision. Relève-les quand tu signales un problème.

## Retrouver un spectacle Lanterne

GrandFA est le nouveau nom du pupitre. Garde tes dossiers en place. Dans **Spectacles**, choisis le dossier du spectacle existant et vérifie la version voulue avant de la charger. Tes vues, ta bibliothèque personnelle et tes raccourcis conservent leurs emplacements. Les mentions techniques de Lanterne restent attendues dans les fichiers des spectacles, les commandes et les échanges entre logiciels.

## Découvrir le pupitre hors ligne

Depuis **Spectacles**, touche **Essais…**. Si un dossier est déjà sélectionné, retrouve le bouton dans **Nouveau**. Laisse les sorties USB et réseau désarmées.

### Ouvrir le plateau dans Preset

1. Choisis **8 PAR + 4 lyres**. Les cadres jaunes montrent l’ordre des huit PAR sélectionnés.
2. Clique sur **Choisir…** pour indiquer le dossier parent. Garde le nom proposé ou saisis un nouveau nom. **Créer l’essai** construit et vérifie un journal neuf. Un dossier existant reste intact.
3. Touche **Charger l’essai**. Le plateau démarre au noir, avec les huit PAR sélectionnés et le rouge prêt à l’emploi. Le pupitre rappelle **2 Preset** si ce bouton est resté disponible sur l’écran principal. Un changement de vue pendant le chargement garde la priorité.
4. Dans **Effets**, touche la case **1** pour le chenillard coupé ou **2** pour le fondu. Ouvre **3D** pour voir le résultat. De retour dans **2 Preset**, touche **Dimmer 1 → case 1 Noir** pour éteindre les huit PAR sélectionnés. Le [guide des effets](effets-reference.md) détaille les cinq cases.
5. Ajoute et dispose tes [fenêtres](presets-surface.md#déplacer-les-fenêtres-directement). **Store View** mémorise leur disposition sur ce poste. Utilise **Quick Save** pour les changements du spectacle lui-même.

Le rappel de Preset accompagne uniquement le bouton **Charger l’essai** du nouveau plateau. Un autre chargement, y compris une reprise depuis le dernier spectacle, conserve le comportement habituel.

### Autres essais

 Pour retrouver le PAR à 1.010, choisis [Flat 18×18 W ou PAR 18×12 W](shehds-essais.md). Pour jouer plusieurs séquences, choisis **Prisme**. GrandFA
prépare un dossier distinct avec quatre projecteurs virtuels, sans ouvrir de
sortie. Les quatre pastilles montrent les couleurs et adresses de la première
séquence du modèle. L’aperçu ne lance aucune lecture. Le [guide Prisme](prisme-accueil.md) explique comment lancer les trois
séquences, voir leur fusion et rouvrir le spectacle.

## Créer un spectacle

1. Ouvre **Nouveau**, puis choisis le dossier parent avec **Dossier…**.
2. Le champ propose un nom daté en UTC. Remplace-le si tu veux et vérifie le chemin affiché. Les espaces intérieurs et les accents sont acceptés. Utilise un nom unique, sans séparateur, caractère de contrôle, espace aux extrémités ou point final. Les noms réservés sur Windows sont refusés. La limite est de 255 octets en UTF-8, parfois moins selon le volume.
3. Confirme avec **Créer le spectacle** en bas à droite. Si le nom est déjà pris, rien n’est remplacé. Les quatre indications à droite rappellent qu’un nouveau dossier part vide et hors ligne. Aucun réglage de sortie du spectacle précédent n’est repris.

Dans le pupitre, suis le [premier exercice](interface.md), puis utilise **Sauvegarder** pour créer le journal du spectacle. La sauvegarde automatique s’active séparément dans le menu **Sauvegardes**. Si le moteur ne démarre pas après la création, le dossier reste en place.

## Retrouver une conduite

**Dossier…** présente les versions du spectacle choisi. **Bibliothèque…** parcourt un dossier parent. Au démarrage, GrandFA lit la liste locale. Il vérifie le dossier quand tu choisis un spectacle.

- Utilise la recherche et les en-têtes de colonne pour trier les résultats. **Effacer** vide la recherche. **Retour** remonte d’un niveau. **F5** relit la liste.
- Le catalogue examine les enfants directs du dossier choisi, dans une limite de 2 048 objets examinés et 512 spectacles affichés. En cas de liste partielle ou d’erreur de lecture, utilise **Dossier…** pour examiner un emplacement précis. Le filtre s’applique aux résultats déjà recueillis.
- **Versions** affiche le détail de la ligne sélectionnée. Les cases **Manuelle**, **Automatique**, **Secours** et **Versions précédentes** filtrent la liste. **Tout afficher** rétablit les quatre catégories.

### Reprendre le pupitre

**Ouvrir le spectacle** demande le chargement de la sauvegarde choisie. Si le moteur du même dossier est encore actif après un détachement, GrandFA reprend la session en cours et préserve la mémoire, qui peut être plus récente que le disque. Vérifie l’état du pupitre et le témoin DMX. Une deuxième interface simultanée est refusée. **Ouvrir le pupitre** est réservé ici à un dossier sans sauvegarde.

### Charger un fichier

Depuis la bibliothèque, **Ouvrir le spectacle** propose la sauvegarde manuelle. Si seules d’autres versions sont disponibles, clique sur **Choisir la version** puis sur la ligne voulue et **Ouvrir le spectacle**. Si un filtre masque ta sélection, choisis une ligne visible.

Le pupitre vérifie l’identité du dossier et du fichier, puis demande au moteur de contrôler le journal et sa révision. Le chargement n’est autorisé au démarrage que sur un moteur neuf, vide, identifié et sans sauvegarde automatique active. Un moteur rejoint conserve son état. Un fichier remplacé impose une nouvelle lecture. En cas de refus ou de réponse incertaine, consulte le journal du pupitre et **Sauvegardes → Comparer les sauvegardes** avant de poursuivre. Aucune tentative d’application n’est répétée automatiquement.

## Conserver une sélection après actualisation

**F5** garde la sauvegarde sélectionnée si le dossier, le fichier et ses métadonnées sont toujours les mêmes. Si le fichier est masqué par le filtre, remplacé ou supprimé, choisis à nouveau une ligne. La sélection ne revient pas automatiquement au journal manuel. Une ligne **À relire** signale que le fichier a changé pendant la lecture du tableau. Relance la lecture avant de choisir.

Après une réponse lente du disque, le pupitre contrôle encore la liaison et la validité de la demande avant de charger. En cas de coupure après envoi, vérifie la mémoire avant toute nouvelle ouverture. Le scénario de démarrage compare les deux niveaux sur les 512 canaux d’un gradateur de test. Il couvre aussi le changement de dossier pendant une pression sur le bouton d’ouverture.

## Lire le tableau des sauvegardes

Avant de demander un chargement, tu peux vérifier la date locale de modification, la taille et les avertissements. La consultation des dossiers lit les métadonnées des six noms ci-dessous. La présence d’une ligne ne garantit ni l’intégrité des commandes ni l’état du moteur. Le choix d’une ligne ne charge aucun fichier.

| Journal | Fichier courant | Copie précédente |
| --- | --- | --- |
| Spectacle | `show.journal` | `show.journal.bak` |
| Automatique | `autosave.journal` | `autosave.journal.bak` |
| Secours | `standby.journal` | `standby.journal.bak` |

Pour examiner la version manuelle précédente, utilise **Sauvegardes → Charger la version précédente…**. Les commandes **Reprendre la sauvegarde automatique…** et **Charger la copie de secours vérifiée…** ouvrent leurs fichiers courants respectifs. Les points de retour nommés se consultent dans **Sauvegardes → Historique et points de retour…**.

Un emplacement peut abriter un moteur détaché ou des points de retour même si les six fichiers sont absents. Un lien, un fichier vide, un fichier de plus de 128 Mio ou un accès impossible est signalé. En cas de doute, consulte les guides [Sauvegardes et reprise](stockage.md), [Historique](historique-ui.md) et [Reconnexion](reconnexion.md). Les journaux de spectacle sont des fichiers en clair.

## Faire une copie avant de travailler

**Dupliquer…** permet de [vérifier et copier un des six journaux](copie-spectacle.md) dans un dossier neuf. Les réglages locaux se choisissent séparément. Si tu as sélectionné une ligne disponible et que ses informations affichées sont inchangées, l’assistant la présélectionne. Il faut encore utiliser **Vérifier la sauvegarde**, puis confirmer la création de la copie. La copie n’ouvre aucun pupitre.

## Se déplacer au clavier

- Utilise **Tab** et **Maj + Tab** pour changer de commande, puis **Entrée** ou **Espace** pour activer un bouton.
- Sur un bouton de rubrique, **Haut** et **Bas** changent de rubrique. Dans le tableau, ils changent de ligne. **Début** et **Fin** sélectionnent la première ou la dernière ligne.
- **Ctrl + O** ouvre **Spectacles**, **Ctrl + N** ouvre **Nouveau**, **Ctrl + F** rejoint la recherche des guides. Sur Mac, utilise **Commande** à la place de **Ctrl**. Ces raccourcis ne créent aucun dossier.
- **F1** rejoint les guides. **Échap** revient de Prisme ou des guides à la rubrique précédente.

## Autres accès

- **Poste invité** présente les éléments nécessaires pour rejoindre une équipe. **Ouvrir le poste invité** ouvre sa fenêtre sans contacter de maître. La connexion demande ses propres paramètres et une confirmation. Voir le [guide invité](team-guest.md).
- **Diagnostic** explique les contrôles proposés. **Lancer le diagnostic** confie au lanceur la vérification de Python, de Tk et du moteur sur un spectacle fictif. Le résultat ne qualifie pas les sorties physiques. En refermant le diagnostic tu reviens à l’accueil. Voir [Vérifier un poste](verification-poste.md).
- **Diagnostic → Tester la conduite** lance une [répétition sans matériel](repetition-locale.md) sur trois séquences. Le rapport vérifie les niveaux, les deux sauvegardes, le détachement et la réouverture.
- **Diagnostic → Synchro lumière et vidéo** compare les départs OSC et DMX en boucle locale. Les écarts sont consultables dans le [graphique avec export CSV](banc-av.md).
- **F1 Aide** place le curseur sur **Filtrer les guides**. Saisis un sujet, une touche ou un modèle de boîtier. Par exemple, `ENTTEC 70303` retrouve [Open DMX USB](usb-direct.md), `70304` retrouve [DMX USB Pro](usb-dmx.md) et `F5 Temp` retrouve [Temp sur les exécuteurs](temp-pupitre.md). Les accents et l’ordre des mots n’ont pas d’importance. Le filtre consulte les titres, noms des notices et mots-clés connus sur le poste.
- Utilise **↑** et **↓** ou **Précédent** et **Suivant** pour changer de guide. **Tout voir** rétablit la liste en conservant la notice ouverte. Appuie sur **Entrée** depuis le filtre ou sur **Ctrl + F** (**Commande + F** sur Mac) pour rejoindre **Dans ce guide**. Une nouvelle pression sur Entrée cherche l’occurrence suivante dans le texte. Les liens restent inactifs. **Retour** ou Échap retrouve la rubrique précédente.
- La croix du bandeau ou **Échap** hors des guides ferme l’accueil. Les raccourcis mémorisés restent disponibles au lancement suivant.

## Consulter un guide pendant la conduite

Sur le pupitre, ouvre **? → Guides** dans la barre de gauche ou le bouton **Guides** de la vue **Help**. Si la vue est très étroite, touche son titre pour agrandir l’aide. Le menu **Aide** de la fenêtre donne aussi accès aux guides locaux et à trois sujets fréquents, les sorties USB DMX, les priorités HTP/LTP et MadMapper.

La fenêtre reste indépendante. On peut changer de cue avec le pupitre sans fermer la documentation. Une seconde ouverture de **Guides** rappelle la même fenêtre et conserve le filtre et la position de lecture. Une entrée par sujet remplace le filtre. Dans la fenêtre des guides, **F1** sélectionne le filtre et **Ctrl F** ou **⌘ F** lance la recherche dans le texte. **Retour** et **Échap** ferment cette fenêtre. Dans la surface de conduite, **F1** garde sa fonction **At Filter**.

La lecture utilise les fichiers locaux livrés avec le pupitre. Les liens du texte sont inactifs. Le contrôle en conduite vérifie le passage d’une cue à la suivante, le maintien de la recherche, le verrouillage, l’utilisation du dossier de distribution et la fermeture sans conserver d’ancienne fenêtre.

## Repères d’interface

La documentation publique grandMA3 2.5 rassemble les opérations sur les spectacles dans un panneau de sauvegarde et distingue la création d’un nouveau spectacle. [Show File Handling](https://help.malighting.com/grandMA3/2.5/HTML/show_file_management.html), [New Show File](https://help.malighting.com/grandMA3/2.5/HTML/sfh_new.html).

Les repères de la [fenêtre de chargement](https://help.malighting.com/grandMA3/2.5/HTML/sfh_load.html) ont guidé la disposition de la liste, des commandes et des filtres. GrandFA utilise ses propres pictogrammes et son format de journal. La lecture des fichiers de spectacle MA reste hors de ce parcours.

## Vérification interne

Le banc de l’accueil exerce les quatre résultats du sélecteur, les noms accentués, les dossiers déplacés, les collisions, les journaux fictifs, les guides incomplets et les fermetures successives. Les fenêtres Tk restent masquées. Les sélecteurs de dossiers sont simulés et les appels réseau et lancements de processus sont bloqués pendant l’essai.

Le catalogue, les reçus de reprise et les gestes dans Backup ont chacun leur banc. Le dernier contrôle aussi les 512 octets du premier univers après un chargement explicite et un GO sur moteur privé.

```sh
mkdir -p .tmp
cargo build --release --locked
for t in startup show_catalog show_launch backup_view prisme_accueil; do
    TMPDIR="$PWD/.tmp" python3 -B "tests/$t.py" || exit 1
done
```
