# Contrôler un échange MVR et GDTF avec deux lecteurs indépendants

**Pour conserver le patch dans ce parcours, laisse le GDTF embarqué intact.**
Les 17 scènes synthétiques réécrites avec pymvr et leur GDTF inchangé
se réimportent dans Lanterne. La réécriture du GDTF par pygdtf introduit
des écarts. Sa liste de canaux développés peut aussi indiquer un seul
départ alors que le fichier en contient deux. Pour les barres à plusieurs
départs, contrôle les bases, les références et le câblage du fabricant
avant de reprendre le plan sur un autre logiciel.

Les formes explicites des valeurs par défaut du profil sont aussi vérifiées sans dépendance externe par le test de réimport. Il compare les valeurs neutres aux champs omis et contrôle le refus des extrêmes physiques ou des fonctions non représentables.

## Libellés et numéros d’unité

Le contrôle de numérotation fait lire
à pymvr 1.0.7 une scène simple et deux matrices avant et après
renumérotation. Il recommence sur un plan de 1 024 projecteurs
numérotés de 64 512 à 65 535, tous de même libellé. Les deux champs
partagés font 256 caractères chacun.

Après deux écritures successives par ce lecteur, les trois scènes
gardent les libellés et les numéros des ancres, les UUID, les poses
et le patch. L’unité est lue comme un entier. `027` devient `27`,
`+12` devient `12` et `-9` reste `-9`. Les 1 024 unités du grand plan
prennent aussi leur forme courte. Si cette présentation compte pour
la régie, conserve le journal qui porte encore le texte d’origine.

Utilise les deux archives du contrôle ci-dessous, sans les installer.

```sh
python3 -I -S -B tests/interop_mvr/labels.py "$LECTEURS"
```

## Refaire le contrôle hors ligne

Ce banc manuel utilise les exemples
synthétiques des [barres à départs affectés par pixel](gdtf-modules-departs-attribues.md).
Il reste indépendant de la distribution et des suites automatiques.
Il ne prend aucun spectacle en argument et n'utilise ni moteur, ni pupitre,
ni équipement.

1. Dans un dossier de test accessible en écriture, hors du dépôt, réunis
   les deux fichiers wheel publiés sur PyPI. Dans les commandes suivantes,
   la variable `LECTEURS` désigne ce dossier.
2. Pour préparer ce dossier une seule fois avec Internet, tu peux utiliser
   la commande ci-dessous. Elle télécharge les deux archives sans installer de paquet.

```sh
python3 -m pip download --disable-pip-version-check --no-cache-dir --no-deps \
  --only-binary=:all: --index-url https://pypi.org/simple --dest "$LECTEURS" \
  pymvr==1.0.7 pygdtf==1.4.5
```

3. Déconnecte le réseau si tu le souhaites. Depuis la racine du projet,
   lance Python 3.10 ou supérieur, avec Tk disponible pour les imports
   existants. Aucune fenêtre ne s'ouvre.

```sh
python3 -I -S -B tests/interop_mvr/check.py "$LECTEURS"
```

Le script vérifie les empreintes avant import. Il lit les deux modules
directement dans les archives, refuse les ouvertures de sockets et de
sous-processus par les interfaces Python surveillées, et crée ses seuls
fichiers temporaires dans le dossier de test. Il écrit une ligne JSON
par scénario et un bilan sur le flux d'erreur.

- Le code **2** du contrôle strict signale les écarts connus ci-dessous.
  Un contrôle inattendu en échec interrompt le test avec un diagnostic.
- Pour vérifier la reproduction des résultats publiés, ajoute
  `--reference initiale` pour la version de départ ou `--reference corrigee`
  avec la correction des champs par défaut. Le code **0** indique alors
  que les contrôles et les écarts attendus ont été reproduits. Les écarts
  restent dans le rapport. Un changement de lecture demande une nouvelle revue.

| Fichier | SHA-256 de la version contrôlée |
|---|---|
| [pymvr-1.0.7-py3-none-any.whl](https://pypi.org/project/pymvr/1.0.7/) | `1387c17971b3ed59f1e1284cdeea20f189d93e94f7a8da1b5a3617c5f024a1fb` |
| [pygdtf-1.4.5-py3-none-any.whl](https://pypi.org/project/pygdtf/1.4.5/) | `852c206a04e978b142be259967676f9acf450328aa43c94b69f8a343369fa447` |

Les distributions Python d'Open Stage pour [MVR](https://github.com/open-stage/python-mvr/blob/v1.0.7/LICENSE)
et [GDTF](https://github.com/open-stage/python-gdtf/blob/v1.4.5/LICENSE)
incluent toutes deux la licence MIT. Elles permettent ici une vérification
sans compilation ni dépendance Python supplémentaire.
[libMVRgdtf v9.0.17](https://github.com/mvrdevelopment/libMVRgdtf/blob/master/CHANGELOG.md)
utilise une [licence MVR SDK 1.0](https://github.com/mvrdevelopment/libMVRgdtf/blob/master/LICENCE.md)
et une construction native. Cette troisième bibliothèque n'a pas été exécutée.

## Résultats et interprétation

Le banc sépare les observations de pymvr, le graphe GDTF lu par pygdtf et
la liste de canaux que pygdtf développe automatiquement. Le champ `attendu`
vient du calcul du banc sur les références et les fonctions du graphe, vérifié
contre le câblage prévu. Le champ `developpe` consigne la liste effective
du lecteur. Les canaux artificiels sont consignés séparément dans `ajout`.
Le champ `adresses` associe les bases MVR et les offsets attendus, en gardant
l'ordre poids fort puis poids faible.

| Cas | Observation |
|---|---|
| Sept appareils simples | Les limites 1.1, 1.512, 2.1, 2.512, 3.1, 32768.1 et 32768.512 restent exactes. |
| M3 direct sur trois univers | Les trois départs et les offsets correspondent. Le PAN du second départ est en 7.512 puis 7.510. |
| Deux sources imbriquées M3 et M4 | Le graphe contient les références et leurs décalages. La liste développée est vide. |
| Trois exports M3 | Les canaux actifs sont sur les bons départs. Le lecteur ajoute neuf canaux NoFeature par mode. |
| Trois exports M4 | Les quatre références gardent leurs départs et décalages. Le mode développé regroupe les canaux sur le départ 1 et ajoute six NoFeature par mode. |
| Un M5 avec tête commune | Le panoramique reste présent. Deux gradateurs sur les mêmes offsets locaux de deux départs sont confondus. |

Les trois exports de chaque barre représentent le montage initial, le
réadressage aux bases 17.1 et 17.16, puis la rotation et le déplacement du
dernier pixel. Le banc vérifie 28 bases, 37 poses et 63 canaux sur les 17
scènes, ainsi que les UUID, les identifiants numérique et textuel, les
numéros d'unité et les groupes. Un changement de base conserve l'identité
du type générique. Une nouvelle pose interne change le type et conserve
l'UUID de l'appareil.

Le dix-huitième cas est un témoin minimal écrit à la main, exécuté avant
tout import de Lanterne. Deux références avec le même gradateur aux
offsets 2 et 1 ciblent les départs 1 et 2. La [résolution Overwrite de
pygdtf 1.4.5](https://github.com/open-stage/python-gdtf/blob/v1.4.5/pygdtf/utils/__init__.py#L58-L98)
retient d'abord la référence, puis remplace le résultat par une copie du
canal au départ 1. Le mode développé ne garde qu'un seul gradateur.
Cette différence est donc reproductible indépendamment de l'exporteur.
Dix cas, témoin compris, conservent au moins un écart.

## Réécriture du type GDTF

La première passe réécrit uniquement la scène en vérifiant les octets du
GDTF conservé. La seconde utilise aussi `FixtureTypeWriter` de pygdtf.

- Sur les deux sources imbriquées, cet outil rend explicites le nom de
  fonction et `Max`. La [table 60 de GDTF 1.2](https://github.com/mvrdevelopment/spec/blob/main/gdtf-spec.md#channel-function)
  définit le nom implicite par l'attribut et son rang. Le maximum suit
  PhysicalTo qui vaut 1 par défaut. La correction Lanterne accepte
  `Dimmer 1` et ses équivalents à fonction unique, ainsi que `Max="1"`
  ou un 1 suivi uniquement de décimales nulles. Les limites physiques
  personnalisées restent refusées. Ce contrôle fait passer de **9 à 11
  sur 17** les réimports après réécriture des deux fichiers.
- Les six autres réimports bloqués contiennent des canaux `NoFeature`
  ajoutés à l'écriture par le [lecteur de modes](https://github.com/open-stage/python-gdtf/blob/v1.4.5/pygdtf/__init__.py#L1493-L1521).
  L'[annexe A de GDTF](https://gdtf-share.com/help/developers/gdtf_1_2/annex/index.html)
  prévoit cet attribut pour les plages sans fonction. Lanterne refuse ici
  les canaux entiers ajoutés. Les supprimer automatiquement pourrait
  libérer des adresses ou masquer un conflit de départs.

La correspondance entre clé MVR et départ GDTF reste la
[convention de Lanterne](gdtf-breaks.md). Les [tables 50 et 51 de MVR 1.6](https://gdtf-share.com/help/developers/mvr_1_6/file-format-definition/index.html)
décrivent la numérotation des adresses. Ces contrôles portent sur les
versions indiquées et sur les profils synthétiques. Aucun fichier
constructeur, pupitre physique ou logiciel de restitution n'est qualifié.

## Contrôler les symboles, les miroirs et les changements de repère

Utilise les deux archives vérifiées plus haut. Le banc de poses
génère ses propres scènes. Il garde les fichiers embarqués intacts dans
un premier passage. Pour les matrices, un second passage réécrit aussi
le GDTF avec pygdtf. La commande avec `--reference` exige les résultats
précis des versions étudiées. Sans cette option, les écarts connus donnent
le code 2. Toute différence inattendue fait échouer le contrôle.

```sh
python3 -B tests/mvr_m5_frame.py
python3 -I -S -B tests/interop_mvr/poses.py "$LECTEURS" --reference
```

**Sur 25 scènes, 24 se réimportent après réécriture du seul MVR.** Un modèle
nommé `Pièce.glb` reste dans l’archive, tandis que pymvr 1.0.7 inscrit
`Pi├¿ce.glb` dans la référence. Lanterne refuse le fichier ainsi modifié.
**Si les deux noms existent dans le ZIP, le réimport réussit mais les deux
pieds pointent alors sur un autre fichier.** Leurs poses et UUID restent
corrects. En cas d’échange avec cette version, choisis des noms de modèles
simples sans accents et vérifie les références dans la scène cible.

Les cinq scènes de [symboles](symboles-mvr.md) placent chacune deux
portes comportant le même pied. Le banc distingue le pied de chaque porte
par les UUID de ses parents. Il contrôle les positions et les axes des
occurrences et des modèles, y compris sous une ferme en miroir. Dans une
liste mêlant `Symbol` et `Geometry3D`, pymvr peut placer le modèle avant
le symbole. Son repère passe alors de G2 à G1. Sa pose reste la même.
Pour identifier un élément d’une version à l’autre, vérifie sa chaîne de
parents, son nom et ses coordonnées. Conserve le fichier d’origine pour
les modèles et symboles. L’export générique de Lanterne ne garde que
les groupes nécessaires au placement des projecteurs.

Les 20 autres scènes couvrent **40 bases, 60 poses et 96 canaux**.
Le banc compare les adresses physiques, dans l’ordre des octets, aux
départs et aux décalages lus dans le graphe par les bibliothèques.
Après réécriture du GDTF également, huit réimports aboutissent.

| Cas | Réimport après les deux écritures |
| --- | --- |
| Quatre sources M3/M4 en miroir, départs fixes ou attribués | 4 sur 4. La liste développée de pygdtf reste vide malgré les canaux du graphe. |
| Douze exports M3/M4, y compris réadressage et déplacement d’un pixel | 0 sur 12. Lanterne refuse les canaux supplémentaires `NoFeature`. Sur M4 fixe le graphe montre six canaux, la liste développée en donne cinq sur le premier départ. |
| Quatre têtes M5 réorientées | 4 sur 4. Les deux gradateurs restent distincts dans le graphe. La liste développée les confond toujours. |

### Identité des têtes M5

Déplacer ou orienter la tête commune d’une matrice M5 peut nécessiter
un changement de repère pour décrire les pixels. L’export conserve
l’écriture directe quand elle restitue exactement chaque pose avec
au plus deux produits non nuls par coordonnée. Sinon il insère sous la
tête des géométries statiques sans canal ni modèle pour revenir au repère
du corps. Les pixels y gardent leurs matrices
locales. Les [tables 34, 35 et 48 de GDTF 1.2](https://gdtf-share.com/help/developers/gdtf_1_2/file-format-definition/index.html)
décrivent les géométries, leurs poses relatives et les références.

Le calcul vérifie que les trois axes reviennent exactement à l’identité
en neuf transformations au plus. Chacune combine au maximum deux axes
pour éviter les écarts liés à l’ordre de sommation. La translation
s’annule en une étape si nécessaire. Un repère impossible à restituer
bloque l’export.
Le changement évite les variations d’UUID du type dues aux erreurs de
calcul répétées, sans arrondir les déplacements des pixels. Un ancien
export qui avait déjà perdu de la précision ne permet pas de retrouver
la valeur originale.

Le test M5 compare le XML décompressé et
l’UUID du type sur cinq retours successifs. Il distingue aussi deux
déplacements voisins représentables, 0,25 et 0,25000000000000006 m.
Ces observations portent sur les données synthétiques et les deux
versions citées, sans qualification d’un matériel ou d’un logiciel tiers.

## Si le bandeau « Risque de substitution » apparaît

**Compare le nom référencé à celui du projet d’origine avant d’ajouter
le patch.** Le fichier appelé dans le MVR et un autre fichier du ZIP
portent des noms liés par un changement d’encodage. Leurs tailles ou
leurs CRC32 déclarés diffèrent. Le nom voulu ne se déduit pas de ces
seuls indices. Les deux noms sont affichés dans des champs séparés,
en lecture seule, au-dessus de la liste. Le bandeau reste visible quand
tu fais défiler les appareils.

- Pour un **profil GDTF**, utilise **Voir la ligne** ou **Parcourir les
  lignes**. Vérifie le mode et l’ordre des octets dans **Voir les plages
  DMX…**. Le premier offset d’un canal à 16 bits porte le poids fort.
- Pour un **modèle 3D**, **Alertes objets** filtre les objets à vérifier.
  Un symbole répété peut concerner plusieurs lignes. La liste affiche
  au plus 1 024 objets. Un modèle signalé au-delà de cette limite reste
  cité dans le bandeau.
- **Alerte suivante** passe à la prochaine paire de noms. Si le doute
  persiste, annule et demande le MVR d’origine. Une substitution peut
  laisser les identifiants, les poses, le mode et les adresses inchangés.

Par exemple, lors de notre essai avec pymvr 1.0.7, la référence
`Pièce.gdtf` devient `Pi├¿ce.gdtf`. Les deux profils de test ont le même
mode `Comète`. Pour l’appareil 42 nommé `Péniche`, le poids fort passe
de 3.511 à 3.512. Le bandeau signale le risque sans renommer les fichiers,
changer le profil sélectionné par le MVR ou bloquer une scène valide.
Une référence obligatoire absente reste bloquante.

Le contrôle de l’aperçu cherche seulement si le nom appelé peut provenir
des octets UTF-8 d’un autre nom exact du ZIP relus en CP437. Il examine
les profils des appareils, les modèles des symboles instanciés et les
références Geometry3D directes des objets inventoriés. Il ne charge aucun
modèle ni profil supplémentaire. Une même taille et un même CRC32 ne
prouvent pas que les fichiers sont identiques. L’absence de bandeau ne
garantit donc pas l’intégrité du contenu et ne couvre pas les autres
conversions, les références isolées ou les anciens noms disparus.

Le contrôle indépendant compare aussi
les octets de ses propres ressources synthétiques. Il reproduit deux
références absentes, deux copies identiques et deux substitutions signalées.
Il vérifie en plus trois passages d’un export générique Lanterne. Le nom
du profil embarqué `Lanterne_001.gdtf`, les accents du nom de l’appareil
et du mode, les coordonnées et les offsets restent stables.

```sh
python3 -B tests/mvr_resources.py
python3 -B tests/mvr_resources_ui.py
python3 -I -S -B tests/interop_mvr/resources.py "$LECTEURS" --reference
```

Le second essai utilise Tk avec des fenêtres retirées. Le troisième reprend
les deux archives vérifiées en début de guide. Sans `--reference` il
renvoie 2 pour rappeler les écarts observés lors de la réécriture.
