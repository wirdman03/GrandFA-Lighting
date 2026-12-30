# Lire le mélange d’un attribut

Dans **Routage des entrées**, sélectionner une route Art-Net, USB ou sACN puis **Mélange…**. Le moteur mesure toutes les sources du même ID et du même attribut à un seul instant. Le tableau peut dépasser la page choisie. La limite est de 64 sources, sans les renvois et les routes Vidéo v1. Une cible trop chargée donne un refus explicite.

**Actualiser le mélange** reprend une seule mesure. Le suivi des entrées continue à son rythme sans actualiser la fiche. Une saisie qui ne correspond plus à la route bloque l’ouverture. La consultation ne remplace aucun champ, ne prépare aucune édition et ne réarme aucune entrée.

## Lire une mesure

- **Bus** montre le niveau avant la première source et après la dernière. Les niveaux vont de 0 à 65 535. Le tableau commence par les déclarations inactives, puis traite les actives du rang le plus faible au plus fort. À rang égal, la priorité réseau puis l’identité de source départagent les lignes. Un tiret signale une information absente.
- **Poids** indique la fraction exacte de la source dans sa propre étape. Le reste vient du résultat précédent. La somme des poids n’a aucune raison de valoir 1. Pendant une montée suivie d’une perte, le moteur combine les fractions de montée et de retour avant d’arrondir. Une source peut être en tête avec un poids nul en début de montée.
- **En tête** désigne la dernière source active du bus. **Propriétaire** vient de la trace de sortie. Une valeur absolue du programmeur, un maintien PARK ou une séquence SUPER en retour peuvent supplanter la tête. Lorsque SUPER ignore entièrement le bus, les poids restent observables et les transitions avant/après sont absentes.
- **Sortie calculée** et **Octets calculés** tiennent compte du traitement final, y compris des masters et de la calibration applicables. Les deux adresses d’un attribut fin peuvent être inversées ou séparées. Un DIM virtuel agit sur les couleurs sans octet propre. Ces indications ne prouvent aucune émission ni réception matérielle.

Exemple synthétique. Une source établit 201. La suivante vaut 300 avec un poids de 450/500. Le moteur arrondit le résultat à 290. Si un PARK fixe la sortie à 201, la tête du bus reste visible avec la mention **sans la main**. Le champ **TRACE** défilable détaille le propriétaire, la valeur et les précisions publiées par le moteur.

Choisir une ligne pour voir l’identité complète, les délais et l’âge du niveau. Le **repère ROUTES** peut avancer lors d’une fin sACN sans rajeunir ce niveau. Le **curseur d’ordre** peut avancer sur un paquet court sans réception d’une nouvelle valeur complète. Art-Net à zéro indique l’absence de compteur. USB utilise un repère local sans curseur d’ordre réseau.

## Validité et reprise

La commande `ROUTEMIX tag revision id ATTR` reprend la révision de la page ROUTES. Le pupitre recoupe les réglages visibles, l’ordre des sources, le calcul de chaque étape et la cohérence des octets avec la sortie. Il ne compare pas les niveaux de deux instants distincts. Aucun accès aux paquets réseau n’est nécessaire.

La fiche indique dès réception une mesure figée à l’heure du moteur en millisecondes. Après 1,6 seconde depuis la demande, elle indique **Historique**. Si le suivi est arrêté et la page ancienne, actualiser les entrées puis rouvrir la fiche. Une réponse après trois secondes est écartée. Une erreur efface le résultat. Une modification de route, de sélection, de révision ou de session retire la fiche. Aucune requête n’est répétée automatiquement.
