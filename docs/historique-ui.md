# Historique et points de retour

Ouvre **Sauvegardes → Historique et points de retour…**. La fenêtre consulte d’abord les 64 dernières éditions. Elle ne lit aucun fichier directement. Le moteur possède le journal, contrôle les révisions et valide les points.

## Revenir sur une ou plusieurs éditions

1. Choisis **À annuler** ou **À rétablir**. La distance 1 désigne la prochaine opération dans ce sens. Le tableau indique l’opération, son verbe et, lorsqu’elle est connue, sa cible numérique ou son adresse de cue. Les valeurs du programmeur, les commandes complètes et les noms du spectacle restent hors du tableau.
2. Parcours les pages de 64 lignes avec les flèches ou tape un numéro de page puis choisis **Voir**. Les doubles flèches rejoignent la première et la dernière page. **Actualiser** revient au début de la rubrique.
3. Sélectionne la dernière opération à inclure. Le surlignage montre les lignes concernées de la page ouverte. Le total affiché inclut aussi les pages précédentes. Par exemple, sélectionner la cinquième ligne de la deuxième page annule ou rétablit **69 opérations**.
4. Choisis **Annuler jusqu’ici…** ou **Rétablir jusqu’ici…** et relis le nombre affiché avant de confirmer. La réponse proposée est **Non**. Le moteur prépare le résultat à partir du journal et applique l’ensemble en une seule révision. La fenêtre relit les deux compteurs.

**Le rendu peut changer immédiatement.** Retirer une cue en cours peut interrompre sa séquence. Son rétablissement ne relance pas la lecture. Annuler un effacement du programmeur peut rallumer des appareils. Les lectures compatibles sont conservées selon les [règles de reprise](stockage.md). Une nouvelle édition supprime les rétablissements possibles et retire les autorisations MIDI de cue.

## Préparer avant de décider

Pour un journal long, tu peux remplacer l’étape 4 par la préparation en deux temps.

1. Une fois la distance choisie, clique sur **Préparer**. Le moteur prend une copie des lignes puis reconstruit la révision en mémoire sur un fil dédié. Les lectures continuent. Tu peux encore utiliser GO et STOP. Le programmeur et les valeurs DMX ne changent pas du seul fait de la préparation.
2. Quand le calcul est prêt, regarde le sens, la distance et la révision. Clique sur **Appliquer…** pour ouvrir la confirmation intégrée. **Revenir** permet de relire, **Abandonner** libère la préparation. La dernière confirmation seule applique le résultat. Une annulation peut rallumer des appareils ou retirer des éditions utiles. Contrôle le spectacle et les plans de sortie après publication.
3. Toute édition du spectacle rend le ticket inutilisable, même si une autre édition ramène les mêmes valeurs. Un changement de sélection ou d’espace retire l’autorisation du pupitre. Pour reprendre, abandonne la préparation encore visible, actualise la page, puis recommence. En cas de perte de liaison après confirmation, relis l’historique avant d’agir. Le logiciel ne répète pas la demande.

Un seul calcul peut être réservé à la fois. Le pupitre interrompt la revue au bout de 110 secondes. Fermer sans abandonner ou quitter la liaison peut laisser une préparation dans le moteur jusqu’à deux minutes. Un calcul annulé se retire entre deux commandes. La copie initiale des lignes, la publication et l’éventuelle sauvegarde automatique prennent encore du temps. Consulte les [mesures de préparation](historique-conduite.md).

Un appui reste lié au choix affiché au départ. Si tu changes de ligne, de nom ou de calcul avant de relâcher, le pupitre attend un nouveau geste. Cela vaut aussi après **Revenir** puis une nouvelle ouverture de la même confirmation. Tu peux toujours abandonner un calcul qui vient de se terminer pendant l’appui sur **Abandonner**.

## Conserver un point

Saisis un nom dans **Nouveau point**, puis choisis **Créer le point**. Un nom prend de 1 à 64 octets en UTF-8. Les accents peuvent occuper plusieurs octets. Les espaces aux extrémités et les caractères invisibles de formatage sont refusés. Le moteur refuse d’écraser un point de même nom.

Le point contient les éditions présentes dans le spectacle à la révision affichée. La pile des opérations à rétablir et les autorisations de sortie ne sont pas enregistrées. La liste **Points de retour** est classée par nom et indique la taille en octets. Sa capacité est de 1 024 points par dossier, dont une place réservée à la création d’un retour automatique. Quand toutes les places sont utilisées, une restauration ne peut plus créer sa copie de retour.

## Restaurer et revenir à l’état précédent

1. Dans **Points de retour**, sélectionne une ligne et choisis **Vérifier le point**. Le moteur lit et rejoue le journal de cette copie pour le contrôler. La fenêtre indique le nombre d’opérations et le temps restant, jusqu’à 120 secondes.
2. Choisis **Restaurer ce point…** puis vérifie le nom. La confirmation remplace le spectacle **en mémoire**, arrête les lectures et les passerelles et vide les rétablissements. La sauvegarde manuelle reste intacte.
3. Avant le remplacement, le moteur enregistre le spectacle courant dans un point distinct. Son nom, de la forme **Retour 123…**, reste affiché en bas de la fenêtre. Pour revenir à cet état, cherche ce nom dans **Points de retour** et vérifie-le à son tour.

La vérification appartient au point sélectionné, à la session et à la révision. Un changement de page, de sélection, de fichier ou de spectacle, une coupure de la liaison, `RELEASE`, `STOP ALL` ou l’expiration du délai impose de vérifier à nouveau. La fenêtre n’applique jamais une restauration à l’ouverture ou à la reconnexion.

Le moteur ne conserve qu’une vérification de restauration à la fois. Si tu vérifies un autre point depuis la fenêtre de récupération, la première confirmation est retirée même si sa réponse arrive plus tard. Vérifie à nouveau le point que tu veux restaurer.

## En cas de refus

- **Révision périmée ou opération concurrente**. Actualise la rubrique et contrôle les lignes avant toute nouvelle décision.
- **Réponse manquante**. Après quinze secondes, la fenêtre retire les actions en attente. La commande a pu aboutir. Vérifie l’état du spectacle et des points. Aucun ordre n’est renvoyé automatiquement.
- **Commande appliquée, sauvegarde automatique suspendue**. La modification en mémoire a abouti. Ne la répète pas. Relis l’historique, note le nom de retour éventuel et vérifie la [sauvegarde](stockage.md).

### Après une sauvegarde ou une reconnexion

Le bandeau relit l’état des fichiers à la fin d’une sauvegarde, y compris lorsque l’écriture échoue et que la révision du spectacle reste identique. Si un reçu ou une page plus récente montre que le spectacle a changé, actualise l’historique et refais ta sélection avant de demander une annulation. Une commande déjà envoyée conserve son suivi, sans second envoi. À la reconnexion, seule une nouvelle vérification du point permet une restauration.

Le parcours de régression croise les reçus de sauvegarde et d’annulation, y compris après plus de 32 commandes et un redémarrage du moteur.

## Vérification interne

```sh
TMPDIR="$PWD/.tmp" python3 -B tests/history_ui.py
TMPDIR="$PWD/.tmp" python3 -B tests/history_changes.py
```

Le banc Tk masqué couvre les pages, les confirmations, l’expiration, la perte de liaison et les réponses concurrentes. Le moteur optimisé travaille dans un dossier fictif. Le test vérifie les deux octets DIM16 avant et après les annulations et les restaurations, le refus d’un fichier changé après vérification, la conservation de la sauvegarde manuelle et le signalement d’une erreur de sauvegarde automatique après application.

Pour les gros retours et les bifurcations, voir [les essais d’historique long](historique-long.md).
