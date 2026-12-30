# Import de patch GDTF et MVR

Garde l’original si tu dois réutiliser les modes et les ressources du fabricant. L’export MVR reconstitue un [type générique à partir du patch et des placements](mvr-type-generique.md). Le guide décrit comment contrôler les deux octets des attributs fins et reconnaître une modification réelle au réimport.

Le lecteur local inspecte des archives et prépare des commandes de patch. Il ne modifie jamais les fichiers d’origine. Il ne lance pas de macro et ne configure aucun protocole. L’opérateur doit s’assurer d’avoir le droit d’utiliser ses fichiers. Aucun catalogue de constructeur n’est livré.

## Contrat

- GDTF 1.0, 1.1 ou 1.2. Lire `description.xml` en UTF‑8 à la racine. Si plusieurs modes existent, utiliser le nom exact, casse comprise. Le premier ID, l’univers et l’adresse proviennent de l’opérateur.
- MVR 1.4, 1.5 ou 1.6. Lanterne attribue des ID consécutifs dans l’ordre du document ou réserve sur demande les ID numériques de la scène. Elle conserve dans le spectacle les numéros d’origine, les noms, les UUID fournis, le mode et les matrices des projecteurs et de leurs parents. Les modèles tiers et le décor ne sont pas copiés. L’adresse absolue 513 et la notation 2.1 désignent le premier canal du deuxième univers. Un appareil utilise le break MVR d’indice 0 ou une série explicite à partir de 0 en MVR 1.6.
- Le break GDTF 1 est le premier. Les modes directs GDTF 1.2 peuvent déclarer [plusieurs départs DMX](gdtf-breaks.md), jusqu’à 32. Chaque canal comporte un attribut logique et une ou plusieurs [plages compatibles](gdtf-plages.md). Les offsets déterminent les adresses. Les [matrices de pixels](gdtf-cells.md) acceptent aussi les canaux de référence `Overwrite` résolus dans le premier break et suivent l’ordre XML des cellules.

Les [personnalités](personnalites.md) acceptent des offsets arbitraires en 8 et 16 bits, y compris les octets inversés et espacés. Les [correspondances GDTF, conventions de matrices et limites d’export](echange-profils.md) décrivent le sous-ensemble pris en charge. Une incompatibilité dans un MVR invalide le lot avant publication.

## Parcours sur le pupitre

Dans une scène acceptée, la [carte des objets MVR](objets-mvr.md) permet de vérifier en mètres les origines des décors, ponts et supports avant l’import. Les formes et les objets ne sont pas conservés dans le spectacle.

Le menu Projecteurs propose l’inspection du patch et l’ajout d’un mode GDTF ou d’une scène MVR. L’import MVR constitue une édition unique avec les données de placement. UNDO et REDO portent sur l’ensemble. L’ouverture d’un document, l’annulation ou le changement d’adresse préservent les liens par identifiant interne. Depuis la [vue en perspective](scene3d.md), saisir une position puis enregistrer le spectacle pour la retrouver au prochain chargement.

**Exporter le patch et les positions en MVR** demande un nouveau nom de fichier. La commande produit une nouvelle scène MVR 1.6 avec des types Lanterne génériques et les adresses actuelles. Un fichier déjà présent est refusé. Un type impossible à traduire ou un changement de révision pendant la lecture empêche l’export. Le format MVR de ce module ne transporte ni cues, ni macros, ni étalonnage. Conserver le journal du spectacle.

## Protocole de transfert

Les réponses et les noms restent sur une ligne. Les données M1 annexées à chaque élément de PATCHSET utilisent des noms UTF-8 encodés en hexadécimal, des UUID sur 32 chiffres et douze nombres IEEE 754 double précision en ordre réseau par matrice. Les tables de parents restent passives. Aucune résolution de fichier par le moteur. Les doublons d’UUID, les matrices non finies et les hiérarchies contradictoires sont rejetés.

Les cellules emploient les mêmes champs. Le premier devient `M2,ancre,rang,nombre,offset,nom,matrice`. L’ancre est le premier ID physique. Le nom de cellule et la matrice locale en mètres utilisent le même encodage que les noms et matrices M1. Le rang 0 désigne le bloc commun facultatif. Les rangs 1 à nombre sont les cellules. Toutes les lignes d’un même appareil doivent être déplacées ensemble dans un seul MOVESET, en conservant les mêmes écarts d’adresse. Le moteur contrôle les positions physiques et l’unicité avant de publier l’ensemble. La validation d’une édition 3D `SCENEEDIT révision POSITION …` exige une révision lue avec SCENE. Seule la commande POSITION entre dans le journal.

Pour figer un aperçu avant même la première page, ajouter `IFREV=23` juste après les trois nombres de `SCENEPART 77 1 2`. Le moteur exige ici la révision 23 sur les deux pages. Le numéro doit être écrit en décimal canonique et permettre une révision suivante. Un ancien moteur refuse le champ inconnu. Un mélange de pages protégées et de pages ordinaires annule la préparation. Seul le PATCHSET final entre dans le journal.

`SCENECANCEL 77` ne retire que le transfert portant le numéro 77. Le pupitre lie les délais au numéro et à la page, vérifie le processus et le dossier avant toute suite, puis attend le reçu final complet, avec le compte d’appareils et la révision suivante. Une interruption ou une sauvegarde automatique en échec après application appelle une relecture du patch avant une nouvelle tentative. Les essais de transfert vérifient ces cas d’interruption et le retour par annulation.

SCENEPART transporte au plus 1 024 blocs pour 1 024 lignes, 32 768 octets de placement par ligne et 16 Mio par import. Au dernier bloc, l’éditeur vérifie l’ordre, la révision de départ et la durée maximale de 120 s. Puis il valide l’ensemble sur une copie du spectacle avant remplacement. Un bloc erroné ou une déconnexion invalide le transfert en attente. SCENECANCEL abandonne la copie. SCENEGET lit par ID croissant, au plus 64 appareils par requête et environ 48 ko de réponse, avec la révision de l’éditeur à chaque page. Les exportations ne bloquent pas le calcul de trames pendant les écritures de fichiers.

## Limites de lecture

Aucune extraction sur disque, lecture réseau ou recherche externe de fichier manquant. Limites de l'importeur, distinctes des spécifications des formats.

- Archive source de 64 Mio, index de 1 Mio et 2 048 entrées au maximum. ZIP classique sans chiffrement, entrées utiles stockées ou compressées par Deflate.
- 16 Mio par archive GDTF intégrée, 4 Mio par document XML, budget cumulé de lecture des entrées de 48 Mio.
- 50 000 nœuds et profondeur 64 par XML. DTD et déclarations d’entités refusées.
- 1 024 lignes de patch après expansion des matrices par scène, 128 fichiers GDTF intégrés consultés et 256 modes par type au maximum. Pas d’instanciation de symboles MVR.

Ce lecteur ciblé ne valide pas l’ensemble des schémas DIN. Les variantes anciennes dans les plages acceptées sont traitées uniquement si elles présentent cette structure commune. L'interopérabilité avec des fichiers industriels réels reste à qualifier.

## Références et décision de licence

Le [dépôt officiel des spécifications](https://github.com/mvrdevelopment/spec) identifie DIN SPEC 15800:2022-02 et 15801:2023-12 et invite à l’implémentation de ces formats. Le [texte GDTF](https://github.com/mvrdevelopment/spec/blob/main/gdtf-spec.md) précise notamment les tables 58 à 60 pour les canaux et leurs fonctions. Le [texte MVR](https://github.com/mvrdevelopment/spec/blob/main/mvr-spec.md) définit la scène, les projecteurs et les adresses aux tables 50 et 51. Le dépôt n’affiche pas de licence générale autorisant à redistribuer toute sa documentation ou des fichiers tiers. Aucun texte normatif, maillage, logo ou exemple du dépôt n’est repris ici.

[pygdtf](https://github.com/open-stage/python-gdtf/blob/main/pyproject.toml) et [pymvr](https://github.com/open-stage/python-mvr/blob/main/pyproject.toml) sont des alternatives sous MIT. Leurs manifestes consultés utilisent setuptools et ne déclarent pas de dépendance d'exécution dans ces fichiers. Une évaluation approfondie serait utile avant la prise en charge d’un modèle de scène complet. La lecture et l’écriture ciblées utilisent des contrôles ZIP et XML bornés. L'implémentation originale repose entièrement sur la bibliothèque standard de Python.

## Vérification

Depuis la racine du dépôt, exécuter `python3 -B tests/exchange.py -v` avec le répertoire temporaire .tmp sur le volume de travail. Les tests de formats génèrent leurs propres archives. Les commandes `python3 -B tests/import_ui.py` et `python3 -B tests/sceneio.py` exercent ensuite le pupitre masqué et le moteur, dont un transfert de 320 appareils avec déplacement, sauvegarde, rechargement, export et conflit de révision. `python3 -B tests/gdtf_cells.py` contrôle la géométrie des modes. `python3 -B tests/matrices_io.py` vérifie l’aller-retour de 1 024 lignes avec le moteur et l’import par le pupitre. Ces vérifications ne constituent pas une certification des formats.
