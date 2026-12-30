# Reprendre un grand spectacle à recettes

Le banc E6 crée un spectacle de toutes pièces et lance trois moteurs privés, un à la fois. Le premier prépare et corrige le spectacle. Le deuxième charge le principal avec `LOAD`. Le troisième charge directement la génération précédente avec `RECOVER`. Chaque reprise doit restituer les commandes enregistrées et produire les niveaux attendus au prochain GO.

Le [banc d’historique long](historique-long.md) isole le nombre d’éditions avec deux appareils et une cue. Ici, la taille du patch, le nombre de cues et le nombre de liens de recettes augmentent aussi.

## Relancer le contrôle

Lancer le contrôle depuis la racine de la copie de travail avec Python 3.10 ou ultérieur et le moteur optimisé dans `target/release`. Utiliser `--engine chemin` pour choisir un autre exécutable local. Le banc importe le transport de tournee.py, sans Tk. Il dialogue par tubes avec le moteur et lit son témoin interne sur la boucle locale. Les journaux restent dans un nouveau dossier temporaire de `.tmp`, retiré en fin de parcours. Aucun matériel ni spectacle de l’opérateur ne sont nécessaires.

```sh
python3 -B tests/show_journal_scale.py
```

Les deux mesures étendues sont facultatives et se lancent séparément.

```sh
python3 -B tests/show_journal_scale.py --large
python3 -B tests/show_journal_scale.py --large --cues-per-sequence 2048
```

| Option | Régression | Avec `--large` |
|---|---|---|
| `--columns` | 2, de 1 à 4 | 16, de 1 à 16 |
| `--cues-per-sequence` | 12, de 8 à 32 | 1 024, de 8 à 2 048 |
| `--seconds` | 90, de 1 à 180 | Identique |
| `--memory-mib` | 512, de 32 à 640 | Identique |

Une colonne ajoute un appareil par univers et par séquence, donc 32 appareils. Le surveillant échantillonne environ toutes les 150 ms la somme des mémoires résidentes de Python et du moteur actif, avec `ps` sous macOS, les pages résidentes de `/proc/<pid>/statm` multipliées par la taille des pages sous Linux et `GetProcessMemoryInfo` sous Windows. Il interrompt le moteur privé si le temps cumulé ou la mémoire observée dépassent le seuil. Les pointes entre deux mesures peuvent lui échapper. La somme peut compter deux fois des pages partagées.

## Ce qui est vérifié

- Huit séquences commandent des groupes distincts sur les univers 1, 42, 314 et 32 768. Les canaux DIM et PAN de chaque appareil occupent quatre octets, les deux fins avant les deux forts. Le sens d’adressage change d’un univers à l’autre.
- Les 192 presets fournissent le DIM absolu, sa correction signée et le PAN. Chaque cue comporte trois lignes de recette. Sur un appareil du groupe, une saisie remplace le DIM absolu tout en conservant le relatif de la recette. Une autre saisie ajuste le PAN. Les cues paires ont un calcul figé.
- Après sauvegarde à mi-parcours puis en fin de programmation, le banc modifie les valeurs des presets et corrige les cues 1, 2 et 4 de chaque tranche de seize. La première applique sa nouvelle ligne PAN automatiquement, la deuxième garde l’ancien décalage et reste signalée comme périmée, la quatrième est recalculée. Toutes suivent les valeurs actuelles des presets liés.
- Une seule annulation groupée revient à mi-parcours. Un seul rétablissement retrouve l’ensemble des corrections. La troisième sauvegarde doit installer le spectacle corrigé et conserver comme secours la version complète antérieure aux corrections.
- Le banc calcule séparément les nombres d’entrées, parcourt toutes les pages de l’historique passé et futur, compare la liste des cues à l’arrêt et relit les états de chaque recette. Il reconstitue les octets du journal v2 et son CRC32 depuis les éditions prévues. Après chaque reprise à froid, il réencode l’historique dans un point de retour distinct et compare chaque octet. Les deux fichiers de départ doivent rester intacts.
- Les trames doivent être noires après chaque reprise avant le premier GO. Le banc envoie ensuite huit GO successifs et observe les huit lectures ensemble. Il écarte la première image complète qui peut déjà être en transit, puis compare deux images d’horodatages croissants sur les quatre univers. La référence de 512 octets par univers se déduit des numéros de cue, du plan d’adressage et des corrections prévues. Les positions jouées couvrent plusieurs cas de recette, le milieu et la fin de séquence. L’historique est parcouru en entier, les GO portent sur un échantillon de cues.
