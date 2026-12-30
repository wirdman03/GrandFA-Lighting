# Composer et rappeler une palette de presets

Une palette rassemble des presets et d’autres palettes. Elle permet par exemple de réutiliser une couleur, une position et une correction relative en un seul rappel. **Le rappel en direct peut modifier les sorties immédiatement.** En aveugle, il écrit uniquement dans le programmeur en aveugle.

## Dans le pupitre

Ouvre **Programmeur → Palettes de presets…**. L’ouverture consulte le catalogue et la première page de presets. Le bandeau indique le mode du programmeur, le nombre de projecteurs, les douze premiers ID dans l’ordre et la révision du spectacle. La sélection elle-même se règle dans le [programmeur](programmeur-ui.md).

1. Choisis une palette dans la liste **Palette G**. Tu peux aussi saisir un numéro puis utiliser **Lire**, ou demander le premier numéro disponible avec **Nouvelle**. Rien n’est créé tant que tu n’as pas confirmé l’enregistrement.
2. Dans le catalogue de gauche, sélectionne une ligne puis **Ajouter le preset**. Les pages comptent 128 presets. Utilise les flèches ou saisis une page puis **Voir**. Pour réutiliser une palette, choisis son numéro en bas puis **Imbriquer**.
3. Dans **Composition**, déplace le membre sélectionné avec les flèches ou retire-le. Sur un membre P, saisis un décalage signé puis choisis **Décaler P**. **Rétablir la composition** abandonne le brouillon local.
4. Dans **Niveaux**, compare **G lue**, la composition enregistrée, et **Projet**, celle que tu prépares. Ces deux colonnes décrivent les valeurs de la palette avant mélange. Une étoile signale une valeur limitée. Sélectionne une ligne pour afficher le chemin complet, le numéro du preset, sa définition et le décalage appliqué. L’onglet **Parents** distingue les usages directs et indirects et permet de lire leur composition.
5. Utilise **Enregistrer…** puis **Confirmer**. Le moteur vérifie aussi les règles de chaque parent avant de publier la modification. Une modification de palette et un rappel sont deux actions distinctes.
6. Pour appliquer une palette enregistrée, vérifie le mode et la sélection du bandeau. Choisis **Rappel lié…** ou **Copie figée…**. Relis le message avant de confirmer. Pour contrôler les valeurs déposées, ouvre le programmeur.

**Supprimer…** est disponible si aucune palette parente ne reste. Sinon sélectionne le numéro de destination dans **Vers G** puis choisis **Relier et supprimer…**. Le tableau compare les niveaux de la palette d’origine et de la remplaçante. Seule la confirmation déclenche le retrait et la réaffectation des parents.

**Annuler** ou **Échap** abandonne la confirmation en conservant le brouillon. La confirmation expire au bout de 25 secondes. Masquer ou désactiver la fenêtre et rappeler un espace de travail l’annulent également. Une modification du spectacle pendant la préparation impose une relecture. Un changement de spectacle ou de connexion abandonne les propositions locales.

Après une écriture, la vue vérifie la révision et relit la palette ou le catalogue. Si la réponse manque après six secondes, vérifie l’état du spectacle avant toute autre action. La fenêtre ne répète jamais automatiquement une écriture. En cas d’échec de la sauvegarde automatique, une modification peut déjà être appliquée en mémoire. Vérifie le résultat puis sauvegarde le spectacle.

## Partir des niveaux actifs

La [capture Store Color](presets-surface.md#enregistrer-une-couleur-sur-une-case-libre) crée avec un geste les trois P pour RGB ou les quatre P pour RGBW et la palette qui les référence. La forme `PALETTE n RGB premier r g b` ou `PALETTE n RGBW premier r g b w` du journal ne peut remplacer aucune définition. Le numéro de palette ne peut appartenir au bloc des P créés. Les niveaux restent des entiers de 0 à 65 535. La ligne contient toutes les valeurs et les numéros nécessaires à la relecture.

## Exemple depuis un spectacle vide

~~~text
PATCHSET 1:1:1:PAN16 2:1:4:PAN16 3:1:7:DIM16
PRESET 1 DIM 255
PRESET 5 REL PAN -10
PALETTE 4 P5:-30
PALETTE 7 P1 G4
SELECT 2 1
PALETTEVIEW 7 18
APPLYPALETTE 7
~~~

G7 contient l’absolu DIM de P1 et appelle G4. Cette dernière ajoute un décalage de −30 au relatif PAN de P5. Les deux projecteurs reçoivent un absolu de 255 et une correction relative de −40. Si tu ajoutes le projecteur 3 à la sélection, le rappel entier est refusé car son profil DIM16 ne possède aucun PAN.

| Action | Effet |
|---|---|
| `PALETTE 4 P5:100` | Remplace la composition de G4. G7 reprend cette nouvelle composition à son prochain rappel. |
| `APPLYPALETTE 7` | Écrit les références et leurs décalages, comme plusieurs `USE` simultanés. |
| `APPLYPALETTE 7 COPY` | Fige les valeurs résolues avec leurs décalages. Les valeurs relatives restent relatives. |
| `UNPALETTE 7` | Retire G7 si aucune autre palette ne la cite. |
| `UNPALETTE 4 RELINK 6` | Redirige les parents de G4 vers G6 puis supprime G4, si G6 existe et présente les mêmes attributs dans les mêmes couches. |

Les numéros des palettes et des presets sont indépendants. `G4` désigne la palette 4, `P4` le preset 4. Seul un membre P accepte une correction, entre −65 535 et +65 535. Le moteur limite la somme de la définition et de la correction à 0…65 535 en absolu et −65 535…+65 535 en relatif. Ces codes précèdent le mélange, les fondus, les masters et les calibrations.

### Ce qui change après un rappel

- Un rappel lié dépose **des liens vers les presets**. Changer la composition d’une palette ou la retirer laisse les rappels précédents intacts. Les prochains rappels des palettes parentes voient la nouvelle définition.
- Modifier un preset avec `PRESET` affecte les liens déjà déposés, y compris dans les cues et sur les pistes en lecture. `UNPRESET 5 RELINK 9` redirige aussi les membres P5 de toutes les palettes vers P9, avec leurs corrections. P9 doit être un preset du même attribut et de la même couche. Une palette qui cite encore P5 suffit à interdire sa suppression sans remplaçant.
- Une copie reste fixe. Une copie de correction relative garde le même décalage quand la base varie. Un rappel n’efface ni les attributs absents de sa composition, ni la correction directe `REL`, ni les autres appareils.
- La création, la redéfinition et le retrait des palettes sont réservés au mode direct. Le rappel emploie la sélection active du [programmeur](relatif.md), en direct ou en aveugle. Il ne lance aucune cue. `STORE` et `UPDATE` mémorisent ensuite les valeurs et les liens selon leurs règles habituelles.

## Limites et refus

Le spectacle accepte 128 palettes numérotées de 1 à 65 535. Chacune contient de 1 à 32 membres directs et au plus 32 presets après développement. La profondeur maximale est de huit palettes, racine incluse. Un même attribut peut recevoir un absolu et un relatif. Deux absolus ou deux relatifs de cet attribut rendent la composition ambiguë, même si les valeurs coïncident ou proviennent de branches différentes.

Chaque dépendance doit exister. Le moteur vérifie les nouvelles compositions et tous leurs parents, y compris les ancêtres indirects. Il refuse les cycles, les dépassements, les doublons et une redéfinition inchangée. Le remplacement d’une palette par elle-même est interdit. Deux palettes de mêmes couches peuvent avoir des valeurs et des corrections différentes.

Pour rappeler une palette, la sélection doit être non vide. Tous les appareils doivent posséder chaque attribut concerné. Le nombre d’appareils multiplié par le nombre de presets développés ne peut dépasser 65 535. Les deux couches d’un même attribut comptent séparément. Chaque vérification précède la première écriture. Un refus conserve l’historique, la sélection, les valeurs et les lectures.

## Lecture et protocole

`PALETTEVIEW numéro tag` consulte une palette. Le numéro zéro consulte le catalogue seul. Le tag est un entier décimal non signé de 64 bits. Le processus ajoute `OK` et la révision à la réponse du moteur. Pour l’exemple précédent, si la révision vaut 21, la réponse complète tient sur une ligne.

~~~text
OK PALETTEVIEW #18 id=7 exists=1 blind=0 selection=2 ids=2,1 ready=OK catalog=4,7 direct=P1,G4 parents=- ancestors=- depth=2 total=2 1@ABS@DIM@0@255@255@7 5@REL@PAN@-30@-10@-40@7:4 revision=21
~~~

- `selection` compte tous les appareils. `ids` donne au plus les douze premiers dans l’ordre de sélection. `blind=1` désigne le programmeur en aveugle.
- `ready` vaut `NONE` pour une palette absente, `EMPTY` pour une sélection vide, `LIMIT` pour un dépassement, `ID:ATTR` pour le premier attribut manquant ou `OK` si le rappel est possible.
- `catalog` liste les numéros de palettes. `direct` donne les membres dans l’ordre de saisie. `parents` liste les palettes qui contiennent directement cette palette. `ancestors` réunit parents directs et indirects sans doublons. Les listes de numéros de palettes sont croissantes, séparées par des virgules. Un tiret indique une liste vide.
- `depth` compte les niveaux et `total` les presets développés. Pour une palette absente, les deux sont nuls, `exists=0` et les listes de membres et de parents sont vides.
- Chaque valeur suit la forme `preset@ABS|REL@attribut@décalage@définition@résultat@chemin`. Les numéros du chemin vont de la palette consultée à celle qui contient le preset. Les valeurs suivent l’ordre des membres, en développant chaque sous-palette à sa place.
- Le corps produit par le moteur est limité à 8 100 octets. Le processus ajoute l’enveloppe et la révision. Une erreur de lecture commence par `ERR PALETTEVIEW #tag`.

Le pupitre envoie `PALCHANGE révision tag commande` avec la révision consultée. Le processus répond `OK PALCHANGE #tag revision=R` avec la révision suivante ou `ERR PALCHANGE #tag raison`. Une erreur de sauvegarde après application prend la forme `ERR commande appliquée …`. Seule la commande interne réussie est journalisée. Les commandes de palette ne font pas partie de `BATCH` ni des macros. Chaque édition, y compris le rappel entier, forme une étape de `UNDO` et `REDO`. Les anciens journaux se relisent sans conversion. Un spectacle contenant ces nouvelles commandes nécessite une version qui les connaît.

### Retrouver les dépendances

Les [usages du preset](references-presets.md) ajoutent une origine `PALETTE@-@numéro@décalage`. Chacun de ces liens correspond à un membre P direct. Pour trouver toutes les palettes touchées par ce lien, consulter `PALETTEVIEW` sur son numéro puis lire `ancestors`. Une palette utilisée par plusieurs parents conserve un seul lien vers ce preset.

La [revue d’un lot](presets-lots.md) compte également ces liens directs. Dans `REFS` et `REFPLAN`, ils viennent après les deux programmeurs et avant les cues, par numéro de palette puis par numéro de preset source. Si le lot touche au moins un membre P, le champ `stats` prend pour toutes les sources la forme `id@direct@blind@palette@manual@row@cooked@live@changés@saturés`. Sinon le compteur `palette` reste absent et le format précédent s’applique. Le plan de confirmation et les autres données du journal conservent leur format.


## Vérification locale

~~~sh
cargo test --offline --locked --test palettes --test preset_refs --test preset_batch --test relative --test relative_cycles
python3 -B tests/palettes_ui.py
python3 -B tests/palettes_protocol.py
~~~

Les essais Rust vérifient les deux couches sur des trames calculées en mémoire, les arbres de huit niveaux, le catalogue de 128 palettes, les limites d’écriture, les liens partagés et l’annulation. Le banc Tk utilise des réponses simulées pour provoquer les conflits, les retards et les déconnexions. Le banc de protocole utilise le moteur optimisé de `target/release` avec des spectacles fictifs. Aucun matériel de scène n’est nécessaire.
