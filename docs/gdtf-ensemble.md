# Préparer tous les canaux d’une fonction liée

Une roue de couleur peut changer les fonctions des deux roues de gobos. La seconde peut aussi dépendre du code de la première. Dans ces cas, il faut relire ce qui changera sur **chaque** canal. Lanterne relie les canaux par leurs références `ModeMaster` et inclut toutes les branches qui descendent du maître commun. La [lecture en cascade](gdtf-conditions.md#lire-les-canaux-en-cascade) précise les modes acceptés.

## Depuis le pupitre

1. Importer puis associer le fichier au catalogue. Sélectionner dans le programmeur les ID d’un même mode simple, les ID de tête commune d’un même mode M2 ou M5, les ID de tête répétée du même profil ou les ID de pixels compatibles. Dans **Plages GDTF**, choisir l’un de ces ID puis un attribut concerné. **Canaux liés…** est disponible pour une cascade ou un maître partagé avec au moins deux autres canaux. Pour ces ensembles, les commandes de valeur seule et de paire restent verrouillées.
2. La ligne de chaque attribut donne le maître direct, les adresses dans l’ordre des octets et le code figé de cet ID si une capture locale récente existe. **Relire la trame** actualise toute la colonne depuis un seul instant de l’univers. Les codes de la capture ne sont jamais recopiés dans les champs à envoyer.
3. Sélectionner une ligne et saisir son code DMX. Passer au suivant avec Entrée ou **Suivant**. Le niveau, la fonction et la plage proposés sont recalculés à chaque changement. Vérifier les branches des autres roues quand on change le maître. L’affichage de capture reste distinct de la proposition, y compris en aveugle.
4. **Préparer l’ensemble…** devient disponible après une saisie valide par ligne. Relire le mode direct ou aveugle, les ID, le nombre de valeurs et les fonctions. Choisir **Confirmer** dans les 15 secondes, ou **Annuler** pour reprendre les saisies. Un changement de contexte constaté ou une confirmation expirée bloque l’envoi. Si le moteur a déjà changé de sélection avant que le pupitre en soit informé, il refuse l’ancienne révision. Après une interruption, relire les valeurs avant de recommencer.
5. Vérifier la nouvelle capture en direct. Sur une sélection à plusieurs univers, regarder chaque ID concerné. Le contrôle est possible en simulation sans boîtier DMX. **Annuler** dans l’historique du spectacle rétablit le lot entier.

Les essais `python3 -B tests/gdtf_linked.py` et `python3 -B tests/gdtf_linked_live.py` utilisent un catalogue fictif et des fenêtres retirées. Le second demande un moteur optimisé à jour sous `target/release`. Il importe un MVR à deux appareils sur les univers 1 et 7, contrôle les deux trames après l’édition et après chaque annulation ou rétablissement, puis rouvre l’importeur sur la même session.

## Têtes communes M2 et M5

L’aperçu d’import reste en lecture seule. Après association, choisir la tête commune du catalogue et vérifier les ID sélectionnés.

- Si le maître indépendant commande un seul canal et que ce canal ne pilote rien d’autre, choisir le dépendant puis [préparer la paire](gdtf-conditions.md#préparer-les-deux-valeurs). Le sélecteur attend les deux codes DMX. Il ne reprend aucune valeur de la capture.
- Pour une [cascade ou une branche de trois canaux ou plus](gdtf-cascades-communes.md), ouvrir **Canaux liés…** depuis un des attributs concernés. Saisir l’ensemble, y compris les autres canaux qui dépendent du même maître. Les attributs indépendants conservent leurs réglages.

Vérifier la mention **Têtes communes M2** ou **Têtes communes M5** et les ID avant de confirmer. Un même geste peut porter sur des appareils d’univers différents. Tous doivent avoir le même mode complet et figurer dans le patch aux adresses associées, y compris les départs des pixels. Une sélection mêlant tête et pixel est refusée. Les pixels et le commun placé au-dessus de têtes répétées restent exclus de cette édition.

Le pupitre contrôle le fichier du catalogue à la préparation et à la confirmation. Si un autre opérateur remplace une fiche, relire le patch et les associations puis refaire la proposition. Le relâchement d’un appui commencé sur une proposition annulée ne confirme jamais sa remplaçante.

Avec le moteur privé, `python3 -B tests/gdtf_linked_common.py -v` contrôle deux têtes M2 puis deux têtes M5 sur des départs croisés, les deux trames de 512 octets, les pixels, l’aveugle, l’annulation et le rechargement. Le test `python3 -B tests/gdtf_pair_common.py -v` exerce la même conduite sur des paires avec un maître 16 bits en M2 et un dépendant 16 bits en M5. Les événements Tk sont locaux à des fenêtres retirées.

## Têtes répétées M2, M4 et M5

Sur une rampe, choisir les ID de tête, par exemple `41.1` et `41.4` si chaque tête possède deux pixels. Vérifier les noms de blocs avant toute saisie. Le titre **Canaux liés** indique la tête consultée. La capture correspond à ce seul ID. La confirmation indique **Têtes répétées**, le type de matrice et les ID qui recevront les niveaux. Les pixels et le commun éventuel restent exclus du geste.

- Pour deux canaux exclusivement liés entre eux, choisir le dépendant et [préparer la paire](gdtf-tetes-repetees.md#préparer-une-paire-locale).
- Pour une cascade ou un maître partagé, ouvrir **Canaux liés…**. Saisir chaque code, y compris ceux des autres canaux commandés par le même maître. Chaque branche utilise le code de son maître immédiat. La préparation reste verrouillée tant qu’il manque un code.
- Pour appliquer les mêmes codes sur [plusieurs départs](gdtf-tetes-departs.md), les têtes doivent avoir le même mode complet, les mêmes canaux locaux, décalages, plages et références de fonctions. Le nom de la tête et le placement physique peuvent différer. En cas de profils différents, préparer chaque tête séparément.

Exemple de deux roues en cascade sur la tête Nord du banc M4. Sur cette tête, les octets de GOBO occupent les adresses 509 puis 508, COLOR le 510 et GOBO2 les 512 puis 511. À code GOBO2 constant, la seconde roue change de branche lorsque GOBO passe de 32 767 à 32 768.

| COLOR | GOBO | GOBO2 | Fonction de GOBO | Position de GOBO2 | Octets 508 à 512 |
|---:|---:|---:|---|---|---|
| 127 | 32 767 | 32 993 | Fixe | Point | `FF 7F 7F E1 80` |
| 128 | 32 767 | 32 993 | Mobile | Point | `FF 7F 80 E1 80` |
| 128 | 32 768 | 32 993 | Mobile | Fente | `00 80 80 E1 80` |

Le lecteur vérifie chaque géométrie séparément. Un lien vers une autre tête, le commun ou un pixel bloque le mode. Le maître racine porte une seule fonction. Une référence à un maître intermédiaire vise son canal entier et chaque fonction du maître a un défaut explicite. Les [autres règles de lecture](gdtf-conditions.md#lire-les-canaux-en-cascade) restent applicables. Le catalogue garde son format. Un lecteur antérieur peut refuser le catalogue entier en présence d’une telle cascade. Garder l’original GDTF ou MVR et vérifier tous les postes avant de partager le catalogue.

Le banc `python3 -B tests/gdtf_linked_repeated.py -v` couvre les deux résolutions du maître intermédiaire, les trois formats, les refus, les annulations et la réouverture. Il vérifie les trames du moteur privé sur des MVR synthétiques, sans câble ni roue mécanique.

## Pixels M2 à M5

Un même pixel peut associer **R** à **G** et **W**, puis **G** à **B**. Les quatre codes forment un ensemble. Si deux canaux sont uniquement liés entre eux, [préparer la paire](gdtf-pixels-conditionnels.md#préparer-la-paire-sur-les-pixels).

1. Sélectionner uniquement les pixels à régler. Dans **Plages GDTF**, cliquer sur **Relire le patch**, puis choisir un de ces ID et un attribut du groupe. L’aperçu d’import reste en lecture seule.
2. Ouvrir **Canaux liés…**. Vérifier le nom du pixel dans le titre, son ID et son univers. **Relire la trame** montre la sortie de cet ID seul. Saisir les codes de toutes les lignes, y compris ceux à conserver.
3. Cliquer sur **Préparer l’ensemble…**. Vérifier **Direct** ou **Aveugle**, la mention **Pixels M2**, **M3**, **M4** ou **M5**, les ID et le nombre de valeurs. **Confirmer** applique les mêmes codes à chaque pixel sélectionné en un geste. **Annuler** rend les champs modifiables.

Sur le profil M4 du banc, quand R passe de 127 à 128, G et W passent de Fixe à Mobile. B reste sur Fixe jusqu’au passage de G à 32 768. Le code de B reste à 32 993 et celui de W à 171.

| R | G | Fonction de G et W | Fonction de B | Octets 507 à 512 |
|---:|---:|---|---|---|
| 127 | 32 767 | Fixe | Fixe | `FF 7F 7F E1 80 AB` |
| 128 | 32 767 | Mobile | Fixe | `FF 7F 80 E1 80 AB` |
| 128 | 32 768 | Mobile | Mobile | `00 80 80 E1 80 AB` |

Les [montages acceptés](gdtf-pixels-conditionnels.md#montages-reconnus) exigent que chaque lien reste sur la géométrie d’un seul pixel. Deux pixels sur des univers différents peuvent partager le geste si le mode et leurs profils locaux complets correspondent. En M3, le profil du patch inclut déjà le décalage de son départ. En M4 et M5 à têtes répétées, le contrôle conserve chaque référence locale de canal ou de fonction quand il compare les blocs. Une tête ou un commun qui reprend les mêmes noms d’attributs ne peut pas rejoindre la sélection.

Le test `python3 -B tests/gdtf_linked_pixels.py -v` compare les trames du moteur privé, les voisins, les annulations et la reprise sur des fichiers synthétiques. Il vérifie aussi, dans le catalogue, la limite de 2 048 pixels pour quatre canaux par ID.

## Contrat du programmeur

Pour une sélection encore à la révision 37 et les mots DMX `32768` et `4660` sur deux canaux à 16 bits, avec un gobo à 8 bits au code `128`, le pupitre prépare cette ligne.

```text
PROGEDIT 37 SETLINKED COLOR 32768 GOBO 32896 GOBO2 4660
```

Le code 8 bits est multiplié par 257 avant mélange. Le moteur valide toute la liste, la sélection et la présence des attributs sur chaque ID avant la première modification. Il accepte de 3 à 52 attributs distincts avec un niveau absolu de 0 à 65 535, dans la limite de 8 192 valeurs par geste, autant que 4 096 paires. Une seule révision, une seule ligne de journal et une seule annulation couvrent la liste. Une annulation après réouverture puis un rétablissement restaurent les mêmes valeurs. La version `PROGEDIT 37 DIRECT SETLINKED …` suspend le temps du programmeur pour ce geste uniquement.

Les liens GDTF et les noms de fonction appartiennent au catalogue local. Le moteur conserve uniquement les valeurs et les attributs. En ligne de commande libre, la composition et la complétude de la liste restent à la charge de l’opérateur. Une version sans `SETLINKED` refusera le journal dès la première utilisation de cette commande. Garder une copie pour revenir à une version antérieure.

La programmation atomique évite un état partiellement saisi. Les temps de transition, corrections, inhibitions et autres sources de la fusion s’appliquent toujours. Un fondu peut traverser d’autres branches. La saisie en aveugle n’affecte pas le direct. Une capture locale ne prouve pas la position mécanique d’une roue.

La commande `cargo test --offline --locked --test paired_values` vérifie les deux résolutions sur deux univers, un dernier appareil incompatible, le passage de la limite de travail, la réouverture et l’aveugle. `cargo test --offline --locked --bin lanterne linked_controls` rejoue une édition sur une ancienne révision.
