# Quand le catalogue vidéo change pendant une relecture

Dans **Paramètres de cue**, un [retour OSCQuery](retour-mapper.md) peut finir juste avant que tu fermes le volet, arrêtes le suivi, ouvres une autre séquence ou recharges la sauvegarde. Lanterne écarte les valeurs de la cue quittée. Si la réponse déjà arrivée signale une rupture de contrat ou une erreur HTTP, le pupitre bloque les nouveaux envois et les nouvelles admissions depuis ce catalogue. Il annule aussi un premier appui sur **Armer**. Le blocage vaut pour toutes les séquences de la passerelle, même si le changement porte sur un autre chemin.

Une simple variation de `VALUE` laisse le contrat valable. Avec quatre arguments, une seule borne modifiée sur le dernier suffit à invalider l’accord, même lorsque la valeur tient encore dans le nouvel intervalle. Si tu arrêtes le suivi au moment où l’alerte arrive, l’ancienne concordance et son historique disparaissent.

## Reprendre la conduite

1. Vérifie **Actif** à côté de **Choix**. Les admissions déjà confirmées peuvent encore partir au GO. Pour couper la vidéo OSC de toutes les séquences avant de comparer les changements, utilise [Couper puis relire](mapper-catalogue-live.md) ou **Arrêt total**.
2. Après un chargement, vérifie que la passerelle indique l’arrêt et qu’aucun paramètre ne reste admis. Si **Lire** était en cours, la réponse abandonnée et la copie à actualiser sont toutes deux écartées des choix actifs. La passerelle garde la copie précédente pour montrer les différences lors de la prochaine lecture.
3. Dans la passerelle, choisis **Lire**. Vérifie l’identité du projet, les ports et les bornes de [chaque argument](osc-arguments.md). Si une ligne a changé de contrat, reprends sa saisie depuis le catalogue actuel. Une nouvelle mesure de valeur ne suffit pas pour débloquer les envois.
4. Confirme la cible, l’armement, puis seulement les lignes voulues. Une nouvelle activation ne rejoue aucun départ.

## Périmètre du contrôle

Le lecteur dépose au plus une réponse. À l’annulation, seule une alerte déjà déposée peut bloquer le catalogue dont provenait la demande. Le pupitre contrôle la même instance de catalogue, la connexion du moteur et la génération locale de la cible. Une réponse d’une autre session ne décide rien pour la nouvelle. Fermer avant la remise d’une réponse n’attend pas la fin des échanges et ne permet pas de déduire l’état du serveur.

## Essai reproductible

Le banc utilise le binaire local dans `target/release` et nécessite Tk. Depuis la racine du projet, lancer ces commandes dans un terminal compatible.

```sh
mkdir -p .tmp
TMPDIR="$PWD/.tmp" python3 -B tests/mapper_catalog_race.py -v
```

Le banc crée une sauvegarde temporaire, un pupitre masqué, un serveur HTTP et un récepteur UDP sur deux ports éphémères de 127.0.0.1. Il attend la remise en file avant de simuler le changement de fenêtre.

| Départ | Méthode OSC | Valeurs attendues |
| --- | --- | --- |
| `1:1.001` | `/xy`, deux flottants | 0,125 et −0,5 |
| `2:1.001` | `/mix`, quatre flottants | 0,5 puis −1,25 puis 0 puis 0,75 |

Quand le plafond du quatrième argument passe de 1 à 0,5, le GO de la deuxième séquence doit rester silencieux. La première, déjà admise, conserve son paquet jusqu’au chargement. Le banc vérifie le silence après reprise et les octets exacts après rétablissement du contrat et activation explicite. Il compare aussi le journal sauvegardé octet par octet. Les mesures portent sur des paquets locaux. Le rendu vidéo et les particularités d’un catalogue MadMapper réel restent à vérifier en régie.
