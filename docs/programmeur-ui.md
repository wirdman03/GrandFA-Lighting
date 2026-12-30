# Valeurs et presets du programmeur

Ouvrir **Programmeur → Valeurs et presets**. Le bandeau indique **DIRECT** ou **AVEUGLE**, le nombre d’appareils sélectionnés et les douze premiers ID dans l’ordre de sélection. **Grille…** ouvre la [grille de sélection](grille-ui.md). L’ouverture de ces fenêtres et la consultation des lignes laissent les niveaux en place.

## Modifier la sélection

Le tableau de gauche regroupe les valeurs du programmeur actif, y compris les appareils actuellement hors sélection. Cliquer une ligne affiche son détail. Les boutons **Appliquer à la sélection** et **Retirer la couche** ciblent toujours les appareils du bandeau. Le moteur vérifie que tous possèdent l’attribut demandé.

Choisir l’attribut, la couche et la valeur. Un second entier dans **Jusqu’à** crée un dégradé selon l’ordre, les axes, les blocs et les ailes de la grille. **Valeur seule** efface la seconde borne. Saisir les valeurs en codes entiers sur 16 bits, sans espace.

| Couche | Appliquer | Retirer la couche |
|---|---|---|
| **Absolu** | De 0 à 65 535. Une valeur fixe remplace aussi un effet ou un lien absolu sur cet attribut. | Retire uniquement l’absolu avec `RESET`. |
| **Relatif** | De −65 535 à +65 535, enregistrable dans une cue. Zéro neutralise la correction héritée. | `ADJUST … OFF` rend la main à la correction des séquences. |
| **Trim direct** | De −65 535 à +65 535. Une valeur fixe, appliquée après le relatif. Le trim est journalisé et reste hors des cues. | Ramène le trim à zéro avec `REL … 0`. |

Une case vide est marquée d’un tiret. Le nombre 0 est une valeur écrite. **PHASER** et **CYCLE** suivi d’un numéro signalent des effets en couche absolue. Les valeurs affichées précèdent les masters et la calibration. Chaque addition est limitée à la plage de sortie. Par exemple, à partir de zéro, un relatif de −500 puis un trim de +125 donnent 125. Voir les [règles de calcul](relatif.md).

**Passer en aveugle** ouvre une sélection, une grille et des valeurs séparées. Le direct continue. **Revenir au direct** retrouve le programmeur précédent et conserve le travail aveugle pour plus tard. Le trim reste réservé au direct.

**Vider tout** demande confirmation. L’opération vide toute la grille, la sélection et les valeurs du programmeur actif, y compris celles des appareils hors sélection. En direct, elle retire aussi les trims. Les presets restent disponibles.

## Créer, lier et copier un preset

1. **Nouveau** prépare un formulaire local à partir de l’attribut et du type de gauche. Un preset contient une valeur absolue ou relative pour un seul attribut. Saisir un numéro de 1 à 65 535, choisir le type et l’attribut, entrer la valeur puis utiliser **Mémoriser**.
2. Pour un numéro hors de la page visible, **Chercher** ou Entrée dans le champ du numéro vérifie les pages triées. Un numéro libre est signalé, y compris entre deux pages. Un numéro occupé charge la ligne correspondante. La recherche seule ne rappelle aucune valeur.
3. Sélectionner la ligne du preset. La sélection de cette ligne remet le champ **Décalage** à vide. Un décalage facultatif de −65 535 à +65 535 s’ajoute lors du rappel.
4. **Lier** conserve la référence. La mention `P7:-3` indique le preset 7 avec un décalage de −3. **Copier** fige le résultat du rappel. Avec le preset relatif −1 000 et un décalage de +250, la copie reste à −750 même après modification du preset.

**Les presets sont globaux.** Pour modifier un preset existant, revenir au direct, sélectionner sa ligne, changer la valeur, cliquer sur **Mémoriser**, puis sur **Remplacer**. Une modification peut se répercuter immédiatement sur le direct et les cues liées en lecture. Le type et l’attribut restent fixes. Tant que la saisie diffère de la valeur enregistrée, le rappel est verrouillé. **Chercher** permet de relire la valeur.

En aveugle, l’éditeur autorise la création d’un numéro libre et bloque le remplacement d’un numéro existant. Le moteur applique aussi ce contrôle aux demandes protégées de la fenêtre. Pour la compatibilité des spectacles précédents, une commande `PRESET` brute à la console conserve son effet global, même en aveugle.

La confirmation de **Vider tout** ou **Remplacer** expire après huit secondes. Échap, un changement de saisie, une sortie de la fenêtre ou une modification extérieure l’annulent.

## Cohérence et reprise

Chaque lecture utilise deux requêtes numérotées, `PROGRAMMER début numéro` et `PRESETS début numéro`. Chaque tableau dispose de sa propre pagination de 128 lignes. La première page commence à zéro. La fenêtre contrôle la structure, les bornes, les comptes, les doublons et la révision commune avant d’autoriser une modification. Les retours tardifs d’une autre requête sont ignorés. Une page incohérente ou une perte de liaison verrouille les écritures.

Chaque action est émise une fois sous la forme `PROGEDIT révision commande`. Les champs produisent uniquement des commandes du programmeur. Si la sélection ou le spectacle a changé entre la lecture et l’action, le moteur refuse l’opération. La fenêtre relit les deux pages et désélectionne le preset. Après une annulation qui réaffecte un numéro, il faut choisir à nouveau la ligne.

En cas de délai dépassé, **Actualiser** relit les pages. Vérifier le résultat avant une nouvelle action. Une commande déjà partie peut avoir été appliquée même si la réponse manque. Le journal conserve les éditions sans le préfixe de révision. La consultation laisse l’historique intact.

## Vérification

Après compilation optimisée, `python3 -B tests/programmer_ui.py` ouvre Tk masqué et le moteur local dans un spectacle fictif. Le scénario couvre les trois couches, les sorties DMX 16 bits, les copies et les liens, la protection du direct en aveugle, les effets, l’annulation, la réattribution d’un numéro, les recherches sur trois pages, les conflits, la grille simultanée et le journal. Les erreurs de transport et les changements de focus sont également simulés. Ces essais ne nécessitent aucun réseau de spectacle. L’ergonomie sur pupitre tactile physique reste à vérifier.
