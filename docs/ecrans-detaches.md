# Conduire sur plusieurs écrans

Dans la barre verticale à gauche, toucher le moniteur, ou saisir `Menu "Displays"`. L’écran 1 est la fenêtre principale. Son numéro reste grisé et son témoin allumé. Toucher les numéros 2 à 7 pour afficher ou fermer les autres fenêtres. On peut aussi saisir le chiffre correspondant pendant que ce menu est ouvert. Fermer le menu avec sa croix.

Les fenêtres 2 à 5 commencent en grand format et les deux dernières en format compact. Les tailles dépendent du bureau disponible. Déplacer et redimensionner les fenêtres avec le système. Lanterne garde la dernière géométrie des fenêtres fermées en taille normale pendant cette exécution. Il ne détecte pas automatiquement la position des moniteurs.

## Préparer une conduite

1. Sur la fenêtre principale, rappeler la feuille et les groupes avec **Fixtures**. Sur la nouvelle fenêtre 2, toucher **Sequence Sheet**. Sur la 3, rappeler **Playbacks**.
2. Pour construire une autre disposition, toucher une case de la grille vide et choisir un panneau dans **Add Window**. Pour travailler sur un seul moniteur, utiliser **Screen** en bas du menu ou le sélecteur **D…** de **Configure Display**. En présence de fenêtres supplémentaires, ce sélecteur donne le focus à la fenêtre correspondante ou l’ouvre.
3. Saisir `Store View 10 "Régie" /Screen "1,2,3"` et vérifier les écrans sélectionnés avant de confirmer. Les [boutons de vues](vues-console.md) sont enregistrés sur ce poste. Un rappel multiple remet en place les grilles de ses écrans, y compris celles qui ne sont pas affichées.
4. Dans une fenêtre détachée, un bouton portant une seule grille la rappelle dans cette fenêtre. Une destination explicite, par exemple `View 3 /Screen "2"`, permet aussi le rappel depuis un autre écran. En cas de modifications non mémorisées, vérifier les numéros proposés avant de les abandonner.
5. Pour masquer les encodeurs uniquement sur la fenêtre de séquence, y ouvrir **Configure Display** puis désactiver **Show Encoder Bar** et appliquer les réglages. Les [préférences des fenêtres](ecran-pupitre.md) sont enregistrées séparément.

Les neuf boutons initiaux ne sont proposés tels quels que sur une nouvelle configuration. La fermeture d’une fenêtre conserve son brouillon jusqu’à la fin du programme. Pour reprendre après redémarrage, mémoriser les grilles et rouvrir les fenêtres.

## Une seule conduite

La page de projecteurs visible, la séquence consultée, les coordonnées des panneaux et la saisie sont locales à la fenêtre. La sélection des projecteurs, les modifications du programmeur, les exécuteurs et les sorties concernent le même moteur. Un changement lancé depuis une fenêtre peut donc affecter les valeurs visibles sur toutes les autres. Vérifier le numéro de la séquence avant un ordre de conduite.

Les fenêtres emploient un même canal vers le moteur. Deux demandes identiques de la page principale peuvent partager une réponse en vol. Chaque destinataire vérifie le numéro de requête, le moteur, le contexte, la révision et l’âge de cette réponse. Des pages différentes restent des échantillons à des instants différents. Les autres lectures, par exemple les couches ou le timecode, conservent leurs propres numéros.

- Si une grille change ailleurs pendant la confirmation d’une modification de vue, recommencer depuis la nouvelle disposition.
- Si un écran maintient Flash ou Solo, la case est occupée sur l’ensemble des écrans locaux, dès le premier appui. Une tentative concurrente sur cette case est refusée même si le premier reçu du moteur n’est pas encore affiché. Les autres cases restent disponibles.
- Fermer une fenêtre abandonne ses gestes. Le pupitre tente de relâcher tout contact maintenu tant que le moteur propriétaire est encore joignable.
- Le verrouillage de la console masque les fenêtres supplémentaires et vide leurs saisies. Le déverrouillage rouvre les fenêtres masquées. En cas de rupture de liaison, les gestes ne sont pas répétés à la reconnexion.
- Une bascule de la surface principale vers le diagnostic avec **Maj+F2** ferme les fenêtres supplémentaires. Ouvrir de nouveau les fenêtres à l’aide de **Displays**.

## Référence et essai

Le [menu Displays de grandMA3 onPC 2.5](https://help.malighting.com/grandMA3/2.5/HTML/ws_onpc_displays.html) décrit le premier écran permanent et les six commutateurs, et le [guide des fenêtres](https://help.malighting.com/grandMA3/2.5/HTML/wvm.html) distingue cinq grands écrans et deux petits. Lanterne les réalise avec ses propres fenêtres et conserve sa banque de dix boutons.

`python3 -B tests/surface_displays.py` exécute les essais sur un spectacle privé, un moteur local et des fenêtres Tk retirées du bureau. Le contrôle visuel des sept fenêtres sur le Mac emploie seize projecteurs fictifs. Il reste à qualifier le déplacement entre des moniteurs de densité différente, les contacts simultanés sur plusieurs dalles et le comportement des gestionnaires de fenêtres natifs sur les autres systèmes.
