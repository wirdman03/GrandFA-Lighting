# Préparer les faisceaux avant le concert

Dans **Vues → Scène 3D en direct**, choisis une tête ou cherche son ID, puis ouvre **Optique…**. Cette fiche règle la géométrie utilisée à l’écran. Son aperçu et son enregistrement ne modifient ni le patch, ni les positions mécaniques, ni les octets DMX.

Les profils sont locaux au dossier du spectacle. La fenêtre principale rappelle les réglages enregistrés à sa prochaine ouverture. En l’absence de profil, elle conserve le modèle standard décrit dans le [guide de scène](stage.md).

## Régler un projecteur

1. Vérifie l’univers, l’ID et la première adresse en haut de fiche. Contrôle la pose de la tête sur le [plan de scène](scene3d.md). Une pose indicative ou un repli après import MVR limite la précision du calcul.
2. Renseigne les deux extrémités de chaque course. La première colonne correspond au code DMX 0, la seconde au code 65 535. Pour un attribut de huit bits, elles correspondent à 0 et 255. Le point et la virgule sont acceptés, jusqu’à quatre décimales.
3. **Inverser** échange les deux valeurs d’une ligne. Le signe des angles donne le décalage par rapport au montage. Pour un pan de 540° centré, saisir −270 et +270. Une ouverture décroissante de 45° à 8° est possible.
4. Compare le plan miniature sur **Trame**, **0**, **32 768** ou **65 535**. Seul le dessin de la fiche suit la saisie immédiatement. Les trois essais positionnent ensemble le pan, le tilt et le zoom disponibles, iris ouvert et sans diffusion. Ils fonctionnent aussi en l’absence de trame. Au milieu, les axes sur huit bits utilisent l’octet 128. Le [diamètre normal](optique-mesures.md) correspond à un écran perpendiculaire au faisceau à la portée indiquée. Le repère circulaire marque la verticale de la tête, la croix marque la visée. Une croix rouge au bord indique un axe sortant du plateau.
5. **Aperçu 3D** essaie le modèle sur l’ID choisi avec la trame effectivement reçue, quel que soit l’essai de droite. Le bandeau de scène signale l’aperçu local. Pour comparer, utilise **Fin d’aperçu**. La modification d’une valeur, la perte de trame ou la fermeture de la fiche retire l’aperçu temporaire. Une tête à intensité nulle peut garder sa visée et son diagramme sans produire de tache colorée.
6. **Enregistrer l’ID** mémorise le profil courant. La mention **Optique locale** identifie ensuite les appareils concernés. **Fermer** ou **Échap** quitte la fiche et abandonne les valeurs non enregistrées.

### Reprendre des courses du catalogue GDTF

1. Dans **Projecteurs → Plages GDTF…**, vérifie que le mode a été [associé au patch](plages-programmeur.md). Choisis **Catalogue**, utilise **Relire le patch** si nécessaire et laisse la fenêtre ouverte. Un fichier encore en **Proposition** ne fournit aucune course à la fiche.
2. Dans **Scène 3D en direct**, choisis l’ID à régler, puis **Optique… → Courses GDTF…**. La cible est la tête choisie dans la scène. La ligne affichée dans le catalogue et la sélection du programmeur restent indépendantes.
3. Compare les deux extrémités de chaque course, du code DMX minimal au code maximal. La fiche indique les adresses du poids fort au poids faible. `506+504` signifie par exemple que l’octet fort se trouve à l’adresse 506 et le fin à 504. Une course de 80 à −90° conserve ce sens. Le zoom correspond aux deux champs **Ouverture**.
4. Confirme sous 30 secondes pour reporter les changements sur ce seul **brouillon**. Le choix proposé est **Non**. Si tous les axes sont identiques, absents ou inutilisables, une explication remplace la question. Une modification retire l’éventuel aperçu 3D en cours.
5. Essaie les extrémités sur le diagramme. Utilise ensuite **Enregistrer l’ID** pour garder tes réglages locaux ou **Relire la sélection** pour les abandonner. La copie sur la page reste une opération distincte à confirmer. Des projecteurs du même mode peuvent avoir des sens de course différents.

Seuls les couples explicites de degrés validés par le [catalogue](catalogue-gdtf.md) pour **Pan**, **Tilt** ou **Zoom** sont proposés. Le canal doit avoir une unité angulaire vérifiée, une fonction unique et des bornes physiques distinctes. Une plage ambiguë, absente, hors des limites de la fiche ou exigeant plus de quatre décimales laisse les valeurs saisies intactes. Aucune valeur n’est recentrée ni ramenée à la limite. Le dessin conserve ses propres règles d’interpolation et de plafonnement.

Pour une matrice, la fiche vérifie les adresses et le mode de tous les blocs du montage. Chaque ID reprend uniquement ses propres canaux. Le pan commun reste sur l’ancre si le profil des cellules ne le porte pas. La fiche n’associe jamais un profil d’après son nom ou sa ressemblance avec une autre tête.

La comparaison vérifie le même moteur, les relevés de scène et de sélection à la même révision, le patch et le contenu du fichier local avant la question puis à la confirmation. Une nouvelle lecture du catalogue, un changement de cible ou de saisie, une déconnexion ou un masquage de la fiche pendant la question imposent de recommencer. Le bouton ne lance aucune commande et n’écrit aucun fichier. Une fois repris, les angles sont indépendants du catalogue. Après un changement de mode ou de matériel, relis l’association et refais la comparaison.

### Déduire une ouverture

Mesure le diamètre du faisceau sur une cible perpendiculaire à l’axe optique, iris ouvert et sans diffusion. Indique la distance axiale de la tête à cette cible et le diamètre, tous deux en mètres. Chaque mesure doit être positive et inférieure ou égale à 1 000 m. Conserve le même critère de bord pour les différentes mesures.

L’ouverture totale vaut `2 × atan(diamètre / (2 × distance))`, convertie en degrés. À cinq mètres, un diamètre de 1,60 m donne environ 18,18°. Choisis **Vers DMX 0** ou **Vers 65 535** pour reporter cette mesure à l’extrémité correspondante. Sur une optique fixe, seul le premier champ s’applique. Le grand diamètre d’une tache oblique au sol introduirait une erreur dans cette mesure.

## Appliquer et revenir en arrière

**Copier sur la page…** utilise le formulaire courant, y compris ses changements non encore enregistrés. Les cibles sont les appareils du même mode exact dans la page affichée, en incluant l’ID sélectionné. La limite est de 32 appareils. Les autres modes, les autres pages et les autres univers gardent leurs réglages. Vérifie les angles, la liste des ID et le nombre de profils remplacés avant de confirmer. La réponse proposée par défaut est **Non**.

**Retirer…** rétablit le modèle standard pour le seul appareil choisi, après confirmation. **Annuler l’écriture** revient sur la dernière modification locale, y compris une copie groupée. Cette annulation reste disponible tant que la fiche conserve sa cible et que le fichier n’a pas été modifié ailleurs. Elle est indépendante de l’historique du spectacle.

Une autre sélection, un changement de patch, d’univers ou de moteur invalide la fiche et retire l’aperçu. Les valeurs saisies restent visibles. **Relire la sélection** recharge les profils depuis le disque et repart de l’appareil courant. Cette action abandonne la saisie et l’annulation locale.

## Interpréter le calcul

| Réglage | Limites et interprétation |
|---|---|
| Pan | Chaque extrémité de −540 à +540°. Course totale de 720° au plus. L’angle obtenu s’ajoute à l’azimut de montage. |
| Tilt | Chaque extrémité de −135 à +135°. La somme avec l’inclinaison de montage est limitée à ±55° pour le dessin. |
| Ouverture | Angle **total** de 1 à 60° avant iris et diffusion. Une seule valeur sur un mode sans zoom. |
| Attribut absent | Pan ou tilt absent, seul le montage détermine l’axe correspondant. Les champs inutilisés sont grisés. |

Les axes sont interpolés linéairement avec le code DMX. Pour le zoom, la vue interpole la tangente du demi-angle. Le diamètre sur une cible perpendiculaire à distance fixe évolue ainsi linéairement. Le modèle standard utilise une pente de 0,16 sur une optique fixe ou de 0,072 à 0,288 pour un zoom.

Le rendu conserve les facteurs illustratifs d’iris et de diffusion. La pente est multipliée par `(1 − 0,8 × IRIS) × (1 + 0,45 × FROST)`, les deux codes étant ramenés entre zéro et un. La fermeture de l’iris peut donc donner une ouverture visible inférieure à 1°. L’ouverture finale est plafonnée à 60°. Les limites sur l’inclinaison et l’ouverture gardent chaque rayon au moins cinq degrés sous l’horizon. La vue signale les plafonnements pour l’appareil sélectionné. Les visées horizontales ou vers le plafond ne sont pas représentées fidèlement.

L’incidence `a` est l’angle absolu entre l’axe et la verticale descendante. Pour une tête à hauteur `z` et un demi-angle final `b`, les distances suivantes décrivent un sol horizontal illimité.

| Grandeur | Calcul |
|---|---|
| Portée axiale | `z / cos(a)` |
| Plus courte distance de la tête au sol éclairé | `z / cos(max(0, a − b))` |
| Plus grande distance de la tête au sol éclairé | `z / cos(a + b)` |

Les deux diamètres concernent l’ellipse entière. La surface en m² concerne uniquement sa partie sur le plateau de 16 × 10 m. L’iris et la diffusion modifient le cône. Les découpes de gobos et la pénombre ne sont pas déduites de cette surface. Le modèle ne fournit pas de mesure en lux. Il ne prédit pas la course mécanique exacte, les obstacles, le rendement optique ou la répartition photométrique d’un projecteur réel.

## Fichier et identité

La fiche lit `lanterne-optique-v1.json` dans le dossier du spectacle. Une écriture explicite utilise un fichier temporaire vérifié puis un remplacement atomique sous le verrou indépendant `lanterne-optique-v1.lock`. La structure JSON version 1 contient `profiles`, indexé par la clé exacte `univers/ID/première adresse/jeton de mode`. Les listes `pan`, `tilt` et `opening` portent les valeurs en degrés. La taille est limitée à 2 Mio et 4 096 profils. Un format inconnu, une entrée incohérente ou un fichier non ordinaire bloque l’écriture. La scène utilise alors le modèle standard.

Le changement d’un seul élément de la clé empêche tout rattachement automatique. Les réglages anciens restent dans le fichier et redeviennent disponibles si la clé revient. La vue ne reçoit pas l’UUID de l’appareil. **Un autre projecteur reprenant exactement les quatre mêmes références héritera du profil.** Vérifie les profils locaux après échange de matériel ou remplacement du spectacle dans un dossier existant. La sauvegarde du spectacle et l’export MVR n’emportent pas ce fichier.

## Essais reproductibles

Depuis le projet muni du moteur optimisé et de son dossier temporaire, les essais suivants fonctionnent avec des données synthétiques.

```sh
TMPDIR="$PWD/.tmp" python3 -B tests/scene_ranges.py
TMPDIR="$PWD/.tmp" python3 -B tests/scene_optics_ui.py
TMPDIR="$PWD/.tmp" python3 -B tests/scene3d.py
TMPDIR="$PWD/.tmp" python3 -B tests/scene_masks.py
```

Le parcours GDTF utilise des modes synthétiques, des angles croissants et décroissants, des cellules distinctes et un montage sur le moteur privé. Il compare les 512 octets de sortie, le journal et le catalogue avant et après la reprise. Il éprouve aussi les refus en cas de patch décalé, de confirmation périmée ou de fichier modifié ailleurs.

Les essais couvrent les 65 536 codes, les rayons aux inclinaisons extrêmes, les lectures concurrentes, les copies, le retour au modèle standard et l’annulation. Le banc mesure la préparation et le rendu de 32 projecteurs à deux roues en plan et en perspective à 1 920 × 1 080. Le parcours Tk masqué vérifie aussi l’intégrité des 512 octets de sortie et de la sauvegarde manuelle. Ces mesures de calcul dépendent du poste. Aucun projecteur physique n’est sollicité.

## Estimer l’éclairement

Le bouton **Lux…** ouvre la [fiche photométrique](photometrie.md). Renseigner une intensité axiale ou une mesure à distance connue. La fiche vérifie la pose, la portée minimale et les réglages des axes. Elle sépare le niveau théorique à pleine puissance de l’estimation avec un gradateur linéaire. Une image du visualiseur seule ne permet pas d’obtenir une valeur en lux.
