# M3 et M4 · Entrées, renvois et retour à la conduite

Une route délègue un attribut précis d’un projecteur à une source identifiée. `ROUTES` montre le dernier niveau, la source qui a la main et le temps écoulé depuis ce niveau. Une perte provoque un fondu vers ce que produisent les autres sources et la conduite à cet instant.

Les règles de choix et de restitution appartiennent à Lanterne. Les [essais MadMapper](madmapper.md) utilisent un pair simulé. La [matrice de couverture](couverture.md) distingue les fonctions documentées des essais restant à faire sur matériel.

Pour préparer jusqu’à 8 192 routes d’un seul geste, utiliser les [entrées de pixels](entrees-pixels.md) sur une sélection directe. La déclaration des routes reste indépendante des sockets.

## Exemple sans émission

Sur un spectacle vide, ces commandes créent deux entrées candidates pour le panoramique 16 bits d’un projecteur de l’univers 1. La source Art-Net lit les canaux 511 et 512 de l’univers 2. La source sACN lit les canaux 1 et 2 de l’univers 3. Un renvoi extérieur de l’univers 1 vers le 4 est déclaré pour le contrôle des boucles.

```text
PATCH 1 1 1 PAN16
ROUTE 1 PAN ARTNET 5 2 511 80
ROUTE 1 PAN SACN 11223344556677889900AABBCCDDEEFF 3 1 110 HOLD 1000 FADE 300
FORWARD 1 4
ROUTES 0 42
```

En l’absence de paquet, les deux routes sont armées et le panoramique reste à la conduite. Avec ce spectacle, `FORWARD 4 2` doit être refusé. Le chemin irait de l’entrée 2 à la sortie 1, puis aux univers 4 et 2.

Une source nommée perdue peut aussi être [réarmée avec une montée progressive](repli-video.md). La durée est propre à cette reprise. Elle ne modifie ni le maintien ni la durée du retour enregistrés avec la route.

## Configurer une route

```text
ROUTE projecteur attribut protocole source univers canal rang [HOLD ms] [FADE ms]
UNROUTE projecteur attribut protocole source
REARM projecteur attribut protocole source
FORWARD amont aval
UNFORWARD amont aval
ROUTES début requête
```

| Protocole | Source | Univers d’entrée | Priorité de la dernière valeur |
|---|---|---|---|
| `ARTNET` | Numéro local de 1 à 65 535 | 1 à 32 768 | 100 |
| `USB` | Numéro local de 1 à 65 535 | 1 à 32 768 | 100 |
| `SACN` | CID de 32 chiffres hexadécimaux, non nul et différent du CID local | 1 à 63 999 | 0 à 200 |
| `VIDEO` historique | Aucune identité configurée | 1 à 32 768 | 100 |

L’identité sert au routage. Elle ne prouve pas l’origine d’un paquet. Les univers sont numérotés à partir de 1 dans les commandes. Un univers patché en sortie est interdit à l’entrée, même sur un autre protocole. Le canal désigne le premier octet de la valeur. Une valeur fine utilise deux canaux consécutifs, poids fort puis poids faible. Le dernier premier canal possible est donc 511. Le profil du projecteur détermine la largeur. Une valeur sur un octet est multipliée par 257.

Le rang local va de 0 à 255. `HOLD` règle la durée de maintien de 25 à 10 000 ms, par défaut 250. `FADE` règle le retour de 0 à 10 000 ms, par défaut 500. Les deux options sont indépendantes. Si les deux figurent dans une commande, écrire `HOLD` avant `FADE`.

Une nouvelle commande `ROUTE` sur la même combinaison projecteur, attribut, protocole et identité remplace la configuration précédente et attend un nouveau paquet. `UNROUTE` la retire. `REARM` efface l’échantillon et le compteur de cette seule route. Après une perte, utiliser `REARM` pour reprendre la réception sur la même configuration. Le réarmement individuel coupe aussi le reste d’un éventuel fondu de restitution. Pour [réarmer une matrice](entrees-pixels.md), le pupitre attend la fin du fondu. Dans les deux cas, le [contrôle de séquence du transport](net-dmx.md) reste actif. Un ancien paquet écarté par la socket ne peut réveiller une route réarmée.

La commande historique `VIDEO projecteur attribut univers canal` demeure compatible avec les sauvegardes existantes. Elle reste exclusive de toute `ROUTE` sur le même attribut et se réarme avec `REARM projecteur attribut`. Les colonnes de l’éditeur indiquent `VIDEO`, source `-` et rang conventionnel 0.

## Lire l’état et comprendre la priorité

Le moteur évalue séparément chaque attribut. Il choisit dans cet ordre le rang local le plus élevé, puis la plus forte priorité réseau du dernier niveau accepté, puis le protocole dans l’ordre sACN, USB, Art-Net. À protocole égal, le plus grand numéro local ou le plus grand CID dans l’ordre des octets l’emporte. La date de la dernière trame ne départage pas les égalités.

`owner=1` indique que cette source occupe le premier rang actif du mélange d’entrées pour cet attribut et qu’aucune valeur absolue du programmeur en direct, de la [classe SUPER](priorites.md), du maintien PARK ou du repérage HIGHLIGHT ou LOWLIGHT ne la masque. Pendant son fondu, elle conserve ce statut jusqu’à l’échéance. Une couche inférieure peut donc contribuer au résultat tout en ayant `owner=0`. Le calcul tient compte des sources des autres pages. Un réglage relatif, un parent, une correction, un groupe inhibé ou le master peuvent encore modifier la valeur finale. `TRACE projecteur attribut` donne le propriétaire et le niveau calculé au point de sortie.

La [reprise des sources concurrentes](reprise-sources.md) détaille le suivi des paquets courts, la perte de numérotation ArtDmx, la reprise après quatre secondes et la comparaison avec TRACE.

| État | Interprétation |
|---|---|
| `ARMED` | En attente du premier niveau valide après chargement, configuration ou réarmement. |
| `LIVE` | Dernier niveau reçu il y a moins de 25 ms, soit une période nominale à 40 Hz. |
| `HOLD` | Niveau maintenu à partir de 25 ms et avant la limite de maintien. Une source lente peut être ici sans avoir été perdue. |
| `RETURN` | Dès l’échéance du maintien ou la première terminaison sACN, retour progressif vers les couches inférieures. |
| `LOST` | Retour terminé ou immédiat si le fondu vaut zéro. La source reste écartée jusqu’au réarmement. |
| `CLOCK` | La date de consultation précède le dernier paquet accepté. Aucun âge fiable n’est affiché. |

Chaque couche possède son propre fondu linéaire. L’évaluation part de la conduite courante et applique les couches du rang le plus faible au rang le plus fort. Par exemple, à mi-fondu d’une source à 50 000 vers une couche inférieure qui vaut alors 18 000, le résultat est 34 000. Si la couche inférieure a elle-même perdu sa source, son niveau est recalculé à chaque instant, sans figer le début du retour.

Les motifs `TIMEOUT` et `END` indiquent respectivement la fin du maintien et la terminaison sACN. Le premier événement détermine le départ du fondu. Les terminaisons répétées peuvent avancer le compteur et la date du dernier paquet. Elles ne remplacent ni le niveau ni sa priorité et ne redémarrent pas le fondu. Les doublons, reculs et valeurs reçues après expiration ne rafraîchissent pas la route.

## Contrôle des boucles

`FORWARD 1 4` signifie qu’un équipement extérieur **déjà présent ou envisagé** renverrait l’univers 1 vers l’univers 4. La commande mémorise cette relation et ne transporte aucun paquet. `UNFORWARD 1 4` enlève cette seule déclaration. Chaque extrémité doit être comprise entre 1 et 63 999. La matrice accepte au plus 1 024 liens distincts. Les doublons, les boucles directes et les cycles indirects sont refusés.

Le contrôle combine les renvois déclarés et le chemin de chaque entrée vers l’univers de sortie de son projecteur. Un gradateur parent agit aussi sur ses cellules et leurs descendants. Le contrôle suit cette dépendance entre univers sans la prêter aux autres attributs. Les routes masquées, les sources absentes et les groupes inhibés restent dans le calcul. Un déplacement groupé vérifie la disposition finale du lot. Un refus conserve les réglages et la lecture en cours.

La matrice utilise les numéros d’univers sans distinguer câbles, sous-réseaux ni canaux à l’intérieur d’un univers. Elle peut donc refuser par prudence des chemins physiquement isolés. Elle ne découvre pas les renvois réels, ne coupe pas un équipement extérieur et ne détecte pas une boucle omise des déclarations. Si le câblage change, mettre à jour les déclarations avant d’utiliser les entrées correspondantes.

## Contrat de consultation du pupitre

`ROUTES 0 42` demande la première page avec l’identifiant de requête 42. `ROUTES` seul équivaut à `ROUTES 0 0`. Chaque réponse du moteur tient sur une ligne et contient au plus 16 éléments. Le processus de contrôle ajoute la révision courante.

```text
ROUTES 0 #42 total=2 next=- R@1@PAN@ARTNET@4@2@1@2@1@80@100@250@500@HOLD@1@30@5@100@40000@- F@1@3 revision=8
```

Le début est un nombre d’éléments à sauter, à partir de zéro. `next` indique le prochain début ou `-` en fin de liste. Une requête au-delà de la fin donne une page vide. Les routes nommées sont classées par projecteur, attribut puis source, suivies des entrées historiques et des renvois par couple amont, aval. L’ordre d’affichage ne détermine pas la priorité.

```text
R@fixture@attr@proto@source@inU@slot@width@outU@rank@net@hold@fade@state@owner@age@seq@at@value@reason
F@from@to
```

`age` donne le temps en millisecondes depuis le dernier **niveau**. `seq` et `at` désignent le dernier **paquet accepté**, avec sa date en millisecondes sur l’horloge du moteur. `value` est le niveau brut de 0 à 65 535. `net` est la priorité du niveau. Une donnée absente est représentée par `-`. En USB, le compteur est local à chaque route, car une trame courte peut contenir certains attributs sans atteindre les suivants. Le compteur ne vaut pas confirmation physique. Voir [les limites du transport USB](usb-dmx.md).

L’éditeur peut envoyer `ROUTEEDIT révision commande` pour une modification et `ROUTEREARM révision REARM ...` pour un réarmement. Une révision périmée impose une nouvelle consultation. Lors d’une lecture en plusieurs pages, recommencer si la révision change. La révision couvre la configuration du spectacle, tandis que les valeurs et leur âge continuent d’évoluer entre deux pages.

## Sauvegarde et vérification

Le journal conserve les routes et les déclarations de renvoi. Il exclut les consultations, les trames et les réarmements. Un chargement repart sans échantillon. Lors d’une annulation ou d’un rétablissement adjacent, une même source sur le même attribut conserve son échantillon si l’univers d’entrée, le canal, la largeur, le maintien et le fondu restent identiques. Une suppression suivie d’une annulation ne ressuscite pas un ancien paquet.

```sh
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked --test routes --test continuity --test conduite --test fixtures --test personalities
cargo clippy --offline --locked --test routes -- -D warnings
```

Le banc vérifie notamment les 4 096 graphes dirigés possibles entre quatre univers distincts sans lien vers soi, les 240 ordres de construction de deux variantes de boucle, les déplacements groupés, les cellules, le fondu sur séquence mobile, les dates extrêmes, les terminaisons sACN et les fragments USB. Les données sont synthétiques. Aucun essai de ce module n’ouvre de sortie réseau ou matérielle.
