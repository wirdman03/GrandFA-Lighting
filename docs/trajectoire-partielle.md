# Changer un seul axe d’une trajectoire

Dans **Trajectoires Pan / Tilt**, la **Sonde** suit le brouillon. Les deux lignes **Motifs lus** décrivent séparément les affectations relues sur la sélection du programmeur. Par exemple, « 15° +180° SYNC2 0 % » signifie départ programmé à 15°, écart de 180° par rang et groupe 2 actuellement gelé. La lecture ne donne pas la phase instantanée, ni la position à laquelle le groupe s’est figé. Le temps et la position de la sonde restent théoriques.

- **Réglage identique** compare les pas et les paramètres de cet axe au brouillon. Deux appareils sous FREE peuvent avoir des origines temporelles distinctes. Leurs valeurs instantanées peuvent donc différer, même à phase programmée identique.
- **Affectation mixte** indique une répartition incompatible avec la sélection ou ses rangs, des paramètres différents entre appareils ou une paire FREE dissociée en direct. Choisir un seul appareil et relire peut aider à comparer les horloges. Un appareil ramené au premier rang peut aussi perdre la compatibilité avec son rang d’origine.
- **Sans lien ici** signifie que le motif demandé ne pilote pas cet axe sur la sélection dans sa couche. Une cue peut toujours l’utiliser. **Non lu** signale une ancienne réponse sans information d’affectation.
- **Reprendre la paire** refuse des réglages incompatibles et laisse le brouillon intact. En l’absence d’affectations sur les deux axes, seuls les pas compatibles sont repris. Voir la [relecture des trajectoires](relecture-trajectoires.md).

## Choisir la portée de l’édition

Pour affecter **PAN seul**, ouvrir **Édition de cycle**. Vérifier le motif, la couche, la sélection, l’horloge et les angles. Le chargement du motif dans cet éditeur lit ses pas. Les champs de phase, d’écart et d’horloge sont des saisies locales. La confirmation précise quel axe sera affecté. Garder les pas d’origine si le but est de modifier seulement l’affectation. Changer les pas d’un motif partagé peut modifier toutes ses utilisations, y compris sur un autre axe ou dans une cue.

Pour réaffecter **les deux axes**, utiliser **Trajectoires**. Même si une seule amplitude change, la confirmation porte sur les deux motifs et les deux affectations. Un changement de sélection après la revue oblige à la reprendre. Aucun de ces éditeurs ne lance de GO.

En direct, modifier une seule affectation d’une paire FREE rompt sa coordination. Annuler cette édition rétablit les réglages de la paire. Si les deux origines ne coïncident plus, le moteur recale les deux axes de cet appareil au même instant. Le TILT peut donc changer au moment de l’annulation, même si seule l’affectation PAN avait été modifiée. Cette reprise ne rembobine pas l’horloge. Pour SYNC, l’axe rejoint le temps du groupe. L’aveugle ne fournit pas d’origine libre du programmeur direct.

## Contrôle sur données synthétiques

La sélection 2, 3, 1 reçoit un départ de 15° et un écart de 180°. Les phases résolues par ID sont 15°, 15° et 195°. La permutation 1, 3, 2 les respecte. La permutation 3, 1, 2 les change et la consultation renvoie une affectation mixte aux deux axes, sans modifier le rendu.

Le test utilise deux rampes linéaires de 180 ms par tour. Les niveaux PAN vont de 1 000 à 11 800, ceux de TILT de 2 000 à 9 200. À 85 ms, seul le PAN du 2 passe au groupe SYNC2, gelé à l’origine. À 211 ms, la réplique retrouve la version précédente par échange du journal. Ces valeurs concernent la couche absolue du 2.

| Instant | État | PAN | TILT |
| --- | --- | ---: | ---: |
| 85 ms | Avant modification | 7 000 | 6 000 |
| 85 ms | PAN sur SYNC2 | 1 900 | 6 000 |
| 211 ms | Avant retour | 1 900 | 7 360 |
| 211 ms | Retour à la paire FREE | 1 900 | 2 600 |
| 211 ms | Autre essai, retour au groupe SYNC1 à 100 % | 9 040 | 7 360 |

Les essais du moteur vérifient aussi la couche relative, les ID hors sélection, les 512 octets du premier univers, les révisions périmées, UNDO, REDO, le journal relu dans un processus neuf et la restitution de cue après effacement du programmeur. Les essais à temps imposé passent par une réplique privée sur tubes. Le pupitre Tk masqué vérifie la lecture, le refus de reprise, l’annulation du dialogue et l’envoi unique d’un seul axe après confirmation. Aucun matériel ni protocole de scène n’est requis.

```sh
python3 -B tests/motion_partial.py -v
python3 -B tests/motion_partial_ui.py -v
```
