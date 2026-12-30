# Conduite simultanée · jalon 2

## Contrat de fusion

Les adresses de cue s'écrivent `séquence:cue`. Sans préfixe, la séquence 1 conserve les commandes historiques. Chaque piste possède ses cues, son tracking et sa propre horloge de transition pilotée par le temps monotone du moteur. Un GO prend un instantané de la cible suivie. Les identifiants de presets restent liés. Le premier STORE ou RECIPE crée la séquence. Les commandes de réglage exigent une séquence existante.

1. `GO 2:3` lance la cue 3 de la séquence 2. Seuls les attributs présents après tracking sont candidats. Un saut en arrière libère immédiatement ceux qui disparaissent. Les pistes masquées progressent. Sur interruption, la même piste repart de son niveau interpolé. Un attribut nouvellement introduit attend son délai avant de participer. En LTP, le départ initial prend le niveau de fusion au moment de la commande. En HTP à priorité égale, une nouvelle intensité part de zéro. Un changement de priorité imposé par l'opérateur prend effet immédiatement.
2. `FADER 2 32768` réduit de moitié les intensités de la deuxième piste avant comparaison. `PRIORITY 2 120` lui donne le rang 120 (défaut 100, de 0 à 255). Seul le rang le plus élevé participe pour chaque attribut, y compris si son niveau est nul.
3. À rang égal, `MODE 2 HTP` (défaut) donne la plus forte intensité. Les pistes HTP priment sur les pistes LTP pour DIM à rang égal. `MODE 2 LTP` fait participer l'intensité au dernier GO si toutes les pistes concurrentes de ce rang sont en LTP. Position et couleur suivent toujours le dernier GO. L'ordre des commandes tranche aussi les égalités HTP et les GO à la même milliseconde. Un GO revendique toute la cible suivie. Les deux octets PAN sont calculés après attribution du paramètre entier.
4. `STOP 2 800` retire la piste 2 et interpole ses attributs gagnants depuis leur valeur de sortie vers la fusion restante, recalculée pendant 800 ms. Une nouvelle prise de contrôle de même rang ou un rang supérieur peut interrompre cette restitution. Une seule sortie progressive par attribut. `STOP 2` est immédiat. `STOP` agit sur la piste 1. `STOP ALL` coupe les lectures, les sorties progressives et les impulsions. Il laisse intacts vidéo et programmeur.
5. Ordre après fusion, de la couche la moins prioritaire à la plus prioritaire, impulsion d'exécuteur, route vidéo, programmeur. Le grand master multiplie l'intensité finale. `TRACE 1 PAN` indique le propriétaire, le niveau final 16 bits, le niveau de base avant ces couches, le rang et le mode de la fusion, ainsi que la présence d'un fondu de sortie. `STATUS` détaille page, cues et réglages de chaque séquence. Une piste en sortie progressive est déjà retirée de la liste des GO actifs.

Ce contrat Lanterne est original. Le [manuel MA 2.5](https://help.malighting.com/grandMA3/2.5/HTML/cue_playback.html) décrit aussi des modes Super, Swap et Soft LTP. Les [priorités avancées de Lanterne](priorites.md) définissent leur comportement, les interactions avec les masters et les règles de passage de main.

## Programmation

| Commande | Portée |
|---|---|
| `BLOCK 2:3` | Matérialise le résultat suivi dans la cue, conserve les liens aux presets et détache la recette locale. |
| `TIME 2:3 PAN 800 200` | Remplace fondu puis délai, en ms, pour les appareils sélectionnés et l'attribut présent dans la cible. |
| `STOREGROUP 4` et `GROUP 4` | Mémorise ou rappelle une sélection ordonnée. Un remplacement incompatible avec une recette est refusé. |
| `GRID 3 SNAKE` ou `GRID 3 COLUMN` | Relit la sélection en rangées de trois, alternativement inversées ou parcourues par colonne. La dernière ligne peut être incomplète. Pas de coordonnées 3D persistantes. |
| `USE 5 OFFSET -2000` | Ajoute un décalage signé au preset 5 à chaque évaluation, saturé dans la plage 16 bits. |
| `RECIPE 2:3 4 5 OFFSET 1000` | Applique le preset 5 au groupe 4, décalage facultatif. Écrit la première ligne de recette. Les valeurs explicites restent prioritaires. Une nouvelle cue reçoit des temps nuls. Recalcul du groupe au prochain GO, du preset en direct. |
| `PHASER DIM 0 65535 2000 50 0 90 SMOOTH` | Niveaux, période ms, largeur %, phase initiale et incrément en degrés selon la sélection. CHASE pour les pas francs. L'effet démarre dans le programmeur puis redémarre à chaque GO après délai, y compris par tracking. Voir [phaser](phaser.md). |
| `ASSIGN 2:4 3:1` | Affecte la cue 1 de la séquence 3 à la touche 4 page 2. |
| `PAGE 2`, `EXEC 4 GO`, `EXEC 4 STOP 500` | Changer de page conserve les lectures. Un STOP vise la séquence affectée. |
| `EXEC 4 FLASH 300`, `EXEC 4 SOLO 300` | Impulsion de 1 à 5 000 ms sur les intensités de la cue à fader plein. SOLO éteint aussi les autres DIM de la couche séquence. Jusqu’à 32 impulsions simultanées. Voir [Exécuteurs](wing.md). Fin automatique même sans interface ou immédiate par RELEASE. |

Le journal v1 s'enrichit de commandes. Les anciens fichiers restent lisibles. Les anciennes versions du logiciel ne connaissent pas les nouvelles commandes. Affectations et réglages persistent. GO, STOP, PAGE, EXEC, RELEASE et TRACE sont transitoires. Le chargement ramène à la page 1 sans lecture. L'annulation transfère les lectures compatibles et la page active. Voir [stockage](stockage.md).

STOP ALL réarme également le [timecode](timecode.md). TC STOP seul laisse les séquences actives et retire le gain des pistes automatisées. Les [inhibitions et exemptions](fixtures.md) interviennent après la fusion. Le [programmeur](interface.md) possède une mémoire aveugle indépendante.

## Feuille de séquence et recettes

La [feuille de séquence](cues_ui.md) lit SHEET et commande NEXT, BACK, GO et STOP. TRACKING 1 OFF limite la prochaine restitution aux données propres à la cue. ONLY requiert le tracking. CUE_TIME 1:3 700 100 définit le fondu puis le délai général pour les prochains départs, en conservant les temps individuels. FOLLOW 1:3 200 enchaîne après le dernier fondu de la cue puis 200 ms. FOLLOW 1:3 OFF désarme le départ. La règle FOLLOW est lue en direct, y compris après annulation. Le temps de fin est celui calculé au GO initial, indépendamment de la phase des phasers.

Le moteur lance au plus un enchaînement automatique par séquence et par trame. Après une interruption il démarre la cue suivante au rendu courant. À égalité les départs automatiques sont ordonnés par numéro de séquence. Les repères timecode de la même trame priment sur FOLLOW. Aucun retour automatique à la première cue.

`ROW 1:3 2 4 5 OFFSET -100` écrit sur la cue 1:3, ligne 2, le groupe 4 et le preset 5 avec correction. Les lignes se calculent par numéro croissant. La dernière ligne l'emporte sur les clés communes puis les valeurs explicites sont appliquées. RECIPE garde son sens historique de ligne 1. `UNROW 1:3 2` retire la ligne, sauf si la cue deviendrait vide. BLOCK matérialise la cue et efface ses lignes. Le remplacement d'un groupe est refusé si une seule ligne devient incompatible.
