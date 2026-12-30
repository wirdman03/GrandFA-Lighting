# Changer de fenêtre pendant un geste de conduite

Un appui appartient à sa fenêtre et au contrôle qui l’a reçu. Si un dialogue s’ouvre, si la fenêtre est masquée ou si un écran disparaît, **relâcher la commande physique**. Vérifier la page, la cue et les niveaux avant de reprendre. Il faut un nouveau geste. Un sélecteur interrompu peut encore afficher la valeur locale proposée. Vérifier le niveau du moteur avant de valider avec **DIM** ou **Envoyer**.

## En régie

- **Plans tactiles**. Un GO attend toujours le relâchement sur la même touche. La désactivation de la fenêtre ou le masquage du plan retire cet appui en attente. Un second appui reçu sur la même case avant le relâchement ne prolonge pas un FLASH ou un SOLO. Si la fenêtre entière disparaît, le plan revient en édition.
- **Exécuteurs**. Sortir de la touche avec la souris termine le maintien déclenché par ce pointeur. Une lettre tenue au clavier reste indépendante. Ouvrir **Affecter** ou **Aller…** interrompt les commandes de la banque avant d’ouvrir le dialogue, y compris si on l’annule. Un curseur masqué perd son geste, même si le moteur confirme la capture juste après.
- **Pupitre principal**. La perte de la fenêtre annule aussi les gestes en cours sur les deux faders et le grand master. Un relâchement tardif ne valide plus une valeur. Cette protection s’applique également aux boutons de validation de ces curseurs. Les boutons d’arrêt général restent indépendants.
- **Télécommandes**. Une simulation qui perd le contact est désarmée. Un appui est relâché sur son adresse d’origine, sans envoyer une valeur de fader à zéro. Vérifier la liaison puis réarmer volontairement la simulation.
- **Écrans**. Les [règles de placement](gestes-ecrans.md) restent valables. Si un retrait d’écran est constaté pendant qu’une fenêtre est réduite ou masquée, l’arrêt de ses gestes est immédiat au constat. Seul le placement attend des coordonnées fiables. Le retour de l’écran ne réarme rien.

Dans une seconde fenêtre restée accessible, un maintien distinct continue tant qu’elle garde sa propre commande. Si un dialogue accapare la saisie de tout le pupitre, plusieurs fenêtres peuvent perdre leurs gestes simultanément. Le relâchement porte sur la page, la case et le numéro d’appui initiaux pour un exécuteur. Plusieurs notifications de perte n’envoient pas plusieurs relâchements. Après perte de la liaison au moteur, le pupitre abandonne les gestes locaux sans renvoyer d’ordre à la séance suivante.

## Ce que vérifie le pupitre

Le pupitre reçoit les événements Tk de focus, de désactivation et de retrait d’une vue. Pendant un geste ou une simulation armée, il consulte aussi la capture Tk, la visibilité et la fenêtre qui détient le clavier toutes les 40 ms environ. Ce contrôle est refait avant les actions différées, notamment au retour de la première prise de fader. Il n’installe aucune capture. Si la souris a commencé son geste alors que le clavier était dans une autre vue, le focus peut rejoindre la première. Le passage du clavier vers une troisième fenêtre interrompt le geste.

Certaines répétitions de type X11 comportent une remontée et une pression de même date pour la même touche. Le pupitre retarde le traitement d’une remontée horodatée jusqu’au prochain temps libre de Tk. Il fusionne cette paire si elle est reçue dans l’intervalle. Deux pressions de dates différentes restent distinctes. Après une interruption, si la remontée physique s’est perdue, la première pression suivante peut rester bloquée jusqu’à son relâchement.

**Limites**. Une boucle d’interface occupée peut retarder ces vérifications. Un dialogue natif très bref qui ne signale aucun changement à Tk peut passer inaperçu. Une commande déjà admise par le moteur garde son effet. Aucune correction inverse ni nouvelle lecture de cue ne compense le geste. Les limites de maintien des [exécuteurs](wing.md) et des [plans tactiles](layouts.md) restent respectivement de cinq et trois secondes. Les [rails tactiles](tactile.md) conservent leur contrôle propre du premier plan et des contacts.

## Vérifications reproductibles sans périphérique

Depuis la racine contenant le moteur optimisé dans `target/release`, créer `.tmp` et l’utiliser pour les fichiers provisoires. Lancer séparément `python3 -B tests/focus_gestes.py -v` puis `python3 -B tests/focus_sliders.py -v`. Chaque programme retire toutes ses fenêtres. Les signaux reçus par les contrôles masqués sont rejoués par leurs liaisons Tcl si Tk ne les distribue pas. Les captures, les écrans, les contacts et les changements de focus sont simulés.

| Situation | Avant correction | Résultat attendu |
|---|---|---|
| GO du plan pressé, fenêtre désactivée, touche relâchée | Le numéro de lecture passe de `1:0` à `3:0`. | Il reste à `1:0`. |
| Dialogue entre la prise à 32 768 et le reçu du moteur | Les positions 51 000 et 55 555 sont transmises. | Seule la prise à 32 768 est envoyée. |
| Trois paires de répétition de la lettre A | Trois relâchements et trois nouveaux départs de FLASH. | Un maintien garde son identifiant jusqu’à la fin du geste. |
| Désactivation du pupitre, autre curseur en cours dans une seconde vue | Le grand master et les deux gestes de séquence sont envoyés. | Seul le curseur de la seconde vue est validé. |

Le moteur de test communique par tubes avec deux gradateurs 16 bits fictifs. Le banc vérifie les 512 octets des trames, les commandes, les départs et le fichier de sauvegarde. Il n’ouvre aucune sortie physique. Les résultats de cette simulation ne qualifient ni un périphérique tactile réel ni le comportement natif de chaque gestionnaire de fenêtres.
