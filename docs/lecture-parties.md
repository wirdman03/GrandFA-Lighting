# Comparer une ligne programmée à sa lecture

Dans **Vues → Parties et noms de cue…**, saisir la séquence et la cue, puis choisir **Lire la cue**. Surligner une seule ligne dans le tableau des temps à gauche et cliquer sur **Comparer en lecture…**. La fenêtre se place sur le couple ID et attribut de cette ligne. Elle reste ouverte à côté de la fiche pour laisser les commandes du pupitre accessibles.

Le surlignage reste local. Il ne faut pas cliquer sur **Sélectionner ces ID** pour cette consultation. Ce bouton distinct modifie la sélection du programmeur.

La comparaison demande un instantané au moteur. Si la cue est arrêtée ou si la séquence joue une autre cue, le moteur refuse le relevé. La consultation ne lance rien. **Actualiser** demande un nouvel instantané sur la même ligne. Échap ou **Fermer** libère la fenêtre de comparaison.

## Lire les deux états

Le bandeau **Programme relu** décrit la révision lue dans [Parties](parties-ui.md). Il indique les couches programmées, la partie, le fondu et le délai en millisecondes. L’origine **Individuel** est prioritaire sur **Partie**, elle-même prioritaire sur **Cue**. Une partie 0 sans temps individuel emploie les temps de la cue. Les valeurs saisies dans les champs et encore en préparation sont exclues.

Les colonnes **Absolue** et **Relative** décrivent la lecture au moment du relevé. La position locale est exprimée au centième de milliseconde. Elle tient compte des pauses et des changements de vitesse déjà joués. Le numéro de départ distingue deux appels successifs à la même adresse. L’heure de réception est celle du poste.

| Ligne du relevé | Interprétation |
| --- | --- |
| Comparaison | « Temps identiques » compare uniquement le fondu et le délai. Un écart de temps ou de présence de couche apparaît en jaune. Le moteur ne restitue pas l’ancien numéro de partie ni l’origine historique des temps. |
| Source en lecture | Valeur, preset avec son numéro et son éventuel décalage signé, cycle numéroté ou effet. |
| Fondu et délai | Durées prises au départ de cette lecture. Les modifications de temps de la fiche s’appliquent au prochain départ. |
| Transition | Délai, progression dans le fondu ou transition terminée. Le pourcentage indique le temps écoulé dans le fondu, tronqué au centième de pour cent. Une cible cyclique peut encore évoluer après le fondu. |
| Cible brute | Valeur instantanée de la source avant gain. Pendant le délai, une horloge locale débute à zéro. Une horloge partagée ou externe peut donner une phase différente. |
| Contribution | Échantillon de la couche après prise en compte du gain et du fondu, avant arbitrage avec les autres sources. L’absolu va de 0 à 65 535 et le relatif de −65 535 à 65 535. |

**En attente** pendant un délai signifie qu’aucune valeur précédente n’est encore portée par cette couche. Une couche préexistante peut au contraire tenir sa valeur pendant le délai. Un zéro numérique est une contribution valide. **Absente de la lecture** signifie que la programmation comporte désormais une couche que la lecture ne possède pas. Les deux peuvent manquer si l’attribut a été ajouté après le départ.

Pour connaître la sortie finale, consulter le moniteur DMX. Par exemple, avec un gain de 32 768 sur DIM, les cibles 30 000 et −3 000 peuvent donner des contributions de 15 000 et −1 500. Avec le grand master à 32 768, sans autre source ni correction, le mot DIM16 vaut alors 6 750.

### Quand la correction impose une limite

**Reprise limitée au GO** signale un passage de SUPER à LTP sur la même piste absolue, pendant son retour, lorsque la correction indépendante ordinaire redevient applicable et rend le niveau précédent inaccessible. La flèche indique le niveau antérieur et la somme atteignable au départ, avant master et calibration. Par exemple, **6 800 → 12 000** signale une nouvelle borne basse. Ce relevé historique reste attaché au départ même après le fondu. Au départ suivant, le moteur recalcule la limite sans réutiliser celle de la cue précédente.

Le champ facultatif `limit=avant:borne` précède la révision de la réponse PLAYTRACK. Il vise ce cas précis en LTP sans Soft, avec un écart supérieur à un code et sans correction cible dans la séquence relancée. Il ne détecte pas tous les changements de propriétaire ou d’intensité. Lire [les règles de prise de main](passage-main.md) et vérifier la sortie DMX.

## Exemple de diagnostic en répétition

Une cue tourne à 137 %. Sa partie 7 a démarré avec un délai de 99 ms et un fondu de 60 000 ms. Après modification de la partie à 0 ms et 0 ms, relire la cue, choisir DIM et demander la comparaison. Le programme indique les temps nuls, tandis que la lecture garde le délai et le fondu initiaux.

Si le preset absolu est relié à un autre preset, la cible peut changer immédiatement, même en pause. La pause conserve la position locale. Une renumérotation de la cue conserve également le départ. Reprendre la comparaison à la nouvelle adresse pour le vérifier. Un nouveau départ explicite utilise les temps nuls et change le numéro de départ.

## Portée et contrôles

La fiche n’actualise pas la lecture en continu. Un départ automatique, une autre commande ou un changement de référence peuvent avoir eu lieu depuis la réception. Vérifier le numéro du départ et actualiser avant d’interpréter le résultat. Si une modification de lecture est signalée au pupitre pour la séquence, il retire le relevé et propose une nouvelle mesure.

Un changement de ligne, de page ou de liaison invalide le relevé. Après une modification du spectacle, vérifier la révision en relisant la cue, puis choisir la ligne et rouvrir la comparaison. Le moteur exige la révision de la fiche et la cue en lecture. Le pupitre vérifie le numéro de demande, la connexion, l’adresse, l’ID et l’attribut. Une réponse après quatre secondes est ignorée. Une interruption ou un refus ne provoque aucun nouvel envoi.

L’inspection emploie uniquement `PLAYTRACK numéro révision séquence:cue ID attribut`. Le contrôle local de la connexion n’interroge pas le moteur. Les relevés restent hors du journal et des annulations.

Les essais sur pupitre masqué comparent les contributions aux trames synthétiques d’un moteur privé, avec un contrôle indépendant des arrondis. Les cas couverts comprennent l’édition pendant le fondu, la pause, la reliaison du preset, le changement d’adresse, le départ suivant et les deux sortes de délai. Voir également les [repères de conduite](temps-conduite.md).
