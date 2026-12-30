# Retrouver le direct après une coupure en aveugle

Le parcours de contrôle fait travailler trois pupitres Tk masqués successifs sur **un seul moteur et un seul spectacle fictif**. Il vérifie séparément les pages du [programmeur](programmeur-ui.md), les niveaux reçus et le propriétaire des attributs. Une édition acceptée peut survivre à la perte de son reçu. Au retour, relire le programmeur avant toute nouvelle action.

## Résultat attendu au pupitre

- **En aveugle**, les valeurs et la sélection sont indépendantes du direct. L’édition du trim reste réservée au programmeur direct. Le passage en aveugle retire le repérage. Un maintien déjà posé reste prioritaire.
- **Au détachement**, le moteur retire les maintiens et le repérage, et il désarme les liaisons réseau DMX. Les séquences, les valeurs et le mode de travail subsistent. Une sortie externe peut conserver sa dernière image tant qu’elle ne reçoit rien. Le silence réseau ne prouve donc aucun niveau sur un projecteur.
- **Au rattachement**, vérifier l’identité du moteur, la capture récente et le mode affiché. Les champs inachevés, les confirmations et les sorties réseau exigent de nouvelles actions. Une entrée déjà perdue exige également le réarmement de sa route.
- **À l’annulation**, une seule édition est retirée. Une source dont le routage reste identique conserve son dernier échantillon et sa date. Les changements de programmeur, leurs annulations et le rattachement ne déclenchent pas une nouvelle lecture de cue.

## Niveaux vérifiés

La cue 7:8 met trois gradateurs 16 bits aux canaux 1 à 6 de l’univers 1, en ordre fort puis fin. Le grand master est à 65 535. La sélection directe est 2 puis 1. L’aveugle travaille sur 3 puis 1.

| ID | Cue | Absolu direct | Relatif direct | Trim direct | Sortie de référence |
|---|---:|---:|---:|---:|---:|
| 1 | 10 001 | — | +250 | +75 | 10 326 |
| 2 | 30 001 | 20 005 | −500 | +75 | 19 580 |
| 3 | 50 001 | — | — | — | 50 001 |

Le test compare la capture du nouveau pupitre avec les octets d’ArtDmx reçus sur un second port. Il vérifie les 512 canaux des paquets observés, dont les 506 canaux inutilisés qui restent à zéro. `TRACE` fournit séparément la valeur et le propriétaire, y compris le niveau sous un forçage.

1. Poser un maintien de 32 002 sur l’ID 2. Un repérage de l’ID 1 à 65 000 impose un niveau bas de 110 aux autres ID de la sélection. Le maintien gagne sur le bas. Le passage en aveugle retrouve 10 326, 32 002 et 50 001.
2. En aveugle, écrire 64 001 sur l’ID 3 et 62 002 sur l’ID 1, avec −2 700 et −5 700 en relatif. L’entrée ArtDmx de l’univers 9, source 19 et port physique 7, apporte 43 000 sur l’ID 1. Les corrections directes portent la sortie à 43 325. Après 1 600 ms de maintien, le retour de 1 100 ms descend vers 10 326. Une valeur de 63 000 reçue après la perte est refusée. Les deux autres gradateurs ne varient pas.
3. Modifier le relatif aveugle à −2 500 et −5 000. Le banc retire exactement le reçu réel de cette opération entre le lecteur et Tk, puis coupe la liaison. Le pupitre suivant relit cette édition à la révision suivante. Il retrouve les trois niveaux de référence sans le maintien.
4. Rouvrir explicitement les deux liaisons de test. La route reste perdue jusqu’à `REARM`. Réinjecter 43 000. `UNDO` retrouve les deux corrections précédentes. Le banc attend le début effectif du retour avant `REDO`. Les deux opérations conservent la valeur d’entrée, le numéro de paquet et sa date. La contribution de cette même trame diminue au fil du temps. La séquence retrouve la main à la fin du fondu.
5. Revenir au direct et repérer l’ID 1 à 61 000 avec un bas à 2 500 sur l’ID 2. Couper pendant ce repérage après la première pression de « Vider tout ». La confirmation disparaît. Le troisième pupitre retrouve la conduite sans forçage et rouvre uniquement la sortie de contrôle. Annuler puis rétablir la sortie du mode aveugle conserve les trois niveaux.

Les deux coupures laissent aussi une saisie `GO 7:8` et une ligne de transport incomplète sans saut de ligne. Les trois pupitres doivent présenter le même PID, le même repère `LOCALID` et la même clé de dossier, avec des interpréteurs Tk et des lecteurs distincts. La seule commande GO complète déclenche une fois la cue 201 du simulateur vidéo. Les compteurs `triggers` et `osc_count` restent à 1.

## Vérifier la courbe au bon instant

La date d’entrée est celle du paquet ArtDmx reçu sur la boucle locale. L’âge d’une lecture est la différence entre sa date moteur et la date d’entrée. Le délai entre deux affichages Tk ne sert jamais de référence. À chaque consultation, `ROUTES` et `ROUTEMIX` doivent retrouver la même entrée de 43 000, le même compteur et la même date. Les deux lectures peuvent appartenir à des phases différentes. Le banc vérifie la révision, le curseur du dernier paquet, la priorité, le propriétaire, le poids et le niveau à la date de chaque relevé.

Pour un âge entier `a` en millisecondes après admission, le nombre de millisecondes restantes dans le retour vaut `r = min(1100, max(0, 2700 − a))`. Le niveau de sortie 16 bits attendu est `10326 + (32999 × r + 550) // 1100`. La division entière arrondit un demi-code vers le haut. Le relatif de +250 et le trim de +75 se retrouvent aux deux extrémités. L’annulation et le rétablissement des saisies en aveugle ne redémarrent aucun compteur.

| Âge moteur | Niveau du premier gradateur | Propriétaire absolu |
| ---: | ---: | --- |
| 1 599 ms | 43 325 | Art-Net 19, maintien |
| 1 600 ms | 43 325 | Art-Net 19, début du retour |
| 1 875 ms | 35 075 | Art-Net 19 |
| 2 150 ms | 26 826 | Art-Net 19 |
| 2 699 ms | 10 356 | Art-Net 19 |
| 2 700 ms et au-delà | 10 326 | Séquence 7 |

Le lecteur conserve les `FRAME` datées de l’univers 1 avant que Tk ne remplace sa dernière image. Au maximum 256 trames par retour sont admises, avec échec explicite en cas de dépassement. Chacune des 512 adresses est comparée exactement. Avant la première prise effective de la source, seul le niveau de conduite est admis en attente du transfert réseau de [moins de 100 ms](net-dmx.md). Après la première trame haute, aucune interruption du maintien n’est tolérée. Les témoins doivent montrer un plateau, une valeur intermédiaire et le retour à la conduite.

Les paquets ArtDmx de sortie ne portent pas la date du rendu. Chaque niveau reçu entre le haut et la fin doit correspondre à un code possible de cette courbe à la milliseconde entière, sans remontée. Aucun saut direct du haut au bas n’est admis. La première `FRAME` intermédiaire provoque une seule interrogation de la route. Le lecteur signale un fil du banc qui écrit cette demande en série avec les commandes du pupitre. Le lecteur ne touche jamais Tk et ne se bloque pas sur le canal d’écriture. Le contrôle reste valable si Tk lit ensemble tous les paquets ArtDmx du retour après son achèvement. L’état `RETURN`, le propriétaire actif et la cause `TIMEOUT` restent obligatoires. Les deux autres gradateurs et les 506 octets inutilisés sont vérifiés sur tous les paquets du retour, y compris après l’injection refusée.

## Rejouer

Sur un poste disposant de Tk et du binaire optimisé dans `target/release`, depuis la racine du projet, exécuter les commandes suivantes.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp"
python3 -B tests/aveugle_reprise.py -v
python3 -B tests/aveugle_reprise.py -v --retard
python3 -B tests/programmer_ui.py
python3 -B tests/overrides_live.py
python3 -B tests/reattach_ui.py
python3 -B tests/route_mix_ui.py
```

L’option `--retard` diffère l’observation des pages UNDO et REDO jusqu’à des âges d’au moins 1 900 et 3 020 ms. Elle place aussi huit étapes de trois secondes avant l’ouverture du premier panneau de maintien. Tk, le lecteur et le moteur continuent à fonctionner. Le maintien de 1 600 ms et le fondu de 1 100 ms sont identiques dans les deux parcours. Chaque attente de réponse reste limitée à cinq secondes. Le panneau conserve son propre contrôle de fraîcheur.

Le superviseur utilise son [canal local habituel](reconnexion.md). Le moteur est arrêté en fin de parcours. Le dossier jetable doit rester vide sous Unix. Sous Windows, seul son verrou local `.lanterne-session.lock` est admis, fichier ordinaire vide sans point de réanalyse ni lien supplémentaire. Seuls des pairs UDP privés sur des ports éphémères de `127.0.0.1` sont configurés. Avant tout réarmement, le banc exige une configuration réseau vide et au moins 160 ms de silence après le rattachement. La reprise ne dépend d’aucun fichier enregistré.

## Résultats et limites

L’ancien banc réclamait une nouvelle image à 43 325 après chaque relecture UNDO ou REDO. Le refus observé en émulation Win32 a été reproduit sur Mac en décalant REDO à l’âge de 1 771 ms. À cet instant le fondu a déjà commencé. Un second échec, signalé pendant l’ouverture du panneau, provenait de l’alarme de 22 secondes comptée depuis la création du pupitre. Elle pouvait expirer malgré des réponses ponctuelles. L’alarme suit désormais l’échéance de l’étape en cours et signale le dernier état du panneau. Aucun défaut du moteur ou du panneau de maintien n’a été établi par ces deux incidents.

| Parcours | Paquets ArtDmx reçus | Trames datées par retour | Âge après UNDO | Âge après REDO |
| --- | ---: | ---: | ---: | ---: |
| Normal | 393 | 32 puis 32 | 236 ms | 1 848 ms |
| Observation retardée | 1 388 | 32 puis 36 | 2 019 ms | 3 115 ms |

Les quatre retours ont chacun produit 44 niveaux intermédiaires distincts. Le nombre d’images et les dates varient avec la cadence du poste. Les contrôles négatifs incluent une date déplacée de 1 ms, une remontée, un niveau monotone impossible, une disparition du fondu et des octets modifiés hors de la cible.

La comparaison porte sur les trames effectivement reçues. Un blocage qui empêcherait de constater le retour reste un échec du contrôle. Ce banc ne qualifie ni les pertes sur un réseau de scène, ni la latence d’un pupitre tactile, ni le comportement d’un appareil ou d’un logiciel vidéo externe. La perte d’un reçu est injectée de façon déterministe à l’entrée de Tk. Les deux ruptures de connexion et les deux rattachements au moteur sont réels.
