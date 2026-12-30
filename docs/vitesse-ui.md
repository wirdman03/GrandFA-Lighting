# Régler la vitesse d’une séquence

Dans **Vues → Feuille de séquence**, afficher la séquence en lecture. Le pourcentage près de **Pause** ou **Reprendre** est la vitesse confirmée par le moteur. Un tiret signale une lecture inactive ou à vérifier.

Ouvrir **Vitesse…** et vérifier le numéro de séquence et la cue en tête du panneau. **La vitesse s’applique à la cue en lecture**, même si une autre ligne est sélectionnée pour modifier ses temps. Ouvrir ou fermer le panneau laisse la conduite en l’état.

- **50 %** ralentit de moitié, **100 %** rétablit la vitesse normale et **200 %** double la vitesse. Chaque bouton agit dès le clic.
- Pour un autre réglage, saisir un entier de **1 à 400** puis choisir **Appliquer**. La frappe, Entrée et la sortie du champ ne déclenchent aucun réglage.
- En pause, régler la vitesse de reprise puis choisir **Reprendre** dans la feuille le moment venu. Une vitesse de 1 % avance toujours. Pour immobiliser l’horloge locale, utiliser [la pause](pause-sequence.md).
- **STOP** reste accessible dans la feuille. Il arrête la séquence et oublie la vitesse. Le prochain départ après l’arrêt se fait à 100 %.

Tant que la lecture existe, les nouveaux départs réussis de cette séquence conservent la vitesse, y compris un rejeu, un départ automatique ou un rappel par exécuteur. Changer la vitesse ne lance aucune cue. **Une accélération peut rapprocher le prochain départ automatique et les actions qui lui sont associées**. Les autres séquences et les horloges partagées conservent leur propre cadence.

## Lire le temps restant

La feuille affiche le temps local. Le panneau détaille le temps joué au centième de milliseconde, puis deux lignes de durées restantes.

| Ligne | Temps local | Temps estimé |
| --- | --- | --- |
| Transition | Reste jusqu’à la fin du dernier délai et fondu de la cue | Durée à attendre à vitesse constante |
| Enchaînement | Reste total avant le prochain départ automatique, transition comprise | Durée à attendre avant cette même échéance |

**Ne pas additionner les deux lignes.** Le tiret indique l’absence d’enchaînement prévu. Zéro signale une échéance atteinte. En pause, la dernière colonne indique le temps **après reprise**, hors temps passé en pause.

Par exemple, après 600,50 ms jouées sur une transition de 1 200 ms et une attente supplémentaire de 500 ms, à 150 %, le panneau indique 600 ms et 1,100 s de temps local restant. Les estimations correspondantes sont 400 ms et 733 ms. Ce sont des relevés ponctuels. La feuille consulte le moteur deux fois par seconde. L’affichage et le prochain rendu peuvent donc suivre l’échéance avec un retard.

Les délais, les fondus, les phasers et les cycles libres suivent le temps local de la séquence. Les cycles TC et SYNC et les courbes de niveau pilotées par le timecode suivent leur propre référence. Un changement de vitesse ne réécrit ni les durées enregistrées, ni le spectacle, ni l’historique d’annulation.

## En cas de changement de lecture

Les contrôles de vitesse et de pause utilisent le même relevé récent. Une nouvelle cue, un rejeu de la même cue, une pause, une modification de vitesse ou un changement de moteur peuvent invalider une saisie. Le texte reste visible. **Reprendre le relevé** remplace le brouillon par le pourcentage actuel. Vérifier le numéro de cue et ressaisir la valeur si nécessaire. Cette action ne règle rien.

Après un refus ou une perte de liaison, attendre le retour du pourcentage. Le pupitre n’envoie jamais automatiquement une seconde commande de vitesse. Une réponse absente ne permet pas de déduire si le premier geste a pris effet. Les règles d’arrêt et de modification des temps restent celles de la [feuille de séquence](cues_ui.md).

## Contrôle technique

Le relevé `RATEVIEW séquence requête` associe l’ordre du départ et la génération de lecture à la vitesse et aux temps. L’interface vérifie aussi l’identité du processus, la séquence affichée, la cue active, la requête et la fraîcheur de la feuille et du relevé, inférieure à deux secondes. Elle réutilise le jeton complet dans `RATESEQ séquence pourcentage ordre:génération`, puis attend un nouveau relevé identifié pour réactiver les commandes. Le seul accusé de réception ne suffit pas. Un changement de vitesse effectif ajoute deux à la génération, un changement de pause ajoute un. La parité identifie donc la pause.

Les échéances locales sont des millisecondes entières. Pour un reste strictement positif déjà arrondi à la milliseconde supérieure, l’estimation en millisecondes est l’entier supérieur de `(100 × reste − fraction) / pourcentage`. La fraction désigne les centièmes de milliseconde déjà joués. Elle est retranchée une seule fois.

Depuis le dépôt, les essais suivants utilisent des fenêtres masquées. Le second nécessite le moteur optimisé compilé avec la commande de vitesse et emploie un spectacle temporaire.

~~~sh
python3 -B tests/sequence_rate_ui.py
python3 -B tests/sequence_rate_live.py
~~~
