# Premier spectacle avec Prisme

Prisme propose quatre projecteurs RVB virtuels sur les canaux 1 à 16 de l’univers 1. Tu peux essayer la fusion de trois séquences, enregistrer la conduite et la reprendre entièrement hors ligne. Laisse les sorties physiques et réseau désactivées pendant l’exercice.

## Préparer un dossier d’essai

1. Lance Lanterne sans indiquer de dossier. Dans **Backup → Shows**, choisis **Essais…**, puis **Prisme**. Si un spectacle est déjà sélectionné dans l’accueil, retrouve ce bouton dans **New Show**.
2. Choisis un dossier parent local et donne un nom à l’essai. Vérifie le chemin complet avant de cliquer sur **Créer l’essai**. Lanterne crée un dossier neuf. Si le nom existe déjà, choisis-en un autre.
3. Attends **Prisme · Essai enregistré**. Lis la fiche puis clique sur **Ouvrir le pupitre**. Le journal est déjà sur le disque. L’ouverture du pupitre laisse le chargement à ton initiative.

**Retour** ou Échap te ramène à la rubrique précédente. Avant la création, le dossier et le nom saisis dans **Nouveau** restent disponibles. Pendant la préparation, attends la réponse avant de quitter. Une fois l’essai créé, tu peux aussi le laisser sur disque et l’ouvrir plus tard.

## Jouer les trois séquences

| Geste au pupitre | Résultat attendu sur le témoin DMX de l’univers 1 |
| --- | --- |
| Clique sur **Charger** puis confirme le remplacement du spectacle vide. | Quatre projecteurs et trois séquences disponibles. Les 512 canaux restent à zéro avant le premier départ. |
| Sur la piste **Séq. 1**, garde la cue 1 et appuie sur **GO**. | Dégradé du rouge au bleu. Les intensités aux adresses 1, 5, 9 et 13 valent 64. |
| Sur **Séq. 2**, garde la cue 1 et appuie sur **GO**. | Une vague de deux secondes parcourt les quatre intensités. La première séquence maintient un plancher à 64. |
| En bas de la fenêtre, saisis `GO 3:1` puis Entrée. | Le vert monte à 191 aux adresses 3, 7, 11 et 15. La vague continue. |
| Clique sur **Sauvegarder** et attends **Enregistré**. | Le programme est sauvegardé dans `show.journal`. Les trois lectures continuent. |

Pour retrouver la source du vert, saisis `TRACE 1 G`. Le propriétaire affiché est `SEQ:3`, pour une valeur interne de 49 151. Pour observer le retour au dégradé de départ, saisis `STOP 2 800` puis `STOP 3 800`. Vérifie les niveaux sur le témoin local.

## Arrêter et reprendre

Ferme la fenêtre et confirme **Arrêter Lanterne** après la sauvegarde. Au lancement suivant, choisis **Ouvrir** et le dossier de l’essai lui-même, puis **Ouvrir le pupitre**. Clique sur **Charger** et confirme. Les trois séquences sont à l’arrêt. Vérifie le témoin et l’état des sorties avant de reprendre les départs.

**Détacher** garde le moteur actif. Rouvrir le même dossier peut alors retrouver une lecture en cours. Consulte d’abord son état, car **Charger** remplacerait le travail en mémoire et interromprait la lecture. Voir [Reconnexion](reconnexion.md) et [Sauvegardes](stockage.md).

## Si la préparation échoue

- Le bouton **Vérifier à nouveau** relit les ressources du poste. Il faut le moteur de cette version et le fichier original `examples/prisme.txt`. Le dossier `examples` se trouve à côté de `docs`. Si tu déplaces le paquet, conserve cet ensemble. Aucune ressource n’est téléchargée.
- Un exemple absent, lié, illisible ou modifié est refusé. Le diagnostic du poste reste accessible, ainsi que **Ouvrir** et **Nouveau**. Les versions LF et CRLF des vingt lignes d’origine sont acceptées.
- Si le dossier a changé ou si le journal ne peut pas être confirmé, retrouve le dossier avec **Ouvrir** et vérifie les sauvegardes avant de continuer. Une interruption en fin de création peut laisser un dossier sur le disque. Une nouvelle tentative exige alors un nom libre.

## Contrôle reproductible

Le pupitre vérifie l’empreinte du texte livré avant de donner les vingt éditions au moteur temporaire sur tubes. Celui-ci produit une sauvegarde sans GO. Chaque accusé est contrôlé, puis le moteur relit le journal et utilise la [copie de spectacle](copie-spectacle.md) pour le publier en mode exclusif, sans réglages associés. L’accueil compare encore les octets avant de proposer l’ouverture, puis à l’ouverture. Si l’exemple évolue, revoir ensemble les vingt lignes, leur empreinte `PRISME_SHA256` dans `ui/startup.py`, les valeurs de la fiche et les essais.

Dans une extraction avec le moteur local disponible sous `target/release`, exécuter

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp"
for suite in prisme_accueil startup show_copy show_copy_ui show_settings check_desktop
do
    python3 -B "tests/$suite.py" || exit 1
done
```

Le parcours automatisé utilise un pupitre Tk masqué, un moteur privé et des fichiers fictifs. Il vérifie les 512 canaux, le reçu et l’état de sauvegarde, l’ouverture depuis un dossier déplacé, la relance sans lecture, les états réseau, MIDI, MTC, LTC et le simulateur vidéo. Il compare aussi les dimensions demandées et les métriques des libellés aux tailles 914 × 598, 960 × 668 et 1 150 × 752. Les sélecteurs de dossier sont simulés. Les transitions d’un moteur détaché, l’apparence sur écran physique et le fonctionnement des sorties réelles relèvent d’essais distincts.
