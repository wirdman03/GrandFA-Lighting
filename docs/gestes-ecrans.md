# Gérer un geste quand une vue ou un écran disparaît

Le [guide du changement d’écran](ecrans-conduite.md) couvre aussi la réduction de résolution et le changement d’échelle sans débranchement.

## En conduite

- Dans **Exécuteurs**, rejoins le niveau affiché d’un geste continu. Le premier franchissement présente au moteur le niveau exact. La suite du mouvement attend la confirmation de capture. Deux cases de la même séquence se partagent un niveau.
- Si un écran disparaît, relâche les commandes concernées. Vérifie la page, les affectations et les niveaux avant de reprendre. Les rails reviennent en pause et un plan tactile interrompu revient en édition. La réapparition de l’écran ne relance aucun geste.
- Si la vue est réduite, restaure-la. Si elle est agrandie ou en plein écran, quitte ce mode. Si nécessaire, retrouve une vue par **Espaces → Organiser les fenêtres**. **Rassembler sur l’écran principal** reste un choix explicite pour déplacer toutes les vues de l’espace.
- Sur les curseurs de la fenêtre principale, un glissement terminé transmet le nouveau pourcentage. Un clic immobile laisse le niveau 16 bits intact. **DIM** et **Envoyer** appliquent toujours explicitement le pourcentage affiché.

## Ce que le pupitre vérifie

### Capture et départs

Le précédent échantillon mémorisé par le moteur pour une case peut provenir d’un autre geste ou des [rails tactiles](tactile.md). Avant cette correction, avec une cible à 32 768, un premier curseur à 0 puis un autre à 65 535 pouvaient suffire pour amener la séquence à 65 535 sans franchissement sur un seul curseur.

Le curseur classique garde sa propre position de départ. Une première variation doit atteindre ou traverser la cible sur la même course. Le premier `MOVE` indique exactement la valeur 16 bits relevée, avec la page, la cible, le niveau attendu, la révision et le numéro de geste du protocole existant. Chaque piste conserve au plus une demande et la dernière position en attente. Pour la suite du mouvement, le reçu doit correspondre à cette demande, confirmer la prise en moins de 500 ms et laisser une position de moins de 250 ms. Les âges négatifs sont refusés. Après le relâchement, le dernier échantillon du geste peut encore être confirmé dans ces limites. Une interruption l’abandonne.

Le relevé de la page expire à deux secondes. Une réaffectation, le changement de page ou de niveau observé sur une autre surface, une modification de révision ou la perte de liaison exigent une nouvelle prise. Une seconde piste de la même banque ne peut pas reprendre une séquence pendant une course ou une attente de confirmation de la première. Deux vues distinctes restent soumises au contrôle du moteur sur les valeurs attendues. Il n’existe aucun verrou exclusif de conduite entre deux pupitres.

Un maintien FLASH ou SOLO dans les [plans tactiles](layouts.md) exclut un second maintien de la même case dans les [exécuteurs](wing.md), et inversement. Deux cases différentes gardent leurs identifiants respectifs. La remontée d’une lettre ne termine pas un appui souris. Un minuteur vise uniquement l’appui qui l’a créé. Une libération vise le processus d’origine et utilise `UP` avec la page, la case et l’identifiant d’appui. Le plan conserve sa limite de trois secondes, la banque celle de cinq secondes. Les protections existantes de perte de focus et les relâchements généraux restent prioritaires.

Un déplacement ou un changement de dimensions du plan annule son contact, y compris un GO dont le relâchement n’a pas encore eu lieu. Un déplacement de la banque suspend également ses gestes, ses activations de rails en attente et ses départs préparés au bouton. Un ordre déjà reçu par le moteur conserve son effet. L’interruption ne déclenche ni nouvelle cue, ni lecture vidéo, ni correction inverse de niveau.

### Curseurs du pupitre principal

Seul le relâchement de la commande qui a pris le curseur peut valider sa variation. Les flèches, Début et Fin coopèrent avec la souris. Une autre commande ne peut ni terminer le geste ni réarmer une touche interrompue par simple répétition. Changer le numéro de séquence, y compris 1 → 2 → 1, invalide aussi le bouton DIM en attente. Une relecture du niveau, la perte de focus, le masquage ou un changement de géométrie neutralisent le relâchement devenu ambigu.

Un niveau de 32 000 s’affiche par exemple à 49 %. Cliquer sans déplacer le curseur garde 32 000. Valider explicitement 49 % envoie 32 112. Les curseurs principaux commandent les niveaux du spectacle et le grand master. Les faders d’exécuteurs restent transitoires. Aucun format de fichier ou de commande n’a changé.

### Ligne de commande partagée

L’appui sur un groupe, un preset, une séquence, un projecteur ou une cue
tient compte du texte déjà saisi. Si un écran change la ligne pendant le
contact, le pupitre abandonne le geste au relâchement. Le contrôle porte
sur la révision de la ligne, même si elle a retrouvé son texte d’origine.
Il s’applique aussi au balayage de plusieurs projecteurs sur la feuille,
dans les fiches et dans la vue Dimmer.

Par exemple, si tu maintiens un preset après avoir saisi `Store Preset`
et qu’un autre écran vide la ligne, le relâchement ne rappelle pas le
preset. Appuie à nouveau avec la ligne voulue. Les départs, retours, arrêts
et fins de maintien de Flash restent indépendants de la saisie.

## Retrait et retour d’un écran

La surveillance commence à l’affichage du pupitre. Elle réutilise les coordonnées de [l’organisateur](workspaces.md) sur la boucle Tk, toutes les 300 ms environ. C’est une observation périodique. Une boucle occupée peut retarder le constat et un geste déjà transmis reste possible avant celui-ci.

1. Le premier relevé valide établit la référence. L’ajout d’un écran seul ne déplace aucune fenêtre. Un relevé natif impossible, vide ou incohérent ne confirme aucun retrait et interrompt le décompte.
2. Au premier constat d’une zone disparue ou redimensionnée, seules les fenêtres qui viennent de perdre l’accès à leur bord supérieur interrompent leurs gestes. Le pupitre vérifie aussi les télécommandes locales et les curseurs en cours de saisie de la vue de mixage, selon la fenêtre concernée.
3. Un deuxième relevé identique confirme le retrait. Le pupitre revérifie chaque position avant de ramener les fenêtres concernées sur l’écran principal, sans les ouvrir, les activer ni enregistrer un nouvel espace. Une fenêtre déjà replacée par le gestionnaire de fenêtres reste où elle est.
4. Les vues masquées, réduites, agrandies ou en plein écran ne changent pas de mode. Le placement est différé pour la même instance, puis réévalué selon sa position réelle lorsqu’elle revient en mode normal. Une vue fermée puis recréée n’hérite pas d’une correction différée.

Le critère de prise sur le titre est une largeur commune d’au moins 96 points de coordonnées Tk, réduite pour une fenêtre plus petite. Son bord haut peut remonter de 32 points dans la marge supérieure et doit laisser au moins 24 points avant le bas de la zone utile, ou sa propre hauteur si elle est plus petite. Les écrans à gauche ou au-dessus du principal conservent leurs coordonnées négatives. Les dimensions minimales de Tk restent prioritaires sur un écran étroit.

Un rappel volontaire d’espace est refusé pendant une course de fader ou un maintien. Il invalide les boutons préparés et relit les écrans disponibles après les ouvertures et mesures des vues. Les coordonnées d’origine restent sur disque. L’observation passive ne remplace jamais le choix explicite d’un autre espace.

## Vérification reproductible

Dans une extraction propre, avec Python, Tk et le moteur local optimisé, exécuter

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=2
cargo build --offline --locked --release -j2
python3 -B tests/gestes_ecrans.py -v
python3 -B tests/surface_line_contacts.py -v
for suite in desk desk_multi desk_view wing wing_guard_ui layouts_ui touch_contacts touch_ui workspaces views_memory
do
    python3 -B "tests/$suite.py" || exit 1
done
```

Le scénario combine trois écrans fictifs, des fenêtres Tk masquées, une horloge de gestes simulée, deux séquences DIM16 et des reçus volontairement retenus. Les trames vérifiées portent sur les 512 canaux internes. Le test contrôle les identifiants de relâchement, la conservation du fichier enregistré, l’absence de démarrage vidéo parasite et un seul déclenchement simulé après reprise explicite du plan. Il inclut la perte de deux contacts de rails en cours de capture et le retour à une commande classique.

Les essais ne déplacent aucun écran réel et n’utilisent aucun matériel. Sous Aqua, la détection s’appuie sur la liste CoreGraphics. [La lecture native sur Windows et sur X11](ecrans-natifs.md) conserve un repli sur le bureau logique Tk. Si l’inventaire natif est incertain, aucun retrait automatique n’est confirmé. La géométrie ne prouve ni la visibilité effective d’un titre masqué par une autre fenêtre, ni l’identité physique d’un moniteur remplacé au même emplacement. Les retraits physiques, la distribution des événements de focus et des répétitions clavier par chaque système, le tactile réel à plusieurs doigts et les facteurs d’échelle mixtes restent à qualifier sur les postes concernés.
