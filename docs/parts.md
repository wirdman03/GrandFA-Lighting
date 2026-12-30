# Parties de cue, noms et adresses

Une cue peut avoir jusqu’à 32 parties nommées avec des temps indépendants. Chaque couple appareil et attribut appartient à une seule partie dans la cue concernée. Les octets fin et fort, les couches absolue et relative du même attribut restent solidaires. Les parties de Lanterne sont des groupes de temps. La [documentation de référence de la feuille de séquence](https://help.malighting.com/grandMA3/2.5/HTML/cue_sequence_sheet.html) ne prouve aucune équivalence des calculs internes.

## Essayer sur un nouveau spectacle

```text
PATCH 1 1 1 DIM=1+2,PAN=3+4
SELECT 1
SET DIM 60000
SET PAN 30000
STORE 1:5 500 100
PARTTIME 1:5 3 2000 200
PARTSET 1:5 3 ALL
TIME 1:5 PAN 400 0
LABEL CUE 1:5 4574C3A9
CLEAR
GO 1:5
PARTS 1:5
```

Le nom affiché est « Été ». Le panoramique termine à 400 ms et le gradateur à 2 200 ms. À 1 200 ms, le gradateur vaut 30 000. L’attente de FOLLOW commence à la fin du plus long délai et fondu présents, sans s’allonger pour une partie vide. Un changement de temps prend effet au prochain départ. Une renumérotation pendant un fondu conserve son point de départ et sa durée.

## Affectations et temps

Les adresses prennent la forme `séquence:cue`. Un numéro seul désigne la séquence 1. Les identifiants de séquence et de cue vont de 1 à 65 535. Les temps vont de zéro à 4 294 967 295 ms.

| Commande | Effet |
|---|---|
| `PARTTIME s:c p fondu délai` | Crée ou remplace les temps de la partie 1 à 32. |
| `PARTSET s:c p attribut` | Affecte la sélection courante à p, ou désaffecte avec p égal à zéro. ALL prend les attributs disponibles dans la cue suivie, y compris les recettes et les valeurs héritées. Un appareil sans correspondance annule la demande entière. |
| `TIME s:c attribut fondu délai` | Fixe un temps individuel prioritaire sur celui de partie et celui de cue. ALL reste possible. |
| `UNTIME s:c attribut` | Rétablit le calcul par partie puis par défaut. |
| `PARTDROP s:c p` | Supprime la partie et ses affectations. Les temps individuels restent en place. |
| `LABEL SEQ s texte`, `LABEL CUE s:c texte`, `LABEL PART s:c p texte` | Le pupitre convertit le nom en UTF-8 hexadécimal. Entre 1 et 80 octets, sans espaces de bord, contrôles ni marques directionnelles de substitution. Le tiret efface. |
| `PARTS s:c début requête` | Rend 128 attributs au plus. Couche A absolue, R relative ou B les deux. La dernière colonne donne KEY, PART ou CUE selon la provenance des temps. La version courte `PARTS s:c` lit la première page. |
| `PARTEDIT révision commande` | Garde de révision pour les modifications de la vue. Une réponse périmée impose de relire. |

## Copies, renumérotation et suppression

- `COPYCUE 1:10 2:7` copie les écritures, les recettes et les réglages propres à cette cue. La destination applique son propre héritage. Ajouter `BLOCK` pour emporter les valeurs suivies des deux couches et matérialiser les recettes, sans casser les références aux presets. Une copie conserve les noms de cue et de parties, les temps, l’attente FOLLOW et le lien vidéo. Elle ne crée aucune nouvelle affectation à un bouton ou au timecode.
- `MOVECUE 1:5 1:8` déplace dans une même séquence vers un numéro libre. L’identité interne suit le mouvement. Les repères de timecode, affectations des exécuteurs, boutons distants GO et la lecture active suivent cette identité. L’ordre numérique détermine les nouveaux voisins et l’héritage des départs ultérieurs. Les commandes textuelles de macros gardent leurs numéros littéraux.
- `DELETECUE 1:8 CONFIRM` refuse une cue active ou visée par le timecode, une télécommande ou un exécuteur. Retirer d’abord les liens concernés. `UNASSIGN page:case` retire une affectation. Une suppression peut modifier l’héritage des cues suivantes.
- Les éditions entrent dans le journal. Les lectures, les consultations et les confirmations d’affichage en restent exclues. Après annulation ou rétablissement, une cue créée de nouveau au même numéro ne prend pas la place d’une lecture d’identité différente.

## Vérification

`cargo test --offline --locked --test parts` vérifie les temps aux bornes, les fronts de FOLLOW, les modifications en cours de lecture, les refus sans écriture, les accents, les copies et la relecture. Les essais contrôlent les deux octets de sortie par attribut. Les essais du pupitre sont dans `tests/parts_ui.py` et `tests/cues_ui.py`.
