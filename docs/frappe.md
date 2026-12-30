# Régler un cycle au tempo frappé

Dans **Vues → Édition de cycle**, le bouton **Tempo par frappes…** propose une vitesse pour le groupe **SYNC1 à SYNC16** choisi. La mesure reste locale. Elle ne déclenche aucune lecture, n’écoute aucun son et n’envoie aucun message MIDI.

## Préparer et appliquer une vitesse

1. Lire un motif ou un numéro libre. Vérifier le tableau des pas. Si un pas est en cours de saisie, le valider avec **Modifier** ou **Ajouter**, ou l’abandonner avec Échap.
2. Choisir le groupe dans **Déphasage et horloge**. Les modes **FREE** et **TC** n’emploient pas la vitesse des groupes.
3. Ouvrir **Tempo par frappes…**. Vérifier le numéro, le type absolu ou relatif, la durée nominale et la mention de brouillon éventuelle. La mesure utilise le motif du tableau, y compris les pas préparés localement.
4. Cliquer sur **FRAPPER** une fois par temps, ou appuyer puis relâcher Espace lorsque cette zone a le focus. Continuer au moins quatre temps. **Recommencer** remet la mesure à zéro.
5. Dans **Un tour en**, choisir la durée d’un tour complet, de ¼ à 32 temps. On peut changer de subdivision pendant la mesure. Comparer la vitesse exacte au réglage entier réalisable et vérifier l’avance ou le retard annoncé.
6. Si la mesure est stable, cliquer sur **Reporter dans SYNC…** avant la fin du compte à rebours. Seule la saisie du groupe indiqué change. Les autres groupes, les pas, l’affectation et la phase restent intacts. **Annuler**, Échap dans la fenêtre de mesure ou sa fermeture abandonnent la proposition.
7. Vérifier la courbe puis cliquer sur **Appliquer la vitesse**. Seule la confirmation de cette opération permet au moteur de modifier le groupe. Une confirmation refusée laisse le chiffre en préparation. La valeur lue dans le spectacle reste indiquée sous le champ.

La vitesse agit sur **tous les cycles du groupe**, même ceux d’autres durées. La frappe ne recale pas le début du tour sur le dernier temps. La vitesse confirmée change la progression à partir de la phase déjà atteinte. Même principe pour l’annulation et le rétablissement du spectacle. Le gel à 0 % reste une saisie volontaire. **Annuler le dernier geste** dans l’éditeur concerne les pas et modèles.

## Exemple à 120 BPM

Pour un tour nominal de 1 000 ms, un temps dure 500 ms. Voici quatre possibilités pour les mêmes frappes.

| Un tour en | Durée visée | Vitesse exacte | Réglage | Durée réalisée | Dérive par tour |
| --- | ---: | ---: | ---: | ---: | --- |
| 1 temps | 500 ms | 200 % | 200 % | 500 ms | Aucune |
| 1,5 temps | 750 ms | 400/3 % | 133 % | 751,880 ms | 1,880 ms de retard |
| 2 temps | 1 000 ms | 100 % | 100 % | 1 000 ms | Aucune |
| 3 temps | 1 500 ms | 200/3 % | 67 % | 1 492,537 ms | 7,463 ms d’avance |

À 133 %, le retard théorique atteint environ 30,075 ms après seize tours. Ce chiffre quantifie l’arrondi de vitesse à tempo constant. La régularité des frappes, le délai de traitement des événements du clavier ou de la souris et la cadence des trames de sortie peuvent aussi influer sur la synchronisation perçue.

## Comment lire la stabilité

- L’horloge monotone du pupitre date chaque appui lors de son traitement. Garder une touche ou le bouton enfoncé compte pour une frappe. Les répétitions de touche sont filtrées, y compris les couples relâchement et nouvel appui espacés de moins de 35 ms.
- Un appui reçu moins de 100 ms après la dernière frappe retenue est ignoré sans prolonger la mesure. Un écart de 100 à moins de 200 ms, ou supérieur à 2 000 ms, commence une nouvelle série. La plage admise va de 30 à 300 BPM, bornes comprises.
- Le pupitre garde les neuf dernières frappes, soit huit intervalles au maximum. Il divise 60 000 ms par la durée moyenne d’un temps. **Stable** exige au moins trois intervalles, chacun à 10 % au plus de la moyenne. L’écart affiché est le plus grand de ces écarts absolus. En cas d’irrégularité, continuer pour remplacer les premiers intervalles ou recommencer.
- La mesure expire exactement dix secondes après la dernière frappe retenue. Le pupitre la revérifie au clic, même si l’affichage du décompte a pris du retard. Un retour en arrière de l’horloge invalide la série.

Le calcul conserve des fractions exactes. Pour une durée nominale `D`, un intervalle moyen `I` et `N` temps par tour, la durée visée vaut `I × N` et la vitesse en pour cent vaut `100 × D / (I × N)`. Le pupitre retient l’entier le plus proche, avec les demis vers le haut. Il refuse une vitesse exacte hors de 1 à 1 600 %, même si son arrondi rentrerait dans la plage. Pour ralentir un réglage trop élevé, choisir davantage de temps par tour. Pour accélérer un réglage trop bas, en choisir moins. La dérive vaut `100 × D / vitesse entière − I × N`. Une valeur positive indique un retard.

## Relecture et contrôles

Changer de groupe, d’horloge, de motif, de pas, de type ou de vitesse pendant la mesure peut la fermer. Une relecture, une révision devenue invalide ou une perte de liaison impose aussi de refaire la mesure. Le bouton de report revérifie le contexte avant de modifier le champ. L’application utilise ensuite la commande habituelle `PATTERNEDIT révision SPEED groupe vitesse`. Un refus pour révision périmée demande une relecture. Le journal ne conserve que le réglage `SPEED` accepté.

Le banc tests/tap_ui.py emploie une horloge simulée, 50 000 frappes de charge et des fenêtres Tk masquées. Il vérifie les seize groupes et subdivisions, les seuils, les annulations, les changements de contexte et l’espace requis à taille minimale. Avec le binaire de production compilé localement, il valide la commande du formulaire, le refus d’une révision périmée et une sauvegarde temporaire. Une réplique passive compare 127 trames de 512 octets à un calcul indépendant sur quatre gradateurs 16 bits lors de changements de vitesse, d’un retour à l’état précédent, d’un gel et d’une reprise. Aucune sortie physique n’est sollicitée.

Consulter aussi [l’éditeur de cycles](cycles-ui.md) et [les cycles relatifs](cycles-relatifs.md).
