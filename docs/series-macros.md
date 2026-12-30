# Préparer une série de niveaux

Dans **Macros → Atelier et extensions…**, choisir **Appliquer le brouillon** ou **Mémoriser une macro**. Utiliser **Variantes… → Série** pour assembler les valeurs de plusieurs appareils. Le calcul utilise les [variantes mémorisées](variantes-macros.md). Il ne lit ni le patch ni la sélection du spectacle. Une saisie en cours qui n’a pas été ajoutée aux variantes ne participe pas au calcul. Une fois exportée, la série peut être [revue sur le pupitre maître](series-equipe.md).

## Exemple de rampe pour cinq appareils

Préparer cinq gradateurs sur les ID 1 à 5, par exemple en mode DIM16. Pour essayer le générateur seul, on peut travailler sans patch.

1. Dans le modèle de l’atelier, ajouter trois paramètres entiers. Choisir `ID` entre 1 et 65 535, `N` entre 0 et 65 535 et `R` entre −65 535 et 65 535.
2. Insérer les trois lignes suivantes dans le brouillon.

```text
SELECT $ID
SET DIM $N
ADJUST DIM $R
```

3. Saisir les valeurs ci-dessous, puis utiliser **Ajouter les valeurs du brouillon** pour chaque variante. Les valeurs du modèle peuvent ensuite être modifiées sans changer les deux variantes.
4. Dans **Série**, indiquer l’ordre `1 2` et l’effectif `5`. Lire les quinze actions. L’ordre `2 1` inverse le parcours, y compris les ID. Il conserve donc les mêmes niveaux par appareil. Pour inverser la répartition des niveaux sur scène, échanger les niveaux des deux variantes en gardant les ID fixes.
5. Choisir **Au brouillon…** et confirmer le remplacement local. Le pupitre conserve une copie en mémoire du modèle, de ses valeurs et de son historique de lignes. Pour les retrouver, ouvrir **Variantes… → Retrouver le modèle…**. Exporter d’abord la série si les changements qui y ont été apportés doivent être conservés.
6. Dans l’atelier, contrôler le mode direct ou aveugle, puis **Comparer le DMX…** pour un lot à appliquer. Vérifier avant de confirmer. En direct, le lot peut changer immédiatement la sortie d’appareils en service. Le dernier ID reste sélectionné. Une valeur absolue manuelle peut remplacer un effet ou une référence.

| N° | Variante | ID | N | R |
|---|---|---:|---:|---:|
| 1 | Cour | 1 | 1 000 | −101 |
| 2 | Jardin | 5 | 40 000 | 101 |

| ID | Valeur absolue | Correction | Résultat sur DIM16 dans l’essai isolé |
|---:|---:|---:|---:|
| 1 | 1 000 | −101 | 899 |
| 2 | 10 750 | −51 | 10 699 |
| 3 | 20 500 | 0 | 20 500 |
| 4 | 30 250 | +51 | 30 301 |
| 5 | 40 000 | +101 | 40 101 |

## Règles du générateur

- Commencer par un seul `SELECT` avec un ID explicite. Ajouter une ou plusieurs lignes `SET` ou `ADJUST`, chacune avec un attribut fixe et un niveau entier. Une couche au plus par attribut et par appareil. Les sélections relatives, les groupes, les lectures d’état, les actions globales, les appels et les commandes d’entrée ou de sortie ne sont pas admis dans une série.
- Sans effectif, reprendre les variantes désignées telles quelles. Un ordre vide reprend toute la liste. Les numéros sont séparés par des espaces et commencent à 1. Les ID peuvent être non consécutifs.
- Pour un dégradé de 2 à 32 appareils, prendre exactement deux variantes. Les bornes sont incluses. Interpoler chaque entier, y compris l’ID, et arrondir au plus proche. Une demi-unité exacte s’arrondit en s’éloignant de zéro. Un paramètre de liste garde la même valeur aux deux bouts. Le calcul refuse les ID en double, y compris après arrondi. Il ne recherche pas d’adresse libre et ne saute pas un appareil manquant.
- Le résultat tient dans les 64 lignes et les 4 096 octets d’un lot. Une série est un [modèle local](extensions.md) sans paramètre. L’export contient les lignes résolues. Le modèle et ses variantes restent exportables séparément. La mémoire de retour au modèle disparaît à la fermeture ou au remplacement du brouillon après confirmation.
- La préparation ne réutilise aucune vérification antérieure. Pour appliquer, le moteur contrôle le lot sur une copie de la révision visée. L’absence d’un ID empêche toute application. Un seul `UNDO` retire le lot. La mémorisation d’une macro se distingue de son exécution. Le contrôle des appareils se fait à l’exécution.

Le contrat local et le parcours avec moteur vérifient le dégradé signé, le dernier ID, l’annulation, le rétablissement, la réouverture, le refus d’un appareil manquant et la différence entre mémorisation et exécution. Les valeurs du tableau supposent un patch linéaire et l’absence d’autres sources ou de masquage.
