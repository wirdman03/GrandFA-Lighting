# Catalogue de paramètres OSCQuery

Le module `ui/query_catalog.py` lit un arbre OSCQuery et contrôle les valeurs proposées. Il fonctionne sans Tk, sans dépendance externe et sans émission de message OSC. Il ne recherche aucun appareil. Le code qui l’intègre doit distinguer l’adresse HTTP fournie par l’opérateur, les métadonnées déclarées et la destination autorisée pour le contrôle.

## Références et périmètre

La [proposition OSCQuery de Vidvox](https://github.com/Vidvox/OSCQueryProposal) décrit l’arbre JSON, la demande d’identité, les types, les droits et les plages. La [spécification OSC 1.0](https://opensoundcontrol.stanford.edu/spec-1_0.html) définit les adresses, les chaînes, les nombres et les balises sans données d’argument. Ce module en couvre un sous-ensemble scalaire.

L’éditeur de [MadMapper](https://madmapper.com/madmapper/features) mentionne OSCQuery parmi ses capacités. La cible du projet reste **MadMapper 5.6.6**. Les deux contrôles de référence reprennent le guide OSC Channels, pages 2, 4 et 5, identifié dans la [matrice M1](couverture.md). Le catalogue examine aussi les autres chemins publiés par un arbre. Ces essais portent sur des données fictives. Aucune lecture d’une instance de MadMapper en fonctionnement ni qualification de cette version n’est revendiquée.

| Chemin de référence | Type | Domaine de référence |
|---|---|---|
| `/cues/selected/cues/start_by_number` | `i` | 1 à 65 536 dans la banque sélectionnée |
| `/surfaces/selected/opacity` | `f` | 0 à 1 sur la surface sélectionnée |

Le mot `selected` désigne un contexte qui peut changer dans l’application. Le chemin ne suffit donc pas à identifier une banque ou une surface immuable. La compatibilité de ces deux chemins dans le simulateur historique reste décrite dans [Profils](profils.md).

## API Python

`parse(tree, host_info=None, *, ip=None, port=None)` analyse hors ligne des documents JSON fournis en texte ou en octets UTF-8. Les coordonnées HTTP sont toutes deux facultatives et doivent être fournies ensemble. `fetch(ip, port, *, timeout=2.0)` effectue une lecture HTTP synchrone. L’appeler hors du fil d’affichage. Les erreurs de lecture de l’arbre ou de validation lèvent `ValueError`.

Les deux fonctions renvoient un `Catalog` immuable. `catalog.entries` est une table en lecture seule indexée par chemin complet. `catalog.host` donne les données d’identité.

```python
from ui.query_catalog import parse, validate_text

document = b'{"FULL_PATH":"/","CONTENTS":{"opacity":{"FULL_PATH":"/opacity","TYPE":"f","ACCESS":3,"RANGE":[{"MIN":0,"MAX":1}]}}}'
catalog = parse(document)
entry = catalog.entries["/opacity"]
assert entry.writable
assert validate_text(entry, "0.25") == 0.25
assert not catalog.host.verified
```

Chaque entrée expose `path`, `kind`, `access`, `minimum`, `maximum`, `values`, `description`, `unit`, `extended_type`, `critical`, `current`, `writable` et `reason`. `values` contient le tuple des valeurs discrètes autorisées ou `None`. Une méthode hors profil, en lecture seule ou dont la plage ne peut être interprétée demeure visible avec `writable=False` et une explication. Un nœud de conteneur sans méthode n’a pas d’entrée propre.

Le champ `current` indique la valeur scalaire `VALUE` observée lors de la lecture, si les droits autorisent cette consultation. Il vaut `None` en cas d’absence, de format illisible ou hors profil, ou pour une impulsion. Zéro, faux et la chaîne vide sont des observations valides. Le module ignore ce champ pour comparer les contrats d’écriture. Il ne le copie pas dans une commande et ne le sauvegarde pas.

**`writable` indique la compatibilité de la méthode et de ses métadonnées.** Il ne garantit ni l’identité du serveur, ni son autorisation, ni la disponibilité du transport. Le champ `critical` signale une exigence de livraison dont le transport devra tenir compte.

## Valeurs et contraintes

`validate(entry, value)` vérifie une valeur Python typée. `validate_text(entry, text)` analyse une saisie puis applique les mêmes contrôles. Le résultat est une valeur Python prête à être encodée. Aucune commande n’est construite ou envoyée ici.

| Balise | Valeur et saisie |
|---|---|
| `i` | Entier signé de −2 147 483 648 à 2 147 483 647. Signe facultatif, chiffres décimaux ASCII. |
| `f` | Nombre fini représentable en flottant 32 bits. Point décimal et notation scientifique acceptés. Le résultat est arrondi au format OSC. |
| `T` ou `F` | Booléen. Les deux balises sont interchangeables. Saisies 1/0, vrai/faux, oui/non, true/false ou T/F. À l’encodage, choisir la balise selon la valeur, sans octets d’argument. |
| `s` | Chaîne ASCII imprimable de 0 à 1 024 caractères. Les espaces sont conservés. Les contrôles et le caractère nul sont refusés. |
| `I` | Balise OSC Infinitum, interprétée comme une impulsion par ce profil. Saisie vide ou valeur Python `None`. Aucun octet d’argument. |

Le masque `ACCESS` vaut 0 pour aucun accès, 1 pour lecture, 2 pour écriture et 3 pour lecture et écriture. En l’absence de ce champ, le module reprend l’hypothèse d’écriture de la proposition OSCQuery. La lecture est aussi présumée lorsque `VALUE` figure sur le nœud ou que cette extension est annoncée par le serveur.

Une plage peut être absente, nulle, fournie directement ou contenue dans un tableau à un élément. `MIN` et `MAX` sont des bornes numériques inclusives. `VALS` peut contenir de 1 à 1 024 valeurs. Les bornes et la liste doivent être cohérentes. Une paire de choix qui devient identique au format OSC est refusée. Les bornes sont contrôlées avant l’arrondi du flottant. La représentation 32 bits exacte de chaque borne reste acceptée après conversion. Le module refuse les dépassements au lieu de forcer une valeur limite.

L’écriture cible un chemin absolu ASCII imprimable de 1 024 caractères au maximum. Les segments vides, `.` et `..` sont exclus. L’espace et les caractères `# * , ? [ ] { }` sont interdits dans les noms de méthodes. Les chemins à motifs ne peuvent donc pas désigner involontairement plusieurs contrôles. Les [signatures de deux à quatre réels](osc-arguments.md) sont interprétées séparément. Les tableaux OSC, les mélanges de types, les symboles, les couleurs codées par la balise `r`, les blobs et les surcharges restent hors du profil. Les métadonnées d’extension inconnues ne donnent lieu à aucune action.

## Identité et actualisation

La lecture HTTP effectue `GET /` puis `GET /?HOST_INFO` sur la seule adresse numérique et le seul port demandés. IPv4 et IPv6 littérales sont acceptées, sans nom DNS, zone ni URI. Les adresses indéfinies et multicast sont exclues, ainsi que les plages IPv4 0/8 et 240/4, y compris dans les adresses IPv6 à IPv4 intégrée de type `::ffff:`. Le port est un entier de 1 à 65 535. Aucune découverte, redirection, utilisation d’un proxy ou connexion vers une adresse annoncée dans la réponse n’a lieu.

`host.ip` et `host.port` sont les coordonnées HTTP choisies. `name`, `osc_ip`, `osc_port` et `transport` décrivent la déclaration du serveur. Un document d’identité valide peut omettre l’adresse OSC ou le port. Les valeurs HTTP correspondantes servent alors de référence. Le transport par défaut est UDP. TCP peut être déclaré. Une réponse absente ou illisible laisse l’arbre consultable. L’identité reste également non vérifiée sans nom, sans coordonnées HTTP associées ou si l’adresse OSC annoncée diffère de l’adresse interrogée. `host.reason` explique ce cas.

**`host.verified` vérifie la cohérence des déclarations. HTTP n’authentifie pas le serveur.** Un hôte qui change tout en reproduisant les mêmes métadonnées n’est pas distinguable avec cette méthode.

`compare(old, new)` renvoie `same_host`, `reason` et `changes`. L’identité compare les coordonnées HTTP et OSC, le nom et le transport. Deux identités inconnues ne sont jamais considérées comme égales. La table `changes` couvre l’union des chemins. Un motif vide indique une ancienne méthode toujours compatible sur la même identité déclarée. Les ajouts, absences, changements de type, droits, bornes, choix, unités, type étendu ou exigence de livraison demandent une nouvelle vérification. La permutation des choix, le passage de T à F et un changement de description ou de valeur instantanée ne rompent pas le contrat. Aucun renommage n’est déduit automatiquement.

## Limites et essais

- Le délai réseau commun aux deux requêtes vaut 2 secondes par défaut, strictement positif et limité à 10 secondes. Les lectures successives partagent la même échéance, y compris lors d’une réponse fragmentée.
- HTTP/1.0 et HTTP/1.1, statut 200, type `application/json`, sans compression. Longueur explicitement déclarée, corps délimité par fermeture ou transfert `chunked`. Chaque en-tête est limité à 16 Kio. Le volume brut de chaque réponse est borné à la limite de son document plus 80 Kio, en-tête et découpage compris.
- L’arbre est limité à 1 Mio et l’identité à 64 Kio. L’arbre accepte 4 096 nœuds racine comprise et 32 niveaux sous la racine. Les métadonnées JSON restent limitées à 72 niveaux et 131 072 éléments. Les clés dupliquées, nombres non finis et incohérences de structure sont refusés.
- `python3 -B tests/query_catalog.py` exécute les contrôles hors écran. Les seuls serveurs du banc écoutent sur `127.0.0.1` et des ports éphémères. Le banc borne également la destination des connexions à son propre serveur. Les essais couvrent les deux chemins de référence, la précision OSC, les documents incohérents, les changements de contrat, les refus HTTP, l’identité indisponible, la fragmentation et les échéances.
