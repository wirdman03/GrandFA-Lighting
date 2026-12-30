# Catalogue local des plages GDTF

## Contrat de la bibliothèque

Le catalogue prépare les données du [sélecteur de valeurs du programmeur](plages-programmeur.md) à partir de l’[inspection des plages](gdtf-plages.md). Cette bibliothèque ne crée aucune fenêtre, n’appelle jamais le moteur et n’émet aucun octet sur une sortie. L’inspection, l’association en mémoire et la sauvegarde locale sont trois opérations distinctes.

1. `prepare(inspection, first_id=1, universe=1, address=1, *, index=None, preserve_ids=False, breaks=None)` utilise l’instantané de **la même analyse** que le patch envisagé. Pour un GDTF, indiquer le numéro du mode à partir de zéro. Si plusieurs départs sont requis, fournir les bases des départs 2 à N dans `breaks`, par exemple `{2: (9, 509)}`. Pour un MVR, conserver `index=None` et les paramètres de numérotation de l’import. Le plan est consultable sans accord d’écriture par `plan.lookup(ident)`.
2. `Snapshot(revision, fixtures)` reçoit le patch complet confirmé de cette révision, sous forme de projecteurs `ui.exchange.Fixture` décodés. Pour les pages `SCENEGET`, utiliser un nouveau `PatchReader()`, passer à `reader.page(message, tag)` chaque réponse et le numéro de requête attendu, puis appeler `reader.finish()` après le curseur zéro. Ne jamais mélanger les processus. Après une déconnexion, une édition du patch ou un chargement, jeter l’ancien relevé et le relire.
3. Pour un GDTF simple sans placement MVR, `plan = plan.for_patch(snapshot)` vérifie aussi la forme sans métadonnées de `PATCHSET`. Seuls l’ID exact, le même univers, la même adresse, le profil complet et l’absence des métadonnées sont alors vérifiables. Le choix du mode dépend de l’opérateur. Cette association évite de créer une pose MVR ou d’interdire le remplacement du mode. Les matrices et scènes exigent leurs métadonnées complètes.
4. `Catalog().associate(plan, snapshot, revision=revision, confirmed=True)` construit un **nouveau** catalogue après accord explicite. L’intégralité de chaque appareil doit correspondre. Un ID déjà associé doit être retiré au préalable. `catalog.remove(ident, confirmed=True)` retire l’appareil entier, commun et cellules compris.
5. `catalog.lookup(snapshot, ident, revision=revision)` compare le bloc complet à l’état du patch et renvoie la fiche résolue. `fiche.channel("GOBO")` donne le canal physique, `canal.addresses` ses adresses du poids fort au poids faible, `canal.report.ranges` les plages inclusives, `canal.locate(code)` la plage d’un code DMX et `canal.levels(plage)` ses bornes de niveau interne. Les gradateurs virtuels n’ont pas de plages physiques.
6. La persistance est facultative. `Store(directory)` charge la préférence voisine du spectacle et expose `store.catalog`. `store.check()` détecte un changement depuis la lecture. `store.save(catalog, confirmed=True)` exige l’accord et refuse un fichier invalide, un changement concurrent ou une publication non vérifiable. Relire et reprendre la décision en cas de conflit. Aucune préférence n’est créée à la consultation.

L’empreinte SHA-256 porte sur la définition normalisée du mode, ses canaux, intervalles et blocs. Elle distingue deux descriptions portant le même nom. Chaque association porte en plus une empreinte des identifiants, du plan d’adresses, des profils et des métadonnées importées de toutes les lignes de l’appareil. Toute incohérence rend la fiche inaccessible sur ce relevé, sans effacer la préférence. Un autre appareil intact reste consultable. L’archive, le XML, les images de roue, les chemins et les poses mondiales de scène ne sont pas enregistrés dans le catalogue.

## Limites de l’identité

Le rapport ne conserve pas l’UUID du type GDTF ni la relation complète des instances de géométrie. Les [blocs d’une matrice](gdtf-cells.md) ne sont admis que si leurs canaux sources peuvent être identifiés sans ambiguïté. Une ressemblance de nom ou un ordre de déclaration ne suffisent jamais. Le catalogue refuse un mode ambigu dans son entier.

Le protocole de patch ne transporte pas les plages. Deux imports qui ne diffèrent que par les libellés ou les plages du fichier d’origine peuvent donc produire exactement les mêmes données de patch. Leur substitution est indétectable à partir de ces seules données. Toujours reprendre l’association depuis le fichier vérifié après remplacement d’une personnalité. La vérification locale ne certifie ni le constructeur ni le contenu du fichier source.

## Exemple de consultation

Dans la scène synthétique « Complet » des tests, l’appareil 22 commence à l’adresse 509 de l’univers 32 768. La roue de gobos utilise les adresses 512 puis 510, dans cet ordre. Le poids faible est à une adresse inférieure et il ne suit pas le poids fort. Une fiche d’aperçu n’a pas de révision du spectacle.

```python
from ui.gdtf_catalog import Catalog, PatchReader, Store, prepare

plan = prepare(inspection, 22, 32768, 509, index=0)
apercu = plan.lookup(22)
assert apercu.revision is None
assert apercu.channel("GOBO").addresses == (512, 510)
```

Pour construire le relevé, le pupitre doit commencer au curseur zéro, demander la suite à partir du curseur renvoyé par la page précédente et fournir à chaque fois le tag attendu. La bibliothèque traite uniquement les textes fournis. Elle ne peut pas vérifier l’identité du processus ni le curseur de départ de la demande, qui ne figure pas dans la réponse. Une page refusée invalide le lecteur entier.

```python
lecteur = PatchReader()
for message, tag_attendu in reponses:
    suite = lecteur.page(message, tag_attendu)
    if suite == 0:
        break
releve = lecteur.finish()
```

Le pupitre vérifie que le processus et la révision restent courants avant de proposer une association. L’exemple suivant suppose que l’opérateur a confirmé ce plan précis. Les valeurs d’accord sont des booléens stricts.

```python
catalogue = Catalog().associate(
    plan, releve, revision=revision_courante, confirmed=accord_association
)
fiche = catalogue.lookup(releve, 22, revision=revision_courante)
canal = fiche.channel("GOBO")
trame = bytearray(512)
trame[511], trame[509] = 0x80, 0x7F
position = canal.locate(canal.read(trame))
assert position.slot_name == "Fente"
assert canal.levels(position) == (32768, 32895)
```

`fiche.channels` contient les canaux physiques du seul ID demandé. `canal.report.offsets` conserve les offsets du canal source. `canal.offsets` donne ceux du profil local, à compter de un. Un module imbriqué dont le canal Pan occupe les offsets sources 16 et 15 peut ainsi présenter les offsets locaux 2 et 1, par exemple aux adresses 504 et 503. `canal.read` attend exactement 512 octets du bon univers. La bibliothèque ne peut pas en certifier la provenance ni la fraîcheur.

`canal.locate` prend un code DMX entier sur 8 ou 16 bits. `canal.level(code)` donne un niveau interne représentatif, le code multiplié par 257 sur un octet et le code inchangé sur deux octets. `canal.levels` donne l’intervalle interne inclusif pour une plage entière. Il tient compte de l’arrondi final `(niveau + 128) // 257` sur un octet. Une correction, un master, un mélange de lectures ou une autre intervention peut modifier le niveau avant cet arrondi. La consultation des plages ne prédit donc pas la sortie effective.

## Matrices et changements de patch

Le numéro de version dépend de l’ensemble des fiches, même si l’on ne consulte qu’un appareil. Le nom du fichier reste inchangé. Les fiches simples et M2 utilisent la v1, les [conditions M5 avec commun](gdtf-commun-departs.md) la v2, les [têtes répétées M4/M5](gdtf-tetes-departs.md) la v3 et les [pixels conditionnels M3/M4 sans tête](gdtf-pixels-conditionnels.md) la v4. Chaque enregistrement reprend la plus haute version encore nécessaire.

Une cellule hérite des plages de sa géométrie source uniquement si tous les attributs, les offsets ordonnés, les résolutions et le décalage commun du bloc concordent. Un module intermédiaire peut avoir un décalage réduit si ses cellules descendantes occupent leurs propres blocs. Deux instances d’une même feuille partagent les descriptions, chacune conserve ses adresses. Si deux géométries répétées offrent par exemple un gradateur au même offset et si le rapport ne permet pas de les distinguer, le catalogue refuse la proposition. Ce refus ne change ni l’analyse GDTF ni le patch.

`catalogue.invalid(releve, revision=revision_courante)` donne les ID d’ancrage devenus incompatibles. Le déplacement d’un appareil, la disparition d’une cellule, la modification de son profil ou de son repère local et la substitution d’une identité MVR obligent à revoir l’association de l’ensemble. Une modification de pose par l’opérateur dans la vue de scène n’intervient pas dans cette identité. Si un retour en arrière rétablit exactement le patch d’origine, l’association redevient lisible. Aucune nouvelle fiche n’est créée par ce mécanisme.

## Choisir d’enregistrer ou de retirer

Ouvrir le catalogue du répertoire du pupitre et partir de son contenu courant pour préserver les associations existantes. Si `store.error` est renseigné, afficher le diagnostic et interrompre l’opération. Un fichier illisible ne devient jamais un catalogue vide. La consultation et le choix d’un niveau ne nécessitent aucune écriture.

```python
store = Store(repertoire_du_pupitre)
store.check()
proposition = store.catalog.associate(
    plan, releve, revision=revision_courante, confirmed=accord_association
)
store.save(proposition, confirmed=accord_enregistrement)
```

Pour retirer une association, partir de `store.catalog.remove(22, confirmed=accord_retrait)`, vérifier les ID concernés, puis enregistrer le résultat avec accord. L’action ne supprime aucun appareil du spectacle. Le retrait du dernier ID conserve un catalogue vide versionné. Un ID ou une adresse physique déjà réservés par une association demandent un retrait explicite avant réutilisation.

Le catalogue partage les [contrôles de dossier des réglages](reglages-copie.md#protéger-les-modifications-du-pupitre). Si un autre dossier prend le même nom, rouvrir le spectacle avant toute nouvelle association. Le catalogue reste indépendant des cinq réglages proposés lors d’une copie.

Le fichier UTF-8 `lanterne-catalogue-gdtf-v1.json` reste local au répertoire choisi. Il contient les libellés, plages, noms des positions de roue, plans de canaux et de cellules, identifiants, adresses et empreintes nécessaires. Le verrou séparé `lanterne-catalogue-gdtf-v1.lock` coordonne les publications. Chaque écriture relit les données, vérifie le fichier temporaire synchronisé puis remplace le fichier local sous verrou après une nouvelle comparaison. Le numéro de publication distingue même deux états revenus au même contenu. Si une autre fenêtre a écrit, utiliser `store.reload()` puis refaire la vérification et la confirmation. Une erreur de lecture, de validation ou d’écriture ne doit jamais déclencher une nouvelle sauvegarde automatique. Les empreintes ne garantissent pas l’authenticité d’un fichier modifié volontairement.

## Capacités et essais

| Objet | Limite |
| --- | --- |
| Plan d’import | 1 024 ID après expansion des cellules |
| Relevé de patch | 65 535 ID, 64 lignes par page, 65 535 octets par réponse et 64 Mio au total |
| Catalogue | 4 096 ID physiques, 256 modes distincts, 16 Mio de JSON |
| Mode | 512 blocs et 512 canaux sources |
| Plages | 4 096 par canal, 65 536 au total sur 8 192 canaux sources maximum après partage des modes |

Depuis la racine, dans un répertoire de test contenant `.tmp`, exécuter `TMPDIR="$PWD/.tmp" python3 -B tests/gdtf_catalog.py`. Les archives, matrices, trames et catalogues sont synthétiques. Le scénario couvre les 65 536 niveaux internes, les deux ordres d’octets, les erreurs de pagination, les associations ambiguës, le remplacement d’un mode homonyme, la concurrence de deux lecteurs et les échecs de publication.
