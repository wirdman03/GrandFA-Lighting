# Routage des entrées vidéo et USB

Ouvrir **Sorties locales → Routage des entrées**. Cette vue configure les attributs délégués et surveille les échantillons reçus par le moteur. Elle ne lance pas MadMapper, ne branche pas de port USB et n’émet aucun paquet vers une destination externe. La déclaration d’une entrée USB et l’ouverture d’un port physique sont deux opérations indépendantes. Pour vérifier le poids de chaque source pendant un fondu et lire les octets DMX calculés, consulter [le mélange d’un attribut](melange-entrees.md).

## Créer une route

1. Choisir **Nouvelle**. Indiquer l’ID de l’appareil, un attribut présent dans son patch, le protocole et la source. L’identité de la route associe ces quatre champs. Pour Art-Net ou USB, la source est un numéro local de 1 à 65 535. Pour sACN, saisir un CID non nul sur 32 chiffres hexadécimaux. Le CID réservé à la sortie du banc est refusé.
2. **Entrée U** accepte de 1 à 32 768 en Art-Net et USB, de 1 à 63 999 en sACN. Le **Canal** est la première adresse entrante de 1 à 512. La largeur de l’attribut dans le patch détermine la lecture sur un ou deux octets. En 16 bits, le premier canal doit donc être compris entre 1 et 511.
3. **Rang** va de 0 à 255. Un rang local élevé prend le dessus. À rang égal, le moteur compare la priorité du flux, puis l’identité source. Art-Net et USB utilisent 100. sACN accepte les priorités de 0 à 200. Le programmeur absolu du direct garde la main. Les masters et traitements de sortie interviennent ensuite.
4. Régler **Maintien ms** de 25 à 10 000 et **Retour ms** de 0 à 10 000. Les valeurs proposées sont 250 et 500 ms. Adapter le maintien à la cadence réelle des paquets. Un retour nul libère immédiatement la route à l’expiration du maintien.
5. **Mémoriser** crée la déclaration. **Chercher** retrouve une identité sur les autres pages ou vérifie sa disponibilité. Pour modifier une route existante, sélectionner explicitement sa ligne. Modifier le rang, les délais ou l’adresse puis confirmer le remplacement. Si l’un des quatre champs d’identité change, le formulaire désigne une autre route.

Le remplacement, le retrait et le réarmement peuvent libérer immédiatement une valeur active. Ils demandent un second appui dans les huit secondes. Échap, la sortie de la fenêtre ou une modification de la saisie annulent cette confirmation. Un changement de propriétaire ou une reprise de flux observés pendant la confirmation l’annulent également. Des paquets peuvent arriver entre la dernière mesure et la validation.

**Réarmer** efface le dernier échantillon et autorise une nouvelle origine de compteur. L’action est transitoire. Les routes **Vidéo v1** des anciens spectacles ne proposent que le réarmement. Elles restent exclusives des entrées nommées pour le même appareil et le même attribut.

## Reprendre en fondu après une perte

Un appareil déjà alimenté par Art-Net, sACN ou USB peut changer de niveau sans nouvel ordre de lecture. Vérifier l’état du tableau et la conduite avant de réarmer. **Retour ms** règle le retrait d’une source qui disparaît. **Reprise ms** règle son arrivée après un réarmement ponctuel.

1. Choisir une ligne **Perdu** dont la source est nommée. Vérifier ID, attribut, identité, date du paquet, compteur et priorité. Pour ArtDmx, **Sans compteur** indique un flux entrant qui n’utilise pas la numérotation.
2. Régler **Reprise ms** entre 1 et 10 000. Garder 0 pour une prise immédiate. Cliquer sur **Réarmer**, vérifier la cible et confirmer. Échap annule. La durée revient à zéro après cette opération.
3. Après acceptation, la route attend un premier niveau complet et valable. Les sources de rang inférieur ou la séquence restent actives. La transition commence à l’arrivée du niveau. Pendant la montée, les niveaux entrants et le fond peuvent changer. Le programmeur et les masters restent applicables.

Une autre perte, une nouvelle configuration ou une nouvelle connexion exige de relire la source. Un ordre à résultat inconnu ne repart jamais seul. Pour les limites en cas de changement de priorité ou de seconde perte, consulter [Repli et reprise](repli-video.md).

## Lire le tableau

La page compte jusqu’à 16 déclarations. Le suivi demande une mesure toutes les 400 ms, au plus une requête de suivi en attente. **Suivi actif** permet de suspendre le suivi. **Actualiser** relit la page sans rejouer une modification. Une mesure âgée de 1,6 seconde ou davantage verrouille les écritures et le réarmement. Après une erreur de lecture, rétablir le suivi à l’aide du bouton **Suivi arrêté**.

Cliquer sur une route pour lire l’identité complète, le numéro du dernier paquet accepté, son horodatage en millisecondes depuis le démarrage du moteur, la priorité et la dernière valeur sur 16 bits. La colonne **Âge ms** mesure le temps écoulé depuis la dernière valeur reçue. Un paquet de fin sACN peut modifier le numéro et l’horodatage du dernier paquet sans modifier cette valeur. La colonne **Main** désigne le propriétaire avant master. Les compteurs en haut portent sur la page visible.

| Flux | Interprétation |
|---|---|
| **Armée** | En attente du premier échantillon depuis la déclaration ou le réarmement. |
| **Reçu** | Niveau reçu depuis moins de 25 ms. Le suivi peut passer directement à l’état suivant entre deux lectures. |
| **Maintien** | Le dernier niveau reste disponible jusqu’à l’expiration du délai. |
| **Retour** | Fondu vers les couches inférieures encore actives après silence ou fin sACN. La route peut garder la main pendant ce fondu. |
| **Perdu** | Le retour est terminé. Réarmer pour accepter un nouveau flux. |
| **Horloge** | Horodatage du dernier paquet postérieur à la mesure. L’âge et la propriété ne sont plus fiables. |

## Déclarer les renvois

Le graphe affiche en vert les routes de la page, de leur univers entrant vers l’univers de sortie, et en jaune les renvois externes déclarés. La sélection souligne le trajet en blanc. Utiliser les barres de défilement pour les grandes chaînes. **Tous les renvois** parcourt la fin de la liste pour inclure les déclarations des autres pages, jusqu’à 1 024 renvois. Les entrées vertes restent limitées à la page active.

Saisir deux univers de 1 à 63 999 puis **Déclarer**. Cette opération décrit au moteur une liaison externe connue. Elle ne crée pas la liaison physique. **Chercher** retrouve le renvoi. Le sélectionner puis confirmer **Retirer le renvoi** pour le retirer du modèle.

La vue signale les cycles visibles. Le moteur vérifie aussi les routes des autres pages et la propagation de l’intensité vers les cellules. Il peut donc refuser une boucle qui n’apparaît pas sur le dessin. Les chemins externes non déclarés restent inconnus.

## Dialogue et vérification

Le journal général donne un reçu court pour la création, le retrait et le réarmement d’une route. Le CID complet et les pages détaillées restent dans la fenêtre de routage. Une page périmée est écartée même si les deux fenêtres sont restées ouvertes. Le protocole moteur et le journal de spectacle conservent les identifiants nécessaires à la conduite.

L’ouverture demande `ROUTES 0 numéro`. Après validation de chaque page, les changements persistants passent par `ROUTEEDIT révision` avec `ROUTE`, `UNROUTE`, `FORWARD` ou `UNFORWARD`. Le réarmement utilise `ROUTEREARM révision REARM …`. Une révision périmée entraîne un refus et une relecture. Les mesures de suivi ne modifient ni le journal ni la révision. Après un délai dépassé, vérifier le résultat avant toute nouvelle action.

Après compilation optimisée, `python3 -B tests/routes_ui.py` contrôle le dialogue Tk masqué, les mesures incohérentes, les conflits, les trames Art-Net et sACN injectées en mémoire, le fondu et la perte, les anciens spectacles, la hiérarchie DIM et trois pages de routage. Le test vérifie la déclaration USB sans ouvrir de port physique. Il ne qualifie ni une interface USB réelle, ni le retour d’une application MadMapper réelle, ni un réseau de spectacle. Voir aussi le [banc MadMapper](madmapper.md).
