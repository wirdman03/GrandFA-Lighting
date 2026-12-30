# Commander Lanterne avec une IA sur cet ordinateur

## Brancher le client

1. Ouvre un spectacle d’essai et choisis **Menu → Network → AI Control MCP**. L’accès est désactivé à chaque démarrage.
2. Utilise **Voir les outils** avant d’activer l’accès. Parcours la liste avec **Suivant** et **Précédent**. Cette consultation laisse la liaison désactivée. Choisis **Lecture** pour consulter l’état, le patch, la bibliothèque, les groupes, les presets, les séquences, les cues, le DMX calculé et la dernière trame USB disponible. **Patch** permet aussi d’ajouter des projecteurs, USB désarmé. **Conduite** permet en plus de régler l’intensité et la couleur d’un projecteur ou d’un groupe, de rappeler un preset, de créer un groupe, un preset Dimmer, une palette ou une cue, de nommer les cases sans nom, de vider le programmeur et de commander une séquence. Une seconde pression confirme ce dernier choix. Une sortie déjà armée peut réagir immédiatement, y compris par les actions associées aux cues.
3. Choisis **Activer**. Copie la configuration JSON du serveur ou le bloc TOML pour Codex dans la configuration privée de ton client local. Relance sa connexion MCP. La copie contient une clé temporaire. Ne la colle jamais dans la conversation, un dépôt ou un document partagé. Si ton presse-papiers est synchronisé, tiens compte de cette synchronisation.
4. Demande par exemple « indique le modèle, le mode et l’adresse du projecteur 1, puis liste les modes SHEHDS 18x12W disponibles ». Vérifie le nom des outils utilisés dans le panneau.
5. **Révoquer l’accès MCP** ou fermer le panneau coupe la liaison. Les niveaux et séquences en cours conservent leur état. Utilise les commandes du pupitre pour les arrêter. Le verrouillage, une demande de chargement, STOP ALL ou une coupure USB depuis le pupitre révoquent aussi l’accès.

Le panneau affiche les dix outils de Lecture, les onze de Patch ou les vingt-quatre de Conduite. Chaque ligne indique l’identifiant MCP et son rôle. Un outil peut encore être indisponible à cause de l’état du spectacle. La liste s’ouvre aussi quand une session est active. Le niveau est alors fixe, le délai continue à courir et **Révoquer l’accès MCP** reste disponible. Reviens à la liaison pour recopier la configuration ou prolonger l’accès.

La liaison expire au bout de dix minutes. Tant que le compte à rebours est actif, tu peux choisir **Remettre à 10 min** sur le pupitre. La même configuration reste utilisable avec les mêmes droits. Attends la fin de la commande en cours. L’IA devra relire `lanterne_status` avant sa prochaine modification. Elle ne peut pas prolonger son accès elle-même.

Après expiration ou révocation, chaque nouvelle activation renouvelle l’adresse locale et la clé. Recopie la configuration après réactivation. Retire l’ancienne entrée du client avant de réutiliser le même nom. Lanterne n’écrit aucun profil de client, n’active aucune sortie et ne donne aucun outil pour envoyer une ligne de commande libre ou ouvrir un fichier.

## Liaison avec le spectacle ouvert

Le client lance le serveur en sous-processus. Les échanges stdio utilisent une ligne JSON-RPC 2.0 en UTF-8 par message. Depuis les sources, la commande est `python3 -I -B -S -X utf8 ui/mcp_server.py`. Le serveur joint le pupitre via `mcp_link.call` avec la variable d’environnement `LANTERNE_MCP_PAIRING` fournie par la configuration. Pendant l’autorisation, le pupitre écoute uniquement sur `127.0.0.1` sur un port attribué par le système. Les deux extrémités authentifient les messages par HMAC-SHA256. Les données locales circulent en clair. Les vingt-quatre outils apparaissent dans le catalogue même quand les droits limitent les appels. Le pupitre contrôle chaque demande.

Avant **chaque** modification, lis `lanterne_status`, vérifie la cible et reprends les deux champs `session` et `revision` du même relevé. Le dernier statut remplace le précédent. Son autorisation d’écriture est valable 45 secondes au maximum, pour une seule tentative. `valid_seconds` indique le nombre de secondes entières restant au moment du relevé, dans la limite de la durée d’accès accordée au pupitre. Deux spectacles peuvent avoir la même révision et certains gestes de conduite la laissent inchangée. Ne reporte aucune commande sur un nouveau spectacle. Une absence de réponse impose une relecture avant de décider de la suite. Un second `go` peut faire avancer la séquence de nouveau. L’identifiant JSON-RPC corrèle uniquement la réponse à la requête.

Le relevé expire si le pupitre n’a pas reçu la réponse en moins de 1,6 seconde. Un changement constaté des deux pistes affichées ou de l’une d’elles invalide aussi la demande et l’autorisation associée. Une nouvelle lecture de statut remplace l’autorisation précédente même en cas d’échec. La consultation du patch n’accorde ni ne prolonge une autorisation.

## Les vingt-quatre outils

| Nom | Arguments de `tools/call` |
|---|---|
| `lanterne_status` | `{}` pour les deux pistes affichées ou `sequence` de 1 à 65 535 pour obtenir une seule piste via `target_track` |
| `lanterne_fixtures` | `offset` de 0 à 65 535 et `limit` de 1 à 50, tous deux facultatifs |
| `lanterne_library` | `query` de 1 à 96 caractères, mêmes options de page |
| `lanterne_presets` | `first` de 1 à 65 535 et `count` de 1 à 48. La dernière case doit rester dans la banque |
| `lanterne_groups` | `first` de 1 à 65 535 et `count` de 1 à 12. Retourne `group`, `name`, `size` et `members` dans chaque ligne |
| `lanterne_sequences` | `first` de 1 à 65 535 et `count` de 1 à 24 |
| `lanterne_cues` | `sequence`, `from_cue` (chaîne `"0"` au début), `count` de 1 à 24 |
| `lanterne_store_dimmer` | `session`, `revision`, `slot` de 1 à 65 535 et `percent` entier de 0 à 100 |
| `lanterne_name_slot` | `session`, `revision`, `bank` parmi `group`, `attribute`, `color` et `palette`, `slot` et premier `name` de 1 à 80 octets UTF-8 |
| `lanterne_store_palette` | `session`, `revision`, `slot` entre 1 et 65 535, `red`, `green`, `blue` et éventuellement `white` en pourcentages entiers de 0 à 100 |
| `lanterne_store_cue` | `session`, `revision`, `sequence`, `cue` (chaîne exacte), `fade_ms` et `delay_ms` entre 0 et 4 294 967 295 |
| `lanterne_fixture_output` | `fid` du projecteur. [Adresses, valeurs calculées et contrôles](#comprendre-un-projecteur-éteint) |
| `lanterne_dmx` | `universe` de 1 à 32 768, `address` de 1 à 512 et `count` de 1 à 48. Pas de passage à l’univers suivant |
| `lanterne_usb_output` | Même plage que `lanterne_dmx`. [État USB et dernière trame disponible](#diagnostiquer-la-sortie-usb-en-lecture-seule) |
| `lanterne_preset` | `session`, `revision`, `fid`, `bank` parmi `attribute` (P), `color` (C) et `palette` (G), `slot` de 1 à 65 535 |
| `lanterne_patch` | `session`, `revision`, clé opaque `model` de 1 à 128 caractères fournie par la bibliothèque, `name` de 1 à 64 caractères, `quantity` de 1 à 64, premier `fid`, `universe` de 1 à 16, `address` de 1 à 512 |
| `lanterne_color` | `session`, `revision`, `fid` et cinq pourcentages entiers de 0 à 100, `red`, `green`, `blue`, `white` et `intensity`. Le FID devient la sélection |
| `lanterne_intensity` | `session`, `revision`, `fid`, `percent` de 0 à 100. Le FID devient la sélection du programmeur |
| `lanterne_store_group` | `session`, `revision`, nouveau `group` et `members` avec 1 à 64 FID distincts dans l’ordre choisi |
| `lanterne_group_preset` | `session`, `revision`, `group`, `members` dans l’ordre lu, `bank` et `slot` de `lanterne_presets` |
| `lanterne_group_intensity` | `session`, `revision`, `group`, `members` et `percent` de 0 à 100 |
| `lanterne_group_color` | `session`, `revision`, `group`, `members` et les cinq pourcentages de `lanterne_color` |
| `lanterne_playback` | `session`, `revision`, `sequence`, `action` parmi `go` (NEXT), `pause` (HOLDSEQ ON) et `off` (STOP) |
| `lanterne_clear` | `session`, `revision` pour vider le programmeur |

Les bornes sont incluses. Les champs de type entier exigent des entiers JSON, sans conversion depuis une chaîne, un flottant ou un booléen. `session` est une chaîne opaque de 1 à 64 caractères. `revision` va de 0 à 18 446 744 073 709 551 615. Un client qui ne peut pas représenter exactement la valeur reçue doit renoncer à la modification. `fid` et `sequence` vont de 1 à 65 535. Les textes conservent leur casse et leurs caractères Unicode. Les blancs de bord, contrôles et caractères U+2028 à U+202E et U+2066 à U+2069 sont refusés. Aucun champ supplémentaire ni ordre libre n’est accepté. Le pupitre contrôle encore la validité du modèle, du nom, du placement et de la paire session-révision.

## Programmer un groupe

Demande par exemple « Sur le spectacle d’essai, vérifie le groupe Face et règle tous ses PAR en rouge à 10 % ». Commence avec les sorties désarmées.

1. Appelle `lanterne_groups` avec `{"first":1,"count":12}`. Reprends `next` comme nouveau `first` jusqu’à `null`. La liste saute les cases libres. Vérifie la révision à chaque lecture. Le nom seul ne suffit pas à identifier le groupe.
2. Contrôle le numéro, la liste ordonnée des FID et le profil de chaque appareil avec `lanterne_fixtures`. Au-delà de 64 projecteurs, `size` donne le nombre total et `members` vaut `null`. Aucun geste de groupe n’est alors disponible via MCP.
3. Relis `lanterne_status` et confirme que la révision correspond toujours. Pour le groupe 5 composé des projecteurs 2 puis 1, tous deux RGBW, un appel à `lanterne_group_color` prend cette forme.

```json
{"session":"exemple-a-remplacer","revision":7,"group":5,"members":[2,1],"red":100,"green":0,"blue":0,"white":0,"intensity":10}
```

Le geste remplace la sélection, charge la grille du groupe et règle tous les niveaux en une seule opération annulable. Le moteur vérifie la composition exacte avant publication. Un FID manquant, ajouté ou déplacé fait échouer le geste entier. Chaque projecteur doit disposer d’une intensité physique ou virtuelle. Pour la couleur, tous doivent être RGB, avec `white` à zéro, ou tous RGBW. Les canaux de stroboscope, de vitesse et de mouvement ne font pas partie du geste. Des appareils de modes différents peuvent produire des octets DMX différents pour le même pourcentage. Vérifie la plage de chacun.

### Créer un groupe et lui appliquer un preset

Pour réunir les projecteurs 2 puis 1 dans le groupe 5, vérifie les deux
FID dans le patch et consulte `lanterne_groups` avec `first=5` et `count=1`.
Si le premier numéro renvoyé est supérieur à 5 ou si la page est vide,
la case était libre au moment de la lecture. Relis le statut. Sur la même
révision, utilise `lanterne_store_group`.

```json
{"session":"exemple-a-remplacer","revision":7,"group":5,"members":[2,1]}
```

Lanterne conserve l’ordre des FID. La grille du nouveau groupe est vierge.
Le programmeur, la sélection et la grille en cours restent intacts. Un
numéro occupé est refusé sans modification. Une annulation au pupitre
retire le groupe.

Relis le groupe, la page de presets et le statut. Si la palette 3 convient
aux deux appareils et que l’ordre est toujours 2 puis 1, utilise
`lanterne_group_preset` avec le nouveau couple session et révision.

```json
{"session":"autre-exemple-a-remplacer","revision":8,"group":5,"members":[2,1],"bank":"palette","slot":3}
```

La sélection du groupe et le rappel constituent une seule opération.
`attribute` et `palette` gardent les liens aux presets, y compris les
décalages. `color` copie le RGB et laisse le blanc en place. Le moteur
refuse le geste entier si un membre manque, si l’ordre a changé ou si
un seul attribut requis est absent. Vérifie ensuite chaque appareil
avec `lanterne_fixture_output`. Pour poser une intensité, choisis un
preset Dimmer ou utilise `lanterne_group_intensity` sur un statut neuf.
Ces gestes peuvent modifier immédiatement les sorties armées.

### Préparer un groupe Face et un niveau sans envoyer de lumière

Exemple sur une copie de travail en mode Conduite, sorties désarmées.
Le projecteur 1 existe déjà. Les quatre actions suivantes nécessitent
chacune un nouveau `lanterne_status` et une vérification des cibles.
Chaque création ou nommage correspond à une opération annulable.

| Outil | Arguments à joindre au statut frais |
| --- | --- |
| `lanterne_store_group` | `{"group":9,"members":[1]}` |
| `lanterne_name_slot` | `{"bank":"group","slot":9,"name":"Face"}` |
| `lanterne_store_dimmer` | `{"slot":9,"percent":15}` |
| `lanterne_name_slot` | `{"bank":"attribute","slot":9,"name":"Entrée"}` |

Pour vérifier, consulte le groupe 9 et les presets au numéro 9. Le preset
Dimmer à 15 % vaut 9 830 sur 65 535. Le groupe et le preset peuvent porter le
même numéro. Les presets d’attribut absolus et relatifs partagent cependant
un seul espace de numéros. Un preset de position P9 empêche donc de créer
un Dimmer P9. Choisis alors un autre numéro disponible.

La création et le premier nommage ne rappellent aucune valeur. Les commandes
refusent une case de preset occupée, un nom déjà renseigné, une révision
périmée ou un texte dépassant 80 octets UTF-8. Un accent peut occuper plusieurs
octets. Pour modifier un nom existant, utilise **Label** dans la
[fenêtre de presets](presets-surface.md#nommer-une-case).

Pour appliquer ensuite le niveau à la face, vérifie de nouveau les numéros,
les membres et le statut, puis appelle `lanterne_group_preset` sur le groupe
9 avec `members=[1]`, `bank="attribute"` et `slot=9`. Ce dernier geste peut
modifier la sortie. Contrôle le résultat avec `lanterne_fixture_output`.

## Régler une couleur sans preset

Dans un spectacle d’essai aux sorties désarmées, demande « Mets le PAR 1 en rouge à 10 % en une seule opération, puis vérifie les valeurs calculées à partir de 1.010 ». L’IA doit commencer par vérifier le modèle, le mode, le FID et l’adresse avec `lanterne_fixtures`. Une fois le projet vérifié, la lecture de `lanterne_status` fournit les deux premiers champs du geste.

```json
{"session":"exemple-a-remplacer","revision":7,"fid":1,"red":100,"green":0,"blue":0,"white":0,"intensity":10}
```

- `color_mode` vaut `rgb` pour les trois émetteurs rouge, vert et bleu. `white` doit alors valoir zéro. Pour `rgbw`, indique explicitement le niveau de la LED blanche. La valeur zéro éteint le blanc même s’il avait été programmé précédemment.
- `color_mode` vaut `null` pour un profil incomplet ou avec d’autres émetteurs additifs comme l’ambre, le vert citron ou l’UV. Le moteur refuse le geste entier sur ces profils.
- La sélection, la couleur et l’intensité forment une seule modification. Un seul Undo rétablit l’état précédent. Les corrections relatives, les roues et les autres attributs restent en place et peuvent influencer le résultat.

Sur les [deux exemples SHEHDS](shehds-essais.md) à l’état initial, vérifie avec `lanterne_dmx` à l’adresse 10 de l’univers 1. En 8CH, les huit valeurs attendues sont `26 255 0 0 0 0 0 0`. En 4CH, le dimmer virtuel agit sur les couleurs et les quatre valeurs attendues sont `26 0 0 0`. Ce contrôle porte sur la trame calculée.

## Préparer une palette sans changer la lumière

En **Conduite**, demande « Crée une palette orange à 100 % de rouge, 50 % de vert, sans bleu, avec le blanc à zéro en case 10 si elle est libre. Ne la rappelle pas. » La création fonctionne même avec un patch vide. Elle ne dépend ni de la sélection ni des valeurs actives du programmeur.

1. Lire `lanterne_presets` avec `first=10` et `count=1`. Vérifier qu’aucune couleur, palette ou valeur de la famille Color n’occupe la case. Certaines palettes non colorées sont absentes de cette vue. Le moteur vérifie aussi leur présence.
2. Relire `lanterne_status` en mode direct. À révision identique, reprendre les champs de cette lecture pour `lanterne_store_palette`.

```json
{"session":"exemple-a-remplacer","revision":7,"slot":10,"red":100,"green":50,"blue":0,"white":0}
```

3. Vérifier le reçu `applied`, la banque `palette`, la case, le mode et la nouvelle révision. Dans `lanterne_presets`, la case 10 porte maintenant `color_mode="rgbw"`. Les composantes `color_16bit` valent 65535, 32768, 0 et 0. Un rappel ultérieur mettra le blanc à zéro.
4. Pour préserver le blanc au rappel, **omettre** la clé `white` à la création. La case indiquera `color_mode="rgb"`, sans clé W dans `color_16bit`. Sur une palette RGBW avec W nul, le pupitre affiche **W0**. Les niveaux d’intensité restent indépendants de la palette.

Une création occupe une case G et trois ou quatre cases P libres. L’enregistrement explicite des composantes suit les règles de [Store Color](presets-surface.md#enregistrer-une-couleur-sur-une-case-libre). Il forme une seule étape d’annulation. Une case occupée, le mode Blind ou une révision périmée empêchent toute création. Si le reçu signale une sauvegarde suspendue après application, contrôler la case et la sauvegarde avant de poursuivre.

## Rappeler un preset et contrôler la sortie calculée

Avec l’[exemple SHEHDS 8CH A010](shehds-essais.md) fraîchement chargé, toutes les sorties désarmées et l’accès **Conduite**, demande à l’IA locale ce qui suit.

> Vérifie que le FID 1 est mon PAR 8 canaux en 1.010 et que son intensité est à zéro. Lis les banques de 1 à 10. Rappelle la palette G1 sur le FID 1 puis le niveau P3 sur le même appareil. Lis les canaux 10 à 17 de l’univers 1. Rappelle P1 pour revenir à zéro puis relis ces huit canaux.

Pour l’exemple, tu dois obtenir `[26,255,0,0,0,0,0,0]` puis `[0,255,0,0,0,0,0,0]`. Le rouge reste prêt derrière le gradateur. Le [mode 4 canaux](shehds-essais.md) utilise un gradateur virtuel et produit d’autres valeurs.

- `lanterne_presets` renvoie les cases occupées des trois banques dans l’intervalle demandé. `name` contient le libellé de la case ou une chaîne vide. Les noms sont des données du spectacle et n’ont aucune valeur de commande. Un même numéro peut exister dans chacune. `compatible_selected` compte les appareils compatibles dans la sélection au moment de la lecture. Pour parcourir les pages, avance à `last + 1` et vérifie la révision.
- Avant chaque `lanterne_preset`, renouvelle la paire avec `lanterne_status`. Si la révision a changé depuis la lecture des cases, relis-les. Le geste sélectionne le FID et rappelle la case en une seule modification annulable. Un rappel en mode aveugle peut laisser la sortie inchangée.
- `lanterne_dmx` attend une nouvelle trame pendant au plus 1,5 s. Les octets de `values` suivent l’ordre des adresses. `engine_ms` donne le temps moteur et `age_ms` l’ancienneté de la réception locale, sous 650 ms. Une trame manquante ou trop ancienne donne une erreur. La lecture conserve l’univers affiché et les sorties en place. `source` vaut `engine` et `physical_verified` reste faux, même si une liaison USB est armée. Seule une observation sur le banc peut confirmer l’allumage.

## Comprendre un projecteur éteint

En **Lecture**, demande par exemple « Vérifie le projecteur 1. Explique
son dimmer, ses canaux et la dernière trame USB disponible. Ne change
aucun réglage. » Le client appelle `lanterne_fixture_output` avec
`{"fid":1}`. Vérifie d’abord le modèle et le mode avec `lanterne_fixtures`.
Le FID est le numéro du projecteur dans le patch. Pour le PAR des exemples,
le FID est 1 et l’adresse est 10 sur l’univers 1.

La réponse donne `revision`, `engine_ms`, `universe`, `address`, `end`
et les octets `values` de cette plage dans l’ordre du câble. Le moteur
les recalcule au même instant que le dimmer virtuel éventuel.
Chaque entrée de `channels` donne la liste des adresses et des octets
dans l’ordre fort puis fin, même s’ils sont éloignés ou inversés,
ainsi que `bits` et le nombre entier `code`. Les adresses réservées
restent dans `values` sans devenir des commandes.

| Champ ou contrôle | Interprétation |
|---|---|
| `dimmer=physical` | `channels.DIM` possède sa propre adresse. `dimmer_zero` signale un code nul après conversion. |
| `dimmer=virtual` | Les émetteurs incluent déjà le gain `virtual_level_16bit`. `virtual_dimmer_zero` signale un gain nul. Aucune adresse DIM n’est inventée. |
| `dimmer=absent` | Le profil n’offre aucun dimmer physique ou virtuel. |
| `master_zero` | Le grand master `master_16bit` vaut zéro. Vérifier aussi les maintiens et les dérogations du spectacle. |
| `blind` | L’édition est en aveugle. Les octets décrivent le direct. |
| `emitters_zero` | Tous les canaux additifs connus dans ce mode sont à zéro. |

Ces constats sont réunis dans `checks`. Une liste vide ne prouve aucun
allumage. Pour comparer au simulateur ou au pilote, demande
`lanterne_usb_output` avec le même univers et la même plage, découpée
en lectures de 48 canaux au plus. Les lectures successives peuvent
différer pendant un fondu. Le mode choisi sur l’appareil, les fonctions
du shutter et les programmes internes restent à contrôler sur place.

La commande interne `AIFIXTURE <tag> <fid>` utilise les bornes de calcul
des [couches](couches-surface.md). Le pupitre refuse un dépassement de
ces bornes, une réponse tronquée ou une révision différente de celle
du relevé initial. `physical_verified` vaut toujours faux.

## Diagnostiquer la sortie USB en lecture seule

Sur le PAR à 1.010 en mode 8 canaux, demande à ton client IA de lire `lanterne_dmx` puis deux fois `lanterne_usb_output` à quelques centaines de millisecondes d’intervalle, avec les mêmes arguments.

```json
{"universe":1,"address":10,"count":8}
```

La lecture ne lance aucune recherche de port, aucun test de firmware et aucun dialogue RDM. Le nom du périphérique et les messages du pilote restent sur le pupitre. Le champ `state` aide à repérer l’étape atteinte.

| État | Ce qu’on sait |
|---|---|
| `no_link` ou `choose_port` | Aucune liaison ouverte. Le second cas indique que le pupitre possède une liste de ports. La liste peut dater d’une recherche précédente. |
| `disarmed`, `input`, `other_universe` | La liaison est désarmée, sert d’entrée ou vise un autre univers. Regarde `linked_universe`. |
| `waiting`, `fault` | Aucun envoi comptabilisé ou incident signalé dans `fault`. Regarde aussi les rejets `dropped` et les blocages `blocked`. |
| `unmanaged` ou `counters_only` | Liaison extérieure au panneau ou sortie directe Open DMX. Les compteurs restent disponibles. |
| `frame` | `values` contient les canaux demandés. `source=simulation` désigne une image en mémoire. `source=driver` désigne une trame USB Pro entièrement remise au pilote. |

Les autres états renvoient `values=null` et `frame_age_ms=null`. En état `frame`, `frame_age_ms` donne le nombre de millisecondes entières depuis la fin de l’écriture au pilote ou la mise en mémoire par le simulateur, au moment du relevé. Cet âge ne couvre pas la transmission de la réponse jusqu’au client. Une valeur élevée dès la première lecture justifie de vérifier le compteur. Pour comparer deux observations, vérifie que `generation`, `status_revision`, `mode`, l’univers et la plage sont identiques. `sent` est lu avec l’état de la liaison. Le compteur `frame_sent`, lu juste après avec la trame, peut déjà le dépasser. Si ce dernier reste fixe, la valeur peut être ancienne. Une nouvelle lecture ne force aucun envoi.

La révision décrit le spectacle à la lecture. La trame ne porte ni date civile ni révision d’origine. Un fondu ou un changement de cue peut donc donner des octets différents entre les lectures. Compare sur un état stable. Même si les compteurs avancent et que les valeurs concordent, `physical_verified` reste faux. Le câble DMX, la réception du PAR, son adresse, son mode et l’allumage se vérifient sur place.

## Préparer et relire une séquence

Pour un exercice hors ligne, ouvre une copie du spectacle d’exemple SHEHDS 8CH. Laisse les sorties désarmées. Après avoir vérifié le contenu du programmeur et accordé l’accès **Conduite**, tu peux demander à ton client IA ce qui suit.

> Liste les séquences. Si la 17 est libre, prépare le rouge à 10 % sur mon PAR avec G1 et P3. Enregistre la cue 1 de la séquence 17 avec une seconde de fondu et aucun délai. Prépare ensuite le bleu avec G3 et enregistre la cue 2.125 avec deux secondes de fondu et aucun délai. Montre-moi les deux cues sans lancer de GO.

`lanterne_sequences` commence au premier numéro supérieur ou égal à `first`. Pour lire une séquence, commence par `lanterne_cues` avec `from_cue` égal à `"0"`. Dans les deux listes, `next` désigne le premier numéro omis, à fournir tel quel pour la suite. La valeur JSON `null` termine la liste. Les états de lecture possibles sont `idle`, `running` et `held`. Une page de cues peut indiquer une cue en cours qui se trouve sur une autre page.

Les numéros de cue sont des **chaînes** sans signe ni zéros inutiles. Utilise `"0.001"`, `"2.125"`, `"9999.999"` ou un entier de `"1"` à `"65535"`. Le curseur `"0"` est réservé à la lecture. Les décimales ont trois chiffres au maximum. Pour un numéro entier, écris `"2"` et évite `"2.0"`. Le lecteur expose les temps en millisecondes, le suivi, les noms et l’éventuelle cue MadMapper. `absolute_count` et `relative_count` comptent séparément les valeurs explicites. Un paramètre peut figurer dans les deux couches. L’héritage et le contenu des recettes non matérialisées ne sont pas ajoutés.

`lanterne_store_cue` enregistre toutes les valeurs actives du programmeur, même hors sélection. Vérifie le mode aveugle avant l’opération. Une case occupée ou un programmeur sans valeur active entraînent un refus. Le geste laisse le programmeur en place et ne lance aucune séquence. L’enregistrement de la cue se défait avec **Undo**. La sauvegarde du spectacle suit les réglages du pupitre.

Vérifie `revision` et le champ texte `transport_stamp` avant de réunir les pages d’une séquence. Un GO manuel ou une transition automatique peuvent faire avancer la lecture à révision constante. La lecture n’immobilise pas la séquence. Après un GO, une pause ou un arrêt, relis l’état effectif. Un ordre sans réponse ne doit jamais être rejoué automatiquement.

## Vérifier la piste avant un GO, une pause ou un arrêt

1. Demande `lanterne_status` avec `{"sequence":17}` pour préparer un geste sur la séquence 17. Examine `target_track`, sa cue courante, la suivante et son état. Cette lecture ne déplace aucune piste du pupitre. Avec `{}`, le résultat contient `displayed_tracks` et seuls les numéros présents sur ces deux pistes sont utilisables pour la conduite.
2. Si la piste et l’action correspondent à ta demande, transmets directement les champs `session` et `revision` de ce statut à `lanterne_playback` avec le même numéro de séquence. Utilise `go`, `pause` ou `off`. Une séquence absente reste indisponible.
3. En cas de refus pour lecture modifiée, demande un nouveau statut ciblé et réévalue l’action. Si la réponse indique que le GO est déjà appliqué avec une confirmation vidéo impossible, contrôle le départ lumière et la destination vidéo séparément. Relis la position de lecture sans répéter le GO.

Le pupitre conserve le compteur exact `transport_stamp` de la piste au moment du relevé. Le moteur le compare dans le même tour que l’ordre de lecture. Une avance manuelle, un Follow, le timecode ou un arrêt suivi d’un retour sur la même cue peuvent invalider l’ordre sans changement de révision. L’avance d’une autre séquence conserve la validité du relevé si le reste du contexte est identique. Une lecture des cues ou du catalogue ne renouvelle jamais l’autorisation.

## Lire les projecteurs et vérifier un ajout

`lanterne_fixtures` classe les FID par ordre croissant. `offset` indique combien de projecteurs sauter, même si les FID sont espacés. Commence par zéro et reprends `next` jusqu’à la valeur JSON `null`. La page contient par défaut 20 éléments. `total` compte tous les appareils de la révision lue. Si `revision` change, reprends la liste depuis le début pour ne pas mélanger deux états du spectacle.

Les champs `name`, `manufacturer`, `fixture_type` et `mode` reprennent uniquement les mentions enregistrées. Une chaîne vide indique une information absente. Un appareil dont on a remplacé le profil peut conserver seulement son nom. Pour un appareil importé d’une scène, le nom et le mode restent disponibles si la scène les indique. Un gradateur sur un canal ne suffit pas à identifier un modèle.

Pour atteindre une page éloignée, le pupitre retient en mémoire les FID déjà parcourus pendant cette activation et à cette révision. Il relit les descriptions demandées. Chaque appel s’arrête après 64 blocs moteur au maximum, chacun de 1 à 64 appareils, ou après huit secondes. Si le message donne la progression de l’index, redemande la même page de lecture. Aucun résultat partiel n’est présenté comme une page complète.

`lanterne_patch` relit toujours le patch entier avant de préparer un ajout. Si la lecture est incomplète, si l’autorisation expire pendant le contrôle ou si un seul appareil dépasse l’univers 16, aucun ajout ne part. En cas de succès, le reçu contient `applied`, `revision`, la liste `fids` et une entrée par appareil dans `addresses`. Chaque entrée précise `fid`, `universe`, `address` et `end`, dernier canal inclus. Deux gradateurs d’un canal à partir de 15.512 occupent 15.512 et 16.001. À partir de 16.512, tout le lot est refusé.

## Échange

Avec la révision [2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning), un client peut commencer directement par une lecture. Chaque requête porte sa version et ses capacités dans [`params._meta`](https://modelcontextprotocol.io/specification/2026-07-28/basic). L’identité du client est facultative. Elle n’accorde aucun droit.

```json
{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"_meta":{"io.modelcontextprotocol/protocolVersion":"2026-07-28","io.modelcontextprotocol/clientCapabilities":{}},"name":"lanterne_status","arguments":{}}}
```

Les mêmes métadonnées permettent de demander `server/discover` et `tools/list`. Les vingt-quatre outils tiennent dans une page. Ces deux résultats portent `ttlMs=0` et `cacheScope="private"`. Les résultats modernes portent `resultType="complete"` et l’identité du serveur. `ping` a disparu de cette révision. Voir les [changements officiels](https://modelcontextprotocol.io/specification/2026-07-28/changelog).

Les quatre variantes antérieures commencent par `initialize`, puis le client attend la réponse et envoie la notification `notifications/initialized` sans identifiant. Une demande d’initialisation pour une version inconnue propose `2025-11-25` au client. `ping` reste disponible dans cet échange.

| Révision | Particularité vérifiée |
|---|---|
| [2025-11-25](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle) | Initialisation avec version, capacités et identité du client |
| [2025-06-18](https://modelcontextprotocol.io/specification/2025-06-18/server/tools) | Dès cette date, l’objet de succès figure dans `structuredContent` et dans le bloc texte JSON |
| [2025-03-26](https://modelcontextprotocol.io/specification/2025-03-26/basic) | Seule variante avec lots JSON-RPC, limités ici à huit messages après une [initialisation individuelle](https://modelcontextprotocol.io/specification/2025-03-26/basic/lifecycle). Les opérations restent indépendantes |
| [2024-11-05](https://modelcontextprotocol.io/specification/2024-11-05/server/tools) | Texte JSON et définitions sans annotations |

Une requête moderne de version inconnue reçoit `-32022` avec `requested` et `supported`. Un outil inconnu ou une enveloppe de paramètres mal formée reçoit `-32602`. Une erreur de validation des arguments d’un outil connu ou un refus public du pupitre donne `isError=true` avec un texte explicatif. Une erreur interne ou une réponse inexploitable donne `-32603`, sans détail privé. Voir la [distinction des erreurs MCP](https://modelcontextprotocol.io/specification/2026-07-28/server/tools).

## Limites et contrôle

Le [transport stdio](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/stdio) accepte des lignes terminées par LF ou CRLF, 64 Kio au plus en entrée et 512 Kio en sortie, fin de ligne comprise. Dans un lot la capacité de réponse est répartie entre les messages. Les lignes trop longues sont consommées jusqu’à leur fin. Une ligne inachevée à la fermeture, des clés répétées, des valeurs non finies ou un JSON de profondeur supérieure à 32 sont refusés. Un entier occupe au plus 256 caractères et un identifiant texte 1 024 caractères.

Les appels au pupitre sont séquentiels. La file contient huit lignes au maximum, puis la lecture attend une place. Le quota par processus démarre à 32 appels et se reconstitue à 32 appels par seconde jusqu’à ce plafond. Une [annulation](https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns/cancellation) lue avant le traitement d’un appel le retire de la file. Si l’appel est déjà parti, son effet peut subsister même lorsque le serveur retient sa réponse. Une réponse en cours d’écriture peut encore parvenir au client. À la fin du flux, le serveur termine les messages complets reçus. L’adaptateur doit borner lui-même son attente.

Depuis la racine, `python3 -B tests/mcp_server.py -v` utilise des sous-processus et un faux pupitre en mémoire. Le test vérifie les variantes du protocole, les entrées invalides, les annulations, le remplacement simulé du spectacle à révision identique, les limites et l’écriture des réponses avant fermeture du flux. Il ne sollicite aucune sortie lumière.

`python3 -B tests/mcp_link.py -v` vérifie le transport local. Après compilation du moteur en mode release, `python3 -B tests/mcp_desk.py -v` lance un pupitre masqué, un spectacle temporaire et un vrai processus stdio. Les essais couvrent les vingt-quatre outils, les droits, le double GO, l’expiration, les changements de contexte, la coupure USB simulée et la perte d’un reçu. Le moteur vérifie aussi les noms après remplacement d’un profil et les adresses de part et d’autre d’une frontière d’univers. La lecture de 6 912 projecteurs et les réponses tardives sont simulées avec une horloge contrôlée. Un scénario part du patch vide, ajoute le PAR SHEHDS à l’adresse 1.010, programme deux cues et vérifie chaque octet du moteur et du tampon USB simulé après deux GO et un OFF. Le premier rechargement est refusé tant que le pupitre attend deux reçus. Après leur arrivée, une nouvelle demande restaure les deux cues, le noir et la sortie désarmée. Les essais ne pilotent aucun boîtier physique.
