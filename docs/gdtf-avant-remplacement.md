# Comparer les fonctions avant de changer de personnalité

Une même valeur de GOBO peut sélectionner une autre fonction après remplacement. Le niveau du canal maître, par exemple COLOR, détermine la branche à lire. **Fonctions GDTF…** compare deux modes sur un ID, aux mêmes niveaux absolus. Pour le niveau du canal dépendant choisi, la fenêtre cherche aussi tous les niveaux du maître qui donnent des descriptions différentes.

## Préparer la comparaison

1. Vérifier la fiche du mode actuel dans [Plages GDTF](catalogue-gdtf.md). Elle doit être associée au bon ID, au bon profil et à l’adresse actuelle.
2. Ouvrir **Projecteurs → Plan de patch… → Remplacer…**. Préparer le [mode proposé](remplacement-ui.md) et sélectionner une seule ligne. **Vérifier** permet d’étudier les adresses d’arrivée du lot contrôlé. Avant cette vérification, la simulation utilise l’adresse actuelle et ignore les autres lignes. Elle reste disponible avec **Mode actuel** pour comparer deux personnalités aux offsets identiques, même si le patch ne demande aucune écriture.
3. Choisir **Fonctions GDTF…** puis le fichier local du mode proposé. La liste ne conserve que les modes simples reconnus avec exactement le profil prévu, dans le même ordre, octets fins compris. Lorsque plusieurs modes conviennent, choisir explicitement celui du projecteur.
4. Sélectionner un attribut dépendant commun. Saisir son niveau puis celui du maître, tous deux entre 0 et 65 535. **Comparer** affiche les codes DMX, les adresses du fort au fin, les références, les conditions inclusives et les fonctions ou positions de roue documentées. Vérifier les empreintes abrégées et les noms de modes.
5. Lire les intervalles du maître en bas du relevé. Ressaisir une de leurs bornes pour voir les deux branches à cet endroit. Le relevé distingue une différence de résolution ou de condition d’une différence de fonction, de sous-plage ou de roue. Des libellés identiques ne prouvent aucune équivalence mécanique.

## Exemple synthétique

Un GOBO 16 bits reste à 32 896. Sur la première fiche, le maître COLOR 16 bits passe de Fixe à Mobile au code 32 896. Sur la seconde, COLOR 8 bits change de branche au code 128. Pour un niveau absolu de 32 768, le code du maître vaut donc 32 768 sur la première et 128 sur la seconde. Le même GOBO sélectionne Fixe puis Mobile.

| Niveau logique de COLOR | Actuel | Proposé |
|---|---|---|
| 0 à 32 767 | Fixe | Fixe |
| 32 768 à 32 895 | Fixe | Mobile |
| 32 896 à 65 535 | Mobile | Mobile |

La conversion 8 bits utilise la division entière de `(niveau + 128) / 257`. La comparaison réunit les débuts de branche des deux maîtres dans le domaine logique, puis teste chaque intervalle à niveau dépendant fixe. Elle regroupe les intervalles divergents contigus. La comparaison porte sur le nom de fonction, le libellé de sous-plage, la roue, le numéro et le nom de position. Le décompte exclut les différences de résolution seules et les écarts propres au maître.

## Limites

- La fenêtre reprend les [conditions acceptées](gdtf-conditions.md). Un canal libre d’un côté et conditionné de l’autre est admis. Deux maîtres d’attributs différents entraînent un refus. Une matrice, des breaks multiples, des métadonnées de scène importées ou une association absente ou périmée ne permettent pas cette simulation.
- La source vient du catalogue local et la cible d’un GDTF ordinaire sans lien, limité à 64 Mio. Le changement observé du fichier, du catalogue, de la ligne, du lot, de la révision ou du moteur retire la comparaison. Une lecture qui dépasse quinze secondes est abandonnée. Une substitution indiscernable dans le patch simple reste possible. Toujours contrôler le mode physique et reprendre l’association après remplacement ou annulation.
- Aucune écriture, association automatique ou commande moteur. La fenêtre ne résout ni cue, ni preset, ni mélange, ni calibration. **Appliquer…** conserve les contrôles et la confirmation habituels. La comparaison n’accorde aucune autorisation et ne valide aucune transition.

Le test `python3 -B tests/gdtf_compat.py -v` parcourt les 65 536 niveaux dans les deux sens de conversion. Les essais Tk retirés avec moteur privé vérifient aussi les refus, la conservation du journal et du catalogue, les réponses tardives et les changements de contexte.
