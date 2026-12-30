# Usages et remplacement d’un preset

Ouvre **Programmeur → Usages des presets…** ou sélectionne un preset dans [Valeurs et presets](programmeur-ui.md) et choisis **Usages…**. La fenêtre consulte uniquement le preset demandé. Un clic sur une référence ne sélectionne aucun projecteur dans le programmeur.

## Lire les usages

Saisis le numéro de preset de 1 à 65 535 puis choisis **Lire**. Le bandeau donne la valeur de base, le type absolu ou relatif, l’attribut, le programmeur actif, le nombre total de liens et le nombre de liens détenus par des lectures. L’heure est celle du dernier relevé. **Lire** actualise les informations après un départ automatique, un suivi de timecode ou un changement de spectacle.

Les pages contiennent 64 références. Les flèches simples avancent d’une page, les doubles rejoignent les extrémités. Un numéro de page suivi de **Voir** donne un accès direct. **En lecture** rejoint la première référence active, surlignée dans le tableau.

| Origine | Portée |
|---|---|
| Programmeur direct | Appareil lié en direct, même hors de la sélection courante |
| Programmeur aveugle | Lien conservé dans le second programmeur |
| Saisie de cue | Appareil et attribut écrits manuellement dans la cue indiquée |
| Rang de recette | Numéro de rang et groupe visé, avant développement des appareils |
| Recette calculée | Résultat figé par appareil, même si une saisie manuelle le masque ou si la recette a changé |
| Lecture en cours | Référence détenue par la lecture de la séquence, y compris par suivi d’une cue antérieure |

Un appareil peut apparaître plusieurs fois. Le total compte des **liens**, y compris ceux actuellement masqués. Une lecture peut encore utiliser une référence après la modification de sa cue. Le mélange décide de la valeur réellement retenue. Le programmeur direct peut aussi agir sans aucune séquence en lecture. Un rappel de type **Copier** a figé une valeur indépendante qui ne figure plus parmi les liens.

## Comparer deux presets

Le numéro de remplacement peut être saisi directement. **Compatibles** lit une page de 128 presets de la banque et ne présente que ceux de même type et de même attribut, en excluant le preset consulté. Le nombre et les flèches du panneau de droite portent sur cette page de la banque. Pour atteindre une autre page directement, saisis son numéro et appuie sur Entrée. Quand le preset initial est absent, **Voir les presets** donne accès à la banque complète. Le signe ± identifie les presets relatifs.

**Comparer** relit le remplaçant. Le tableau calcule alors la valeur du lien avant et après remplacement en conservant le décalage de chaque ligne. Il s’agit de la valeur du preset après décalage, avant mélange, faders, masters et calibration. Une étoile signale un écrêtage de 0 à 65 535 pour un absolu, ou de −65 535 à +65 535 pour un relatif. Les [règles des recettes](recettes-ui.md) distinguent la déclaration et les résultats déjà calculés.

## Supprimer ou réaffecter

- **Supprimer sans lien…** demande un preset inutilisé, y compris dans les lectures et le programmeur aveugle. Laisse le champ du remplaçant vide.
- **Remplacer et supprimer…** demande un remplaçant compatible et une comparaison à jour. L’opération porte sur toutes les pages. Les liens du preset d’origine sont transférés avant la suppression de son numéro. Les liens déjà présents sur la cible restent en place.
- En mode **AVEUGLE**, seule la consultation est disponible. Revenir au direct nécessite une action distincte dans le programmeur.

La confirmation présente les numéros, les valeurs et les nombres de liens. La réponse proposée est **Non**. Les niveaux du programmeur et des lectures peuvent changer dès la réaffectation. Comme toute édition du spectacle, elle retire les autorisations MIDI de cue.

Après confirmation, la fenêtre relit la page d’origine et, le cas échéant, le remplaçant. Le moteur compare encore la révision du spectacle, le compteur de départs et le nombre de séquences actives juste avant de modifier les liens. Un nouveau GO peut donc annuler une demande même à révision identique. Après remplacement, la fenêtre se place sur le preset conservé et vérifie le nombre de références transférées. L’[historique](historique-ui.md) permet de revenir sur l’édition.

Si une réponse manque, si le moteur change ou si un conflit est signalé, relis les usages avant de décider. Une écriture déjà transmise a pu aboutir. Aucun ordre n’est répété automatiquement. Enregistre le spectacle pour conserver les changements.

## Vérification locale

```sh
TMPDIR="$PWD/.tmp" python3 -B tests/preset_refs_ui.py
```

Le banc Tk masqué couvre les six origines, les pages, les conflits de révision et les confirmations abandonnées. Sur le binaire optimisé et un spectacle fictif, il vérifie les niveaux DIM16 avant et après deux réaffectations, deux annulations et deux rétablissements. Il provoque un départ de cue entre la dernière vérification et l’édition, contrôle le refus, le contenu du journal et les cinq pages de 260 liens. Les mesures portent sur les octets du moteur local.
