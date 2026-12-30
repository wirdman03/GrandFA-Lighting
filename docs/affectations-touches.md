# Affectations des touches F5

Sur chaque voie, les quatre rangées peuvent recevoir des fonctions différentes. Une fonction ne peut occuper qu’une touche de cette voie. Choisir une fonction déjà présente échange les deux touches. Plusieurs touches peuvent rester vides.

| Rangée, de haut en bas | Fonction initiale | Rôle |
| --- | --- | --- |
| 400 | Arrêter la séquence | `off` |
| 300 | Solo pendant le maintien | `solo` |
| 200 | Avancer d’une cue, ou démarrer sur la cible au repos | `go` |
| 100 | Flash pendant le maintien | `flash` |

Les autres choix sont le départ sur la cue affectée (`start`), la pause ou la reprise (`pause`), la cue précédente (`back`), [le maintien Temp avec durée de retrait](temp-pupitre.md) (`temp`) et une touche vide (`""`). En lecture, **Go+** avance depuis la cue active et **Goto** repart sur la cue affectée.

Le manuel grandMA3 décrit la configuration des fonctions et un verrou d’édition qui laisse la lecture disponible. [Assign, onglet Handle, version 2.5](https://help.malighting.com/grandMA3/2.5/HTML/executor_assign.html). Dans Lanterne, les quatre rangées correspondent à quatre touches distinctes. Le réglage couvre une fonction par touche. Les déclenchements multiples selon le relâchement ou les modificateurs, les dimensions de l’exécuteur et les fonctions des molettes restent hors de ce modèle.

## Choisir la cible dans Object

1. Dans **F5**, toucher le bandeau d’une voie. Pour sélectionner une des quatre rangées sans la lancer, toucher **Assign** dans le titre puis la touche voulue. La touche **Assign** de la section de commande ouvre aussi ce mode. **Échap** quitte la sélection.
2. Une voie vide affiche **Object**. Sur une voie occupée, toucher **Object** pour changer la cible. Le [catalogue](catalogue-affectations.md) propose 32 séquences par page. Les flèches passent aux pages voisines. Entrer un numéro au clavier puis appuyer sur Entrée pour atteindre le premier identifiant présent à partir de ce numéro.
3. Choisir une séquence puis sa cue. La cible actuelle et la nouvelle cible apparaissent avant la modification. **Remove** prépare le retrait du lien. Cliquer sur **Confirmer** ou appuyer sur Ctrl+Entrée pour appliquer. Entrée seule annule. La relecture du moteur confirme l’affectation. Fermer pendant cette attente ne retire pas une demande déjà envoyée.
4. L’affectation modifie le spectacle et peut être annulée par **Oops**. Aucun ordre de lecture n’est envoyé par cette fenêtre. Après une perte de liaison ou un changement de page, **Relire** et vérifier la cible. Une réponse tardive ne valide pas une nouvelle opération.

## Organiser les touches dans Handle

Choisir une touche dans le bloc de cinq colonnes à gauche. La touche sélectionnée porte un cadre jaune. Choisir une fonction à droite. Son emplacement actuel est indiqué sous son nom. **Defaults** rappelle la disposition initiale dans le brouillon. **Annuler** retrouve la disposition enregistrée. **Enregistrer** permet de relire et confirmer les quatre fonctions ensemble.

**Lock Executor** prépare le verrouillage ou le déverrouillage des touches sur ce poste. Tant que le verrou est enregistré, le panneau interdit aussi la réaffectation ou le retrait de la cible par **Object**. Les commandes de lecture restent disponibles. Une modification effectuée ailleurs dans le spectacle peut tout de même changer l’affectation. On peut alors déverrouiller une voie même si elle est devenue vide.

## Quand l’affectation change

Un profil local désigne une page, une case absolue et la cible numérique `séquence:cue`. La première case de la fenêtre 2 est la case 16. Une autre page garde son propre réglage.

- Si la cible change, la voie reprend ses quatre fonctions initiales. L’ancien profil reste mémorisé. Si sa cible revient, il s’applique à nouveau.
- Une voie libre donne quatre touches vides. Pour modifier ses fonctions, affecter d’abord une cible.
- Le verrou protège les réglages locaux. Le moteur et les autres pupitres ne partagent pas ce verrou. Pour modifier un profil verrouillé, enregistrer son déverrouillage puis ouvrir un nouveau brouillon. Si la cible a changé, le déverrouillage conserve les anciennes fonctions sur leur cible initiale.
- Une modification explicitement enregistrée pour une autre cible remplace le profil de cette case. La simple consultation et un brouillon inchangé préservent l’ancien profil. Revenir aux quatre fonctions initiales sur la cible mémorisée supprime le profil personnalisé si le verrou est ouvert.

Ces préférences suivent le compte local. Deux spectacles qui réutilisent exactement la même page, la même case et la même adresse de séquence et de cue retrouvent donc les mêmes fonctions.

## Utiliser le modèle

`ui.surface_handles` ne crée aucune fenêtre et n’envoie aucune commande. Il fournit les rôles à afficher et un brouillon immuable. Seul `save` publie une modification de l’ensemble des quatre touches.

```python
from ui.surface_handles import SurfaceHandles

h = SurfaceHandles(path).load()
before = h.recall(3, 16, "7:5")
draft = h.draft(3, 16, "7:5")
draft = draft.assign(200, "solo")
assert draft.role(300) == "go"
draft = draft.assign(400, "pause").lock(True)
saved = h.save(draft, 3, 16, "7:5")
assert saved.locked and saved.role(400) == "pause"
```

L’exemple utilise un chemin JSON absolu neuf. Dans le pupitre, reprendre la page, la case et la cible sur le relevé valide au moment de l’enregistrement. Si le relevé a changé ou si le pupitre s’est reconnecté entre-temps, abandonner le dialogue et relire. Le modèle vérifie les adresses fournies. Seul le contrôleur connaît la révision du spectacle, l’actualité de l’affichage et les autorisations de geste.

- `recall(page, slot, target)` consulte la mémoire. Une voie libre se lit avec `target=None`. Le profil expose `roles`, `role(row)`, `off_ms`, `locked`, `saved_target` et `stale`. Cette dernière propriété signale la présence d’un profil pour une autre cible.
- `draft(page, slot, target)` vérifie le disque et ouvre un brouillon. `assign`, `swap`, `defaults`, `lock`, `with_off_ms` et `with_roles` renvoient chacun un nouveau brouillon. `with_roles` accepte un tuple complet dans l’ordre `ROWS`. `dirty` signale une différence avec le profil ouvert.
- `check()` compare les réglages sur disque à la dernière lecture. `save(draft, page, slot, target)` vérifie aussi l’origine du brouillon et le verrou. Une relecture ou une publication rend les brouillons précédents caducs.
- En cas de `ValueError` ou `OSError`, conserver le dernier affichage valide et relire avant de proposer une nouvelle modification. Après une interruption de la confirmation, le remplacement peut déjà avoir eu lieu. Ne pas renouveler automatiquement l’écriture.

## Fichier local et vérifications

`surface-handles.json` se trouve à côté des préférences `surface-views-panes.json`. Le dossier est créé lors de la première modification enregistrée. Le journal de spectacle et les fichiers de vues restent séparés. Le format contient jusqu’à 4 096 profils dans 512 Kio. Les doublons de clés ou d’adresses, les rôles inconnus et les documents incomplets sont refusés en entier.

`LocalSetting` vérifie le dossier, les fichiers et le verrou d’écriture `surface-handles.lock`. Avant le remplacement, il compare les octets constatés à ceux de la dernière lecture. Une révision dans le fichier distingue aussi deux modifications successives ramenant les rôles à leurs valeurs antérieures. Le contenu publié est relu avant de remplacer le profil en mémoire.

```sh
python3 -I -S -B -X utf8 tests/surface_handles.py
```

Les essais dans le pupitre masqué vérifient aussi les deux onglets, la liste de 37 séquences avec numéros espacés, le choix de la cue 65 000 de la séquence 65 535, le déplacement de Go+, le verrou, la perte de focus et le changement de page en pleine confirmation.

Les tests sur fichiers synthétiques couvrent les 4 096 combinaisons de quatre touches, la réouverture, les changements de cible, les publications concurrentes, les erreurs avant et après remplacement, la corruption et les bornes de stockage.
