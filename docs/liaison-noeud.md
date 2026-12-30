# Relier une réplique passive du journal

La [procédure de lancement](noeuds.md) utilise `tools/nodes.py`. La passerelle et chaque réplique communiquent par une liaison TLS 1.3 à authentification mutuelle. Le [module de transport](../tools/node_transport.py) reste inactif à l’import. Il ne recherche aucun hôte et ne s’enregistre dans aucun service de démarrage.

**Le journal complet circule entre ces deux postes.** Choisis des machines de confiance et un réseau privé maîtrisé. Le destinataire peut lire le journal. La liaison ne fournit ni sauvegarde durable, ni reprise automatique du direct. Seule la passerelle décide de la [majorité et du droit d’émettre](quorum.md). Un succès de transport n’accorde aucun droit de sortie.

## Préparer une association

Crée séparément les associations 1, 2 et 3 sur un support protégé. Utilise trois dossiers neufs et un point d’écoute distinct par réplique. Choisis des hôtes indépendants pour que la perte d’une machine ne retire pas plusieurs voix. Le contrôle local peut distinguer les adresses et les identités. Il ne peut pas vérifier l’indépendance physique des machines.

Chaque création établit une autorité réservée à cette paire et prépare les deux dossiers suivants.

| Dossier | Destination et rôle |
| --- | --- |
| `noeud/` | À remettre uniquement à la machine qui reçoit le journal. Elle écoute sur sa propre IPv4 et sur le port choisis. |
| `passerelle/` | À remettre uniquement à la passerelle. Elle se connecte à cette réplique. Garde les trois dossiers de passerelle séparés. |

Chaque dossier contient exactement les cinq fichiers utiles à son rôle. `liaison.json` indique le numéro et l’adresse. `ca.pem` contient l’autorité publique. `identite.crt` et `identite.key` constituent l’identité locale. `pair.crt` est le certificat public exact attendu de l’autre poste. Chaque rôle fonctionne sans accéder à l’autre dossier.

- Transfère **le dossier du seul rôle concerné** par un moyen protégé et contrôle son destinataire. Ne place pas les clés, les dossiers ou leurs archives dans un dépôt, un spectacle ou un rapport de diagnostic.
- Sur macOS et Linux, réserve le dossier au propriétaire et les fichiers à son seul compte, par exemple avec les permissions `0700` et `0600`. Sur Windows, prépare au préalable un emplacement dont les autorisations NTFS limitent l’accès à l’opérateur. Le module n’installe ni règle d’accès ni certificat système.
- La clé de signature reste dans le dossier temporaire de création. Ce dossier est retiré à la fin du traitement. Cette suppression ne constitue pas un effacement physique garanti. Utilise un support chiffré dès la création.
- Par défaut, les certificats durent sept jours. La plage admise va de un à trente jours. Vérifie l’heure des deux systèmes avant le raccordement. Pour renouveler ou remplacer une identité compromise, arrête l’écoute, génère une nouvelle paire et remplace les deux dossiers par un transfert protégé. La fermeture d’une session n’inscrit pas son certificat sur une liste de révocation.

### Description locale

Exemple de fichier de passerelle pour une association de laboratoire sur la même machine.

~~~json
{"version":1,"role":"passerelle","slot":1,"host":"127.0.0.1","port":18601}
~~~

Les cinq champs sont les seuls admis. Le numéro `slot` vaut 1, 2 ou 3. Le rôle vaut `noeud` ou `passerelle`. Les bornes du port sont 1 024 et 65 535. La seule adresse de boucle admise est `127.0.0.1`. Les autres adresses autorisées appartiennent à `10.0.0.0/8`, `172.16.0.0/12` ou `192.168.0.0/16`, hors adresses extrêmes de ces trois blocs. Choisis une adresse unicast affectée à la machine sur son sous-réseau réel. Le module ne déduit pas les préfixes locaux et ne change aucune interface. Aucun nom DNS ni adresse générique n’est accepté.

Le contrôle local refuse les champs inconnus ou répétés, les numéros ou versions incompatibles, les fichiers spéciaux, les liens symboliques des fichiers et du dossier final, les fichiers comportant plusieurs liens physiques et les tailles excessives. Le JSON est limité à 2 048 octets, chaque fichier d’identité à 65 536 octets. Le nom du programme et ses arguments ne figurent jamais dans cette description.

## Contrat Python

Python 3.11 ou plus récent avec prise en charge de TLS 1.3 et d’ALPN suffit pour la liaison. La création hors ligne utilise également l’exécutable OpenSSL local et les gabarits de [création des certificats d’équipe](../tools/team_certificates.py). Les autorités et identités de collaboration restent indépendantes.

| Appel | Effet |
| --- | --- |
| `create(directory, host, port, slot, days=7)` | Crée uniquement un dossier neuf, ses deux rôles et une autorité dédiée. Renvoie le chemin du dossier. Aucune écoute. |
| `load(path, role, slot=None)` | Lit le JSON indiqué par `Path` et les quatre fichiers voisins. Vérifie le rôle et le numéro demandé. Renvoie une `Association` immuable. |
| `validate_set(paths)` | Contrôle trois associations de passerelle numérotées de 1 à 3. Exige trois couples IP et port distincts, trois autorités et six identités distinctes. Renvoie les associations dans l’ordre des numéros. |
| `Server(engine, config).start()` | Ouvre explicitement une seule écoute IPv4. `engine` est un chemin local vers le binaire Lanterne choisi par l’opérateur. `config` est le chemin du JSON du nœud ou une association prévalidée. Renvoie le serveur. |
| `server.address`, `server.stats()` | Indiquent le point d’écoute et un instantané des compteurs. `active` signale une réplique en cours, `started` les processus démarrés, `refused` les refus, `requests` les réponses terminées et `failed` les sessions interrompues sur erreur. |
| `server.revoke()` ou `server.close()` | Interrompt l’écoute et la session, puis attend la fermeture. Le même objet ne peut plus redémarrer. `server.stopped` et `server.failed` sont des événements, ce dernier signalant un incident local de service ou de fermeture. |
| `client(config, stdin=None, stdout=None)` | Relie le flux binaire d’entrée au canal authentifié et écrit les seules réponses du protocole sur le flux binaire de sortie. Renvoie 0 pour une fin locale normale ou `QUIT` et 1 pour une perte de liaison ou une incohérence. Aucune reconnexion automatique. |

`Association.slot`, `.host`, `.port`, `.directory` et `.role` reprennent le contexte local. `.fingerprint` est l’empreinte SHA-256 en hexadécimal minuscule du certificat distant attendu, calculée sur son encodage DER. `.identity` et `.authority` identifient le certificat local et l’autorité. Compare les empreintes attendues par un canal de confiance. Passer une association déjà chargée demande une nouvelle lecture et un contrôle d’identité avant l’ouverture. Le contrôle local ne sonde aucun autre poste. La validation de la chaîne et de l’identité distante intervient à la connexion.

Les deux extrémités limitent la négociation à [TLS 1.3](https://www.rfc-editor.org/rfc/rfc8446.html). Le contexte [SSL de Python](https://docs.python.org/3.11/library/ssl.html#ssl.SSLContext) exige un certificat du pair et utilise seulement l’autorité sélectionnée. Chaque extrémité compare le certificat reçu au contenu exact de `pair.crt` et vérifie les [noms alternatifs du certificat](https://docs.openssl.org/3.0/man5/x509v3_config/#subject-alternative-name). Le nœud présente son IPv4 et `noeud-N.journal.lanterne.invalid`. La passerelle présente `passerelle-N.journal.lanterne.invalid`. Ces noms identifient les rôles sans résolution DNS. Le protocole [ALPN](https://www.rfc-editor.org/rfc/rfc7301.html) attendu est `lanterne-journal/1/N` avec le numéro de l’association. Le serveur ne délivre aucun ticket de reprise et les sessions TLS reprises sont refusées.

## Durée d’une session

Une seule connexion à la fois peut utiliser une association. Une tentative concurrente ne remplace jamais le premier canal. Après authentification, le serveur démarre exactement `<binaire local> --journal-node` dans un nouveau dossier temporaire. Le seul programme lancé par le service est celui choisi localement. Aucun chemin, argument, interpréteur de commandes ou ordre d’appareil n’est fourni par le poste distant. Le moteur démarre vide et son flux d’erreur ne rejoint pas la liaison. La gestion du processus et de ses deux canaux repose sur [subprocess](https://docs.python.org/3.11/library/subprocess.html#subprocess.Popen).

Le client est prévu pour un processus consacré à une seule liaison. Les canaux par défaut sont `sys.stdin.buffer` et `sys.stdout.buffer`, raccordés par la passerelle avant tout échange. Le transport utilise directement les descripteurs des tubes. Aucun autre lecteur, tampon prérempli ou message de console ne doit partager ces canaux. La surveillance de l’entrée permet de détecter la disparition de la liaison alors que la passerelle n’écrit plus. Les [descripteurs Unix](https://docs.python.org/3.11/library/select.html#select.select) et les tubes Windows emploient des mécanismes distincts. Sur Windows, le module consulte les [octets disponibles](https://learn.microsoft.com/en-us/windows/win32/api/namedpipeapi/nf-namedpipeapi-peeknamedpipe) et borne les écritures au moyen du [mode sans attente du tube](https://learn.microsoft.com/en-us/windows/win32/ipc/named-pipe-type-read-and-wait-modes).

Le contenu applicatif suit le [protocole binaire de la réplique](journal-node.md). Aucun préambule, marqueur de longueur supplémentaire ou acquittement de transport n’est inséré. L’en-tête est imprimable, terminé par LF et limité à 4 096 octets, LF inclus. `PREPARE` et `SYNC` transportent exactement le nombre d’octets déclaré, dans la limite de 32 Mio. Le transfert se fait par morceaux d’au plus 64 Kio. Le moteur vérifie le journal et la passerelle compare son écho. `COMMIT`, `ABORT`, `STATUS`, `EXEC`, `TICK`, `FRAME` et `QUIT` suivent la même discipline d’une requête puis une réponse. `FRAME` renvoie 1 024 chiffres hexadécimaux majuscules. Le transport contrôle la forme des commandes de lecture, dont `HOLDSEQ` et les deux formes de `EXEC … MOVE`. Le moteur valide leurs valeurs.

| Limite | Valeur |
| --- | --- |
| Négociation | 5 secondes pour la connexion du client et 5 secondes pour la négociation côté serveur |
| Sans requête | 300 secondes |
| En-tête | 2 secondes pour le premier fragment TLS une fois la socket lisible, puis 2 secondes pour compléter l’en-tête |
| Requête et réponse après l’en-tête | 2 secondes, portées à 12 secondes pour le transfert et l’écho d’un instantané |
| Session | 12 heures au plus et dans la validité des identités |
| Tentatives de connexion | 10 par seconde avec une réserve de 10 |
| Requêtes par liaison | 4 096 par seconde avec deux secondes de réserve |
| Budget par liaison | 64 Mio par seconde avec deux secondes de réserve. Chaque requête réserve deux en-têtes de 4 096 octets et deux fois la taille déclarée pour le corps et son écho. |

Les échéances du transport sont des plafonds. La passerelle peut retirer une voix bien plus tôt. Une transmission fragmentée ne renouvelle pas le budget d’une requête. Un en-tête ambigu, un ordre étranger au protocole, un débit excessif ou un délai dépassé provoque la fermeture du canal. Une réponse `ERR` valide de la réplique est transmise telle quelle.

Une fermeture interrompt les attentes, termine l’entrée du moteur, vide ses sorties et attend sa fin. Si le moteur local ne se termine pas à temps, le serveur arrête uniquement ce processus. Une nouvelle connexion crée une réplique vide. **Un ordre sans réponse peut déjà avoir été exécuté.** Le transport ne rejoue rien. Après une interruption, l’application de la passerelle doit décider de la réintégration, du rattrapage et de la comparaison des trames avant de compter à nouveau cette voix.

## Contrôle isolé

Le banc de liaison exige le moteur optimisé et OpenSSL pour ses identités jetables. Il crée et retire un dossier privé sous le répertoire temporaire choisi par le laboratoire. Prépare `.tmp` comme espace de travail local exclu du suivi de versions. Les écoutes de test utilisent uniquement `127.0.0.1` et un port attribué par le système avec `test_port=True`.

~~~sh
TMPDIR="$PWD/.tmp" python3 -B tests/node_transport.py -v
~~~

Les scénarios vérifient trois liaisons indépendantes, la préparation, la publication, le rattrapage, les trames, la fragmentation, les retards, les refus d’accès, la révocation au repos, la disparition du moteur et la réouverture sans état résiduel. Ils n’envoient aucun niveau DMX et ne qualifient ni un réseau physique ni le comportement de plusieurs machines réelles.
