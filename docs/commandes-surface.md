# Commandes lumière de la surface

La fonction [translate](../ui/surface_commands.py) reconnaît un sous-ensemble des saisies de conduite de grandMA3 2.5. Elle produit une ligne pour le moteur Lanterne. Elle ne lit aucun spectacle et n’envoie aucune commande. Le manuel grandMA3 sert de référence pour la syntaxe. Les niveaux, les temps et les effets sur la lecture suivent le moteur Lanterne.

## Sélection et intensité

| Saisie | Résultat dans GrandFA |
|---|---|
| `Fixture 1 Thru 8` | `SELECT 1 THRU 8` |
| `Fixture 1.2` | `SELECT 1.2` pour la deuxième cellule de la matrice 1 |
| `Fixture 1.1 Thru 1.4 At 0 Thru 100` | `BATCH SELECT 1.1 THRU 1.4 ; SET DIM 0 THRU 65535` |
| `1.4 Thru 1.1 - 1.2` | Les rangs 4, 3 et 1 de la [matrice 1](grille-cellules.md) |
| `Fixture 1 + 3 + 7 At 75` | `BATCH SELECT 1 3 7 ; SET DIM 49151` |
| `Fixture 8 Thru 1 At 10 Thru 90` | `BATCH SELECT 8 THRU 1 ; SET DIM 6554 THRU 58982` |
| `Group 1` | Commande native `GROUP 1` |
| `Group 1 At Full` | `BATCH GROUP 1 ; SET DIM 65535` |
| `Group 91 + 92` | Réunit les deux groupes dans leur ordre de sélection. Un projecteur commun garde sa première place. |
| `Group 91 - 92` | Garde les membres du premier groupe qui ne figurent pas dans le second. |
| `Group 91 + Fixture 101 Thru 104` | Ajoute les projecteurs 101 à 104 après le groupe 91. |
| `Attribute "Pan" At 40` | Règle Pan à 40 % de sa course, indépendamment de l’intensité. |
| `Attribute Tilt At 10 Thru 90` | Répartit Tilt selon l’ordre de la sélection. |
| `At Gel L106` | Applique la teinte approchée LEE 106 du [nuancier](couleur-surface.md). Une référence ambiguë demande une précision. |
| `Step 2` ou `Step Off` | Choisit le deuxième pas ou libère le pas figé. Voir [Single Step](pas-programmeur.md). |
| `At 20` | `SET DIM 13107` |
| `At 0` | `SET DIM 0` |
| `Full` ou `At Full` | `SET DIM 65535` |
| `Clear` ou `Cl` | `CLEAR STEP` |
| `ClearAll` | `CLEAR` |

[Fixture](https://help.malighting.com/grandMA3/2.5/HTML/keyword_fixture.html) désigne des appareils par numéro. [Thru](https://help.malighting.com/grandMA3/2.5/HTML/keyword_thru.html) définit un intervalle et [le signe +](https://help.malighting.com/grandMA3/2.5/HTML/keyword_plus.html) réunit plusieurs termes dans une liste. Lanterne impose les deux bornes. Les plages descendantes restent descendantes. Un doublon garde sa première place. [Group](https://help.malighting.com/grandMA3/2.5/HTML/keyword_group.html) rappelle ici la sélection et la grille enregistrées avec le groupe.

[At](https://help.malighting.com/grandMA3/2.5/HTML/keyword_at.html) agit sur la sélection du programmeur. [Full](https://help.malighting.com/grandMA3/2.5/HTML/keyword_full.html) donne 100 %. Lanterne accepte le DIM absolu de 0 à 100, avec au plus trois décimales après un point. Les valeurs sont arrondies à l’entier 16 bits le plus proche, vers le haut en cas d’égalité. Une plage de niveaux respecte la distribution de la grille. La [commande At avec un signe](gestes-programmeur.md) incrémente ou décrémente un niveau fixe du programmeur. Elle ne crée pas de couche relative.

**En direct, une saisie de niveau peut immédiatement changer la sortie.** En aveugle, le travail reste dans le programmeur aveugle. [ClearAll](https://help.malighting.com/grandMA3/2.5/HTML/keyword_clear_all.html) vide la sélection et les valeurs du programmeur courant. `At 0` conserve une valeur explicite à zéro. Une sélection et son niveau saisis ensemble forment un seul lot annulable. Si la seconde action échoue, la sélection antérieure et les rétablissements disponibles sont conservés.

## Enregistrement et lecture

Les exemples supposent la séquence 2 sélectionnée. Un numéro de séquence explicite prévaut.

| Saisie | Ligne Lanterne |
|---|---|
| `Store Group 7` | `STOREGROUP 7` |
| `Store Cue 3` | `STORE 2:3 0` |
| `Store Sequence 1 Cue 2 CueFade 1.5` | `STORE 1:2 1500` |
| `Go+ Sequence 5` | `NEXT 5` |
| `Go-` | `BACK 2` |
| [`>>> Cue 8.125`](sauts-rapides.md) | `FAST GO 2:8.125` |
| [`<<< Executor 103`](sauts-executeurs.md) | Lecture puis confirmation de la case 3 |
| `Goto Cue 3` | `GO 2:3` |
| `Goto Cue 1.10` | `GO 2:1.1` |
| `Store Cue 0.001 Fade 1.005` | `STORE 2:0.001 1005` |
| `Goto Sequence 4 Cue Previous` | `BACK 4` |
| `Off Sequence` | `STOP 2` |
| `Pause` | `HOLDSEQ 2 TOGGLE` |
| `Pause On` | `HOLDSEQ 2 ON` |
| `Pause Off Sequence 5` | `HOLDSEQ 5 OFF` |

**Store Group remplace un groupe de même numéro.** Cette modification peut affecter les recettes et les inhibiteurs. Le contrôleur doit prévenir avant l’envoi de cette traduction. Une cue existante est refusée par `STORE`. Aucune fusion ni mise à jour implicite. La forme de [Store](https://help.malighting.com/grandMA3/2.5/HTML/keyword_store.html) retenue exige un numéro de [cue](https://help.malighting.com/grandMA3/2.5/HTML/keyword_cue.html) entier et crée une cue à partir du programmeur. Sans fondu explicite, Lanterne enregistre **0 ms**.

Le manuel distingue [CueFade](https://help.malighting.com/grandMA3/2.5/HTML/keyword_cuefade.html) pour le temps de la cue et [Fade](https://help.malighting.com/grandMA3/2.5/HTML/keyword_fade.html) pour une commande de lecture ou une saisie individuelle. Lanterne accepte aussi `Store Sequence 1 Cue 2 Fade 1.5` comme raccourci local de `CueFade`. Les secondes sont converties exactement en millisecondes, au plus trois décimales et 4 294 967,295 secondes. La forme native `STORE 1:2 1500` garde ses millisecondes.

- [Go+](https://help.malighting.com/grandMA3/2.5/HTML/keyword_goplus.html) avance à la cue suivante et démarre la première à l’arrêt. [Go-](https://help.malighting.com/grandMA3/2.5/HTML/keyword_gominus.html) revient à la précédente et échoue à l’arrêt ou en première cue. Aucune boucle automatique.
- [Goto](https://help.malighting.com/grandMA3/2.5/HTML/keyword_goto.html) demande `Cue` puis un numéro, `Next` ou `Previous`. Les temps de lecture natifs restent en vigueur. Les surcharges de fondu au départ sont refusées. Comme pour un GO natif, les actions lumière et vidéo déjà associées à la cue peuvent être déclenchées.
- [Off](https://help.malighting.com/grandMA3/2.5/HTML/keyword_off.html) est limité à une seule séquence, arrêt immédiat. `Off Sequence` sans numéro cible la séquence sélectionnée. `Off` seul et `Off All` sont refusés.
- [Pause](https://help.malighting.com/grandMA3/2.5/HTML/keyword_pause.html) suspend ou reprend la séquence dans le moteur local au moment de l’appui. Un deuxième appui reprend la lecture si elle est suspendue. La bascule reste locale. Ne jamais la renvoyer après une reconnexion. `Pause On` et `Pause Off` imposent l’état explicitement. Les paramètres `On` ou `Off` précèdent `Sequence n`.

## Créer et nommer des objets

| Saisie | Résultat |
|---|---|
| `AutoCreate Selection At Group 1` | Un groupe par projecteur, à partir de 1 et dans l’ordre de la sélection du programmeur actif |
| `Ac Fixture 9 Thru 4 At Group 21 /OddEven` | Les projecteurs 9, 7, 5 dans le groupe 21 et 8, 6, 4 dans le 22 |
| `Au Fixture 1 Thru 5 - 4 At Group 31 /All` | Les projecteurs 1, 2, 3 et 5 dans le même groupe |
| `AutoCreate Preset "Dimmer" At Preset 1.11 "DimmerIncrement" 25` | Niveaux 0, 25, 50, 75 et 100 % dans les presets 11 à 15 |
| `Label Group 1 "Face"` | Nom du groupe 1 |
| `Label Preset 1.3 "Accueil"` | Nom du preset d’intensité 3 |
| `Label ColorPreset 1 "Rose"` | Nom du raccourci RGB 1 |
| `Label Palette 1 "Rouge chaud"` | Nom de la palette 1, indépendamment de la case RGB 1 |
| `Label Sequence 2 "Plateau"` | Nom de la séquence 2 |
| `Label Sequence 2 Cue 3 "Entrée été"` | Nom de la cue 3 dans la séquence 2 |
| `Label Cue 3 "Intro"` | Nom de la cue 3 dans la séquence sélectionnée |
| `L C 3 Par 1 "Face"` | Nom de la partie 1 de cette cue |

**AutoCreate** accepte aussi **Ac** et **Au**. La sélection courante est résolue dans le moteur à la révision affichée, y compris les projecteurs hors écran. Un lot peut créer jusqu’à 512 groupes, chacun sur une grille simple. La disposition spatiale et les transformations de grille ne sont pas réappliquées. Les plages explicites peuvent atteindre 4 096 numéros avant dédoublonnage et retraits, puis 512 au total. Le premier passage fixe l’ordre. Un retrait suivi d’un ajout place le numéro en fin de liste. Les groupes utilisent **/Single** par défaut. L’occupation d’une seule case annule la demande entière. Le numéro de départ des gradateurs porte le préfixe `1.`. Un pas de 5 à 50 % inclut toujours le niveau final de 100 %.

La ligne de commande effectue la création dès la validation. Pour examiner les cases avant publication, ouvrir [Show Creator](show-creator.md). La sélection par type ou couche et la création de roues de couleurs restent accessibles dans cette fenêtre. Les options de remplacement et de fusion de la référence ne sont pas prises en charge par cette commande.

**Label** attend un objet existant et un nom entre guillemets. La limite est de 80 octets UTF-8. Les accents, les majuscules et les espaces internes sont conservés. Un espace en bordure ou un caractère réservé provoque un refus. Un nom vide `""` retire le libellé d’un groupe, d’un preset ou d’une palette. Il est refusé pour une séquence, une cue ou une partie. Une partie est numérotée de 1 à 32. Les commandes natives en hexadécimal restent disponibles. En cas de refus, vérifier le numéro, la révision du spectacle et les caractères du nom.

Les syntaxes ont pour repères [AutoCreate](https://help.malighting.com/grandMA3/2.5/HTML/keyword_autocreate.html), [Label](https://help.malighting.com/grandMA3/2.5/HTML/keyword_label.html) et [Part](https://help.malighting.com/grandMA3/2.5/HTML/keyword_part.html). Les tests AutoCreate, Label et commandes sur pupitre contrôlent la saisie, la relecture et l’historique.

## Contrat d’intégration

Après les commandes locales de vues et de filtre, essayer successivement les traductions de libellé, de création, de sélection individuelle, de preset, du programmeur puis de conduite sur la ligne originale. Passer à la suivante uniquement sur `None`. Une traduction de nom est enveloppée par `PARTEDIT` avec la révision du pupitre. Fournir le numéro de la séquence sélectionnée si le pupitre en affiche une. Si son champ est invalide, le conserver tel quel pour que les ordres qui en dépendent soient refusés.

- Une chaîne est une ligne native complète à passer **une fois** au contrôleur habituel, avec ses contrôles de connexion et de confirmation.
- `None` laisse la saisie d’origine au contrôleur existant. Ce résultat ne vaut pas validation. Les commandes natives, dont les lots, conservent leur traitement et leurs propres limites.
- En cas de `ValueError`, afficher le message et ne rien envoyer. Ne jamais réessayer la ligne brute ni lancer une cue de remplacement.

Hors libellés, syntaxe de création et recherche d’une teinte par nom, les formes de cette page acceptent les mots entiers sans distinction de casse, une ligne ASCII de 4 096 caractères au plus, des numéros de 1 à 65 535 sans signe ni zéro initial et des sélections de 131 070 numéros avant retrait des doublons. Les sous-commandes, chemins, adresses, exécuteurs, macros, libellés et options ne sont pas admis dans ces formes. Seul le traducteur compose le séparateur interne du lot.

## Vérification privée

Depuis la racine, avec Python 3.10 ou ultérieur, tournee.py et le moteur optimisé local dans `target/release`, lancer le test de commandes.

```sh
python3 -B tests/surface_commands.py
```

Le test relit les 13 éditions et le CRC du journal, annule puis rétablit un dégradé et force un échec sur le deuxième geste d’un lot. Après chargement, il contrôle les changements de cue, la pause, la reprise, l’arrêt et la stabilité de l’historique. Il compare deux trames successives de 512 octets par univers sur les univers 3 et 9, y compris en aveugle. Les fichiers sont temporaires et le témoin du moteur reste sur la boucle locale. Ce contrôle couvre le moteur Lanterne et les traductions. Il ne pilote aucun logiciel tiers ni matériel de scène.
