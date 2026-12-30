# Relire une série après remplacement de sa macro

Le banc de relecture reprend le deuxième passage du [transfert entre postes](series-tournee.md). Le document résolu de cinq gradateurs reste intact. Un opérateur remplace la macro 17 en changeant un seul niveau de l’ID 3, de 20 500 à 20 501. Les deux versions comportent toujours quinze actions et 214 octets.

**Après un changement de poste, relire la macro et vérifier son contenu.** Deux moteurs fraîchement chargés peuvent afficher chacun la révision 1 avec des spectacles différents. Sur le même moteur, la révision antérieure est refusée dès le remplacement. À la réouverture, le contrôle de l’atelier confronte le corps exact à la série attendue. Les comparaisons du programmeur montrent une seule différence sur les 512 octets, à l’adresse 41 de l’univers 1. L’octet fin passe de 20 à 21. La copie de secours redonne la macro d’origine.

L’invité Modèle propose ensuite le dégradé d’origine en aveugle. La proposition concorde avec la série du fichier et diffère à la huitième ligne de la macro modifiée. Le maître révoque le poste après la revue. Toute tentative d’accepter la proposition révoquée est refusée, y compris après réattribution du même numéro de poste. Le scénario vérifie les piles d’historique, les fichiers, la révision, le programmeur et les cinq niveaux maintenus à 600 pendant les contrôles. Aucune macro n’est exécutée.

## Reproduire

Avec les sources, Python 3.10 ou ultérieur, les modules Tk et le moteur dans `target/release`, lancer `python3 -I -B -S tests/series_relecture.py`. Le banc autonome prépare les deux premiers passages et vérifie aussi dix enveloppes altérées. Il utilise des spectacles synthétiques, des processus privés et des opérateurs simulés, sans affichage ni équipement.

Pour séparer les systèmes, conserver `2.json` de l’étape 2 du banc de transfert puis transmettre `modified.json` en octets au poste de relecture. Exemple sous un interpréteur POSIX, dans un dossier d’essai neuf désigné par `d`.

```sh
python3 -I -B -S tests/series_relecture.py --change < "$d/2.json" > "$d/modified.json"
python3 -I -B -S tests/series_relecture.py --verify < "$d/modified.json"
```

Chaque commande accepte `--engine CHEMIN`. Conserver les modules `ui/` et les trois scripts `tournee.py`, `series_tournee.py` et `series_relecture.py` du même lot. L’enveloppe modifiée de 2 518 octets, terminaison LF comprise, est réservée à cette épreuve. Seul le jeu de données exact de chaque étape est accepté. La série `lanterne.actions` et les formats de spectacle restent inchangés.
