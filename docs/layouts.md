# Plans tactiles

Ouvre **Vues → Plans tactiles…**. Le plan démarre en **Édition**, sans interroger le moteur. Tu peux préparer des touches sans déclencher de cue ni modifier la sélection du programmeur.

## Composer une page

1. Clique sur une case vide. Donne un nom à la touche, choisis son action, ses numéros et sa couleur.
2. Règle sa largeur et sa hauteur en cases. Le cadre en pointillé indique le futur emplacement. Clique sur **Ajouter** pour le valider.
3. Sélectionne une touche pour modifier ses réglages puis clique sur **Enregistrer**. **Réinitialiser** abandonne la saisie en cours. Termine cette saisie avant de changer de page ou de passer en conduite.
4. Pour déplacer une touche, fais-la glisser puis relâche-la sur la grille. Son format est conservé. Un cadre rouge signale un dépassement ou un chevauchement. La touche garde alors sa place. Les champs **Colonne** et **Rangée** permettent aussi de la placer précisément.
5. **Dupliquer** place une copie sur le premier emplacement libre de taille suffisante. **Retirer** supprime la touche sélectionnée. **Annuler** et **Rétablir** portent sur les modifications locales du plan, y compris les déplacements et retraits de pages.

Chaque page comporte **8 colonnes et 6 rangées**. Une touche occupe de 1 à 48 cases. Donne davantage de place aux titres longs pour éviter leur abréviation. Le nom choisi et la cible réelle sont affichés séparément. Les noms acceptent de 1 à 32 caractères imprimables sur une ligne. Ils servent uniquement à l'affichage.

Les commandes du haut permettent de créer, renommer, copier ou retirer une page. Les flèches et la liste de noms permettent de circuler entre les pages. Le plan accepte **16 pages** aux noms distincts. Il faut en conserver au moins une.

## Conduire

Choisis **Passer en conduite** sur une page non vide. Le bandeau ambre indique que les touches sont actives. Le passage en conduite ne lance aucune action. Une touche ordinaire demande un appui puis un relâchement sur la même touche. Sortir de la touche pendant le geste annule l'ordre.

**Un GO peut démarrer des liaisons vidéo et des enchaînements associés à la cue.** Vérifie les cibles avant la conduite, notamment après avoir déplacé ou renuméroté une cue. Les numéros inscrits dans le plan restent fixes.

| Action | Cible à renseigner | Effet |
| --- | --- | --- |
| Sélection · Groupe | Groupe | Rappelle la sélection et la grille du groupe dans le programmeur. |
| GO · Cue précise | Séquence et cue | Lance la cue indiquée. |
| GO · Cue suivante | Séquence | Avance d'une cue, ou démarre la première si la séquence est arrêtée. |
| BACK · Cue précédente | Séquence | Lance la cue précédente de la séquence. |
| OFF · Séquence | Séquence | Arrête cette séquence immédiatement. |
| GO · Exécuteur | Page et case d'exécuteur | Lance la cue affectée à cette case. |
| OFF · Exécuteur | Page et case d'exécuteur | Arrête la séquence affectée, même si une autre cue joue. |
| FLASH · Maintenir | Page et case d'exécuteur | Applique momentanément les intensités de la cue affectée. |
| SOLO · Maintenir | Page et case d'exécuteur | Applique l'impulsion et met à zéro les autres intensités de cette couche. |

Les numéros de groupe, de séquence, de cue et de page d'exécuteurs vont de 1 à 65 535. Les cases d'exécuteurs vont de 1 à 8. Le plan accepte uniquement ces neuf actions. Il ne permet ni macro libre, ni commande saisie en texte.

### Les deux types de pages

Changer de page tactile affiche d'autres touches. La page active des [exécuteurs](wing.md) se règle dans leur propre fenêtre. Ainsi, **P4 · E2** vise toujours la case 2 de la page d'exécuteurs 4. Si une autre page est active ou si la case est libre, la touche est grisée et indique **INACTIF**.

En conduite, les pages comportant des exécuteurs consultent leur état toutes les 500 ms. La touche active affiche la cue affectée, précédée de l’emplacement si la largeur le permet. Un point signale sa lecture. Le plan mémorise la page et la case. Un appui vise la cue affichée au début du geste. Le moteur vérifie la révision, la page et l’affectation à l’exécution. Si la cible change pendant l’appui, la touche reste sans effet. Vérifie la nouvelle cible avant de recommencer. Le [contrat des exécuteurs](wing.md) détaille cette protection.

### Maintien et relâchement

FLASH et SOLO démarrent dès l'appui. Le plan suit **un seul contact à la fois**. Évite de piloter simultanément la même case depuis plusieurs surfaces. Le relâchement identifie la page, la case et l’appui d’origine. Un refus ou une réponse tardive ne peut pas relâcher un nouvel appui sur la même case.

Le relâchement est demandé au retrait du doigt, à la sortie de la touche, lors de la perte de focus, d'un changement de page ou de taille de fenêtre, d'un retour en édition ou d'une fermeture. Le moteur limite également chaque impulsion à **3 secondes** si le pupitre disparaît. Il faut un nouvel appui pour la relancer.

**Retour à l'édition** ou **Échap** désactive les touches sans arrêter les séquences déjà lancées. Le rappel d'un [espace de travail](workspaces.md), le masquage du plan, le chargement d'un spectacle, une annulation du spectacle ou la perte du moteur ramènent également à l'édition. Le plan n'installe aucun raccourci global et ne réactive pas la conduite après reconnexion.

## Fichier local

Chaque modification validée est enregistrée dans `lanterne-layouts.json` dans le dossier du spectacle. Pour transporter le plan, conserve ce fichier avec le spectacle. Il reste séparé du journal, des sauvegardes et des positions d'écran. Le fichier `lanterne-layouts.lock` sert à coordonner les écritures entre pupitres.

Le fichier JSON est limité à 512 Kio. Il reste en version 1 tant que les cibles sont entières. Si une touche **GO CUE** utilise un [numéro décimal](numeros-cues.md), le format 2 écrit toutes les cibles de cue sous forme de texte canonique. Les autres numéros restent entiers. Après une renumérotation, le plan revient en édition. Contrôle et corrige les adresses avant de réactiver la conduite. Le pupitre valide les champs, les nombres, les cibles et les chevauchements. Il écrit dans un fichier temporaire du même dossier, synchronise et relit les données puis remplace le fichier de façon atomique après comparaison avec la version ouverte. Une modification concurrente interrompt l'écriture.

En cas de fichier inconnu ou illisible, le pupitre préserve l'original et désactive l'écriture et la conduite. Vérifie le fichier puis clique sur **Relire**. Cette commande recharge les pages en édition et efface l'historique local. Cet historique garde au maximum 30 modifications et ne survit pas à la fermeture de la vue.

## Vérifications

Le test des plans tactiles vérifie la grille pleine sur 16 pages, les déplacements, les collisions, les annulations et les erreurs de fichier. Des gestes simulés couvrent notamment la sortie de touche, le retour tardif d'un relâchement et la perte du pupitre. Le test intégré ouvre des fenêtres Tk masquées et contrôle les trames de deux gradateurs fictifs sur le moteur optimisé. Il vérifie le maintien maximal, le changement de page et le rappel d'un espace de travail. Il n'utilise aucune surface tactile physique.

```sh
TMPDIR="$PWD/.tmp" python3 -B tests/layouts_ui.py
```
