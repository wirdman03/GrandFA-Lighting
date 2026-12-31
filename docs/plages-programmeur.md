# Programmer une plage GDTF

Dans **Projecteurs** ou **Programmeur**, choisir **Plages GDTF…**. Le panneau lit le patch, les associations locales et la sélection du programmeur. La ligne consultée et la sélection active sont indépendantes.

## Associer les plages

1. Choisir **Ouvrir un fichier…**. Vérifier le mode, les ID, les univers et les adresses dans l’[inspecteur](gdtf-plages.md).
2. Pour un patch déjà en place, utiliser **Associer au patch existant**. Lors d’un ajout, cocher la proposition de plages au catalogue. L’outil attend l’accusé de réception de l’ajout complet, y compris la dernière page de la scène. Il ne renvoie jamais la commande de patch.
3. Dans **Proposition**, examiner l’appareil et ses cellules. **Lier…** puis **Confirmer** enregistre toutes les fiches proposées dans le [catalogue du dossier](catalogue-gdtf.md). **Écarter** abandonne la proposition. Ces deux décisions laissent les niveaux inchangés.
4. Si une fiche porte la mention **Écart**, vérifier les adresses. **Retirer…** efface l’association de l’appareil et de toutes ses cellules après confirmation. Le patch reste en place. Les fiches d’une autre séance ne sont jamais remplacées silencieusement.

Un profil simple sans nom de mode dans le patch peut être associé après contrôle de l’ID, des adresses et du plan de canaux. L’identité de deux fichiers différents avec le même patch reste indiscernable dans le moteur. Après un changement de fichier, refaire l’association même si les adresses semblent correctes. Archiver la préférence locale séparément du journal si elle doit suivre le spectacle. Les opérations du catalogue sont indépendantes des annulations du moteur.

## Retrouver un gobo et arrêter sa rotation

1. Dans **Catalogue**, choisis l’appareil associé, puis **Optiques…**. Choisis la roue dans la liste. Chaque case donne le nom indiqué dans le profil et les bornes DMX. Survole la case pour distinguer deux fonctions utilisant le même motif, par exemple un gobo fixe et sa version tremblée.
2. Choisis une case. GrandFA affiche le milieu de cette plage dans le tableau. Vérifie l’appareil, la sélection et la fonction. **Retour** ou Échap ferme les cases sans rien choisir.
3. Pour transmettre ce réglage au programmeur, utilise **Préparer la valeur…**, puis **Confirmer**. Pour arrêter la rotation, ouvre la roue **Rotation gobo 1** ou **Rotation gobo 2** et choisis la plage d’arrêt indiquée par le fabricant. Sa valeur dépend du mode.

Les boutons s’adaptent aux plages disponibles pour les gobos, leurs rotations, le prisme, l’iris, le frost, le focus et le zoom. Un canal continu sans position de roue se règle dans le tableau. Les canaux conditionnels et leurs maîtres restent dans l’éditeur de canaux liés. GrandFA ne déduit aucun arrêt à partir d’un numéro DMX arbitraire.

## Préparer une valeur

- Dans **Catalogue**, saisir l’ID puis **Voir**. Pour remplacer la sélection et sa grille par cet ID, employer **Sélection…** puis **Confirmer**. Pour régler plusieurs appareils, sélectionner les ID dans le programmeur et utiliser **Relire le patch**. Le mode direct ou aveugle, la révision et l’ordre des premiers ID figurent en tête.
- Choisir un attribut. Les adresses physiques apparaissent du poids fort au poids faible. Les boutons de page parcourent les listes par 96 lignes. Choisir une fonction ou une position de roue place la proposition au milieu de son intervalle. **Début**, **Milieu** et **Fin** appellent les valeurs représentatives. Pour trouver une valeur précise, saisir le code puis **Localiser**.
- Pour une [fonction pilotée par un maître](gdtf-conditions.md), saisir aussi le code du maître puis **Localiser**. **Préparer la paire…** devient disponible si ce maître ne pilote qu’un seul autre canal et si les deux codes correspondent à la plage retenue.
- Le trait doré repère le code préparé. Le triangle vert montre le dernier code capturé **après mélange** dans la trame du moteur. Les priorités, les fondus, l’aveugle, le maintien et la calibration peuvent les faire diverger. Le triangle disparaît après 600 ms sans trame. La capture est une observation logicielle locale. Elle ne renseigne ni sur la réception d’un paquet par un appareil ni sur sa position mécanique.
- **Préparer la valeur…** vérifie tous les appareils sélectionnés. Les liaisons, les empreintes du mode et les plages de l’attribut doivent concorder. L’ID consulté doit appartenir à la sélection. L’outil refuse le lot entier en cas de différence. Lire la proposition puis **Confirmer** avant 15 secondes. Une fermeture, un changement de proposition, une autre édition, un rappel de disposition ou une déconnexion invalide la confirmation. Utiliser **Annuler** ou Échap pour renoncer.
- Un code 8 bits de 128 propose le niveau 32 896, soit 128 × 257. Un code 16 bits de 32 895 propose le niveau 32 895. Pour un appareil commençant à 509 avec un canal aux décalages 4 et 2, la capture doit alors donner 128 à l’adresse 512 et 127 à l’adresse 510 en l’absence d’autre traitement.

## Contrat et contrôle local

Le pupitre réserve les identifiants d’échange `SCENEGET` de 2⁶² inclus à 2⁶³ exclu et `GRIDVIEW` de 2³¹ inclus à 2³² exclu à cet outil. Les réponses tardives restent privées après fermeture. Le lecteur rejette deux pages de révisions différentes, puis contrôle la grille à cette même révision. La lecture du catalogue et les écritures de préférence se font hors de la boucle graphique. Une nouvelle écriture est refusée si le fichier a changé depuis sa lecture.

La confirmation d’une modification du spectacle transmet une seule requête `PROGEDIT révision SET attribut niveau` ou `GRIDEDIT révision SELECT ID`. Le moteur garde la décision finale sur la révision. Après refus ou absence de réponse, relire l’état avant tout nouvel essai. Aucun réarmement automatique. Le catalogue admet jusqu’à 4 096 ID. Les autres limites de la [lecture GDTF](gdtf-plages.md) s’appliquent également.

Après compilation du binaire optimisé, ces scripts utilisent des archives synthétiques, des fenêtres masquées et une capture locale.

```sh
python3 -B tests/catalog_import.py -v
python3 -B tests/gdtf_program_ui.py -v
python3 -B tests/gdtf_program_live.py -v
```
