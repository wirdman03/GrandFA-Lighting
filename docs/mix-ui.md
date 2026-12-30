# Priorités et masters

Ouvrir **Vues → Priorités et masters…**. L’ouverture demande la première page des séquences. Elle ne lance aucune cue. Les flèches parcourent les résultats par pages de 32 séquences. Choisir une ligne pour préparer ses réglages.

## Identifier la source d’un niveau

Saisir un ID de projecteur, choisir son attribut puis cliquer sur **Observer à 5 Hz**. L’en-tête indique la source de la valeur absolue, le résultat final sur 16 bits, la correction relative et sa source. Le résultat tient compte des masters et corrections applicables à l’attribut. Les deux colonnes de candidats permettent de comparer les contributions des séquences. Un tiret indique l’absence d’une contribution.

**Suspendre** conserve le dernier relevé. **Actualiser** relit la cible affichée. **Sans sonde** revient à la liste générale. La sonde fonctionne indépendamment du moniteur DMX et de la sélection du programmeur.

| Colonne | Lecture |
|---|---|
| Cue et ordre GO | Cue active et rang de son lancement. Le dernier GO possède le plus grand rang. |
| Mode et priorité | Règles utilisées pour comparer les candidats de chaque attribut. |
| Fader | Niveau de la séquence, y compris une éventuelle prise en main par un exécuteur. |
| Effectif | Gain de lecture avec l’automation temporelle et le master de lecture, avant le grand master. |
| Master | Numéro du master de lecture affecté. Un tiret indique une séquence indépendante. |
| Absolu et relatif | Valeur et correction proposées pour l’attribut observé. En Soft LTP, la pondération par le fader intervient après ces valeurs. |

Pour DIM, le master de lecture est déjà inclus dans les candidats. Hors Soft LTP, le fader et sa courbe temporelle y sont également inclus. Une correction relative peut être négative. La source de la couche relative peut différer de la source absolue.

## Régler le mode et la priorité

Choisir le mode, puis **Appliquer le mode**. Le bouton **Priorité** applique le rang saisi, de 0 à 255. Dans une même classe, le rang le plus haut prévaut, même si le niveau vaut zéro.

- **HTP** privilégie la plus forte intensité à priorité égale. À ce rang, une intensité HTP passe devant une intensité LTP ordinaire. Les autres attributs suivent le dernier GO.
- **LTP** donne la main au dernier GO entre candidats LTP de même priorité.
- **Soft LTP** se règle une fois le mode LTP appliqué. Le fader ou sa courbe temporelle pondère chaque attribut par rapport aux lectures LTP antérieures de même priorité. À zéro, la séquence cède la main. Quitter LTP désactive Soft.
- **SWAP** place le DIM en LTP devant les intensités HTP et LTP ordinaires. Les autres attributs suivent les règles LTP ordinaires.
- **SUPER** peut prendre la main devant le programmeur, la vidéo, SOLO et FLASH sur les attributs écrits. Pour l’activer dans cette vue, confirmer l’avertissement puis retaper le numéro exact de la séquence. Le grand master, le parent et la calibration continuent de s’appliquer selon leurs réglages.

## Préparer les niveaux

Les trois curseurs préparent le fader de la séquence choisie, un master de lecture et le grand master. Chaque champ accepte de 0 à 65 535. Le repère blanc sur chaque curseur indique le niveau lu. La couleur dorée signale une saisie locale.

- Faire glisser un curseur ou saisir une valeur. Les flèches gauche et droite déplacent le curseur de 257 unités. Avec Maj, le pas est de 1. Échap annule le glissement en cours.
- Pour affecter une séquence à un master de lecture, choisir un numéro de 1 à 16 puis **Affecter au master**. Le numéro 0 retire cette affectation.
- Cliquer sur l’un des seize indicateurs en bas ou choisir son numéro dans la carte du milieu. Cela sélectionne le master à éditer sans modifier son niveau ni l’affectation de la séquence.
- Cliquer sur **Appliquer** dans la carte correspondante. Un master de lecture agit sur les intensités de toutes les séquences qui lui sont affectées. Le grand master agit sur les intensités après la fusion, sous réserve des [exemptions](calibration-ui.md).

Les saisies restent locales entre les relevés et lors d’un changement de page. **Écarter les saisies** les abandonne pour toutes les pages. Les commandes déjà appliquées relèvent de l’historique du spectacle. Lors d’une déconnexion ou d’un conflit de révision, actualiser la vue et vérifier les valeurs avant de reprendre. La fenêtre ne renvoie pas automatiquement une opération refusée.

## Vérifications

Les essais masqués vérifient 35 séquences sur deux pages, les modes de fusion, les masters, la reprise de fader par un exécuteur, les conflits de révision et la persistance. Le parcours compare les codes DIM et PAN aux octets 16 bits capturés sur un moteur local isolé, sans projecteur ni sortie physique.

## Changement de cible et reprise par un exécuteur

Un appui appartient à la séquence ou au master affiché au départ. Le pupitre abandonne le geste si la cible, la liaison au moteur, la révision, la valeur de référence ou le brouillon changent en cours de route. Comparer les deux confirmations avant d'activer SUPER. Un fader repris sur une autre case reçoit son propre contrôle. Une modification de l'effet ou de la valeur DMX calculée n'interdit pas de régler un fader dont le niveau brut reste inchangé.

En suivi suspendu, si le pupitre reçoit une prise d’exécuteur avant la mise à jour du repère blanc, utiliser **Actualiser** et vérifier le niveau avant un nouveau geste. Un déplacement peut aussi précéder son accusé. Dans les deux vues de réglage, le moteur compare le niveau brut lu par le pupitre juste avant l’écriture, y compris à révision inchangée. Un refus conserve la saisie locale.

Pour le protocole de réglage, `MIXEDIT 6 FADER 1 10000 IFLEVEL 32768` demande 10 000 sur la séquence 1 à la révision 6 seulement si le niveau brut vaut encore 32 768. Le journal contient seulement `FADER 1 10000`. La forme courte historique reste acceptée, avec vérification de révision seule. La comparaison porte sur le niveau au moment de la commande. Un aller-retour non observé vers la même valeur est indiscernable.

Le banc des gestes interpose une prise sur tubes avant et après le dernier relevé. Après le refus, les deux octets restent à `80 00` et le journal est identique. Après relecture et nouvel appui, ils passent à `27 10` avec une seule écriture.
