# Catalogue des cibles d’affectation

Le pupitre peut parcourir les séquences, puis les cues d’une séquence, sans changer le spectacle. Chaque consultation renvoie au plus 32 entrées triées par numéro croissant. Le catalogue n’effectue ni sélection du programmeur, ni affectation, ni lancement. Il ne réserve aucun geste WING.

## Choisir une cible

1. Commencer par `ASSIGNLIST 71 0 1` pour obtenir les séquences à partir du numéro 1.
2. Pour la séquence 7, demander `ASSIGNLIST 72 7 1`. Une séquence vide n’offre aucune cible. Une séquence absente produit une erreur.
3. Conserver l’adresse `séquence:cue` choisie et la révision examinée. Avant l’affectation, vérifier à nouveau la page, la case absolue, l’ancienne cible et la révision de la banque. Utiliser le mécanisme WINGEDIT déjà protégé par le ticket de la fenêtre affichée.

Les numéros de demande vont de 1 à 2⁶⁴−1. Le deuxième nombre est zéro pour le catalogue des séquences ou un numéro de séquence de 1 à 65 535. Le dernier nombre est un **identifiant de départ inclusif** de 1 à 65 535. Il peut tomber dans un trou. Les numéros sont des entiers décimaux ASCII sans signe ni zéro initial.

`previous` et `next` donnent les identifiants à reprendre dans une nouvelle demande. Zéro signifie que la limite est atteinte. Pour parcourir une liste entière, démarrer à 1 et suivre `next`. Après un saut libre, `previous` désigne le début des 32 entrées précédant le départ, ou la première entrée s’il en existe moins de 32. Dans ce dernier cas, les pages peuvent se recouvrir. Une recherche au-delà du dernier numéro permet de revenir par `previous`.

## Exemples de réponses

```text
OK ASSIGNLIST #71 revision=12 sequence=0 start=1 total=2 previous=0 next=0 name=- active=0 rows=2 S@7@C389@2@5@13 S@9@-@0@0@0
OK ASSIGNLIST #72 revision=12 sequence=7 start=1 total=2 previous=0 next=0 name=C389 active=13 rows=2 C@5@- C@13@4D
```

Chaque réponse tient sur une ligne. L’en-tête reprend le numéro de demande, la révision, la séquence et le départ. `total` compte toutes les entrées du catalogue demandé. `rows` est le nombre d’entrées effectivement renvoyées.

| Entrée | Contenu |
| --- | --- |
| `S@7@C389@2@5@13` | Séquence 7 nommée É, deux cues, première cue 5, cue 13 en lecture |
| `S@9@-@0@0@0` | Séquence 9 vide et sans nom |
| `C@13@4D` | Cue 13 nommée M |

Les libellés utilisent l’UTF-8 en hexadécimal majuscule, de 1 à 80 octets avant encodage. Le tiret représente un nom vide. Sur une page de cues, `name` est le nom de la séquence et `active` la cue en lecture, même en pause ou hors de la page. Zéro signifie qu’aucune cue ne joue. Ces indications sont ponctuelles. La lecture peut avancer sans changer la révision du spectacle.

## Lecture Python

```python
from ui import surface_assign_data as catalog

sequences = catalog.parse(send(catalog.request(71)), 71, revision=bank.revision)
cues = catalog.parse(send(catalog.request(72, 7)), 72, 7, revision=sequences.revision)
for cue in cues.entries:
    display(cue.id, cue.name, cue.id == cues.active)
```

`send` représente ici un aller-retour sur le canal local. Avec une interface asynchrone, associer la connexion, le dialogue et les trois entiers de chaque demande à sa réponse. Abandonner le choix si le dialogue a été remplacé ou si la révision a changé. Un refus reprend `ERR ASSIGNLIST #71` avec une explication. Un numéro de demande illisible est signalé par `#0`.

`Page`, `Sequence` et `Cue` sont immuables. `Page.entries` est un tuple. `parse` valide l’écho, l’ordre des champs et des entrées, les libellés, les bornes et la cohérence des curseurs. Le mot-clé facultatif `revision` impose la révision attendue. Toute réponse incompatible déclenche `ValueError`.

## Vérification et charge

```sh
cargo test --offline --locked -j1 --test assign_catalog
cargo test --release --offline --locked -j1 --test assign_catalog -- --include-ignored --nocapture
cargo build --release --offline --locked -j1 --bin lanterne
python3 -I -S -B -X utf8 tests/assign_catalog.py --measure
```

Le moteur consulte les clés voisines dans les tables triées. Une lecture examine au plus 32 clés antérieures et 33 clés à partir du départ, puis écrit au plus 32 entrées. Aucun numéro manquant n’est parcouru. Le relevé de séquences utilise la longueur et la première clé de chaque liste de cues. Il ne copie aucune feuille de séquence.

Les bornes sont de 6 134 octets pour les séquences et 5 725 pour les cues, préfixe OK inclus et hors fin de ligne. Le protocole refuse les réponses de 8 192 octets ou plus. Le banc Rust mesure des pages de noms complets avec 4 096 séquences et 4 096 cues dans la séquence examinée. L’option Python `--measure` mesure le temps CPU du décodage, hors transport et dessin.

Les essais utilisent un moteur local par tubes, en mode standard et avec `--exit-on-eof`. Les lecteurs du pupitre réattaché sont testés en mémoire après identification, avec des fragments de 29 octets. Sur un hôte Unix, les deux décodeurs Unix et Windows sont exercés. Ces essais n’ouvrent aucune connexion de pupitre ni aucun équipement.
