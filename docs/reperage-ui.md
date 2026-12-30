# Repérage et maintien au pupitre

Dans **Vues → Repérage et maintien…**, repérer un projecteur pendant quelques secondes ou garder un attribut à une valeur choisie. Le bouton **Repérage…** du journal ouvre la même fenêtre. **L’ouverture lit l’état du moteur. Elle ne change aucun niveau.**

**Arrêter le repérage** agit immédiatement, même pendant une confirmation ou l’attente d’une réponse. Cette commande laisse les maintiens en place. **Tout libérer…** demande confirmation et retire les deux types d’intervention. Fermer la fenêtre laisse le repérage finir et conserve les maintiens. Le bouton du journal rappelle leur présence et permet également d’arrêter le repérage.

Une intervention peut faire varier brutalement la lumière ou déplacer un projecteur. Au retrait, le mélange reprend à sa valeur de l’instant. Ne jamais utiliser un maintien pour sécuriser un appareil pendant une intervention physique.

## Repérer un ID

1. Sélectionner les appareils dans le programmeur direct, éventuellement via la [grille de sélection](grille-ui.md). Cliquer sur **Relire** si la fenêtre était déjà ouverte.
2. Dans le tableau de gauche, contrôler le rang et l’ID. Le premier ID de la sélection est proposé par défaut. Cliquer sur une autre ligne pour changer la cible ou sur **Tous** pour repérer toute la sélection. La sélection du programmeur reste inchangée.
3. Régler **Haut** et **Bas** entre 0 et 65 535. Le haut fixe le gradateur de la cible. Le bas s’applique seulement aux autres ID de la sélection et doit rester inférieur ou égal au haut. **KEEP** conserve leur gradateur. Avec **Tous**, le bas est sans effet.
4. Choisir **DIM** pour agir sur le gradateur seul ou **RGB** pour imposer aussi les composantes rouge, verte et bleue à 65 535 sur la cible haute. Les attributs requis doivent être présents sur les appareils concernés. Le moteur vérifie l’ensemble avant d’agir. Le mode RGB ne garantit pas du blanc et n’ouvre aucun obturateur.
5. Saisir une durée de **1 000 à 60 000 ms**. Cliquer sur **Repérer…**, vérifier la cible, les niveaux et la durée dans le bandeau, puis **Confirmer**. Un nouveau repérage accepté remplace le précédent.

Par exemple, pour une sélection dans l’ordre `17, 2, 6, 3`, cliquer sur la deuxième ligne pour repérer l’ID 2. Avec **DIM**, **Haut** à 32 768, **Bas** à **KEEP** et **ms** à 3 000, seul son gradateur reçoit une consigne temporaire, pendant trois secondes.

Pendant le repérage, la durée restante est estimée au dixième de seconde à partir des relevés du moteur. La barre représente le temps restant depuis le début du suivi. L’indicateur orange et les trois pastilles colorées identifient respectivement le repérage et son option RGB. Ils ne mesurent pas la lumière. **Fin ?** signale que l’échéance estimée est atteinte et que le moteur n’a pas encore confirmé l’arrêt. Le moteur impose lui-même la durée, indépendamment du timecode et de la fenêtre.

## Maintenir un attribut

**Maintenir… concerne tous les ID de la sélection directe**, y compris si une seule ligne est choisie à gauche pour le repérage.

- Choisir l’attribut et garder **HOLD** pour capturer la valeur logique de chaque ID au même instant, à l’application de la commande. Les valeurs peuvent être différentes et le mélange peut évoluer pendant la confirmation. Arrêter d’abord tout repérage.
- Pour imposer la même valeur brute à tous les ID, remplacer **HOLD** par un entier de 0 à 65 535. Cette opération est également possible pendant un repérage.
- Cliquer sur **Maintenir…**, vérifier les ID et l’attribut, puis confirmer. Un maintien existant sur le même couple ID et attribut bloque tout le lot. Le retirer explicitement avant de recommencer.

Le tableau de droite recense tous les maintiens connus, y compris ceux d’appareils hors de la sélection actuelle. Chaque ligne affiche l’ID, l’attribut, sa **valeur brute** et le pourcentage de la pleine échelle 16 bits. Un maintien à zéro reste actif. Le tableau de gauche signale les attributs maintenus et les cas où le gradateur maintenu est prioritaire sur le repérage.

Les valeurs maintenues incluent les corrections logiques lors de la capture. Elles passent avant le repérage, le programmeur et les lectures, y compris SUPER. Les parents, masters applicables, inhibiteurs, calibrations et gradateurs virtuels continuent d’agir ensuite. Une valeur logique maintenue peut donc correspondre à une sortie DMX variable. Consulter [Priorités et masters](mix-ui.md) pour examiner le mélange et le [mur DMX](mur-dmx.md) pour consulter les témoins locaux.

## Retirer une intervention

| Bouton | Portée | Confirmation |
|---|---|---|
| **Arrêter le repérage** | Le seul repérage, sans retirer de maintien | Immédiat |
| **Retirer la ligne…** | Le couple ID et attribut choisi à droite | Oui |
| **Libérer sur sélection…** | Les maintiens de l’attribut choisi sur la sélection directe, en ignorant les ID qui en sont dépourvus | Oui |
| **Tout libérer…** | Tous les maintiens du spectacle et le repérage | Oui |

Les opérations sur la sélection acceptent de 1 à 256 ID en direct. Au-delà, le panneau indique l’effectif sans tronquer la liste et demande de réduire la sélection. La capacité totale est de 512 couples ID et attribut. En aveugle ou sans sélection exploitable, l’arrêt du repérage, le retrait d’une ligne et la libération générale sont toujours possibles.

Le changement de sélection ou le passage en aveugle coupe le repérage. Les maintiens sont temporaires et ne sont enregistrés ni dans les cues ni dans les sauvegardes. Une annulation, un rétablissement, une modification du patch, une reprise, le détachement ou un remplacement du moteur peuvent tout retirer. Les commandes générales `RELEASE` et `STOP ALL` libèrent également ces interventions et ont d’autres effets sur la conduite. Voir les [règles du moteur](reperage.md).

## Annulation et perte de liaison

Le bandeau propose **Annuler** par défaut. Échap, un changement de cible ou de réglage, la désactivation de la fenêtre ou un rappel d’espace abandonnent la confirmation en attente. Elle expire après 15 secondes. Une commande déjà transmise peut avoir été exécutée, même si sa réponse manque.

Le suivi automatique de la fenêtre est limité à deux lectures par seconde pendant le repérage. Au repos, utiliser **Relire** après 30 secondes, après une édition concurrente ou après reconnexion. La révision du spectacle et la génération des interventions protègent chaque opération confirmée. L’arrêt du seul repérage reste indépendant de ces deux nombres.

Une réponse incohérente, une perte de session ou une attente de trois secondes rendent l’état incertain. **À relire** ne signifie pas que les maintiens ont été libérés. Vérifier le nouveau relevé avant de décider d’une autre intervention. Aucune écriture n’est répétée automatiquement.

## Essais sans matériel

Depuis les sources, `TMPDIR="$PWD/.tmp" python3 -B tests/overrides_ui.py -v` vérifie les échanges simulés, les tableaux et les confirmations avec Tk masqué. Les scénarios couvrent notamment 256 ID et 512 maintiens, l’ordre de sélection, les changements de ligne et de session, les refus, les délais, l’arrêt prioritaire et les accusés tardifs. Ils ne démarrent aucun moteur et n’ouvrent aucun port.

Après compilation de la version optimisée, `python3 -B tests/overrides_live.py` branche le pupitre masqué sur un moteur avec capture ArtDmx locale. Les cinq scénarios suivent les deux octets de chaque gradateur. Ils couvrent la fermeture de l’outil, l’expiration, les conflits de sélection, l’arrêt immédiat, le retrait en aveugle, l’annulation, le chargement, la lecture manuelle et la sauvegarde. La ligne de commande rend les requêtes saisies et leurs réponses visibles dans le journal du pupitre. Les lectures automatiques demeurent discrètes. `tests/local.py` vérifie séparément le détachement réel sur Mac et Linux. `tests/local_windows.py` comporte l’équivalent pour les canaux nommés.
