# MadMapper · comparer deux fichiers OSCQuery

Dans **MadMapper → Liaison OSC et catalogue…**, choisir **Fichiers A/B…**. Cette fenêtre lit des fichiers locaux. Elle fonctionne sans cible, sans cue et sans serveur vidéo. Elle ne modifie ni la destination de la passerelle, ni ses réglages, ni les admissions du moteur. Les départs déjà autorisés restent possibles.

## Préparer une réattribution

1. Choisir **Ouvrir A…** et sélectionner l’arbre OSCQuery du projet de référence. La liste présente les chemins, les accès, les types et les domaines. Il est aussi possible de commencer par B.
2. Choisir **Ouvrir B…** pour le nouveau projet. Les nombres à côté de A et B indiquent le nombre de chemins dans chaque instantané. Le bilan va toujours de A vers B.
3. Filtrer par **Retraits**, **Modifications** ou **Ajouts**. **Écarts** les réunit. **Limites** recense séparément les lignes à vérifier, y compris celles qui figurent déjà dans une autre catégorie. Saisir une partie du chemin pour réduire la liste. Utiliser les flèches ou les touches de page dans le tableau pour parcourir les pages de 96 lignes.
4. Sélectionner une ligne. Le champ du bas montre le chemin OSC complet. Le détail présente les différences puis le contrat de chaque côté, dans l’ordre des arguments.
5. Avant toute correction effective, relire le [catalogue de la passerelle](mapper-catalogue-live.md), vérifier l’identité et la destination puis reprendre la [revue des cues](mapper-plan.md). Ne déduire aucun renommage du seul rapprochement d’un retrait et d’un ajout.

**Exemple.** Le chemin fictif `/Fond/Position` publie deux réels. Son premier domaine reste de −5 à 5. Le second passe de 0–4 à 0–2. Le détail signale **Arg. 2 · Maximum 4.0 → 2.0**. Avant de réutiliser la méthode, vérifier la fonction de la seconde coordonnée et les valeurs des cues, même si le nom reste le même.

## Lire le bilan

- Un tiret indique une donnée non publiée. Une borne absente diffère de zéro. L’astérisque signale un accès présumé selon les [règles du lecteur OSCQuery](catalogue.md). Si `ACCESS` manque, le lecteur présume l’écriture. La présence de `VALUE` lui fait aussi présumer la lecture.
- Le bilan suit le profil local pour les scalaires et les [méthodes de deux à quatre réels](osc-arguments.md). Il distingue notamment les droits, la livraison garantie, les bornes, les choix et les unités. Un passage de T à F, une permutation de choix ou une simple variation de la valeur publiée à droits constants ne changent pas le contrat.
- **Limites** comprend les méthodes non interprétables, sans droit d’écriture, exigeant une livraison garantie ou incompatibles avec les deux raccourcis réservés. Une méthode hors profil peut rester visible sans comparaison complète de ses domaines.
- **Sans écart** signifie uniquement que les métadonnées de contrat reconnues concordent entre les deux fichiers. Aucune identité de serveur, affectation de cue, autorisation ou image projetée n’est contrôlée. Une permutation de fonctions entre arguments aux mêmes métadonnées est indétectable.

## Fichiers et reprise

Utiliser un fichier `.json` UTF-8 de 1 Mio maximum contenant la racine OSCQuery avec `FULL_PATH` égal à `/` et un objet `CONTENTS`. Un objet vide est valable. Les fichiers de projet vidéo et les réponses d’identité seules ne conviennent pas. Le lecteur refuse notamment les liens, les remplacements pendant la lecture, les clés JSON répétées, les chemins incohérents, plus de 4 096 nœuds racine comprise ou plus de 32 niveaux. Les noms réservés et chemins réseau explicites sont exclus.

Seuls les fichiers choisis sont lus. Les chemins OSC, les types et les unités doivent être adaptés à un affichage au pupitre. La fenêtre ne conserve aucune identité de serveur, description, valeur observée ou adresse de fichier dans son bilan. Pour les choix textuels, seuls les nombres d’ajouts et de retraits apparaissent. Aucun export ni enregistrement dans le spectacle.

Remplacer un fichier exige un nouveau choix explicite. Annuler le sélecteur garde la sélection. Si le fichier choisi est refusé, le côté concerné est retiré et le bilan disparaît. **Vider**, **Fermer** ou **Échap** abandonnent le résultat en attente. La passerelle conserve ses propres contrôles d’état.

Vérification sur données fictives avec `python3 -B tests/mapper_files.py`. Aucun accès réseau ni lancement du moteur requis.
