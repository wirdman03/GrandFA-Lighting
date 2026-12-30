# Retrouver une position de roue après changement de mode

Une recette peut rester à jour et pourtant donner une autre position de roue. Les presets et les calculs de recettes suivent l’ID, l’attribut et le niveau logique. Le nom d’un gobo ou d’une couleur vient du fichier GDTF associé au poste. Une nouvelle table de fonctions peut changer le sens du code sans changer sa largeur.

## Comparer les niveaux avant de reprendre

1. Dans **Plan de patch → Remplacer**, lire les baisses de résolution. La confirmation signale aussi les ID dont le mode proposé comprend GOBO, GOBO2, COLOR, COLOR2 ou PRISM. Cette alerte indique une roue possible. Elle ne certifie ni la présence de cette roue ni son usage dans une cue.
2. Après remplacement, annulation ou rechargement, contrôler les [associations locales](plages-programmeur.md) dans **Plages GDTF**. Le catalogue reste indépendant du journal et de son historique. Un profil différent avec des adresses identiques peut être indiscernable dans un patch simple. Dans ce cas, retirer puis refaire l’association, même si la fiche semble valide. Vérifier aussi l’ordre des attributs du profil personnalisé, dont la signature doit correspondre exactement.
3. Sélectionner les ID dans le programmeur, ouvrir **Plages GDTF → Catalogue**, puis **Relire le patch → Comparer des niveaux…**. Choisir l’attribut et saisir deux niveaux absolus entre 0 et 65 535, par exemple ceux d’une ligne du [lot de presets](presets-lots.md) après décalage. Ne pas saisir directement un code 8 bits ou une correction relative. Calculer d’abord la valeur absolue à comparer. Si les décalages diffèrent selon les ID, comparer chaque paire séparément.
4. Lire les deux codes et les plages obtenues **sur la même fiche**. Cliquer sur une ligne pour voir les fonctions, les intervalles inclusifs, les positions documentées, les adresses du fort au fin et le début de l’empreinte du mode. La barre horizontale donne accès aux noms longs. « Même code » et « Même plage » comparent A à B pour cet ID. Deux ID dont les codes ou les noms sont identiques peuvent avoir des fonctions différentes.
5. Vérifier la [capture locale](plages-programmeur.md) pour la lecture en cours, puis les liens manuels et calculés. Le comparateur n’émet rien. Il ne résout ni cue, ni tracking, ni couche relative, ni calibration, ni mélange. Il ne vérifie aucune position mécanique.

La comparaison suit l’ordre du programmeur par pages de 64, jusqu’à 4 096 ID. Les compteurs concernent la page affichée. Une fiche manquante ou périmée, ou l’absence de canal physique, donne **Inconnu**. Une fonction sans roue renseignée conserve sa plage numérique. Le calcul repose sur le catalogue et la sélection déjà lus à la révision indiquée. Après une modification externe du catalogue, relire le patch. Une invalidation de la session ou une déconnexion ferme la comparaison. Les conditions de programmation restent plus strictes et excluent les modes hétérogènes.

## Comparer deux réglages avec un maître

Si une ligne indique **Conditionnel**, lire l’attribut demandé dans **Maître**. Choisir cet attribut dans la seconde liste, puis saisir ses niveaux A et B. Les quatre champs attendent des niveaux absolus de 0 à 65 535. Cliquer sur **Comparer**. Le calcul convertit séparément chaque paire à la résolution du canal de chaque ID.

Sur la roue fictive ci-dessous, le maître COLOR détermine la fonction de GOBO. Le profil utilise 16 bits pour COLOR et 8 pour GOBO. Le code et la position de roue restent identiques.

| Réglage | Niveau GOBO | Niveau COLOR | Codes GOBO et COLOR | Fonction et position |
|---|---:|---:|---|---|
| A | 32 896 | 32 767 | 128 et 32 767 | Fixe · Point |
| B | 32 896 | 32 768 | 128 et 32 768 | Mobile · Point |

**Autre branche** signale le changement de fonction. **Même paire** signifie que les deux codes obtenus sont identiques de A à B. **Maître modifié** indique que seul son code change, dans la même branche. Le détail précise ses bornes inclusives et les adresses du fort au fin.

Pour comparer COLOR seul, choisir COLOR dans **Attribut** et « — » dans **Maître**. **Branche liée** signale que le changement de COLOR active une autre fonction sur un canal piloté, même si COLOR reste dans sa propre plage. Lire les fonctions dans le détail. La position de la roue liée reste indéterminée tant que son niveau manque. Si le maître pilote plusieurs canaux, le détail indique aussi les autres branches qui changent sur cet ID. Les compteurs de plage et de branche comptent chacun les ID concernés sur la page. Un ID marqué **Plage + branche** figure dans les deux.

Un seul maître est comparé à la fois. **Maître requis** compte les lignes dont le maître manque ou diffère de celui saisi. Refaire la comparaison avec le maître demandé sur ces ID. Un canal sans condition se lit indépendamment. Sur une [tête commune](gdtf-commun-conditionnel.md) ou un [pixel](gdtf-pixels-conditionnels.md), la comparaison consulte exclusivement les canaux du même ID.

Modifier un champ efface les résultats. Les valeurs restent dans cette fenêtre pendant les changements de page et les comparaisons successives. Les champs grisés sont ignorés. La comparaison ne prépare aucune saisie et laisse intacts les codes physiques du [sélecteur](gdtf-conditions.md). Les tests sur roues conditionnelles contrôlent cette séparation et les trames simulées.

## Témoin de réouverture

Le scénario fictif utilise la cue 4:5, deux lignes figées sur le groupe 7 et trois ID. GOBO passe de 32 894 à 32 895 avec un décalage de +1. Les niveaux à comparer sont donc 32 895 et 32 896. COLOR passe de 32 767 à 32 768. Après remplacement des deux premiers modes, le moteur applique en 8 bits la division entière de `(niveau + 128) / 257`. En 16 bits, il garde les deux octets. Les trous restent nuls.

| ID | GOBO A puis B selon la fiche | Capture après modification du lot et nouveau GO après LOAD, quatre octets par ID |
| --- | --- | --- |
| 1 | 128 Point → 128 Point | `80 80 00 00` |
| 2 | 32 895 Fente → 32 896 Fente | `80 00 80 80` |
| 3 | 32 895 Fente → 32 896 Texture | `80 7F 00 80` |

Sur le 3, la saisie manuelle 32 895 masque le lien de recette. La capture reste sur Fente malgré le passage théorique à Texture. Sur le 1, le retour à 16 bits retrouve 32 896. Supprimer l’attribut GOBO du mode du 2 fait refuser tout le lot. L’absence d’une information de roue dans une fiche est une autre situation, sans reconstruction de position.

Les trames de 512 octets sont comparées à chaque étape du scénario sur le premier univers interne. La réouverture utilise un nouveau processus et reste à zéro avant GO. Les essais Tk et le pupitre masqué relié au moteur s’exécutent séparément avec le binaire optimisé présent dans target/release.

```sh
python3 -B tests/roues_profils.py -v
python3 -B tests/roues_profils_ui.py -v
python3 -B tests/roues_profils_live.py -v
python3 -B tests/roues_conditionnelles.py -v
```
