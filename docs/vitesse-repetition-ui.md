# Suspendre ou accélérer une séquence pendant la répétition

**Pause et vitesse…** agit uniquement dans la [répétition à trois répliques](cluster-ui.md). Les séquences du pupitre, ses sorties vidéo, ses liaisons MIDI et son moniteur DMX restent indépendants. Pour régler une séquence du direct, utiliser la [feuille de séquence](vitesse-ui.md).

## Parcours rapide

1. Ouvrir **Sauvegardes → Répétition à trois nœuds…**. Démarrer les copies, vérifier la majorité et désigner un titulaire dans cette fenêtre.
2. Dans le champ **Séquence**, saisir le numéro à observer. Si nécessaire, saisir la cue et utiliser **GO de répétition**. Ouvrir **Pause et vitesse…**. Aucun départ n’est déclenché à l’ouverture du panneau.
3. Vérifier le nœud titulaire, la génération de son bail, la publication des copies et la cue qu’elles indiquent. **La commande vise la cue en lecture sur la séquence observée.** Le champ **Cue** de la répétition reste la cible d’un futur GO.
4. **Pause** fige le temps local de cette lecture. **Reprendre** le fait avancer à partir du même point. Les boutons **50 %**, **100 %** et **200 %** agissent immédiatement. Pour une autre vitesse, saisir un entier de 1 à 400 puis choisir **Appliquer à la répétition**. La frappe et la touche Entrée n’envoient aucun ordre.
5. Pour observer une autre séquence, modifier **Séquence** dans la fenêtre de répétition, puis choisir **Lire la séquence** dans le panneau. Ce bouton rétablit le pourcentage relevé et abandonne toute saisie locale.

À l’arrêt, aucun réglage n’est préparé pour un futur GO. Changer la vitesse pendant la pause fixe la vitesse de reprise. À 1 %, le temps avance encore. Un nouveau départ réussi sur la même séquence reprend sa vitesse et libère la pause. **STOP séquence** arrête cette séquence et oublie sa vitesse. **STOP toutes** arrête les lectures des copies. Les trois processus continuent jusqu’à **Arrêter les copies**.

## Comprendre les indications

La date est celle de la passerelle de répétition, en millisecondes sur son horloge monotone. La fraction affichée sur le temps local joué est en centièmes de milliseconde. **3/3** indique trois réponses concordantes et **2/3** une majorité avec le titulaire. La valeur porte sur ce relevé précis.

| Ligne | Temps local restant | Estimation |
| --- | --- | --- |
| Transition | Jusqu’à la fin du dernier délai et fondu | Temps à attendre à vitesse constante |
| Enchaînement | Jusqu’au départ automatique, transition comprise | Temps à attendre avant cette même échéance |

Les deux lignes ne s’additionnent pas. Les durées restantes et les estimations sont arrondies à la milliseconde supérieure. Le panneau tient compte de la fraction déjà jouée avant de calculer l’estimation. À 150 %, un reste local exact de 599,50 ms prend environ 400 ms. En pause, l’estimation court à partir de la reprise. Le tiret indique une absence d’échéance ou de relevé.

**Un enchaînement peut indiquer zéro sans que la cue suivante soit déjà partie.** La consultation de l’horloge ne prélève aucune trame. Les copies calculent le temps écoulé à la date du relevé. Les repères du timecode et les départs automatiques sont traités au prélèvement d’une trame. Utiliser **Suivre à 5 Hz** dans la répétition pour les faire avancer et examiner les 512 niveaux. **Suspendre** arrête ces prélèvements. Pour suspendre une seule lecture, utiliser **Pause** dans le panneau.

## Contrôle et interruptions

La fenêtre de répétition renouvelle son bail toutes les 200 ms. Sa durée est de 500 ms. Le panneau sollicite séparément un relevé environ quatre fois par seconde pendant l’observation. Fermer le panneau ou y presser Échap arrête ces consultations. La fenêtre principale de répétition conserve le contrôle et son éventuel suivi de trames. Aucun réglage n’est annulé par la fermeture du panneau.

Un changement de titulaire ou de moteur nécessite une nouvelle désignation manuelle et une nouvelle lecture. Observer un titulaire déjà en place ne donne aucun droit de commande. Le pupitre rejette les réponses de la mauvaise requête, les relevés de plus de 400 ms, une incohérence de date, de publication, d’identité ou de voix. Quand un droit de contrôle est perdu, vérifier les copies, utiliser **Actualiser**, puis les synchroniser si la révision a changé. Désigner à nouveau un titulaire et cliquer sur **Lire la séquence**.

Un geste commencé sur une ancienne lecture ne peut pas viser sa remplaçante. La passerelle vérifie également un identifiant de répétition à usage unique pour chaque ordre. L’accusé seul ne valide pas l’état affiché. Un relevé indépendant doit confirmer la cue, la pause et la vitesse. **Un ordre sans confirmation peut déjà avoir été consigné dans les copies.** Le pupitre ne renvoie jamais l’ordre automatiquement. Contrôler le résultat avant de répéter un geste.

## Vérifier sans équipement

Les essais ci-dessous travaillent dans des dossiers temporaires. Ils utilisent des fenêtres Tk masquées, des réponses simulées et trois répliques locales reliées par des tubes privés au moteur optimisé. Ils vérifient notamment les rejets après perte de majorité, la continuité d’un niveau DIM16 en pause pendant une bascule, la progression des enchaînements au prélèvement et la conservation du journal et de la trame du pupitre.

~~~sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_BUILD_JOBS=2
cargo build --locked --offline --release
python3 -B tests/cluster_rate_ui.py
python3 -B tests/cluster_rate_live.py
python3 -B tests/cluster_ui.py --pipes
~~~

## Retour d’une réplique en cours de lecture

Le ralliement démarre un processus et lui transmet l’historique. Pendant ce travail le moteur peut ne pas répondre au renouvellement périodique. Si la fenêtre détient encore un bail valable, le pupitre place donc une demande de renouvellement devant le ralliement, sauf si une demande est déjà en attente. Il conserve l’échéance en cours jusqu’à réception d’une réponse valable et à temps. En cas de réponse trop tardive, le contrôle est abandonné. Relire l’état avant une nouvelle désignation. Aucun ordre de lecture n’est rejoué.

Le test `tests/cluster_rate_ui.py` simule le ralliement d’une troisième réplique avec une lecture figée à 157 %. Il couvre aussi l’échéance dépassée et l’observation d’un bail détenu ailleurs. Le parcours `tests/cluster_rate_live.py` compare les valeurs sur la sortie privée avant et après ralliement.

## Comprendre une lecture refusée

Une lecture de répétition exige deux copies concordantes, dont le titulaire. Les trois copies partagent le même délai de 40 ms. La lecture doit encore avoir moins de 100 ms au contrôle final et le bail de 500 ms doit toujours être valable. Une perte de majorité ou du titulaire peut donc retirer le bail avant son expiration.

En cas de refus après la demande aux nœuds, le message distingue le retrait du bail, son expiration, une lecture périmée et un accord insuffisant. Le temps du **relevé** inclut le retrait des copies écartées. Une durée de retrait apparaît si elle atteint 1 ms. Le numéro de chaque nœud écarté pendant le vote est suivi du motif observé.

| Motif | Ce que le moteur a constaté |
| --- | --- |
| hors file | La demande n’a pas été acceptée dans la file de cette copie. |
| départ tardif | Le délai commun était écoulé avant le prochain échange. |
| réponse tardive | La comparaison s’est terminée à l’échéance ou après. |
| sans réponse | Aucun résultat de vérification n’est parvenu dans le délai. |
| liaison ou fermé | La communication ou le fil local s’est interrompu. |
| écart | La réponse vérifiée diffère de celle attendue ou son format est invalide. |

Une absence de reçu laisse le résultat de la demande incertain. Relire l’état avant toute nouvelle action. Aucun contenu de la réponse distante ne fait partie du diagnostic. Le test `tests/cluster_rate.py` coupe les trois réponses après la vérification des horloges, puis contrôle le refus, l’historique, le numéro de trame et la perte du droit de renouveler.
