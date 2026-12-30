# Faire voyager un spectacle d’essai entre cinq postes

Le banc de tournée transmet deux fichiers synthétiques
par étape, le journal courant et son secours. Chaque poste reçoit la version
sauvegardée par le précédent et ajoute une cue. Après la cinquième étape, une
dernière lecture indépendante vérifie les six cues et l’ancienne version.

## Exécution locale

Utiliser un répertoire de travail inscriptible et exclusivement réservé à
l’essai. Chaque processus du moteur démarre dans un sous-répertoire temporaire
neuf supprimé à la fin. Le script peut être copié seul. Avec `--engine`,
le chemin désigne le binaire local à contrôler. Sans cette option, le script
cherche `target/release/lanterne` ou `lanterne.exe` à la racine du projet.

~~~sh
python3 -I -B -S tests/tournee.py
~~~

Sans option de parcours, les cinq étapes et la vérification utilisent le même
binaire avec six processus successifs. Avant de les lancer, le banc refuse dix
enveloppes invalides et accepte les trois fins de ligne prévues.

## Relais séparés

Dans des dossiers de laboratoire neufs, affecter `BANC` au chemin absolu de
`tournee.py` et `MOTEUR` au chemin absolu du binaire local. Transférer entre
postes uniquement la ligne de sortie de l’étape réussie. La commande suivante
lit cette ligne sur son entrée standard **jusqu’à la fin du flux**. Les noms de
fichiers ci-dessous servent uniquement aux redirections du shell. Sous
Windows, utiliser les redirections binaires de `cmd.exe` ou les tubes binaires
du lanceur, sans convertir le JSON en UTF-16.

~~~sh
# Mac ARM
python3 -I -B -S "$BANC" --engine "$MOTEUR" --step 1 > 1.json
# Debian ARM
python3 -I -B -S "$BANC" --engine "$MOTEUR" --step 2 < 1.json > 2.json
# Windows sous Wine, avec Python pour Windows et le moteur Windows
python -I -B -S "%BANC%" --engine "%MOTEUR%" --step 3 < 2.json > 3.json
# Debian Intel
python3 -I -B -S "$BANC" --engine "$MOTEUR" --step 4 < 3.json > 4.json
# Mac Intel
python3 -I -B -S "$BANC" --engine "$MOTEUR" --step 5 < 4.json > 5.json
# Retour au poste de contrôle
python3 -I -B -S "$BANC" --engine "$MOTEUR" --verify < 5.json
~~~

Le code de sortie doit être zéro à chaque étape. La vérification et le mode
intégré affichent `OK TOURNEE 5 6 59 3 9` pour cinq relais, six cues, 59
entrées et les univers 3 et 9. L’enveloppe est un objet ASCII canonique avec
les champs `tournee`, `step`, `main` et `previous` dans cet ordre. Les deux
derniers sont les octets des fichiers en Base64. Avec LF, les tailles sont
1 471, 1 747, 2 019, 2 287 et 2 559 octets. Pour un terminal à lignes
courtes, fragmenter et réassembler les octets en dehors du script.

La lecture est bornée à 32 Kio plus un octet de détection. Avant toute
désérialisation ou écriture, le script exige l’enveloppe exacte de l’étape
attendue avec LF, CRLF ou sans saut final. Même un autre journal valide avec
son propre CRC est refusé. Seuls `show.journal` et `show.journal.bak` sont
matérialisés par le script. Aucun chemin ni ordre n’est choisi par le JSON.

## Critères

- Le spectacle commence par une matrice M4 de quatre cellules dans un ordre
  différent de leur rang. L’univers 3 porte les gradateurs 16 bits aux
  adresses 512 et 510 puis 504 et 502, octet fort en dernier dans chaque
  paire. L’univers 9 porte deux pixels, dont un bleu à demi-intensité.
  Chaque cue change les deux mots et le vert du premier pixel. Le rouge
  et le bleu sont hérités de la première cue. Le lien vidéo va de 71 à 76.
- Dès le deuxième poste, `LOAD` relit le principal puis `RECOVER` reprend
  l’ancienne version en mémoire. Les deux fichiers restent identiques aux
  octets reçus. Un nouveau `LOAD` retrouve la version de départ avant
  modification. Chaque sauvegarde vérifie la rotation et le CRC32 calculé
  indépendamment sur le journal complet, en-tête v1 et compte final inclus.
- Le banc compare l’ordre de toutes les opérations et les cibles renvoyées
  par `HISTORY PAST` et `FUTURE`. Avant chaque SAVE il annule et rétablit le
  dernier lien vidéo. Une lecture à froid contrôle les quatre descriptions
  du patch, l’arrêt des lectures et du timecode, l’absence de plan MIDI,
  de port MIDI, de destination réseau, de pont actif et de titulaire.
- Le moteur fournit les images de ses témoins internes en boucle locale.
  Le banc laisse passer un premier lot complet à la frontière de chaque
  commande, puis exige deux lots successifs de dates croissantes, avec
  une date commune aux deux univers. Il compare les 512 octets de chaque
  univers, y compris les canaux libres. Sur un parcours complet, les 21
  contrôles à l’arrêt et 26 départs donnent 188 trames comparées.
  Le nombre de déclenchements du simulateur vidéo doit suivre les GO.

## Portée

Les modes intégré et fractionné ont été reproduits sur un seul poste avec
le moteur local. Le même script peut servir au parcours intersystème. Il ne
certifie ni le poste d’origine des enveloppes déterministes ni le transport
entre invités. Consigner séparément les versions et résultats de chaque
poste. Seuls les témoins internes et le simulateur de Lanterne interviennent.
Aucun appareil, réseau de scène ou logiciel vidéo externe n’est sollicité.
