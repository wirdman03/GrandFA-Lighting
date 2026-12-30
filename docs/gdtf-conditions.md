# Lire une fonction pilotée par un autre canal

Dans **Importer un patch GDTF ou MVR**, l’aperçu indique les conditions en lecture seule et précise que le patch conserve seulement les offsets. Ouvrir **Voir les plages DMX**, choisir le canal dépendant et saisir `maître:DMX` dans **Valeur DMX**. Les deux nombres sont des codes de canal en décimal. Cliquer sur **Localiser**. Le détail indique la référence du maître, la résolution, les bornes incluses et la fonction.

Dans le [catalogue local](catalogue-gdtf.md), sélectionner une ligne avant de rechercher un code. Sans code maître, la recherche reste dans la branche sélectionnée. Un code maître explicite permet de retrouver une autre branche. La capture affiche séparément la fonction active et le code du maître, lus dans une seule trame locale récente. Dans [Comparer des niveaux](roues-profils.md), choisir le maître demandé puis saisir ses deux niveaux absolus A et B. Si son niveau manque, la ligne reste conditionnelle. Cette simulation ne remplit aucun champ du sélecteur.

Sur les têtes communes [M2](gdtf-commun-conditionnel.md) et [M5](gdtf-commun-departs.md), la recherche et la capture restent en lecture seule. Après association, [Canaux liés…](gdtf-ensemble.md#têtes-communes-m2-et-m5) peut régler une cascade ou un maître partagé avec au moins deux autres canaux sur une tête unique. Pour deux canaux liés uniquement entre eux, **Préparer la paire…** est disponible sur un mode simple, une tête commune unique, une [tête répétée](gdtf-tetes-repetees.md#préparer-une-paire-locale) ou un [pixel](gdtf-pixels-conditionnels.md#préparer-la-paire-sur-les-pixels) après association.

Si le maître et le dépendant semblent appartenir à des blocs distincts, ouvrir [Liens GDTF…](gdtf-liens.md) dans **Plages GDTF**. Cette inspection indépendante permet aussi d’examiner un mode refusé par le patch.

## Préparer les deux valeurs

1. Associer le fichier d’origine au [catalogue](catalogue-gdtf.md). Sélectionner des appareils du même mode dans le programmeur. Pour une tête commune unique, sélectionner les ID **Commun**. Pour des têtes répétées ou des pixels, sélectionner uniquement des ID de même rôle et de même profil local. Relire le patch dans le sélecteur.
2. Choisir le canal dépendant, par exemple **GOBO**. Renseigner son code dans **DMX** et le code du maître dans le champ du bas. Sur une tête commune, une tête répétée ou un pixel, les deux champs sont initialement vides. Les touches **Début**, **Milieu** et **Fin** renseignent le code du dépendant dans la plage choisie. La fiche du maître seul reste en lecture seule.
3. Choisir **Localiser**. Vérifier la fonction, la sous-plage, les niveaux proposés avant mélange et le mode direct ou aveugle. Changer un code annule une confirmation déjà ouverte.
4. Choisir **Préparer la paire…**, relire les deux codes et les ID, puis confirmer dans les 15 secondes. Une commande remplace les deux valeurs absolues pour toute la sélection. Une seule annulation les restaure. Le sélecteur efface ensuite le code du maître et, sur une tête commune, une tête répétée ou un pixel, celui du dépendant.
5. En direct, contrôler la fonction réellement observée dans la capture. En aveugle, la capture continue à indiquer le direct. Le programmeur conserve les corrections relatives. La calibration, un mélange ou une autre source peuvent modifier le résultat final.

Pour un maître lié à plusieurs canaux dépendants, [Canaux liés…](gdtf-ensemble.md) est disponible sur les modes simples, les têtes communes uniques, les [têtes répétées](gdtf-ensemble.md#têtes-répétées-m2-m4-et-m5) et les [pixels](gdtf-ensemble.md#pixels-m2-à-m5). Choisir un canal dépendant puis saisir les deux codes DMX pour **Localiser** la fonction. La préparation de la paire est désactivée pour éviter de modifier les autres canaux pilotés. Une paire peut viser 4 096 ID. Pour un ensemble, le nombre d’ID multiplié par le nombre de canaux doit rester inférieur ou égal à 8 192. Le catalogue lui-même accepte 4 096 ID au total, pixels compris. Sur une tête répétée ou un pixel, chaque lien doit rester sur le même ID. Le commun placé au-dessus de têtes répétées reste exclu de **Canaux liés…**. La lecture du patch, celle de la grille et la commande doivent porter la même révision. L’empreinte du mode doit correspondre sur les ID choisis.

Le moteur reçoit deux attributs et deux niveaux. Il vérifie la compatibilité des deux attributs avec tous les ID avant la première modification. La commande `PROGEDIT 37 SETPAIR COLOR 32768 GOBO 32896` vise la révision 37. Le journal enregistre `SETPAIR COLOR 32768 GOBO 32896`. Les versions antérieures à cette commande refuseront un spectacle qui la contient. Conserver une copie de la version précédente avant la première utilisation.

Les conditions appartiennent au catalogue local. Le moteur, la ligne de commande et l’export générique ne les reconstruisent pas. Un fondu entre deux paires traverse des valeurs intermédiaires et peut donc activer une troisième fonction. Conserver le fichier d’origine. Vérifier les transitions hors ligne avant restitution.

## Exemple synthétique

Le maître `Base_Color1` occupe les offsets 3 puis 1, poids fort en premier. Le canal `Gobo1` occupe l’offset 2. Avec ce profil de test, la recherche donne les résultats suivants.

| Saisie | Fonction | Sous-plage |
| --- | --- | --- |
| `32767:127` | Fixe | A |
| `32767:128` | Fixe | B |
| `32768:128` | Mobile | aucune |
| `65535:255` | Mobile | aucune |

## Quand le maître porte plusieurs fonctions

Sur un **mode simple GDTF 1.2**, `ModeMaster="Base_Color1"` peut désigner le canal entier même s’il porte plusieurs fonctions. Le code du maître sert à deux lectures indépendantes. Il désigne une fonction du maître par `DMXFrom` et une branche du gobo par `ModeFrom` et `ModeTo`. Les deux changements peuvent se produire à des codes différents.

Sur le profil de contrôle, placer les offsets 3 et 1 du maître aux adresses 512 et 510 et le gobo à l’adresse 511. Dans **Comparer des niveaux**, examiner d’abord COLOR, puis GOBO avec les deux niveaux du maître. Pour GOBO, saisir 32 896 en A et en B afin de garder le code 128 sur 8 bits. Les niveaux du maître correspondent directement à ses codes 16 bits.

| Code du maître | Octets en 510, 511, 512 | Fonction COLOR | Fonction GOBO |
| ---: | --- | --- | --- |
| 32 767 | `FF 80 7F` | Mélange | Fixe |
| 32 768 | `00 80 80` | Mélange | Mobile |
| 32 895 | `7F 80 80` | Mélange | Mobile |
| 32 896 | `80 80 80` | Prisme | Mobile |

Quand la préparation de la paire est autorisée, la confirmation indique aussi la fonction de ce maître. Les noms longs peuvent être abrégés. Vérifier les deux codes avant de confirmer. Cette lecture ne déduit aucune position physique intermédiaire.

Pour ce cas, Lanterne exige que chaque fonction du maître déclare son propre `Default` dans sa plage. Lanterne contrôle celui de la fonction désignée par `InitialFunction`, ou de la première si le lien est absent. Dans cet exemple la deuxième fonction, Mélange, démarre à 16 384 et son défaut vaut 32 768. Le gobo doit donc commencer dans Mobile. Si plusieurs canaux partagent le maître, leurs fonctions initiales doivent toutes être actives pour ce même code.

Le catalogue conserve les plages et les noms des fonctions initiales. Sans le XML, la relecture vérifie qu’il existe au moins un code commun compatible avec ces noms. Elle ne restitue aucun défaut numérique. **Conserver le fichier d’origine** pour retrouver ces valeurs. La structure du catalogue ne change pas. Un ancien lecteur limité aux maîtres à une fonction refuse une fiche du nouveau cas et bloque l’écriture du catalogue. Avant de revenir à ce lecteur, retirer les associations concernées avec la version récente ou conserver une copie compatible. Le format du spectacle reste inchangé.

## Lire les canaux en cascade

Dans le mode simple de test, **COLOR** détermine quelle fonction est active sur **GOBO**. À son tour, le code de **GOBO** détermine la fonction de **GOBO2**. Avec les trois codes 33 024, 127 et 65 280, la première roue est mobile et la seconde est fixe. À 128 sur **GOBO**, la seconde passe à Mobile. Il n’est pas nécessaire de modifier **COLOR**.

1. Associer le fichier au catalogue, choisir **GOBO2** et saisir son code puis celui de **GOBO**. **Localiser** retrouve sa fonction dans les plages. La saisie porte toujours sur le maître immédiat.
2. Comparer les indications de **Capture** aux codes attendus. Le sélecteur utilise une seule trame récente de cet univers, y compris si les octets fort et faible ne sont pas voisins. Une capture absente ou trop ancienne ne fournit aucun code de remplacement.
3. Dans **Comparer des niveaux**, modifier **GOBO** avec **COLOR** renseigné. Une modification de la branche de **GOBO2** apparaît même si la fonction de **GOBO** ne change pas. Pour comparer **GOBO2** seul, le code de **GOBO** suffit. La fonction propre de **GOBO** reste inconnue sans **COLOR**. La comparaison avant remplacement signale la même limite.

Pour programmer la cascade complète, ouvrir [Canaux liés…](gdtf-ensemble.md) depuis l’un de ses attributs. Le sélecteur refuse de préparer une paire isolée sur une cascade. Changer un seul membre de la paire pourrait changer la fonction d’un troisième canal.

Cette prise en charge est un choix de Lanterne fondé sur les liens de canal de la [spécification GDTF, ChannelFunction](https://github.com/mvrdevelopment/spec/blob/main/gdtf-spec.md#channel-function). Un lien à un maître lui-même conditionnel doit viser le canal entier. Chaque fonction du maître intermédiaire doit avoir un défaut explicite dans un canal à plusieurs fonctions. Le lecteur contrôle toutes les fonctions initiales, les bornes et l’absence de cycle à l’import. Il revérifie le graphe à la réouverture du catalogue sans inventer les défauts du XML. Les anciens lecteurs refusent ces fiches. La [lecture des cascades sur les têtes communes M2 et M5](gdtf-cascades-communes.md) est possible sur une seule géométrie avec un maître racine à une fonction. La même règle s’applique à chaque [tête répétée](gdtf-ensemble.md#têtes-répétées-m2-m4-et-m5). Elle vaut aussi pour les [pixels](gdtf-ensemble.md#pixels-m2-à-m5). Le commun qui précède des têtes répétées reste limité à un niveau.

La commande `python3 -B tests/gdtf_cascades.py` couvre les six ordres des trois canaux, une cascade de quatre canaux importée par MVR sur deux univers, l’octet 512, les seuils, la comparaison, le rechargement du catalogue et les refus. Les personnalités sont synthétiques.

## Règles de lecture

Le lien `ModeMaster` part du mode DMX et peut viser un canal ou une fonction. Les deux bornes `ModeFrom` et `ModeTo` sont des `DMXValue` dont la valeur par défaut est `0/1`. [GDTF 1.2, tableaux 58 à 60](https://gdtf-share.com/help/developers/gdtf_1_2/file-format-definition/index.html)

Lanterne convertit les bornes à la résolution du maître. En 16 bits, `128/1s` donne 32 768 par décalage et `128/1` donne 32 896 par répétition de l’octet. La réduction de 16 à 8 bits doit être exacte. Les valeurs non nulles sur trois ou quatre octets sont refusées. [Spécification officielle, tableau 1, DMXValue](https://github.com/mvrdevelopment/spec/blob/main/gdtf-spec.md#user-content-attrtype-dmxvalue)

Pour un mode simple, Lanterne applique les restrictions suivantes pour obtenir une interprétation unique.

- Mode simple GDTF 1.2, break 1, géométries du mode sans référence de cellule, un seul canal logique par canal physique, attributs distincts et offsets sur un ou deux octets.
- Même référence exacte sur toutes les fonctions du canal dépendant. Le maître est un autre canal physique. Le lien complet vers une fonction, par exemple `Base_Color1.Color1.Choix`, reste réservé au maître à une seule fonction. Un maître à plusieurs fonctions exige le nom exact du canal. Sur une tête de matrice, cette possibilité concerne seulement les maîtres intermédiaires. Le maître racine et les maîtres de pixels gardent une fonction unique. Un nom partiel ou un cycle bloque le mode.
- Les intervalles du maître sont inclusifs, triés et couvrent tous les codes une seule fois. Un trou, un chevauchement ou une fonction initiale inactive à la valeur par défaut du maître bloque le mode.
- Chaque branche exclusive commence à zéro et couvre tout le canal dépendant. Lanterne applique la règle du départ suivant moins un à l’intérieur de la branche, aux [sous-plages](gdtf-plages.md). Elle refuse les branches à couverture partielle et les mélanges de fonctions libres et conditionnelles.
- Le catalogue conserve la référence et les bornes d’origine avec la résolution du maître. Les profils sans condition gardent leur représentation précédente. Une ancienne version du catalogue ne sait pas relire les nouvelles plages conditionnelles.

Le test `cargo test --locked --offline --test paired_values` couvre deux univers, la sélection hétérogène, l’aveugle et la réouverture du journal. Le parcours `python3 -B tests/gdtf_program_live.py` passe le seuil 32 767 / 32 768, vérifie les trois octets puis annule et rétablit la paire dans un pupitre masqué raccordé au moteur privé. Le cas avec trois fonctions contrôle les deux confirmations de seuil, les codes 32 767, 32 768, 32 895 et 32 896, puis les octets du moniteur après annulation et rétablissement. À 32 896, seule la fonction du maître change.

Le test `python3 -B tests/gdtf_master_functions.py` vérifie les seuils indépendants, le défaut initial, les refus, la relecture et la préparation d’une paire sans envoi. Le test `python3 -B tests/gdtf_conditions.py` génère ses propres données, parcourt les 65 536 codes du maître 16 bits et vérifie aussi un maître 8 bits, les recherches, la capture simulée, la persistance et les refus. Les essais complémentaires `tests/gdtf_ranges.py` et `tests/gdtf_program_ui.py` vérifient la recherche et les changements de branche en fenêtre masquée sous Tk 8 et 9. La capture simulée conserve le code du gobo à 128 pendant que le maître change. Aucun appareil physique n’est nécessaire.
