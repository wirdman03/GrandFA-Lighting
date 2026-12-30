# Simuler un fondu avant de fusionner des recettes

**Fondu…** compare 512 octets DMX aux mêmes instants, avant et après le recalcul du lot entier. Une cue qui perd un lien peut retrouver un phaser, une correction suivie ou le temps propre d’une partie. La simulation montre leur effet sur les adresses physiques de l’univers choisi. Elle travaille sur deux copies du spectacle, sans départ en scène.

## Préparer la mesure

1. Dans **Recettes de cue… → Lot de cues…**, lire la séquence, cocher les recettes à recalculer puis choisir **Prévisualiser le lot**.
2. Sélectionner une ligne et ouvrir **Fondu…**. Vérifier la **Cible** parmi les cues du lot et l’**Univers** du patch.
3. Pour un seul GO simulé, garder **Départ** vide et **Durée avant GO** à zéro. Pour observer le passage depuis une autre cue de la même séquence, entrer son numéro et sa durée de lecture avant le second GO. Le premier fondu peut encore être en cours.
4. Choisir un intervalle qui encadre le changement attendu, puis **Simuler le lot**. Avec 500 ms, les mesures suivent le GO cible à +0, +500 et +1 000 ms. Changer un réglage efface le relevé précédent.

Chaque case donne l’octet **avant → après**. Les adresses qui diffèrent apparaissent en jaune en tête de liste. Les trois compteurs indiquent combien d’adresses changent à chaque instant. Un paramètre 16 bits peut occuper deux adresses éloignées, y compris dans l’ordre fin puis fort.

**Fermer** ramène au bilan. La mesure ne confirme aucune fusion. Fermer pendant une lecture abandonne la revue et oblige à reprendre l’aperçu.

## Comparer entre deux postes

**Exporter v7…** inclut cette simulation dans la [proposition de recettes](recettes-equipe.md). Le pupitre relit le lot et répète la mesure sur un nouvel aperçu local avant de créer le fichier. Un résultat différent bloque l’export. Le fichier comporte les réglages de la simulation et six empreintes, sans trames brutes ni ticket.

Sur le second poste, lire la séquence et choisir **Ouvrir un lot…** avec une sélection vide. Après les contrôles habituels, Lanterne rejoue le scénario sur des copies locales. Un seul octet différent suffit à refuser le lot. Le message indique l’univers, l’instant et le côté de la comparaison. Vérifier notamment la cue de départ, les réglages du projecteur et les niveaux des masters du spectacle.

**Retenir ce lot** reste un geste distinct. Refaire ensuite l’aperçu puis les deux gestes de confirmation habituels. Tout changement de sélection nécessite une nouvelle simulation pour vérifier le lot modifié.

Le fichier exige le lecteur `lanterne-recettes` version 7 et un moteur prenant en charge `RENDER`. Le bouton ordinaire **Exporter…** du bilan conserve les versions 3 à 6, sans comparaison d’octets. Un ancien lecteur refuse une proposition v7.

## Portée

Le moteur reprend le journal à la même révision, y compris les réglages persistants. Sur chaque copie, il quitte l’aveugle et vide le programmeur avant de simuler les GO. Il recalcule toutes les cues du lot sur la seconde copie, y compris la cue de départ si elle appartient au lot. Sans départ préalable, le scénario correspond à `PREVIEW` aux trois temps choisis.

Le moteur ne déclenche aucun FOLLOW automatique et n’avance pas la frise. Les horloges sont celles des copies. La phase courante du plateau, les autres lectures en cours et les signaux entrants ne sont pas repris. **Trois trames concordantes par scénario ne garantissent pas les instants intermédiaires, les autres univers ni la sortie réelle.** Une différence sur une autre adresse du même univers compte aussi.

Le journal actif peut contenir jusqu’à 65 536 entrées pour cette mesure. Lanterne vérifie que la future ligne de fusion tient dans la limite de taille de la sauvegarde, sans l’écrire. Le délai de 2 secondes est contrôlé entre les opérations de relecture et les calculs de trame. Une opération déjà commencée peut le dépasser. Une mesure interrompue ne publie aucun résultat partiel.

## Lecture privée

```text
COOKPROOF <requête> <révision> <séquence> <cible> 0 RENDER <ticket> <univers> <départ ou -> <durée> <intervalle> CUES3
```

Le ticket est celui du dernier `COOKPLAN` local valide. La cible doit en faire partie. L’univers va de 1 à 32 768. La durée va de 0 à 3 600 000 ms et l’intervalle de 1 à 3 600 000 ms. Le départ facultatif est une autre cue existante de la séquence. Son absence impose une durée nulle. Les numéros de cues suivent la [notation canonique](numeros-cues.md).

La réponse privée contient `render=1`, les paramètres vérifiés et les champs `before` et `after`. Chacun réunit trois trames en hexadécimal majuscule séparées par une virgule. Le JSON conserve la structure v6 et ajoute `transition`. Les champs `cue` et `source` sont en texte canonique, avec `null` pour un départ absent. `universe`, `hold` et `step` sont des entiers. Chaque entrée de `before` et `after` porte l’empreinte SHA-256 des 512 octets d’une trame, dans l’ordre chronologique. Ces empreintes ne signent pas le fichier.

## Cas reproductible

Le test automatisé crée les deux gradateurs de l’univers 3 avec les commandes `SHOW`. Le premier utilise les adresses 509 et 512, le second les adresses 4 et 1. Simuler la cible `4:5.2` depuis `4:1.25` après 1 000 ms, avec un intervalle de 500 ms. La partie du premier gradateur démarre avec 250 ms de retard. Le recalcul y révèle le phaser de `4:2.5`. Le motif relatif est également suivi.

| Instant | Premier gradateur avant → après | Second gradateur avant → après |
| --- | --- | --- |
| +0 ms | 4 000 → 4 000 | 4 000 → 4 000 |
| +500 ms | 11 017 → 3 767 | 4 000 → 18 000 |
| +1 000 ms | 24 950 → 6 200 | 4 000 → 32 000 |

À +500 ms, l’octet fin de l’adresse 512 passe de 9 à 183. En remplaçant uniquement 4 000 par 4 001 sur le premier gradateur de la cue de départ, les origines suivies restent identiques sur la cible. La version 7 détecte l’écart dès +0 ms.

Depuis la racine du dépôt, avec un moteur de la même version dans `target/release` et un environnement Tk disponible, exécuter `python3 -B tests/recipe_transition.py`. Le test crée des spectacles temporaires dans `.tmp` et retire les fenêtres de l’écran.
