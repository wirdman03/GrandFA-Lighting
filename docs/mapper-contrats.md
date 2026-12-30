# MadMapper · comparer deux catalogues sur les cues choisies

Avant de changer de projet vidéo, repérer les lignes à revoir même si le serveur publie encore les mêmes chemins. Préparer la comparaison sortie désarmée. Si une sortie est déjà armée, consulter d’abord les [effets d’une coupure](mapper-catalogue-live.md). La comparaison ne retire aucune admission et une commande déjà engagée ne se rappelle pas.

## Garder A et lire B

1. Dans **MadMapper → Liaison OSC et catalogue…**, lire le catalogue A et confirmer **Définir la cible** si nécessaire.
2. Dans **Paramètres de cue… → Plusieurs cues…**, saisir par exemple `1:1 2:3`, choisir **Comparer** puis, une fois la [revue](mapper-plan.md) complète, **Contrats A/B…**. Garder cette fenêtre ouverte. Elle retient en mémoire les lignes et contrats utilisés, la révision et la génération de A.
3. Dans la passerelle, vérifier la destination et utiliser **Lire** pour B. La revue ordinaire peut disparaître. Revenir à **Contrats A/B…** et choisir **Comparer B** sans confirmer la nouvelle cible. Ce bouton exploite uniquement la lecture existante.
4. Sélectionner une ligne pour voir la valeur, le bilan de chaque côté et les écarts détaillés. **Écarts seuls** masque les lignes sans anomalie détectée.

Une **Rupture** signifie qu’une ligne compatible en A échoue au contrôle [Q1](mapper-bindings.md) en B. **Admis en A** rappelle la situation lors de la revue initiale. **Pas d’écart Q1** renseigne uniquement sur les deux lectures. Aucun envoi, relevé de valeur, changement de cible, armement, correction ou validation n’est effectué par la comparaison. Contrôler séparément les admissions actuelles et la vidéo.

## Exemple à deux arguments

Pour la méthode fictive `/surface/position` de type `ff`, la borne haute du deuxième argument passe de 4 à 2. La ligne 4 de la cue `1:1` contient `0.25,3` et dépasse désormais cette limite. La ligne 4 de `2:3` contient `0.25,1` et reste dans la plage. Les deux contrats Q1 établis en A sont rompus, car la limite fait partie de leur empreinte. Vérifier chaque ligne avant de décider de la conserver ou de la recréer.

## Portée et péremption

- De 1 à 64 cues et jusqu’à 2 048 paramètres, une ligne par occurrence. Les déclenchements LINK MM, le MIDI, les descriptions, les valeurs courantes et les méthodes sans affectation sont exclus.
- Le détail distingue nom du serveur, destination HTTP et UDP, chemin disparu, type, accès, livraison et domaines. Les méthodes prises en charge à plusieurs arguments (`ff`, `fff`, `ffff`) sont comparées par position. Une permutation de rôles aux métadonnées identiques est indétectable. Les types hors profil ne donnent lieu à aucune correspondance supposée.
- A expire cinq minutes après sa lecture initiale. Une nouvelle revue, une modification de la liste, une édition signalée du spectacle ou une rupture de séance imposent de recommencer. Une nouvelle lecture ou une modification de destination efface le bilan B. La comparaison ne prolonge aucune validité et ne surveille pas le serveur à distance.

Vérifications locales avec `python3 -B tests/mapper_contracts.py` et `python3 -B tests/mapper_contracts_live.py`. Le second essai utilise le moteur local, un serveur synthétique et un témoin UDP sur boucle locale.
