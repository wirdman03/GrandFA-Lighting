# MadMapper · retrouver les lignes en conflit avant correction

Dans **Plusieurs cues → Corriger un chemin**, choisir l’ancien chemin disparu et la méthode publiée, puis **Vérifier les lignes → Conflits**. La vue examine les deux chemins dans toutes les cues de la revue, même filtrées, dans l’ordre demandé puis par numéro de ligne. Elle couvre au plus 64 cues et 2 048 lignes. Les autres cues du spectacle restent inconnues.

| Indication | À vérifier |
|---|---|
| Collision | La même cue contient les deux chemins. Le nouveau est déjà occupé, même à valeur égale. |
| Répétition | Plusieurs index de la même cue utilisent un même chemin. Les types et les octets distinguent les répétitions identiques ou variables. Deux impulsions identiques restent deux ordres. |
| Autre cue | Le nouveau chemin intervient dans une cue sans ancien chemin. Cette seule présence ne bloque pas le renommage. |
| Hors limites ou choix | Contrôler les arguments signalés, numérotés dès 1, et les bornes publiées. |
| Contrat modifié | La valeur peut encore convenir mais le contrat Q1 reconstitué diffère. Vérifier le serveur et les propriétés de la méthode. |

Exemple fictif. Dans `2:7`, les lignes 1 et 9 pilotent `/atelier/Alpha` et les lignes 3 et 32 utilisent déjà `/plateau/Brume`. La nouvelle méthode `ff` accepte de 0 à 0,5 puis de 0 à 2. La ligne 1 contient `0.25,3`. Outre la répétition et la collision, seul l’argument 2 est hors limites. La ligne 9 avec `1,3` dépasse les deux bornes.

Choisir la ligne pour lire sa valeur enregistrée et le diagnostic complet sous le tableau. **Relire la ligne** demande au moteur la cue entière et vérifie son identité, sa révision et ses paramètres avant de pointer l’index dans l’éditeur. Le choix d’activation y revient à vide. Une relecture périmée exige une nouvelle revue. L’admission indiquée est celle du relevé local. Elle ne garantit ni émission, ni effet dans le projet vidéo. Une modification côté serveur reste invisible jusqu’à une nouvelle lecture volontaire du catalogue.

**Conflits** annule toute préparation et désactive la correction. Le calcul local peut être interrompu par **Retour au lot**, qui revérifie le lot entier. Aucun tri des lignes compatibles, retrait de doublon, changement de valeur ou remplacement n’est appliqué automatiquement. Les [conditions de correction](mapper-remap.md) restent valables. Une seule ancienne ligne refusée suffit à bloquer le lot. Pour une modification unitaire, vérifier manuellement la fonction et la valeur avant d’éditer, puis relire toutes les cues concernées.
