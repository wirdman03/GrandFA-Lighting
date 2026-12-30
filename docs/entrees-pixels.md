# Router une matrice de pixels vers la lumière

**MadMapper → Entrées de pixels…** prépare en une seule opération les entrées Art-Net ou sACN de 1 à 1 024 projecteurs. Un projecteur ou une cellule du patch représente un pixel. L’aperçu indique l’adresse de chaque composante, les modifications prévues et les autres sources déclarées sur le même attribut.

L’ouverture ne demande rien au moteur. Cette fenêtre ne lance aucune application, ne modifie aucun port et n’active aucune écoute réseau. Déclarer des routes et recevoir effectivement un signal sont deux opérations distinctes. **Signal…** compte les états d’une source sur la sélection directe. Pour inspecter un paquet ou connaître le propriétaire d’un attribut, utilise **Sorties locales → [Routage des entrées](routes-ui.md)…**.

## Préparer le lot

1. Reviens au **direct**. Dans **Programmeur → [Grille de sélection et groupes](grille-ui.md)…**, sélectionne les appareils dans l’ordre voulu. Les projecteurs doivent tous posséder les attributs demandés. L’aveugle, une sélection vide ou plus de 1 024 appareils empêchent la préparation.
2. Choisis **Définir**, le protocole et la source d’entrée. En Art-Net, saisis le numéro local de source de 1 à 65 535. En sACN, saisis le CID de la source sur 32 chiffres hexadécimaux, sans séparateurs. Le CID nul et celui du banc interne sont refusés. Au moment de configurer les sockets, le filtre vérifie aussi le CID de sortie du poste. Changer de protocole efface le champ source.
3. Renseigne le premier univers d’entrée et le premier canal. Les commandes de Lanterne comptent dès 1. Un univers Art-Net va de 1 à 32 768, un univers sACN de 1 à 63 999. Le canal de départ va de 1 à 512. Les univers utilisés en sortie sont interdits à l’entrée, y compris pour un autre protocole.
4. Indique le **pas**, le **rang**, le **maintien** et le **retour**. Le rang local va de 0 à 255. À rang égal, le moteur applique les [priorités des entrées](routes.md). Le maintien va de 25 à 10 000 ms. Le retour vers la conduite ou les autres sources va de 0 à 10 000 ms. Un retour nul libère la route dès l’expiration du maintien.
5. Choisis l’ordre de parcours et les attributs dans l’ordre fourni par la source. Un modèle comme `R+G+B` est modifiable au clavier. Les boutons **Ajouter**, **Ôter le dernier** et **Vider** modifient cette liste locale. Choisis entre un et huit attributs distincts parmi `DIM R G B W A LIME UV C M Y CTO CTB CCT`.
6. Appuie sur **Aperçu** ou valide un champ numérique avec Entrée. Le moteur lit une copie de la configuration courante. Cette lecture laisse les routes, les niveaux et la sélection inchangés.

Le profil `PIXEL` possède trois canaux de sortie R, G, B et un gradateur virtuel DIM. Avec `DIM+R+G+B`, le premier canal vidéo commande ce gradateur et les trois suivants la couleur. Avec `R+G+B+W`, l’absence du blanc sur un seul `PIXEL` fait refuser le lot entier. Pour envoyer aussi une intensité, vérifie d’abord les [attributs du patch](personnalites.md).

### Ordre des appareils

| Réglage | Parcours de la grille |
|---|---|
| Sélection | Ordre des ID dans la sélection active. |
| Sélection inversée | Même liste lue depuis la fin. |
| Lignes X | Plans Z croissants, puis lignes Y et colonnes X croissantes. |
| Colonnes Y | Plans Z croissants, puis colonnes X et lignes Y croissantes. |
| Serpentin X | Comme Lignes X, avec X décroissant sur les lignes dont la coordonnée Y est impaire. |

Les cases vides n’occupent aucune adresse. Sans points de grille explicites, les appareils forment une ligne dans l’ordre de sélection. Les ailes, blocs et autres paramètres de répartition des valeurs n’ajoutent pas de répétitions. Le lot n’altère pas la grille.

### Pas et fin d’univers

La largeur d’une composante vient du patch. Un attribut 8 bits utilise un canal d’entrée et un attribut 16 bits deux canaux consécutifs, poids fort puis poids faible. Le pas **0** compacte chaque pixel selon sa largeur réelle. Un pas fixe de **1 à 512** réserve ce nombre de canaux pour chaque pixel et doit couvrir toutes ses composantes, y compris sur le projecteur le plus large.

Le moteur place chaque pixel en entier dans un seul univers. S’il manque de la place, **le pixel commence au canal 1 de l’univers suivant**. La réservation inclut les canaux de remplissage. Un dépassement du dernier univers annule tout le projet.

Exemple pour deux pixels R, G, B de 16 bits chacun, à partir du canal 507 de l’univers 101.

| Réglage | Premier pixel | Deuxième pixel |
|---|---|---|
| Pas 0 | U101, canaux 507 à 512 | U102, canaux 1 à 6 |
| Pas 16 | U102, canaux 1 à 6, puis 10 réservés | U102, canaux 17 à 22, puis 10 réservés |

Le remplissage ne crée aucune route. Pour une source qui envoie G avant R, choisis `G+R+B`. Le moteur conserve l’ordre physique du patch de sortie.

## Contrôler et confirmer

Le bilan porte sur **toutes les pages**. Une ligne représente un attribut d’un pixel. Une page comporte jusqu’à 32 lignes, soit 256 pages pour 1 024 projecteurs de huit attributs. Un pixel peut occuper des lignes sur deux pages. Les colonnes **Pixel** et **ID** permettent de le retrouver. Les flèches changent de page. Un numéro de page suivi de **Voir** ou Entrée permet d’y accéder directement.

- **Sortie U** désigne l’univers du projecteur. **Avant U · C** et **Après U · C** donnent l’univers et le premier canal d’entrée. Sélectionne une ligne pour comparer aussi les rangs et les durées.
- **Autres** compte les autres sources déclarées pour ce projecteur et cet attribut, tous protocoles confondus. Une ligne signalée peut être en concurrence avec une autre entrée. Le compteur ne permet pas de savoir si ces sources reçoivent des paquets. Une route vidéo historique exclusive empêche la création d’une route nommée pour le même attribut.
- Les créations et remplacements concernent uniquement la combinaison choisie de protocole, source, projecteur et attribut. Modifier la source dans le formulaire laisse en place les routes de la source précédente. Les renvois déclarés, les autres routes et les dépendances entre gradateurs et cellules participent au contrôle des boucles. Les renvois physiques non déclarés restent inconnus.

**Appliquer…** prépare la confirmation. Relis le nombre de modifications et la source. Le remplacement ou le retrait d’une route active peut changer la sortie dès l’application. Une route inchangée conserve son dernier échantillon. Une route créée ou modifiée attend un nouveau paquet. Une prévisualisation n’immobilise pas les flux en cours.

**Confirmer** fait relire la première page et la page affichée si elle est différente. Si la sélection, les paramètres, la révision ou les lignes contrôlées ont changé, il faut reprendre l’aperçu. Le moteur valide de nouveau le lot complet avant de le publier. Une édition réussie forme une seule étape de l’historique. La fenêtre compare ensuite la révision et la première page relue avec le résultat attendu. Cette comparaison porte sur les configurations des routes.

**Annuler**, Échap, le masquage ou la désactivation de la fenêtre et le rappel d’un espace de travail interrompent une confirmation en attente, y compris pendant la relecture finale. La confirmation expire après 25 secondes. Une fois l’édition transmise, aucune répétition automatique n’a lieu. Une perte de connexion, un délai de réponse de six secondes dépassé ou une erreur de sauvegarde imposent de vérifier l’état des routes avant de recommencer. Une édition peut déjà être appliquée en mémoire.

### Retirer des routes

Choisis **Retirer**, le protocole, la source et les attributs concernés, puis examine l’aperçu. Le retrait n’utilise ni adresse de départ ni pas. Les routes absentes figurent comme inchangées. Les autres sources conservent leurs déclarations. **Appliquer…** reste indisponible si le bilan ne comporte aucune modification.

## Contrôler le signal et réarmer après une perte

1. Sélectionne les projecteurs ou cellules dans le programmeur **direct**. Indique le protocole, la source et les attributs concernés. Inutile de saisir les adresses. L’action Définir ou Retirer, l’ordre de grille, le pas et les réglages de temps sont ignorés.
2. Appuie sur **Signal…**. Les compteurs remplacent le tableau des adresses. Ils concernent uniquement cette source sur toute la sélection, jusqu’à 8 192 emplacements. Avec quatre pixels et les attributs R, G, B, tu obtiens douze emplacements. Une seule route est comptée par appareil et attribut. Un attribut sans route pour cette source compte comme absent.
3. Vérifie la source, le nombre de projecteurs et les attributs affichés. Utilise **Relire le signal** pour actualiser la mesure. Seul le décompte du délai de confirmation évolue automatiquement.

| Compteur | Signification |
|---|---|
| Armées | En attente du premier niveau après création ou réarmement. |
| Reçues | Un niveau est arrivé depuis moins de 25 ms. |
| En maintien | Le dernier niveau reste disponible avant expiration du maintien. |
| En retour | Le fondu vers les autres contributions est en cours. |
| Perdues · Silence prolongé | Le maintien et le retour sont terminés après une interruption du flux. |
| Perdues · Fin de flux sACN | La source a signalé la fin du flux et le retour est terminé. Ce compteur vaut toujours zéro en Art-Net. |
| Horloge | L’horodatage du dernier paquet est postérieur à la mesure. Tout le réarmement est bloqué. |
| Absentes | Aucune route déclarée pour cette combinaison. Elle ne sera pas créée. |

**Réarmer les pertes…** prépare une confirmation uniquement pour les deux lignes **Perdues**. Les autres routes conservent leur état. Vérifie une dernière fois la sélection et la source, puis appuie sur **Confirmer**. Le délai maximal est de **dix secondes à compter de la demande de mesure**, temps de réponse compris. Au-delà, relis le signal. Échap, **Annuler**, le masquage de la vue, le changement de sélection ou une autre édition interrompent la confirmation.

Le moteur compare les pertes à celles de la mesure, y compris les routes concernées et leur dernier échantillon. Un changement de ce lot fait refuser l’ensemble. L’opération réussie remet uniquement ces routes en attente, sans changer les adresses, les rangs ou l’historique du spectacle. Le filtrage des numéros de paquets par le transport reste en vigueur. **Le prochain paquet accepté peut modifier la sortie.**

L’accusé confirme le nombre de routes réarmées. Il ne prédit pas leur état après réception d’autres paquets. Clique sur **Signal…** pour obtenir une nouvelle mesure. Si l’accusé manque, si le moteur est remplacé ou si la connexion se coupe, vérifie l’état avant toute nouvelle intervention. Le pupitre ne répète jamais un réarmement. **Fermer le signal** revient au formulaire des adresses.

## Protocole local

Pour une sélection directe d’un seul projecteur RGB sur l’univers de sortie 1, la requête suivante prépare la lecture de la source Art-Net 7 sur l’univers 101.

~~~text
PIXELPLAN 0 7 WRITE ARTNET 7 101 1 80 250 500 0 ORDER R+G+B
~~~

Dans cet exemple, R est nouveau, G était déclaré sur l’univers 99 à un autre rang, B est identique et une autre source est déclarée sur G.

~~~text
OK PIXELPLAN #7 start=0 total=3 fixtures=1 new=1 changed=1 same=1 removed=0 spec=WRITE,ARTNET,7,101,1,80,250,500,0,ORDER,R+G+B 1@R@1@1@-@101:1:80:250:500@0 1@G@1@1@99:2:100:250:500@101:2:80:250:500@1 1@B@1@1@101:3:80:250:500@101:3:80:250:500@0 revision=4
~~~

`PIXELPLAN début tag paramètres` attend un index de ligne à partir de zéro, multiple de 32 et inférieur au total. Chaque ligne suit la forme `ID@attribut@univers_sortie@largeur@avant@après@autres`. Une adresse est `univers:canal:rang:maintien:retour` ou `-` en son absence. Les paramètres suivent l’une des deux formes suivantes.

~~~text
WRITE protocole source univers canal rang maintien retour pas ordre attributs
DROP protocole source ordre attributs
~~~

Les protocoles autorisés sont `ARTNET` et `SACN`. Les ordres sont `ORDER`, `REVERSE`, `X`, `Y` et `SNAKE`. Pour confirmer l’exemple à la révision 4, le pupitre réemploie les mêmes paramètres et choisit un nouveau tag.

~~~text
PIXELEDIT 4 8 WRITE ARTNET 7 101 1 80 250 500 0 ORDER R+G+B
OK PIXELEDIT #8 revision=5
~~~

Le moteur exige une première page sur la même révision et consomme cette revue à l’édition. Les messages de refus commencent par `ERR PIXELPLAN #tag` ou `ERR PIXELEDIT #tag`. `ERR commande appliquée …` signale une modification déjà effectuée avec un problème de sauvegarde. Le journal du spectacle conserve la commande interne `PIXELS` avec les paramètres, y compris la source. Les demandes de lecture et les tags n’y figurent pas. Le journal d’affichage général du pupitre ne recopie pas les commandes de cette vue ni le CID.

### Mesure et réarmement

La consultation suit la forme `PIXELSIGNAL tag protocole source attributs`. Le réarmement utilise `PIXELRESET révision ticket tag protocole source attributs` avec un nouveau tag. Dans cet exemple, cinq routes en perte sont réarmées sur douze emplacements. La révision du spectacle reste à 10.

~~~text
PIXELSIGNAL 81 ARTNET 7 R+G+B
OK PIXELSIGNAL #81 spec=ARTNET,7,R+G+B fixtures=4 total=12 absent=1 armed=1 live=2 hold=2 returning=1 timeout=5 end=0 clock=0 ticket=6 revision=10
PIXELRESET 10 6 82 ARTNET 7 R+G+B
OK PIXELRESET #82 count=5 revision=10
~~~

La somme des huit compteurs est égale au nombre de projecteurs multiplié par le nombre d’attributs. Le ticket vaut zéro si `timeout + end` vaut zéro ou si `clock` est non nul. Un ticket positif autorise une seule tentative, pour la même révision et les mêmes paramètres. Une autre consultation ou tentative, même refusée, remplace ou consomme le ticket précédent. Le moteur refuse un ticket âgé de 15 secondes ou plus. Le pupitre limite sa propre confirmation à dix secondes.

Les erreurs commencent par `ERR PIXELSIGNAL #tag` ou `ERR PIXELRESET #tag`. Les deux commandes sont transitoires. Leurs paramètres, le CID, le ticket et les réponses restent hors du journal d’affichage général. La mesure et le réarmement n’ajoutent rien au journal du spectacle.

## Vérifications locales

`python3 -B tests/pixel_routes_ui.py -v` utilise des réponses fictives et des fenêtres Tk masquées. Les essais couvrent les largeurs mixtes, le remplissage, les changements d’univers, les lectures non consécutives, les 8 192 lignes, les conflits et les pertes d’accusé. Ils vérifient aussi les huit compteurs, les refus de ticket, l’expiration pendant une confirmation, les réponses tardives et l’absence de seconde émission. Le banc de la vue n’ouvre aucun port et n’exécute ni moteur, ni logiciel vidéo. Il ne qualifie pas une liaison réelle avec MadMapper.

`cargo test --locked --test pixel_routes` vérifie les adresses compactes et espacées, les cycles entre renvois, les cellules, la restauration et la sélection de 1 024 appareils sur 16 univers. Après `cargo build --locked --release`, lancer `python3 -B tests/pixel_routes_protocol.py -v` sur un poste graphique. Le test compare les deux pages de 36 routes, interrompt le processus après sauvegarde et utilise deux émetteurs UDP confinés à la boucle locale. Une capture ArtDmx vérifie chaque composante après permutation du vert et du rouge, une ligne en sens inverse, le fondu de repli et le retour à la séquence.

### Changement de sélection pendant la confirmation

Le bandeau et la fenêtre partagent la dernière révision connue pour le même moteur. Si le bandeau a déjà vu une modification, la confirmation en cours est retirée et les réglages restent disponibles pour un nouvel aperçu. Une réponse tardive d’une ancienne page ne lance aucune écriture. Les reçus d’une commande déjà envoyée restent attendus jusqu’à leur propre échéance. Si le tube ne confirme pas la transmission, lire à nouveau les routes ou le signal avant de décider de la suite.

Le contrôle des changements en attente retient notamment la dernière page d’une proposition de 36 routes sur 12 appareils pendant que la sélection passe au seul appareil 9. Après un nouvel aperçu, seules ses trois entrées sont appliquées. L’annulation et le rétablissement vérifient la présence et l’absence des autres routes.
