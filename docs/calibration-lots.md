# Copier une calibration sur plusieurs appareils

Choisis un ID source, un attribut et de 1 à 32 autres ID. La copie reprend la courbe (`CURVE`), les bornes (`BOUNDS`) ou les deux (`BOTH`). Un réglage par défaut sur la source remet la composante choisie à sa valeur par défaut sur les cibles. Les valeurs de repos, liens entre cellules, groupes et autres attributs restent en place.

**Effet sur le spectacle.** L’aperçu lit les corrections enregistrées dans le journal en mémoire. Il ne déclenche ni rendu de test, ni envoi, ni lecture. La confirmation peut modifier les sorties dès la prochaine trame, même pendant une cue ou en mode aveugle. Par exemple, à pleine intensité, une courbe qui se termine à 32 768 suivie de bornes 0 et 32 768 donne 16 384 sur 65 535, soit 64 sur 255 en DMX 8 bits. Le DIM virtuel module les couleurs additives. Des bornes inversées sur PAN peuvent inverser la course. Vérifie les mouvements et l’intensité avant de confirmer.

## Exemple dans la console

Pour une source 1 et deux cibles 3 puis 2, demande un aperçu.

```text
CALIBPLAN 11 1 DIM BOTH 3 2
OK CALIBPLAN #11 revision=5 source=1 attr=DIM mode=BOTH width=8 min=0 max=32768 curve=0:0,65535:32768 state=READY changed=2 3@CHANGE@0@65535@LINEAR 2@CHANGE@0@65535@LINEAR
```

Chaque ligne de cible est codée dans un mot `ID@état@minimum@maximum@courbe`. Il décrit la situation **avant** copie. La source indique les valeurs proposées pour les composantes choisies. La largeur vaut 8 ou 16 bits, ou `V` pour un DIM virtuel. Les points de courbe et les bornes sont toujours exprimés sur 0 à 65 535.

Pour appliquer exactement cet aperçu à la révision 5, en conservant l’ordre des cibles, utilise une nouvelle requête.

```text
CALIBCOPY 12 5 1 DIM BOTH 3 2
OK CALIBCOPY #12 revision=6 changed=2
```

Les numéros de demande sont des entiers positifs sur 64 bits. Les ID vont de 1 à 65 535. Écris les nombres en décimal sans signe ni zéros initiaux. Une demande tient dans 512 octets ASCII. Une source absente, l’inclusion de la source, une cible répétée ou une syntaxe invalide entraînent une erreur.

## Vérifier le bilan

- `CHANGE` et `SAME` indiquent si les composantes choisies diffèrent. Le compteur `changed` indique le nombre de cibles à modifier, même si le lot est bloqué.
- `MISSING`, `ATTRIBUTE`, `VIRTUAL`, `WIDTH` et `MODE` signalent respectivement un ID absent, un attribut absent, une différence de gradateur virtuel, de largeur ou de mode. Les valeurs indisponibles sont remplacées par trois tirets séparés par `@`.
- Les profils doivent porter exactement le même identifiant de mode, y compris la définition des canaux pour un profil personnalisé. Pour les placements importés, le moteur compare aussi le mode et la source de l’ancre. Il distingue appareil simple, bloc commun, cellule et break indépendant. Il ne déduit aucune équivalence entre deux noms ou configurations. Les appareils physiques restent à contrôler sur place.
- Seul `READY` autorise une copie. `INVALID` bloque tout le lot si une seule cible est incompatible. `SAME` ne nécessite aucune édition. `LIMIT` indique que les commandes dépassent les 4 096 octets du lot existant. Réduis le nombre de cibles et revois chaque lot séparément.

Une nouvelle demande d’aperçu remplace la précédente. Une tentative de copie consomme l’aperçu. Après une édition, un arrêt général ou une reconnexion, reprends la revue. La révision est contrôlée à la confirmation et au moment de publier les tables de correction. Le moteur valide les commandes usuelles `CURVE` et `CALIBRATE` sur une copie privée, puis inscrit une seule entrée `BATCH` pour tout le lot. `UNDO` et `REDO` portent sur l’ensemble. Si le moteur signale « commande appliquée » puis une suspension de la sauvegarde automatique, l’édition est déjà active. Vérifie le spectacle et sauvegarde-le avant de poursuivre.
