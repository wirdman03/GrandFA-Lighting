# Mélanger les couleurs sur le pupitre

Sélectionne les projecteurs et ouvre **Color Picker** en mode absolu. La pastille du titre montre le mélange proposé. Le bas de la fenêtre indique le mode Direct ou Blind, la première tête et le nombre de destinataires.

Une sélection peut associer des PAR **RGB** et des lyres **CMY**. Le pupitre applique le même mélange numérique aux trois canaux adaptés à chaque appareil. Le gradateur, le blanc et la correction de température de couleur gardent leur réglage. Un appareil dépourvu des deux triplets bloque le geste pour toute la sélection. Le message indique les projecteurs à vérifier quand leurs profils sont connus.

- **CIE** propose un diagramme xy et les réglages de luminosité. Le triangle
  délimite le mélange sRGB théorique. Les zones hachurées ne sont pas des
  cibles programmables. Le [bandeau inférieur](presets-surface.md#utiliser-le-bandeau-inférieur)
  donne accès aux encodeurs.
- **Book** ouvre les [nuanciers de GrandFA](#choisir-une-couleur-dans-book).
- **Wheel** choisit la teinte par l’angle et la saturation par la distance au
  centre. Sur un panneau large, les trois faders du triplet physique restent
  à droite de la roue.
- **HSB** propose un champ rectangulaire. Parcours les teintes horizontalement,
  remonte pour saturer et règle la luminosité avec **Brightness** à droite.
- **Fader** lie les contrôles RGB, CMY et HSB. Sur un écran étroit, choisis
  le groupe à afficher. **Blue** correspond au bleu et **Brightness** (Bri ou V)
  à la luminosité du mélange. Ces réglages préservent le dimmer, le blanc,
  l’ambre et le CTO.

Glisse pour prévisualiser localement. Relâche dans la zone initiale pour écrire
les trois valeurs absolues sur toute la sélection, y compris les têtes hors de
la feuille visible. **Undo** rétablit le geste entier. Relâcher hors de la
zone annule le geste. Sur du blanc, le choix d’une teinte seule reste local
jusqu’au réglage de saturation. Sur du noir, relève la luminosité pour rendre
le mélange visible.

## Choisir l’onglet de chaque fenêtre

Tu peux [mettre Book et CIE côte à côte](presets-surface.md#garder-deux-sélecteurs-ouverts). Chacun garde ses réglages. Une seule lecture fournit les valeurs aux deux fenêtres d’un même écran. L’aperçu pendant un glissement appartient au sélecteur touché. Un relâchement sur un autre sélecteur annule le choix de la vignette. Après application, les deux fenêtres relisent le même mélange du programmeur.

## Choisir une couleur dans Book

Dans **2 Preset**, ouvre **Book** en haut de **Special Dialog** ou de **Color Picker**. Les **64 teintes GrandFA** des quatre collections historiques conservent leurs numéros. Les deux autres collections proposent **152 références LEE** et **169 références Rosco**. Ces 385 entrées donnent accès à 382 mélanges, dont certains ont la même valeur. L129, L226 et R3114 décrivent des filtres physiques. Tu peux les rechercher et lire leur nom, sans envoyer de couleur au programmeur.

1. Ouvre **Filter** et saisis par exemple `LEE 106`, `R80`, `rouge primaire`, `Poudré` ou `2C47FF`. Confirme avec **OK**. Accents et majuscules sont facultatifs. **Clear** retire le filtre dans la collection choisie. **Échap** abandonne la saisie et conserve la ligne de commande du spectacle.
2. Le bouton **View** affiche le mode actuel. Touche-le pour alterner entre grandes vignettes, liste et petites vignettes. **Sort by** change l’ordre des couleurs entre l’ordre de la collection, le numéro et le nom. Parcours les pages avec les flèches ou la molette.
3. Maintiens une teinte pour la prévisualiser. Relâche dans sa case pour l’appliquer ou en dehors pour annuler. Sur une sélection **RGB + CMY**, un seul geste agit sur les deux familles. **Undo** et **Redo** traitent toute la sélection ensemble.
4. Pour le Flat PAR RGBWA UV, le blanc, l’ambre, l’UV et le gradateur gardent leur valeur. Pour conserver le mélange entier, ouvre **Color 4** et utilise [Store Color](presets-surface.md#enregistrer-une-couleur-sur-une-case-libre). Éteins les émetteurs supplémentaires si tu veux enregistrer des zéros pour ces canaux.

### Choisir au clavier

| Commande | Couleur |
| --- | --- |
| `At Gel 008` | GrandFA · Orange |
| `At Gel 106` ou `At Gel Pastels 106` | GrandFA · Poudré |
| `At Gel L106` ou `At Gel "LEE Filters" 106` | LEE · Primary Red |
| `At Gel Lee 192` | LEE · Flesh Pink |
| `At Gel Lee Mauve` | LEE · Mauve |
| `At Gel Rosco 80` | Rosco · Primary Blue |

Le code sans fabricant garde le sens qu’il avait dans GrandFA. Si un nom est ambigu, précise sa collection ou son code. Une entrée ambiguë, inconnue ou sans couleur numérique ne change rien. Les valeurs des filtres sont des approximations à l’écran. L’optique et le spectre d’un appareil peuvent donner un résultat différent sur scène.

### Retrouver une teinte

Dans le pool **Color**, choisis **RGB** pour retrouver les presets à trois composantes. Enregistre une case puis sauvegarde ton spectacle. Tu peux rappeler cette case sur des projecteurs RGB, CMY ou sur un groupe de ces deux familles. Une palette qui mémorise des émetteurs précis, par exemple RGBWA UV, garde ses propres exigences. Une sélection mixte ne propose pas le curseur de blanc séparé.

## Régler le blanc dédié

Quand le blanc W est commun à la sélection RGB, tu peux le régler dans
**CIE**, **Wheel**, **HSB** et **Fader** avec le curseur **White** à droite.
Dans **Book**, seul le bouton **W = 0** agit sur le blanc. Relâcher ce curseur modifie
uniquement la valeur absolue W de la sélection. Le bouton **W = 0** l’inscrit
à zéro même si la sortie indiquait déjà zéro. Ce geste peut remplacer un lien
de preset sur W. **Undo** restaure la situation antérieure.

La valeur de départ vient du premier projecteur. Sur un panneau large,
**W à régler** indique que son programmeur n’a pas de blanc, **W inactif**
qu’il possède une valeur désactivée, **W actif** qu’il a une valeur active.
L’indicateur ne certifie ni une couleur fixe ni l’égalité de toute la sélection.
Pour [Store Color](presets-surface.md#enregistrer-une-couleur-sur-une-case-libre),
choisis ta teinte dans la roue puis le niveau de blanc ou **W = 0** et ouvre
**Preset → 4 Color → Store Color**. La pastille RGB ne simule pas l’apport
de l’émetteur blanc.

## Lire le résultat

La première tête donne les valeurs de départ. Pour un canal RGB sans valeur
absolue, le mode direct peut reprendre sa sortie visible. En Blind, la saisie
reste dans le programmeur aveugle et n’emprunte aucune valeur du direct. Les
canaux manquants d’un programmeur partiel sans sortie disponible commencent à
zéro. Sans valeur connue ni couleur visible, le sélecteur propose une base
blanche explicitement signalée.

Les valeurs du programmeur restent en 16 bits. Le CMY est calculé par
complément à 65 535 du RGB. La pastille est une simulation théorique. Les
couches relatives, courbes, dimmers, profils optiques et autres émetteurs
peuvent changer le rendu réel. Un réglage remplace les trois valeurs absolues,
y compris leurs éventuels liens. Le sélecteur se verrouille en mode relatif, si un appareil ne possède aucun triplet complet ou si une valeur CMY liée ou animée de la première tête ne peut pas être résolue. Quand le premier appareil d’un groupe mixte est hors page, le nuancier peut encore appliquer une teinte complète après vérification du groupe.

## Référence et limites

Le manuel public grandMA3 2.5 situe le sélecteur dans la fenêtre de fonctions
spécialisées. [Special Dialog](https://help.malighting.com/grandMA3/2.5/HTML/operate_special.html).
Ses repères HSB et ses faders de couleur liés ont guidé l’organisation de
Lanterne. [Using the Color Picker](https://help.malighting.com/grandMA3/2.5/HTML/operate_color_picker.html).
La révision de référence est documentée séparément.
[Correctif 2.5.1.1](https://help.malighting.com/grandMA3/2.5/HTML/rn_bug_fix_version-2-5-1-1.html).

La roue HSV complète ces modes. Tous les dégradés sont calculés par
Lanterne. Les données mesurées de gélatines, la simulation spectrale CIE, la
photométrie, le pilotage d’une roue mécanique et l’optimisation de plusieurs
émetteurs avec un fader de qualité restent hors de ce sélecteur.

## Intégration et vérification

Le panneau `color` appelle `ColorPicker(v)`, `tick(now)`, `draw(p, box)` et
`action(key)` pour le préfixe `color:`. Transmettre `press(key, area, x, y)`,
`motion(x, y)` et `release(x, y)` avant les gestes génériques. Appeler
`cancel()` à la perte de focus et `reset()` au changement de processus.
Une modification de sélection, vue, mode, révision ou connexion annule le geste.

La feuille `SURFACE` suffit aux RGB visibles. Une sélection hors page ou un
profil incertain peut nécessiter un contrôle `ACTIONCHECK` sur une copie
isolée du spectacle. La lecture CMY utilise les pages `PROGRAMMER`. Router
les réponses vers `receive(line)` avant les autres dialogues. Seuls les
retours associés à la demande en cours sont consommés. Une demande sans
réponse expire au bout de huit secondes. Le geste validé émet un unique
`SURFEDIT <révision> BATCH SET … ; SET … ; SET …` pour un triplet commun, ou `SURFEDIT <révision> BATCH SET MIX <rouge> <vert> <bleu>` pour un groupe mixte. Chaque composante va de 0 à 65 535.

Le blanc utilise les identifiants de lecture partagés avec les encodeurs
et la réponse `ENCVIEW` du premier projecteur. La sélection complète est
vérifiée par les profils visibles ou par `ACTIONCHECK` sur une copie quand
plusieurs projecteurs ont des modes inconnus ou hors page. Une absence de
réponse masque le blanc sans bloquer la roue. Une écriture de blanc envoie
uniquement `SURFEDIT <révision> BATCH SET W <valeur>`. Les tests SHEHDS dans
`tests/surface_live.py` comparent une trame USB simulée des deux profils
après rappel, sauvegarde et relecture.

Lancer `python3 -B tests/surface_color.py` avec le binaire de production dans
`target/release`. Les spectacles de test restent dans `.tmp`, la racine Tk
est masquée et les échanges transitent par les tubes du processus local.
