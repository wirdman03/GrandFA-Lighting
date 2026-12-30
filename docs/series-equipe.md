# Reprendre une série préparée par un autre opérateur

Sur le pupitre maître, ouvrir **Sauvegardes → Travail partagé…**. Deux parcours permettent de relire un [export de série](series-macros.md).

| Objectif | Point de départ | Après la revue |
|---|---|---|
| Reprendre la série dans l’atelier du maître | Sans aperçu de lot, **Série locale…** | Copier dans un brouillon, puis décider séparément de le vérifier, de l’appliquer ou de mémoriser une macro. |
| Contrôler le calcul d’un invité | **Examiner le lot** d’un poste Modèle, puis **Comparer au fichier…** | Revenir à la décision sur la proposition aveugle. La série du fichier reste hors de l’atelier. |

## Préparer le fichier

Sur le poste de préparation, générer les valeurs dans **Macros → Atelier et extensions… → Variantes… → Série**. Choisir **Au brouillon…** puis **Exporter…** dans l’atelier. Remettre ce fichier au maître par le moyen convenu entre opérateurs. Vérifier ensemble le spectacle, le patch et les ID attendus. Un titre de série ou un nom de fichier ne garantit ni l’identité de l’auteur ni la compatibilité des ID avec le spectacle.

**Ouvrir le fichier…** lit un document local à la demande. Le pupitre n’écrit rien à cette étape. Il ne publie ni le fichier, ni ses valeurs, ni son chemin aux invités. La session de partage peut rester fermée pour une reprise locale. Le canal [Modèle](modeles-equipe.md) conserve ses droits habituels et refuse notamment toute instruction de sélection.

## Reprendre le travail dans le brouillon

1. Écarter un éventuel aperçu de lot, ouvrir **Série locale…** et choisir le fichier. Relire tous les blocs par ID. Le panneau indique le nombre d’actions, de couches par appareil et d’octets.
2. Choisir **1 Lire l’atelier**. Le pupitre demande au moteur la sélection et le mode du programmeur à la même révision. Un grand effectif est accompagné de ses premiers ID et de points de suspension. Vérifier **DIRECT** ou **AVEUGLE**. Terminer tout brouillon incomplet et annuler tout contrôle encore en cours avant de recommencer.
3. Choisir **2 Au brouillon…** et confirmer. Le pupitre relit le fichier et vérifie que la fenêtre, le moteur, la révision, la sélection et le brouillon sont toujours ceux examinés. Un refus laisse le brouillon intact. Une série acceptée devient le brouillon local, sans commande d’application. Le choix entre application et mémorisation reste celui de l’atelier, ainsi que le numéro de macro. Si un modèle était déjà en cours, **Variantes… → Série → Retrouver le modèle…** permet de retrouver ses valeurs et son historique de lignes. Cette mémoire de retour disparaît à la fermeture de l’atelier. Pour conserver une nouvelle version, l’exporter séparément.
4. Dans l’atelier, utiliser **Comparer le DMX…** si une application immédiate est envisagée. Choisir l’opération, **Vérifier**, puis confirmer uniquement après la revue du moteur. **Mémoriser une macro** enregistre les actions. Pour les lancer ensuite, lire la macro et vérifier son exécution séparément.

L’application du brouillon remplace la sélection à chaque bloc. **Le dernier ID reste sélectionné**. En direct, les niveaux peuvent modifier la sortie immédiatement. Une saisie manuelle peut remplacer une liaison ou un effet. La vérification de l’existence des appareils et des attributs appartient au moteur lors du contrôle d’application ou d’exécution. Une seule annulation retire le lot appliqué.

## Comparer une proposition aveugle

Le rôle **Modèle** reste limité à la sélection aveugle accordée par le maître, de 1 à 16 appareils. Examiner la proposition et ouvrir **Comparer au fichier…** avant d’accepter ou de refuser. La fenêtre confronte l’ordre des ID puis chaque valeur absolue et relative au résultat calculé par le moteur pour cet appareil. L’ordre des lignes indépendantes dans le lot proposé peut différer. **Écart suivant** parcourt les différences, y compris les niveaux présents d’un seul côté. Une couche répétée ou un retrait dans la proposition empêche la comparaison.

Par exemple, sur la sélection ordonnée 1 à 5, une proposition `SET DIM 1000 THRU 40000` et `ADJUST DIM -101 THRU 101` a les mêmes extrémités que la série linéaire du guide. Avec `DISTRIBUTE ORDER WINGS 3` sur le maître, les trois appareils du milieu diffèrent sur les deux couches.

| ID | Série absolue | Lot absolu | Série relative | Lot relatif |
|---:|---:|---:|---:|---:|
| 1 | 1 000 | 1 000 | −101 | −101 |
| 2 | 10 750 | 40 000 | −51 | 101 |
| 3 | 20 500 | 1 000 | 0 | −101 |
| 4 | 30 250 | 1 000 | 51 | −101 |
| 5 | 40 000 | 40 000 | 101 | 101 |

Fermer une comparaison incomplète ou divergente écarte l’aperçu. La proposition reste en attente et le maître doit l’examiner de nouveau. En cas de concordance, **Fermer** rend la main à la [revue habituelle du lot](proposition-modele.md) tant que son autorisation reste valable. **Appliquer…** vise uniquement le lot proposé, en aveugle et sans sélectionner d’autre appareil. La concordance des niveaux ne garantit pas le même résultat DMX, qui dépend notamment de la conduite, des masters et de la calibration.

## Limites et interruptions

- Document `lanterne.actions` v1 de 32 768 octets au plus, sans paramètre. Entre 1 et 32 blocs, 64 actions et 4 096 octets de commandes au total. Chaque bloc commence par `SELECT` et un ID distinct de 1 à 65 535, suivi d’au moins une ligne `SET` ou `ADJUST`. Tous les blocs ont les mêmes couches et attributs dans le même ordre. Une couche ne peut pas apparaître deux fois dans le même bloc.
- Entiers décimaux sans zéro de tête ni signe `+`. Niveaux absolus de 0 à 65 535 et relatifs de −65 535 à 65 535. Seuls les niveaux déjà résolus sont lus. Aucun calcul de dégradé à partir du fichier, aucune déduction sur le modèle ou les variantes d’origine.
- Un changement de contexte, un retrait de la proposition ou l’expiration d’un droit coupe la revue concernée. Après une perte de liaison ou un changement de révision, **Actualiser** et reprendre la lecture. Fermer le panneau puis le rouvrir oblige à choisir de nouveau le fichier. Aucune décision ne repart automatiquement.

La [vérification sur plusieurs postes](series-tournee.md) suit une série depuis sa préparation jusqu’à l’exécution, l’annulation et la réouverture du spectacle.

Les essais du panneau utilisent des fenêtres retirées. Le parcours intégré vérifie les cinq gradateurs 16 bits, la trame, la cue en pause, le compteur vidéo du simulateur local, les décisions isolées et la réouverture. L’opérateur distant et les fichiers sont synthétiques. Le parcours n’utilise aucun appareil.
