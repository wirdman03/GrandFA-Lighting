# At Filter · Transfert ponctuel du programmeur

Choisis les **destinations**, ouvre **At Filter** avec **F1**, puis saisis le numéro du projecteur **source**. **Entrée** lit ses valeurs. Les cases jaunes passent le filtre. Coupe un groupe, une fonction ou un attribut en touchant sa case. **Ctrl + Entrée** ou **Appliquer** écrit le résultat en une seule opération. **Échap** ferme sans appliquer. Une seule annulation restitue les valeurs, leur activité et la sélection antérieures.

### Saisie

| Expression | Effet dans Lanterne |
| --- | --- |
| `Menu "AtOverlay"` ou `At Filter` | Ouvrir le masque, même sans sélection. |
| `At Filter Attribute R + G + B` | Ouvrir le filtre limité au rouge, au vert et au bleu. |
| `At Fixture 12` ou `A F 12` | Prévisualiser une copie depuis le 12 vers toute la sélection. Son ordre, sa grille et sa distribution sont conservés. |
| `Fixture 2 At Fixture 1` ou `2 A Fi 1` | Copier depuis le 1 vers le 2. La confirmation sélectionne le 2 dans le même lot. |
| `At Fixture 12 If Attribute "Pan" + Tilt` | Limiter l’aperçu aux deux axes. Le complément accepte les noms d’attributs du patch, ainsi que `Dimmer` pour `DIM`. |

**Préparer** ou **P** garde le masque pour le prochain transfert `At Fixture`. Tu peux ainsi choisir tes attributs avant de sélectionner les cibles. Un complément `If Attribute` restreint encore ce masque. Le masque préparé est local au pupitre et se consomme à l’envoi, y compris si le moteur refuse ensuite la révision. Échap abandonne les changements en cours et conserve le dernier masque préparé. Pour revenir au départ, active **Tout**, désactive **Actifs seuls** et touche **Préparer**. La réinitialisation du pupitre efface le masque.

### Clavier et repères

- **T** active tout, **N** ne garde rien, **I** inverse le masque. **Tab**, **Maj + Tab** et les flèches déplacent le cadre blanc. **Espace** inverse la case courante.
- **A** restreint la copie aux valeurs actives. Les niveaux inactifs apparaissent entre parenthèses. Leur copie les active sur les destinations. Un zéro est une vraie valeur.
- **C** conserve parmi les cases cochées les seuls niveaux fixes ou issus de presets que toutes les cibles acceptent. En rouge, le premier attribut bloquant indique le numéro du premier projecteur incompatible ou le type d’animation. Rien n’est copié tant qu’un blocage demeure.
- **Retour arrière** retire un chiffre. **Suppr** ou la touche **C** du pavé numérique à l’écran efface la source. Changer le numéro invalide son aperçu. **Entrée** relit sans jamais déclencher la copie.

### Ce qui est copié

Le programmeur ouvert, direct ou aveugle, fournit des **absolus 16 bits**. Un preset marqué `P·` donne sa valeur résolue avec sa correction, sans créer de lien. Les valeurs retenues remplacent les absolus correspondants des cibles, y compris leurs anciens liens ou animations. Les attributs sans valeur absolue sur la source restent intacts sur les cibles. Les corrections directes, valeurs relatives et lectures ne sont pas copiées. Le nombre de relatifs exclus est affiché. Les masters, l’étalonnage et le dimmer virtuel agissent ensuite au rendu.

Une source absente, la source incluse dans ses propres cibles, une sélection vide sans cible explicite, un masque sans valeur, le mode relatif et les animations `PHASER` ou `CYCLE` retenues bloquent le transfert. Un seul projecteur peut être source. Pour plusieurs destinations, construis la sélection avant `At Fixture`. Les listes explicites de cibles dans la même saisie, les options de fusion, les cues sources, le clonage de spectacle et l’enregistrement dans un pool de filtres restent hors de cette fonction. Le masque ponctuel concerne les transferts depuis un projecteur. Il n’affecte pas les autres gestes comme `At 50`, `At Preset`, `Store` ou `Update`.

### Contrat local

`ATVIEW <repère> <révision> <source> [<destination>]` effectue une lecture sans modification. Les nombres sont décimaux canoniques. Le repère commence à 1 sur 64 bits, la révision à 0 et les identifiants vont de 1 à 65535. Une révision périmée ou épuisée est refusée. Une requête concerne jusqu’à 4096 cibles et 52 attributs. Chaque attribut est confronté aux modes des destinations. La première incompatibilité suffit.

```text
ATVIEW 7 123 1
OK ATVIEW #7 revision=123 source=1 target=0 selected=2 first=2 blind=0 relative=1 count=2 DIM@0@1@V@0 PAN@3@2@P5@12345
```

`target=0` désigne la sélection courante. Les entrées triées portent le nom, le premier ID incompatible ou 0, l’activité (1 active, 2 inactive), la nature (`V`, `P` suivi du numéro, `PHASER`, `CYCLE`) et le niveau ou `-` pour une animation. Un refus porte `ERR ATVIEW #<repère>`, ou `#0` si le repère est invalide.

La lecture expire après deux secondes sans réponse. Le pupitre contrôle le processus, le contexte, la sélection, l’espace de programmation et la révision avant de confirmer. Si la cible change, ferme puis rouvre le filtre. Le moteur contrôle encore la révision de l’aperçu à l’entrée de `SURFEDIT`. Un seul `BATCH` de `SET`, précédé de `SELECT` pour une cible explicite, entre dans le journal. Le mécanisme de reprise des lots reste inchangé.

### Référence et vérification

Le manuel 2.5 décrit F1 et l’appui maintenu sur At. [Raccourcis](https://help.malighting.com/grandMA3/2.5/HTML/do_shortcuts_framework.html), [touche At](https://help.malighting.com/grandMA3/2.5/HTML/key_at.html). Le sens destination puis source et la portée du programmeur suivent les exemples documentés. [At](https://help.malighting.com/grandMA3/2.5/HTML/keyword_at.html), [transfert entre projecteurs](https://help.malighting.com/grandMA3/2.5/HTML/operate_clone_overlay.html). Le masque jaune, les familles d’attributs et la sélection globale suivent la description de la fenêtre. [At Filter](https://help.malighting.com/grandMA3/2.5/HTML/worldfilter_at_filter.html), [filtres](https://help.malighting.com/grandMA3/2.5/HTML/worldfilter.html). Les limites, l’aperçu obligatoire, les commandes de préparation et la copie fixe sont des choix propres à Lanterne.

Tests avec des spectacles synthétiques, un moteur relié par tubes, deux univers simulés et Tk masqué. Ils ne nécessitent aucun projecteur.

```sh
cargo build --release --locked --offline -j2
cargo test --locked --offline -j2 --lib engine::at_filter::tests
python3 -I -S -B -X utf8 tests/surface_filter.py --engine target/release/lanterne
```
