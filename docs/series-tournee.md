# Vérifier une série de macros d’un poste à l’autre

Le banc de transfert vérifie que le second opérateur peut relire une [série résolue](series-macros.md), détecter un écart au milieu du dégradé, puis mémoriser la macro sur décision distincte. Un troisième poste vérifie son exécution et le retour à la sauvegarde précédente.

## Trois passages

1. **Préparation.** Le premier poste génère une rampe de cinq gradateurs entre deux variantes. Il exporte un document `lanterne.actions` sans paramètre et sauvegarde une cue de référence à 600 sur chaque gradateur. Le fichier comporte quinze actions. La série ne s’exécute pas.
2. **Revue et mémorisation.** Le deuxième poste rouvre le fichier. Il [compare les niveaux](series-equipe.md) aux deux couches calculées par le moteur pour une proposition Modèle en aveugle. Avec trois ailes, les extrémités concordent, mais les trois appareils du milieu divergent sur les deux couches. Le banc refuse la proposition. Dans une session neuve avec une distribution linéaire, il vérifie la concordance, accepte le lot en aveugle et l’annule. Dans un troisième processus, il vérifie les quinze actions, puis mémorise la macro 17. La cue en pause reste à 600.
3. **Exécution.** Le troisième poste relit le secours sans macro, puis le journal qui contient la macro. Il compare le calcul isolé du programmeur et les deux trames de 512 octets attendues. En parallèle, la cue en pause reste inchangée. Après accord explicite du scénario, il exécute la macro, annule le lot en une fois, le rétablit puis sauvegarde. Le journal reçoit un seul `BATCH` pour l’exécution. La réouverture sur un moteur neuf et la restauration de la copie précédente sont contrôlées.

La revue vérifie les deux piles d’historique, la révision, le programmeur, la sélection et les octets des fichiers avant l’accord. La session de collaboration évolue lors de la proposition, de l’aperçu et du refus. Ces étapes doivent préserver le spectacle.

## Valeurs vérifiées

| ID | Adresses sur U1 | SET DIM | ADJUST DIM | Niveau attendu après RUN |
|---:|---:|---:|---:|---:|
| 1 | 1 et 2 | 1 000 | −101 | 899 |
| 2 | 8 et 9 | 10 750 | −51 | 10 699 |
| 3 | 40 et 41 | 20 500 | 0 | 20 500 |
| 4 | 255 et 256 | 30 250 | 51 | 30 301 |
| 5 | 511 et 512 | 40 000 | 101 | 40 101 |

Les valeurs attendues sont écrites indépendamment du moteur et du calcul des variantes. Chaque paire commence par l’octet fort. Les 502 autres canaux restent à zéro. À chaque point de contrôle, le banc laisse passer une image éventuellement déjà en transit puis compare les 512 octets sur deux images successives. L’aperçu du programmeur part de zéro. Le contrôle de la sortie en cours tient compte de la cue à 600.

## Reproduire le banc

Dans les sources avec Python 3.10 ou ultérieur, les modules Tk importables et le moteur local compilé, lancer `python3 -B tests/series_tournee.py`. Le parcours intégré utilise des répertoires et des moteurs séparés sur le même système. Il comprend dix refus d’enveloppes altérées. Aucun écran n’est requis.

Pour vérifier plusieurs systèmes, transporter la sortie de chaque étape en **octets** vers l’entrée de la suivante. Utiliser un dossier neuf par essai. Exemple depuis la racine des sources sous un interpréteur de commandes POSIX.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp"
d=$(mktemp -d "$TMPDIR/serie.XXXXXX")
python3 -I -B -S tests/series_tournee.py --step 1 > "$d/1.json"
python3 -I -B -S tests/series_tournee.py --step 2 < "$d/1.json" > "$d/2.json"
python3 -I -B -S tests/series_tournee.py --step 3 < "$d/2.json" > "$d/3.json"
python3 -I -B -S tests/series_tournee.py --verify < "$d/3.json"
```

Chaque étape accepte `--engine CHEMIN` pour choisir le moteur à vérifier. Conserver `ui/`, `tests/series_tournee.py` et `tests/tournee.py` du même lot. L’option `--verify` permet un retour sur le premier poste. Elle rouvre le dernier journal, le secours, puis le dernier journal, sans enregistrer.

L’enveloppe JSON de 8 192 octets au plus est réservée à cette épreuve. Elle transporte en base64 le document, le journal et son éventuel secours. Seules les données synthétiques attendues pour l’étape sont admises, avant toute écriture ou lecture par le moteur. Les opérateurs et leurs décisions sont simulés. L’export, la comparaison, l’édition Rust, les fichiers et les images internes sont réels. Les essais du pupitre exercent les boutons séparément. Cette épreuve ne mesure ni la transmission réseau, ni un appareil physique.
