# Proposer un modèle à un poste maître

Un invité peut préparer un lot à partir d’un [modèle JSON local](extensions.md). Le poste maître reçoit les actions résolues, les simule et choisit de les accepter ou de les refuser. Un invité ne lance aucune macro sur le maître. Le nom du fichier, les libellés et les paramètres restent sur sa machine.

| Droit accordé par le maître | Choix accessibles à l’invité |
|---|---|
| **Lecture** | Lire la feuille, les reçus et le détail des propositions de feuille. |
| **Édition** | Proposer des éditions de feuille à la main ou à partir d’un modèle. Dans l’onglet de modèle, toutes les cibles doivent être visibles sur la page lue. |
| **Modèle** | Lire les identifiants autorisés en aveugle, proposer des niveaux d’intensité ou de couleur et consulter ses propres simulations. La feuille de conduite et les niveaux antérieurs restent privés. |

La liste des reçus permet de suivre les numéros, états, révisions et tailles des lots du groupe. Le détail d’un lot en aveugle est réservé au maître et à l’attribution précise de son auteur. L’invité voit les valeurs qu’il propose. Seul le maître voit les niveaux antérieurs de la couche modifiée.

## Préparer un essai en aveugle

1. Sur le maître, passer le programmeur en **Aveugle** et sélectionner de 1 à 16 appareils dans l’ordre souhaité. Vérifier leur grille de distribution. Les identifiants de ces appareils seront visibles du poste invité autorisé. Ses propositions utiliseront cette grille.
2. Dans [Travail partagé](collaboration-ui.md), ouvrir la session, saisir le numéro du poste et la durée, choisir **Modèle** puis **Accorder…**. Relire la liste des identifiants et la révision avant de confirmer. Vérifier l’association du certificat dans [Accès des postes invités](liaison-equipe.md).
3. Sur le [poste invité](team-guest.md), se connecter. Dans **Modèle JSON**, cliquer sur **Lire la sélection**. Avec un accès **Édition**, commencer par **Lire la feuille** sur la page des cues visées, puis revenir dans **Modèle JSON**.
4. Cliquer sur **Importer JSON…**, choisir un fichier local, sélectionner chaque paramètre à gauche et ajuster sa valeur. **Par défaut** restaure le choix du fichier pour ce paramètre. Les commandes résolues apparaissent à droite. Un changement de valeur impose une nouvelle vérification. **Effacer** abandonne la préparation locale.
5. **Vérifier** contrôle le format, les paramètres, les bornes et le périmètre localement. Seul **Proposer…** suivi d’une confirmation transmet le lot. Le registre du maître vérifie les attributs, les valeurs déjà présentes et l’effet de chaque étape sur une copie privée. Un reçu *En attente* confirme la réception.
6. Le maître utilise **Lire la liste** et **Examiner le lot**. Dans l’aperçu, chaque action donne les identifiants et les valeurs avant et après dans l’ordre de sélection. Un tiret indique l’absence de niveau sur cette couche. Les gradients sont calculés par le moteur selon la grille, y compris les ailes, les blocs et l’inversion. Contrôler chaque ligne avant **Appliquer…**. La confirmation expire au bout de 60 s au plus, ou dès la fin du bail contrôlé.
7. Une décision acceptée crée une entrée unique dans l’historique. **Annuler** ou **Rétablir** porte sur le lot entier. Les niveaux restent sur la sélection aveugle. Une édition acceptée suit aussi les règles du spectacle pour la sauvegarde automatique et l’invalidation des autorisations dépendantes de la révision. Vérifier ces autorisations avant la suite de la conduite.

**Le droit Modèle vise une seule révision.** Toute édition du spectacle le rend inutilisable pour une nouvelle proposition, y compris un aller-retour de sélection, un changement de mode puis retour ou une annulation suivie d’un rétablissement. L’auteur peut encore relire ses reçus jusqu’à expiration. Pour continuer, le maître révoque ce droit, vérifie la sélection, accorde une nouvelle attribution et réassocie le certificat. La réouverture du poste ne renvoie aucune commande en attente.

## Exemple de fichier local

Ce modèle convient à une sélection où chaque appareil possède un attribut DIM. Le choix R exige que tous les appareils disposent de cet attribut. Le fichier n’indique aucun numéro d’appareil.

~~~json
{
  "format": "lanterne.actions",
  "version": 1,
  "name": "Dégradé de répétition",
  "parameters": [
    {"id": "A", "kind": "choice", "label": "Attribut", "choices": ["DIM", "R"], "default": "DIM"},
    {"id": "N", "kind": "integer", "label": "Départ", "min": 0, "max": 65535, "default": 1200}
  ],
  "actions": [
    ["SET", "$A", "$N", "THRU", "30000"],
    ["ADJUST", "$A", "-100"]
  ]
}
~~~

Un modèle du rôle **Édition** peut par exemple contenir les deux lignes <code>["CUE_TIME","2:3","500","0"]</code> et <code>["FOLLOW","2:3","OFF"]</code> si la page courante contient la cue 3 de la séquence 2. Les noms de feuille doivent être encodés selon le [profil partagé](collaboration.md). FOLLOW peut faire avancer une séquence en cours dès son échéance.

## Limites et refus

- Le modèle local suit le format v1 de l’atelier. La proposition partagée contient 1 à 16 actions et tient dans 2 048 octets, sélection et séparateurs compris. Aucun découpage implicite. Une seule action refusée bloque tout le lot.
- L’accès **Modèle** accepte `SET attribut niveau [THRU niveau]` de 0 à 65 535, `ADJUST attribut décalage [THRU décalage]` de −65 535 à 65 535, `ADJUST attribut OFF` pour retirer le relatif et `RESET attribut` pour retirer l’absolu. Les attributs possibles sont `DIM R G B W A LIME UV C M Y CTO CTB CCT`.
- Une liaison à un preset, un phaser ou un autre effet sur l’une des deux couches d’une clé visée impose un traitement local par le maître. La vérification exige une vue complète du programmeur aveugle et accepte 512 lignes au maximum, y compris les lignes hors sélection et les états intermédiaires.
- `SELECT` peut modifier l’implantation même si les numéros semblent identiques. Les commandes de sélection, de grille, de direct, de lancement, de preset, de master, de calibration, de fichier, de vidéo et de réseau sont exclues de ce rôle. Les actions de feuille et les niveaux ne peuvent pas être mélangés.
- Un fichier est lu localement sur demande explicite. Les fichiers choisis doivent être ordinaires, sans lien et sur un volume de confiance. L’invité n’envoie ni le document JSON, ni son chemin. Les mots et valeurs présents dans les actions résolues sont transmis. N’y placer aucun renseignement privé.
- Après une coupure, lire les reçus avant toute autre proposition. Un accusé perdu peut correspondre à une opération déjà appliquée. En cas de message de sauvegarde automatique suspendue, le maître vérifie l’historique avant de sauvegarder. Un reçu rejoué n’est jamais une invitation à appliquer une seconde fois.

## Protocole et vérification

Les [règles de session](collaboration.md) s’appliquent. Les exemples supposent la session 1, l’attribution du poste 7 en génération 1, la sélection aveugle 2 puis 1 et la révision 8. Le maître local peut demander le périmètre puis confirmer cette attribution.

~~~text
COLLAB SCOPE 1
COLLAB GRANT 1 7 MODEL 60000 8 2,1
~~~

Le client envoie uniquement les suffixes suivants. Le transport authentifié ajoute les identifiants et son numéro de requête. Les verbes de transport restent identiques.

~~~text
STATUS MODEL
SUBMIT 1 8 MODEL BLIND 2,1 SET DIM 1200 THRU 30000 ; ADJUST DIM -100
SHOW 1
~~~

Le maître obtient les changements avec `COLLAB PREVIEW 1 1 8`, puis peut confirmer `COLLAB ACCEPT 1 1 8 CONFIRM`. Un aperçu en aveugle ajoute `scope=BLIND ids=2,1` puis des champs `verbe@attribut@avant@après@argument`. Les vecteurs indiquent une valeur par appareil. Le champ avant de SHOW est toujours `HIDDEN`. L’argument d’un dégradé indique les deux extrémités séparées par `:`. Le rôle Édition utilise le protocole de feuille historique.

À chaque soumission, aperçu et acceptation, le [registre](../src/collaboration/model.rs) travaille sur une copie privée du journal. Il compare la révision, le périmètre ordonné, la grille, les deux couches de chaque clé et les effets successifs. Le [rédacteur](../src/control/collaboration.rs) vérifie ensuite l’état du programmeur actif, la grille, le délai et la révision juste avant la demande de remplacement. Le moteur vérifie encore la révision au remplacement. Le temps de traitement et la latence jusqu’à la trame suivante restent variables.

Les tests suivants utilisent des spectacles synthétiques et des vues masquées. Le dernier banc exige le moteur optimisé et OpenSSL. Il crée deux identités temporaires et écoute uniquement sur `127.0.0.1`.

~~~sh
cargo test --offline --locked --test collaboration --test collaboration_model
python3 -B tests/team_models_ui.py
python3 -B tests/team_models_tls.py
~~~

Cette vérification locale couvre les droits, les conflits, la confidentialité des niveaux précédents, le retrait des autorisations, l’absence de seconde application, les erreurs de sauvegarde et l’annulation. Elle ne qualifie aucune machine distante ou sortie physique.
