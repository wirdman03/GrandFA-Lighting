# Dupliquer un spectacle sans lancer la conduite

Dans **Backup → Shows**, **Dupliquer…** copie une **sauvegarde sur disque** dans un dossier neuf. Sauvegarde d’abord les dernières modifications que tu veux emporter. La sélection, son ordre, les valeurs du programmeur, les faders et les maîtres enregistrés font partie du spectacle. Aucun départ réseau, MIDI ou vidéo n’est déclenché par la duplication.

## Passer d’un ordinateur à l’autre sur une clé USB

1. **Sur le poste de départ**, utilise **Sauvegarder**. Depuis l’accueil, choisis le dossier du spectacle, puis **Dupliquer…**. Vérifie **Spectacle** et choisis la clé dans **Parent…**. Donne un nom neuf à la copie et coche les réglages à emporter. Attends le message de confirmation, ferme l’assistant puis éjecte proprement la clé.
2. **Sur le second poste**, utilise une version de Lanterne qui lit les mêmes commandes. Dans **Backup → Shows → Dossier…**, ouvre le dossier créé sur la clé. Avec **Dupliquer…**, vérifie son journal, choisis un parent sur le disque local et **coche à nouveau** les réglages voulus. Crée la copie locale. L’empreinte affichée concerne le journal seul.
3. **Avant de retirer la clé**, touche **Sélectionner la copie** et vérifie le chemin local. Charge cette copie avec **Load**. Vérifie le patch, les modes, l’ordre de sélection, les presets et les maîtres. Sur un moteur neuf, les séquences restent arrêtées et les sorties physiques restent à armer. **Les valeurs du programmeur peuvent déjà produire des niveaux dans le témoin DMX.** Contrôle-les avant tout armement.

Les données du patch incluent les adresses, les canaux et les identités de bibliothèque enregistrées. Pour retrouver tes propres types dans la bibliothèque de création ou de remplacement, prévois un transfert séparé de cette bibliothèque. Les médias externes et les catalogues de ressources restent aussi à part.

## Avant une répétition ou une réparation

1. Choisis **Backup → Shows → Dossier…** puis le dossier du spectacle. **Dupliquer…** apparaît si le tableau contient au moins un fichier de taille compatible.
2. Choisis le journal de spectacle, la sauvegarde automatique ou le secours, en version courante ou précédente. L’assistant peut reprendre ta sélection du tableau si elle est toujours disponible. Les dates et les tailles servent uniquement au repérage.
3. Clique sur **Vérifier la sauvegarde**. Le moteur lit le fichier, vérifie son format et reconstruit le spectacle hors ligne. Le résultat indique le vrai nom de fichier, la version, le nombre d’éditions du journal et le début de l’empreinte SHA-256. Un fichier refusé reste intact. Essaie une autre ligne si besoin.
4. Choisis **Parent…** pour changer le dossier de destination. Par défaut, la copie sera voisine du spectacle actuel. Saisis un nom libre, sans séparateur. Le dossier ne peut pas se trouver dans le spectacle d’origine.
5. Choisis séparément les [réglages locaux](reglages-copie.md). Tous sont exclus au départ. Leurs versions actuelles peuvent correspondre à un patch plus récent que la sauvegarde choisie. Contrôle les affectations et les positions avant usage.
6. Clique sur **Créer la copie…**. Relis les deux chemins, l’empreinte complète et les éléments choisis. Confirme uniquement pour un emplacement local privé. Le spectacle peut contenir des noms et des adresses de commande. Cette opération n’anonymise et ne chiffre aucun contenu.
7. **Sélectionner la copie** revient à l’accueil en affichant ce nouveau dossier. **Fermer** conserve la sélection de départ. Les deux choix laissent les fichiers en place. Pour ouvrir le spectacle depuis ce dossier, choisis **Load**.

Le résultat contient un seul journal `show.journal` en version 2, même si la source était en version 1 ou portait le suffixe `.bak`. L’empreinte affichée concerne la source avant migration. Les éditions enregistrées restent annulables après chargement. La pile de rétablissement de l’ancien poste, les points de retour et les fichiers personnels du dossier restent sur place. Le système et le moteur peuvent créer leurs propres métadonnées ou verrous.

## Si la copie s’interrompt

Le moteur compare à nouveau les octets avec la version vérifiée. Les réglages choisis sont écrits et relus dans le nouveau dossier avant la publication du journal. Une modification de la source, une collision ou une erreur de lecture entraîne un refus. Choisis une nouvelle fois la sauvegarde et relance la vérification.

Un dossier incomplet peut rester présent après une interruption. S’il manque la dernière confirmation, le journal peut aussi avoir été écrit sans que le pupitre reçoive le résultat. Rouvre ce dossier par **Dossier…** puis contrôle son journal via **Dupliquer…** et **Vérifier la sauvegarde**, sans créer de seconde copie. Pour une nouvelle tentative, utilise un nom libre. Ne remplace pas ton original par une copie dont l’intégrité n’est pas confirmée. Garde toujours une sauvegarde indépendante sur un autre support.

## Vérification interne

Les tests `tests/show_copy.py`, `tests/show_settings.py` et `tests/show_copy_ui.py` utilisent des dossiers fictifs et un moteur compilé. Ils simulent notamment une interruption avant publication, une source remplacée et une écriture concurrente. Le protocole privé `--show-copy` nécessite des tuyaux binaires et ne doit pas être redirigé vers un journal de diagnostic. La réponse à la lecture contient le fichier brut.

`python3 -IB tests/show_transfer.py` réalise les deux copies avec cinq réglages, puis ouvre la destination dans un second moteur après retrait des deux dossiers temporaires de départ et de transport. Le banc vérifie le refus d’un journal altéré, huit PAR SHEHDS Flat 6 CH à partir de 1.010, quatre lyres, la palette G4 RGBW+A+UV, le phaser Dimmer P9, deux séquences, les 512 octets de chaque image contrôlée et l’absence de réarmement. Pour imposer un autre volume, ajoute `--support-parent /chemin/du/volume-de-laboratoire --require-cross-volume`. Le banc emploie un sous-dossier temporaire neuf. Il ne simule ni coupure physique ni passage entre systèmes d’exploitation.
