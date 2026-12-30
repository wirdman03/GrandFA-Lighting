# Comparer les valeurs DMX avant une macro

`ACTIONDIFF` calcule les 512 octets d’un univers à un instant précis sur deux copies indépendantes du journal en mémoire. La première sert de référence. La seconde applique les actions dans leur ordre réel avant de calculer la même trame. L’aperçu ne réserve aucune modification et ne vaut pas confirmation d’exécution.

## Depuis le pupitre

1. Ouvrir **Macros → Atelier et extensions…**. Préparer le brouillon avec ses paramètres ou lire la macro voulue dans la bibliothèque. Choisir **Appliquer le brouillon** ou **Exécuter la macro lue**.
2. Dans le volet d’aperçu, choisir **Comparer le DMX…**. La fenêtre indique la source, la révision et le mode direct ou aveugle. Elle annule une éventuelle vérification précédente.
3. Choisir **Programmeur** ou **Cue**. Dans le second cas, entrer l’adresse sous la forme `séquence:cue`. Choisir l’univers et l’instant en millisecondes puis cliquer sur **Comparer**.
4. Le nombre à gauche de la ligne désigne son premier canal. Ajouter le décalage indiqué en tête de colonne. Le signe + sur fond turquoise indique une hausse. Le signe − sur fond orangé indique une baisse. La première différence est sélectionnée d’office. Lire les valeurs avant et après et l’écart signé en bas de la fenêtre.
5. Cliquer dans la grille ou utiliser les flèches. Début et Fin vont aux canaux 1 et 512. Page précédente et Page suivante parcourent les écarts en boucle. Un tiret dans le relevé indique une valeur absente. En cas de changement de contexte ou de reconnexion, fermer la comparaison puis actualiser l’atelier.
6. Vérifier d’autres instants et univers si nécessaire. Fermer la comparaison, puis utiliser **Vérifier** et la confirmation de l’atelier pour appliquer l’opération. Aucune touche de la grille ne lance la macro.

Un délai de huit secondes met fin à l’attente du pupitre. Toute réponse tardive reste hors du journal d’affichage et ne modifie pas une comparaison plus récente. Une nouvelle demande est nécessaire après une interruption.

## Choisir le point de comparaison

Pour examiner la macro enregistrée 14 sur le programmeur direct de l’univers 1 à la révision 27, utilise une demande de ce type.

```text
ACTIONDIFF 27 11 1 0 PROGRAMMER RUN 14
```

Pour vérifier un brouillon déjà résolu qui met à jour la cue 2:5, compare les deux trames de l’univers 3 à 750 ms du départ simulé.

```text
ACTIONDIFF 27 12 3 750 2:5 BATCH SELECT 8 ; SET DIM 32000 ; UPDATE 2:5
```

Les champs sont la révision obligatoire, le numéro de demande, l’univers, le temps en millisecondes, la cible et l’opération. Utilise des entiers décimaux sans signe ni zéro initial. La révision et la demande tiennent sur 64 bits, avec une demande strictement positive. Univers, séquence, cue et macro vont de 1 à 65 535. Le temps va de 0 à 4 294 967 295 ms. La demande tient dans 4 200 octets sur une ligne, dont 4 096 au plus pour le corps normalisé de 1 à 64 actions.

Seuls `RUN` et `BATCH` sont admis. Les restrictions de `ACTIONCHECK` s’appliquent aussi à la simulation. Les définitions et suppressions de macros, les départs, les commandes de transport, de sortie et de fichier ne sont pas simulés. Pour examiner le contenu d’une définition en cours, transmets ses actions résolues sous forme de `BATCH`.

- **PROGRAMMER** échantillonne le programmeur direct à partir de l’origine temporelle de la copie, sans séquence lancée. En mode aveugle, la saisie aveugle reste hors de cette projection. Les réglages globaux peuvent tout de même modifier le résultat.
- **Séquence:cue** reprend exactement `PREVIEW`. La copie revient au direct, efface son programmeur direct et lance la cue isolément à 0 ms. Le moteur tient compte du suivi des valeurs selon `TRACKING`, des délais, fondus et effets. Il ne simule aucune lecture sortante ni enchaînement `FOLLOW`. Il n’avance ni la frise ni une horloge externe. Une simple saisie sans mise à jour de la cue peut ainsi ne produire aucun écart.

Ces deux projections incluent le patch, les valeurs de repos, le grand master, les inhibiteurs, les corrections et l’arrondi DMX. Elles n’intègrent aucune trame entrante, lecture du plateau ou intervention temporaire non enregistrée. Un écart nul à cet instant ne garantit aucune équivalence à un autre instant, sur un autre univers ou lors d’une conduite réelle. Les changements de libellé, de liaison MIDI ou vidéo et de sélection ne sont pas mesurés par cet indicateur.

## Lire la réponse

```text
OK ACTIONDIFF #11 op=RUN id=14 steps=1 universe=1 ms=0 target=PROGRAMMER blind=0 changed=1 before=<hex> after=<hex> revision=27
```

Chaque champ `<hex>` représente 1 024 caractères hexadécimaux majuscules. Les deux premiers représentent le canal 1 et les deux derniers le canal 512. `changed` compte les octets dont la valeur diffère. Un mouvement 16 bits peut donc modifier un seul canal fin ou deux canaux. `id=0` désigne le brouillon. `blind=1` indique que l’espace de saisie initial était aveugle.

Si une création ou un déplacement rend la cue absente sur un seul côté, la trame correspondante et le compteur valent `-`. Une trame absente ne doit jamais être interprétée comme 512 zéros. Si la cue manque des deux côtés ou si l’univers est absent du patch, le moteur renvoie une erreur. La comparaison suit l’adresse demandée, même quand une opération y remplace l’identité de la cue.

Une réponse est valable pour le moteur, la révision, la demande, la cible et le brouillon consultés. Après une coupure, une modification du spectacle ou une nouvelle saisie, redemande la comparaison. Les réponses ne contiennent ni texte du spectacle ni corps de macro. Pour détailler une action refusée, utilise la vérification habituelle `ACTIONCHECK`.
