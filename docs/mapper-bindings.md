# Paramètres OSC associés à une cue

Le module Python `ui/mapper_bindings.py` prépare les lignes de paramètres et vérifie leur compatibilité avec un [catalogue OSCQuery](catalogue.md). Il fonctionne sans Tk, réseau ni processus moteur. Ses fonctions renvoient des données ou une ligne de commande pour le pupitre. **Enregistrer une ligne et lire son aperçu ne donnent aucun droit d’émission.**

Le départ d’une cue peut appeler un numéro de cue MadMapper par le lien historique. Les paramètres décrits ici ont leur propre autorisation. Un lien ancien dépourvu de contrat reste consultable. L’opérateur doit le recréer depuis une identité vérifiée, puis le choisir explicitement pour autoriser son exécution.

**Relire via OSCQuery** ouvre le [relevé comparatif](retour-mapper.md) des lignes de la cue. Le bouton fonctionne sur une cible confirmée, prête ou armée. Il permet de contrôler les valeurs publiées sans changer les affectations.

## Depuis le pupitre

1. Ouvrir **MadMapper → Liaison OSC et catalogue…**, vérifier le serveur et choisir un paramètre dans le [catalogue](mapper-link-ui.md). Saisir la valeur souhaitée. Laisser le bouton **Envoyer une fois** de côté pour préparer le spectacle sans transmission.
2. Ouvrir **Paramètres de cue…** dans la passerelle. Saisir une séquence et une cue déjà créée, puis **Ouvrir**. Cette lecture locale ne lance aucun départ lumière ni vidéo. Le volet rassemble automatiquement les pages dans une seule liste de 32 lignes au maximum.
3. Le champ **Depuis la passerelle** affiche le chemin et la valeur en préparation. Choisir le numéro libre proposé, ou saisir un autre numéro, puis **Ajouter**. Un numéro occupé demande de confirmer **Remplacer**. Cliquer sur une ligne puis sur **Supprimer la ligne** demande également une confirmation. Modifier ou supprimer un paramètre retire toute autorisation de cette cue dans le moteur.
4. La colonne **Actif** montre les indices dont l’autorisation a été vérifiée auprès du moteur. Un tiret indique un paramètre inactif et `?` indique une vérification en cours ou impossible. La colonne **Choix** sert à composer la prochaine activation. Cliquer dans cette colonne ou utiliser **Retenir / retirer** sur une ligne, avec la barre d’espace si souhaité. **Tout retenir** sélectionne également les lignes incompatibles. Il faut les retirer explicitement du choix avant d’activer. **Vider le choix** ne modifie aucune autorisation en cours.
5. Confirmer et armer la destination dans la passerelle. Le mode manuel reste exclu de l’activation de paramètres. Dans le volet, vérifier le choix, cliquer sur **Activer le choix**, puis confirmer dans les huit secondes. Cette action remplace les paramètres admis pour cette seule cue et ne provoque aucun départ. Le prochain départ de la cue transmet les paramètres autorisés dans l’ordre des indices.
6. **Couper les paramètres de cette cue** nécessite des indices actifs vérifiés. **Couper tous les paramètres** reste disponible lorsqu’il y a des admissions, même sans connaître le détail de chaque cue. Les liens historiques vers les numéros de cue MadMapper sont indépendants. **Arrêt total** coupe la passerelle entière et oublie la destination.

Fermer le volet, fermer la fenêtre de passerelle ou laisser expirer la lecture du catalogue ne coupe pas les admissions du moteur. Chaque réouverture repart d’un choix vide. Une modification du contrat détectée lors de la lecture bloque toute nouvelle activation de la ligne ancienne. Si un paramètre est actif sur un projet qui vient de changer, couper l’autorisation avant de réviser la ligne.

Le moteur retire automatiquement les admissions d’une cue dont les paramètres changent ou qui est déplacée. Une copie ne reprend pas l’admission. Une annulation, un rétablissement ou une transaction remplaçant l’ensemble du spectacle retire les admissions des paramètres. Le chargement coupe également la passerelle. Les paramètres enregistrés dans le spectacle restent visibles après relecture.

## Préparer et conserver les lignes

Une adresse de cue comprend les numéros de séquence et de cue, de 1 à 65 535, séparés par `:`. L’index d’une ligne va de 1 à 32. Les indices peuvent comporter des trous. L’ordre de déclenchement souhaité est celui des indices croissants.

| Appel Python | Résultat |
|---|---|
| `mapview(cue, start, tag)` | Requête d’une page de huit lignes, à partir de 0, 8, 16 ou 24 |
| `read_page(msg, cue, start, tag)` | Page vérifiée, avec identité de cue, révision et effectif |
| `assemble(pages)` | Vue immuable de la cue complète, après vérification des pages et des indices |
| `prepare(source, index, path, text)` | Ligne validée à partir du chemin exact et de la saisie opérateur |
| `mapset(snapshot, binding, overwrite=False)` | Commande d’ajout. Un remplacement exige une confirmation puis `overwrite=True` |
| `mapdrop(snapshot, index)` | Commande de suppression d’une ligne présente, à proposer après confirmation |
| `preview(snapshot, source)` | Une résolution par ligne, avec motif en cas d’incompatibilité |
| `resolve(binding, source)` | Compatibilité d’une seule ligne, sans mise à jour du contrat |

La requête et la réponse du protocole convenu avec le moteur ont les formes suivantes.

```text
MAPVIEW s:c start tag
OK MAPVIEW #tag cue=s:c exists=1 identity=N start=0 total=N index@path_hex@type@valeur@contrat … revision=R
MAPEDIT R MAPSET s:c index path_hex type valeur contrat
MAPEDIT R MAPDROP s:c index
```

Les positions représentent le nombre de lignes déjà lues, indépendamment de leur index. La lecture d’une cue absente donne `exists=0 identity=0 start=0 total=0`. Une cue existante porte une identité non nulle propre à la séquence. La révision, l’adresse, l’identité et l’effectif doivent être identiques sur toutes les pages. Des réponses désordonnées, partielles ou répétées font abandonner la lecture entière.

Le chemin est un chemin OSC littéral encodé en hexadécimal ASCII. Les chaînes de texte suivent la même convention. Le texte vide est représenté par `-`. Les types du protocole interne diffèrent des balises OSC.

| Type interne | Balise OSC | Charge de la commande |
|---|---|---|
| `I` | `i` | Entier signé 32 bits en décimal |
| `F` | `f` | Réel 32 bits, neuf chiffres significatifs au maximum après conversion |
| `T` | `T` | `-` pour vrai |
| `B` | `F` | `-` pour faux |
| `S` | `s` | Texte hexadécimal ou `-` |
| `IMP` | `I` | `-` pour une impulsion |

La validation est commune aux [commandes manuelles](mapper-link-ui.md) et à la préparation des lignes. Elle conserve les règles particulières des chemins Cue et Opacité. Elle refuse les méthodes non accessibles en écriture et les livraisons garanties sur ce transport UDP. Le champ `current` du catalogue ne remplit jamais une ligne.

## Identifiant de contrat Q1

Le contrat est `Q1:IPv4:port_UDP:empreinte`. Le port va de 1 à 65 535. L’empreinte comporte 64 caractères hexadécimaux majuscules. La forme `-` reste réservée à l’aperçu. Un changement de numéro d’index demande une nouvelle préparation.

L’identifiant donne au moteur l’IP et le port à comparer à la cible armée. Le reste est un identifiant opaque calculé dans le pupitre. **Cet identifiant ne signe pas le spectacle et n’authentifie pas le serveur.** Il permet de détecter les incohérences entre une ligne enregistrée et le catalogue relu. Une personne pouvant modifier le fichier ou commander directement le moteur peut construire ses propres identifiants.

Pour reproduire Q1, construire les quatre éléments suivants en ordre fixe, dans un tableau JSON.

1. La chaîne `Lanterne/Q1`.
2. Le tableau `[ip_http, port_http, nom, ip_osc, port_osc, transport]`. Les IP sont numériques et normalisées. Le transport doit être UDP et l’IP OSC doit correspondre à celle du serveur interrogé.
3. Le tableau `[chemin, type_osc, droits, minimum, maximum, choix, unité, type_étendu, critical]`. Pour le type déclaré, `T` et `F` représentent tous deux un booléen et sont normalisés en `T`. Les valeurs discrètes sont triées dans leur type d’origine. Les bornes et choix réels utilisent `float.hex()` avant arrondi à 32 bits, avec normalisation du zéro des métadonnées. Les absences sont `null`. Description et valeur observée sont exclues.
4. Le tableau `[index, type_interne, charge]`. Pour `I` et `F`, la charge correspond aux quatre octets en ordre réseau, représentés en hexadécimal majuscule. Les autres types prennent la charge de la commande telle que décrite dans le tableau.

La sérialisation Python est `json.dumps(fields, ensure_ascii=True, separators=(",", ":"), allow_nan=False)`. Calculer SHA-256 des octets ASCII de cette chaîne et convertir le résultat en hexadécimal majuscule. Le vecteur fictif suivant permet de contrôler l’encodage.

```json
["Lanterne/Q1",["127.0.0.1",4500,"Banc fictif","127.0.0.1",12345,"UDP"],["/cues/selected/cues/start_by_number","i",2,1,65536,null,null,null,false],[1,"I","00010000"]]
```

Le résultat attendu est `Q1:127.0.0.1:12345:18CC201D4AF1C7F7240767C49F8193FB3873A0F2750546CEE24F8F0A1870CEBA`.

## Demander l’activation

Le pupitre doit construire le contexte à partir d’une **destination OSCQuery confirmée et armée localement**. Une adresse en saisie manuelle, une identité non vérifiée et une génération différente de celle confirmée sont refusées.

1. Au premier appui, récupérer `target = context(view.state, view.bound, view.authorized_generation, view.read_at)`, puis `intent = request(snapshot, source, target, indices)`. Seule une sélection explicite et non vide peut donner une intention. La moindre incompatibilité dans cette sélection bloque la demande entière.
2. Afficher la cue, les indices, les valeurs et la destination à vérifier. Annuler sur changement de sélection, fermeture, changement de contexte ou après huit secondes.
3. Au second appui, reconstruire le contexte à partir de l’état courant et appeler `confirm(intent, snapshot, source, target, indices)`. Vérifier de nouveau l’intégralité de la cue et des paramètres sélectionnés, la génération, l’identité et les deux échéances. Transmettre la ligne renvoyée une seule fois et abandonner l’intention. En cas d’absence d’accusé, demander l’état sans répéter l’action.

Les deux vérifications utilisent l’horloge monotone. Le catalogue doit dater de moins de cinq minutes. Un changement du moment de lecture entre les deux appuis annule la confirmation. Le temps `now` peut être passé explicitement pour les tests. La confirmation renvoie une commande limitée à la cue et aux indices choisis.

```text
BRIDGE MAP génération révision s:c identité index@contrat …
BRIDGE MAPPED tag s:c
OK BRIDGE MAPPED #tag generation=N cue=s:c identity=N indices=1,2,5
BRIDGE UNMAP génération [s:c]
BRIDGE MAPPED tag s:c
```

`unmap(generation, cue)` prépare la révocation de cette cue. `unmap(generation)` vise l’ensemble des paramètres. Les deux restent accessibles sans catalogue. Le compteur `mapped` du statut représente des cues admises, indépendamment du drapeau `linked` des numéros MadMapper. `BRIDGE MAPPED` relit la génération, la cue, son identité et les indices réellement actifs. Une cue sans admission renvoie `identity=0 indices=-`. La lecture ne confère aucun droit.

Si le compteur global est non nul, `mapped(cue, tag)` demande les admissions de la seule cue ouverte. `admitted(msg, snapshot, generation, tag)` vérifie l’identité, la génération, l’adresse et les indices croissants. Le couple `identity=0 indices=-` signifie que la cue n’a aucune admission. Lors d’une modification extérieure, la vue relit le statut de la passerelle avant les lignes. Une réponse tardive, incomplète ou rattachée à une autre génération ne rend aucun paramètre actif dans l’affichage. **Actualiser** lance une nouvelle lecture, sans répéter une demande d’activation.

Lors d’un ajout, remplacement ou retrait local, le pupitre vérifie l’accusé, les nouvelles lignes complètes et l’identité de la cue avant de lire l’état de la passerelle. Il ne conserve un accord local sur la même destination que si son état est inchangé ou si cette seule édition a retiré exactement une admission et incrémenté la génération de un. Les autres changements imposent une nouvelle vérification. Une fermeture ou une perte de liaison en cours d’édition ne rejoue aucune écriture.

L’activation reste du ressort du moteur. Il doit contrôler la génération, la révision, la cue, son identité, l’adresse et le port de sortie et les lignes exactes, sans admettre un sous-ensemble en cas d’échec. Les autorisations sont transitoires. Charger le spectacle, copier une cue ou créer une ligne ne doit jamais les conférer. Une émission automatique déjà autorisée n’est pas surveillée par HTTP. Pour la couper, utiliser la révocation ou l’arrêt total.

## Vérification

`python3 -B tests/mapper_bindings.py` bloque toute ouverture de socket et vérifie deux empreintes, les types, les valeurs aux limites, les pages, les conflits et les confirmations périmées. Le scénario à 32 lignes utilise des chemins et textes de 1 024 caractères. Le maximum calculé atteint 4 240 octets pour une édition, 33 679 pour une page et 3 052 pour une admission de 32 paramètres. Les tests de ce module portent sur le contrat Python. Ils ne constituent pas une qualification réseau ni un essai dans MadMapper.

## Exécution dans le moteur

Chaque admission est comparée à la version des lignes et à l’identité de sa cue lors de l’activation puis de chaque émission. Un lancement adresse d’abord le lien de numéro si LINK est actif, puis les paramètres admis, par index croissant. Un départ vers le même numéro vidéo que le dernier déjà transmis dans ce lancement est regroupé, même si une valeur d’opacité les sépare. Un numéro différent rétablit la possibilité de transmettre le précédent. Les autres paramètres, y compris les impulsions répétées, gardent chacun leur datagramme. L’acceptation de la sélection est atomique, leur réception à distance ne l’est pas. Éviter de programmer deux fois la même action sur le même départ.

Le moteur peut garder 4 096 cues autorisées par connexion et 32 lignes par cue. Une autre activation de la même cue remplace la sélection. Une modification de ligne, un déplacement ou une suppression révoquent cette admission. Une copie garde les lignes et demande une autorisation distincte. Le remplacement du spectacle, y compris par une annulation, un rétablissement ou un lot reconstitué, révoque toutes les admissions des paramètres. La génération de la passerelle change lorsqu’une telle révocation a eu lieu.

Les chemins et arguments sont enregistrés dans le journal du spectacle, avec le contrat qui peut contenir une adresse et un port. Ne pas y placer d’informations confidentielles. Les opérations BRIDGE et les autorisations n’y sont jamais enregistrées.

Les essais des versions de cue contrôlent l’identité, l’adresse, les index, les erreurs et les invalidations. Le banc à deux processus utilise un port local privé, compare les octets des messages et exerce les mêmes comportements à travers la sauvegarde, l’historique et la reprise.

`python3 -B tests/mapper_cues_ui.py --double` teste les fenêtres masquées, les erreurs, les réponses tardives, les déconnexions et les conditions exactes du retrait d’une admission. Sans option, il ajoute le moteur optimisé, deux cues fictives, un serveur HTTP et un témoin UDP sur `127.0.0.1` à ports éphémères. Il vérifie les datagrammes des six types, le remplacement par un sous-ensemble, le maintien de la seconde cue, les réouvertures et l’annulation. `python3 -B tests/mapper_live.py` couvre la copie, le déplacement et la sauvegarde des paramètres dans le moteur. Aucun de ces scénarios ne démarre MadMapper.
