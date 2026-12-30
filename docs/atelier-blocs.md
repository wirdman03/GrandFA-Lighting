# Atelier Trio · Un sélecteur commun pour trois pixels

Avec [atelier-blocs.gdtf](../examples/atelier-blocs.gdtf), observe comment le
même code DMX peut changer de fonction. Cette réglette fictive utilise le format
GDTF 1.2. Tu peux faire tout l’exercice hors ligne, sans appareil, sans ajouter
de projecteur au spectacle et sans confirmer de commande.

## Faire basculer le pixel du centre

1. Dans **Projecteurs → Plages GDTF…**, choisis **Liens GDTF…** puis
   **Atelier Trio**. Le pupitre ouvre le mode **Trio 5** et simule le pixel du centre.
2. Sélectionne la ligne **Entre blocs** dont le dépendant est **DIM · Centre**.
   Le verdict **M2 · Import direct refusé** concerne l’import ordinaire.
   Le lecteur de liens reconnaît les trois pixels et leur maître commun.
3. Entre `32767` dans **Maître** et `128` dans **Dépendant**. Clique sur **Simuler**.
   Le résultat indique **Duo · 128–255 · Haut**.
4. Remplace seulement le maître par `32768`, puis relance **Simuler**.
   Le même pixel indique **Trio · 64–191 · Milieu**.

Le canal de commande du rail sert de `ModeMaster`. Sur la première moitié de
sa course, chaque pixel possède deux plages. Sur la seconde, il en possède trois.
Le code d’intensité reste à 128. La simulation lit les plages du fichier et ne
prédit pas la lumière émise.

## Revoir les quatre blocs ensemble

Depuis cette même ligne, ouvre **Préparer les blocs…**. Dans **1 Patch**,
vérifie les valeurs proposées, `41` comme ID de l’ancre et `3.101` comme seul départ. Relis les
adresses puis passe directement à **2 Niveaux**, sans préparer l’ajout.
Les quatre codes de l’atelier sont déjà renseignés. Clique sur une ligne pour
modifier son code. **Entrée** passe à la suivante.

| ID et bloc | Adresse | Code initial | Maître à 32767 | Maître à 32768 |
| --- | --- | ---: | --- | --- |
| 41 Rail · CONTROL | 3.101 et 3.102 | 32767 | Sélecteur · Duo | Sélecteur · Trio |
| 42 Jardin · DIM | 3.103 | 63 | Duo · Bas | Trio · Bas |
| 43 Centre · DIM | 3.104 | 128 | Duo · Haut | Trio · Milieu |
| 44 Cour · DIM | 3.105 | 192 | Duo · Haut | Trio · Haut |

Change le code du rail en `32768`. Ses octets de poids fort et de poids faible
passent de `127 255` à `128 0`. Les trois codes sur 8 bits restent à `63 128 192`,
soit les niveaux `16191`, `32896` et `49344` sur 65535 avant mélange.
Ferme la fenêtre pour terminer l’exercice.

Pour [programmer ensuite les blocs](gdtf-edition-blocs.md), garde exactement
la même archive. L’ajout exige quatre ID consécutifs et cinq adresses libres
dans un même univers, avec un départ au plus à 508. La commande de niveaux
exige la sélection des quatre ID, sans aucun autre.

## Reproduire l’exemple depuis les sources

À la racine du projet, le générateur crée le fichier absent ou contrôle le fichier
identique. Il refuse d’écraser une version différente. Le test vérifie l’archive,
les adresses, les plages et les propositions du pupitre en mémoire.

```sh
python3 -X utf8 -B tools/exemple_blocs.py
python3 -X utf8 -B tests/exemple_blocs.py -v
```
