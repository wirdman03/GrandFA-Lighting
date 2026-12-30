# Relâcher les touches du pupitre après une interruption

Une perte de focus peut survenir pendant un FLASH, entre deux répétitions de
**Ctrl+G** ou avant la remontée d’une touche. **Relâcher les touches et
vérifier la cue avant de reprendre.** Si la remontée s’est perdue en
arrière-plan, la première pression suivante reste sans effet. Le pupitre
indique par exemple « Relâcher F1 puis appuyer à nouveau. » Le message
apparaît une fois par interruption de touche. Après son relâchement, un
nouvel appui est possible.

Cette protection concerne les raccourcis pris par la section de commandes,
y compris ceux de l’opérateur. Les écrans d’un même pupitre partagent la
liste des touches interrompues. Fermer la fenêtre d’origine ou passer d’un
écran à l’autre ne réarme pas une touche encore enfoncée. Le pupitre
identifie la touche par son symbole Tk en minuscules. Il ne distingue pas
deux claviers physiques qui présentent le même symbole.

## Qui termine le maintien

Dans **Playbacks**, **Alt+F1** avec les raccourcis actifs commande le FLASH
de la première piste affichée. La remontée du bouton de souris d’un geste
antérieur ne peut pas interrompre ce FLASH. La remontée tardive d’une
lettre ne coupe pas non plus le SOLO déclenché ensuite par le pointeur.

Une interruption du maintien libère la page, la case et l’identifiant
d’appui initiaux, si la liaison d’origine reste utilisable. Le retrait
répété de la même fenêtre ne multiplie pas les relâchements. Un autre
écran peut conserver un maintien indépendant sur une autre case. Le
[plafond des exécuteurs](wing.md) reste de cinq secondes. Un GO déjà
admis par le moteur n’est pas annulé par la perte de focus.

Pour reconnaître une répétition de type X11, Tk doit recevoir la remontée
et la pression du même symbole avec la même date avant le prochain
traitement différé. Les deux événements peuvent arriver dans deux
fenêtres du pupitre. Une date différente ou une remontée déjà traitée
permet un nouvel appui.

Les maintiens disponibles sur cette banque sont FLASH et SOLO. Il n’y a pas
de commande TEMP distincte dans le protocole des exécuteurs de cette version.

## Banc local

Depuis la racine du projet avec le moteur déjà construit dans
`target/release` et un dossier `.tmp` accessible en écriture, lancer
`python3 -B -X utf8 tests/surface_focus_events.py -v`. Utiliser l’interpréteur
et le binaire de la plateforme testée, avec un affichage Tk disponible.

Les fenêtres sont retirées. La prise de focus, l’affichage et le placement
des fenêtres secondaires sont neutralisés dans le processus de test. Les
événements de fenêtre et de souris sont adressés aux seuls widgets Tk
de l’essai. Si Tk les ignore, le banc appelle leurs liaisons Tcl enregistrées,
comme pour les touches du clavier. La boucle Tk traite les minuteries,
les retraits de fenêtres et les relâchements différés. Une capture par un
dialogue est simulée en substituant uniquement la réponse du canevas
interrogé, sans prise de capture réelle.

Deux gradateurs 16 bits du moteur privé occupent les quatre premiers octets
de l’univers 1. Les 508 autres doivent rester nuls. Chaque état observé
est comparé à la trame complète.

| État | DIM 1 | DIM 2 |
|---|---:|---:|
| Cue 1 au repos | 32 768 | 40 000 |
| FLASH de la case 1 | 65 535 | 40 000 |
| SOLO de la case 2 | 0 | 65 535 |
| FLASH et SOLO simultanés | 65 535 | 65 535 |
| Premier Ctrl+G, cue 2 | 15 000 | 40 000 |
| Nouveau Ctrl+G après relâchement, cue 3 | 10 000 | 40 000 |

Sur les huit scénarios du banc, cinq montraient initialement une commande
superflue et deux une absence d’avertissement. La fermeture avec une
remontée différée et la réouverture de l’écran fonctionnaient déjà.
Les essais vérifient les ordres, les accusés du moteur et les états
atteints. Ils ne mesurent pas la latence et ne qualifient pas la
distribution native des événements par le gestionnaire de fenêtres,
le branchement d’un écran réel ou le tactile physique.
