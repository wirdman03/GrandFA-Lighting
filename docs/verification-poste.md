# Vérifier un poste Lanterne

Le [diagnostic](../tools/check_desktop.py) vérifie le pupitre Python et le moteur déjà compilé. Lancer la commande depuis une copie de travail accessible en écriture, dans une session graphique. Un moteur de confiance doit être présent dans `target/release`. Pour une compilation croisée, transporter le binaire sur le système visé avant cette vérification.

| Système | Commande | Binaire recherché |
| --- | --- | --- |
| macOS et Linux | `python3 -B tools/check_desktop.py` | `target/release/lanterne` |
| Windows | `py -3 -B tools/check_desktop.py` | `target/release/lanterne.exe` |

Si le lanceur `py` est absent, utiliser le Python 3 choisi pour ouvrir le pupitre. L’option `--engine` donne le chemin du moteur à **exécuter**. N’indiquer qu’une compilation connue de Lanterne. Le contrôle du format natif ne certifie ni l’origine du fichier ni ses options de compilation.

- **Code 0** indique que le poste peut commencer les essais locaux. Les lignes **ATTENTION** signalent les limites du poste.
- **Code 1** signale au moins un contrôle **BLOQUANT**. Vérifier le point indiqué puis relancer.
- **Code 2** signale une erreur d’arguments.
- **`--json`** fournit le booléen `pret` et une liste `controles`. Chaque entrée contient `controle`, `etat` et `detail`. Les états possibles sont `ok`, `attention` et `bloquant`.

## En cas d’échec du pupitre

Le test du pupitre s’exécute dans un processus isolé. Un dépassement de 12 secondes indique qu’aucun résultat complet n’a été obtenu dans ce délai. Quand la dernière étape a pu être identifiée, le diagnostic indique où en était le contrôle. Il distingue l’ouverture de Tk, la vérification des sources, le chargement des modules, la construction du pupitre, la saisie et la fermeture. Le signal indique le début de l’étape. Il ne permet pas d’attribuer la cause d’une lenteur. Le texte brut, les chemins et les messages internes restent hors du compte rendu. Si le processus a quitté en erreur, le diagnostic donne son code de sortie. Si le processus n’a pas pu être lancé, vérifie les droits d’exécution. Le diagnostic du moteur se poursuit séparément. Les messages du processus et les chemins ne sont pas repris dans le bilan.

## Ce que fait le diagnostic

1. Il vérifie Python 3.10 ou supérieur et les prérequis de la liaison locale. Sur Unix, la vérification porte sur les primitives de socket, les verrous et le dossier de session prévu. Elle n’ouvre aucune session de conduite.
2. Un interpréteur Python isolé charge les modules du pupitre, crée la fenêtre principale masquée, contrôle Tk 8.6 ou supérieur et la saisie accentuée. Un avertissement indique si la taille minimale de la fenêtre dépasse celle du bureau logique.
3. Le moteur démarre par ses tubes d’entrée et de sortie dans un sous-dossier neuf de `.tmp`. Il reçoit une programmation fictive avec un gradateur 16 bits, sauvegarde deux versions, vide le programmeur puis recharge le journal. Le contrôle vérifie la copie de secours, le retour UTF-8, la consultation numérotée d’un motif et les 512 octets du témoin DMX. Le niveau 258 doit produire les octets 01 et 02 puis 510 zéros. Le témoin doit ensuite montrer le noir après CLEAR, puis le niveau 258 après LOAD, à des instants croissants. Les deux journaux sont comparés aux octets attendus, y compris le contrôle CRC32.
4. Le script envoie QUIT, attend la fin du processus et retire uniquement son dossier d’essai. En cas d’absence de réponse à QUIT, il demande l’arrêt forcé de son propre moteur d’essai et signale l’échec.

Le contrôle des réponses refuse un compte rendu vide ou incomplet, les lectures hors délai, la présence d’un module du pupitre absent de l’inventaire et un cache chargé qui diffère de sa source. Il compare les réponses aux commandes envoyées et confirme la fin normale du moteur. Si le dossier de cache était absent au départ de la vérification isolée et apparaît pendant le chargement, le diagnostic demande de refaire le contrôle. Un cache redirigé par Python garde ses contrôles individuels. Un rapport vert concerne l’installation examinée.

Le moteur utilise son témoin UDP interne sur la boucle locale. Le contrôle laisse le matériel, MadMapper et les spectacles existants hors de l’essai. Il n’installe ni ne configure aucun composant. Il ne valide pas l’affichage réel, la latence physique ou la reprise après une coupure de liaison.

L’[essai de conduite](repetition-locale.md) complète le diagnostic par un détachement, le retour au même moteur et la vérification des priorités sur trois séquences.

## Points de portabilité à traiter

| Priorité | Constat | Vérification et suite |
| --- | --- | --- |
| Démarrage | [Le lanceur du pupitre](../ui/console.py) sélectionne le nom du binaire selon le système. [Cargo](../Cargo.toml) vise Rust 1.85 sans dépendance de paquet externe. Python, Tk, les bibliothèques natives et un affichage disponible restent nécessaires. `Suivre Lanterne.command` ouvre uniquement le suivi de progression. | Les [paquets de bureau](paquets-bureau.md) et [paquets Linux](paquet-linux.md) fournissent leurs lanceurs. Vérifier le démarrage depuis un chemin comportant espaces et accents. Contrôler les dépendances du binaire produit, notamment les éventuelles bibliothèques du compilateur Windows. |
| Continuité sous Windows | Le [canal nommé local](reconnexion-windows.md) utilise une identité de dossier calculée à chaque extrémité et un verrou de spectacle. | Vérifier la DACL, le second opérateur, la reprise après incident, le relâchement en cas d’écriture bloquée et les huit scénarios natifs de `tests/local_windows.py`. |
| Continuité sous Linux | Le démarrage suit le même chemin Unix que macOS. La session exige AF_UNIX, flock et un dossier privé sous `/tmp`. Les droits et les fonctions de verrouillage du volume de spectacle comptent pour la sauvegarde. | Dans une session graphique Linux, exécuter local.py, reconnect.py et workspaces.py. Comparer système de fichiers local et volume de travail cible. |
| Banc commun | lab.sh exige un shell POSIX. Les scénarios local et reconnect importent le superviseur directement. show.py impose une session partagée puis le détachement. Plusieurs scripts codent le nom Unix du binaire et utilisent l’encodage implicite du terminal, notamment recovery_mapper.py. | Prévoir un lanceur Python, un chemin de binaire partagé et des tubes UTF-8 explicites. Séparer les essais communs des scénarios Unix. usb_port.py sait déjà signaler une plateforme non couverte. La mesure mémoire de l’endurance dépend de la commande ps. |
| Affichage et matériel | Le [placement](../ui/workspaces.py) utilise les écrans physiques de CoreGraphics sur Mac et le bureau logique Tk ailleurs. Les pilotes série couvrent aussi [Windows](usb-windows.md). | Qualifier séparément les mises à l’échelle, le tactile et le retrait d’un écran. Garder les essais de ports réels dans une campagne distincte. |

## Reproduire le contrôle

Après compilation optimisée sur le poste cible, lancer `python3 -B tests/check_desktop.py` ou `py -3 -B tests/check_desktop.py`. Ce banc vérifie les sorties positives et négatives du diagnostic, des flux CRLF et UTF-8, les délais, les cas de moteur absent et de support indisponible, ainsi que la préservation d’un fichier témoin. L’analyse de syntaxe Python 3.10 et les en-têtes de fichiers simulés complètent le contrôle. Seule une exécution sur chaque système peut qualifier ces plateformes.
