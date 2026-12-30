# Méthodes OSCQuery à plusieurs arguments flottants

Le catalogue reconnaît les signatures explicites `ff`, `fff` et `ffff`. Chaque lettre désigne un argument flottant de 32 bits, dans l’ordre publié. Les tableaux OSC comme `[ff]`, les mélanges de types et les groupes de plus de quatre arguments restent indisponibles. Les raccourcis de cue et d’opacité conservent chacun leur type scalaire. Aucun chemin de commande supplémentaire n’est présumé présent dans MadMapper.

Dans une méthode publiée comme `fff`, une saisie telle que `0.1,-2,3E-1` représente trois nombres. Utiliser le point décimal et une virgule entre arguments, sans espace. La limite est de 32 caractères par nombre. Un groupe incomplet, un booléen, une valeur non finie, non représentable ou hors contrat fait refuser l’ensemble. Le pupitre ne corrige pas silencieusement les dépassements.

## Préparer une valeur

Depuis la [passerelle OSC](mapper-link-ui.md), sélectionner la méthode du catalogue et utiliser **Détail…** pour renseigner chaque argument. Les champs reprennent uniquement le brouillon de saisie. Le relevé publié sert à la comparaison. **Reporter dans la saisie** ne transmet rien. Relire la valeur, puis utiliser le geste ordinaire d’envoi ou [d’enregistrement dans une cue](mapper-bindings.md). Les types de la saisie manuelle restent scalaires.

## Métadonnées et relecture

Le champ RANGE peut manquer. Chaque composante peut alors accepter tout nombre représentable dans le profil. Si le champ est présent, un tableau comme `[{"MIN":0,"MAX":1},null,{"VALS":[0,0.5,1]}]` borne le premier argument, laisse le deuxième sans borne publiée et fixe trois choix pour le dernier. Les éléments nuls conservent leur position. Une valeur commune fournie sans tableau est répétée. Les attributs UNIT, EXTENDED_TYPE et CLIPMODE suivent le même ordre. Un tableau de longueur incorrecte ou imbriqué dans ces champs invalide le contrat.

Le témoin Q1 inclut chaque composante, ses bornes avant arrondi, ses choix, son unité, son type étendu et son mode de limitation. Les valeurs de commande sont codées dans l’ordre sous forme d’octets flottants. La description et le dernier relevé VALUE n’accordent aucun droit supplémentaire. Le format des témoins scalaires est inchangé. La disponibilité dans le catalogue ne vaut ni confirmation de la cible ni admission de la cue.

Une relecture n’est comparable que si la destination, le contrat et tous les arguments sont vérifiables. Un seul écart fait apparaître la ligne dans le bilan des différences. Un VALUE incomplet ou illisible ne fournit pas d’état partiel. Le relevé ne prouve pas le rendu de l’image.

## Contrat interne et vérification

Les commandes BRIDGE SEND, MAPSET et les réponses MAPVIEW utilisent les identifiants internes `F2`, `F3` ou `F4` et un seul champ de nombres séparés par des virgules. Le banc Python `python3 -B tests/osc_arguments.py` emploie des données fabriquées hors ligne et interdit les ouvertures de sockets.

Dans le banc sur la boucle locale, `python3 -B tests/mapper_link_ui.py` et `python3 -B tests/mapper_live.py` comparent les octets envoyés en direct et par une cue. La chaîne de types comprend toutes les lettres dans leur ordre d’émission et son remplissage propre, conformément au [format OSC 1.0](https://opensoundcontrol.stanford.edu/spec-1_0.html).

Les règles de position, de valeur commune et de métadonnées absentes suivent la [proposition OSCQuery de VIDVOX, section Other notes on attributes](https://github.com/Vidvox/OSCQueryProposal#other-notes-on-attributes).
