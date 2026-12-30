# Plan de patch

Ouvre **Projecteurs → Plan de patch** ou utilise le bouton **Plan de patch** du pupitre. L’éditeur s’ouvre sur l’univers 1. Tu peux consulter un autre univers tout en gardant la capture DMX du pupitre sur celui que tu surveilles.

## Bibliothèque utilisateur

Appuie sur **Détails** ou **F1** pour consulter l’ordre des canaux avant de choisir un mode. **Library → Fiches… → Importer** accepte les fichiers locaux JSON, QXF et GDTF. Le [guide des projecteurs](bibliotheque-projecteurs.md) précise les limites pour les modes composés et les plans de plusieurs FID.

Dans **Menu → Patch → Insert New Fixtures → Library**, filtre par fabricant,
modèle ou mode. La flèche **Manufacturer** replie la marque entière. La flèche
**Name** replie un seul modèle. Les modèles repliés le restent quand tu rouvres la marque.

- **New…** crée un type. Renseigne fabricant, modèle et mode. Dans **Modifier les canaux…**,
  vérifie chaque position et valide chaque ligne avant de reprendre les canaux.
- **Copy…** ouvre une copie du mode sélectionné. Donne un autre nom au modèle
  ou au mode. **Edit…** change une fiche utilisateur. Pour plusieurs modes, conserve
  exactement le même fabricant et le même modèle, puis change le nom du mode.
- **Enregistrer** rend la fiche disponible dans les autres spectacles de ce compte
  sur ce poste. Pour l’affecter ensuite, sélectionne la ligne, touche **Select**,
  puis vérifie quantité, FID et adresse. La modification d’une fiche ne réécrit
  jamais les projecteurs d’un spectacle existant.
- **Import GDTF… → Enregistrer dans Library…** ouvre une copie du plan DMX du
  mode simple sélectionné. Vérifie fabricant, modèle et affectations. Le bouton
  **Ajouter le patch** est indépendant. Conserve le GDTF original pour les
  plages, roues, médias, géométries et modes composés. Les plans conditionnels ou
  incomplets ne peuvent pas être copiés comme un mode simple.

Le fichier local `user-fixtures.json` est enregistré avec les préférences du pupitre.
Sur macOS, il se trouve dans `~/Library/Application Support/Lanterne/`. Sous Windows,
le dossier est `%LOCALAPPDATA%\Lanterne`. Sous Linux, il s’agit de
`$XDG_CONFIG_HOME/lanterne` ou de `~/.config/lanterne`. Après une interruption,
**Relire** permet de vérifier la bibliothèque. Si une version de secours reconnue
est disponible, l’éditeur propose **Reprendre la copie** avec confirmation.
Un format inconnu reste intact. Un profil personnel doit être vérifié sur le projecteur.

## Changer le mode ou supprimer une fixture

**Patch → Fixture Types** affiche les types du spectacle et leurs FID. Pour un
changement individuel, touche la cellule **Mode** de la fixture, choisis une autre
variante puis vérifie le FID. Dans **Edit Patch**, la cellule **Mode DMX** et le bouton
**Changer le mode…** ouvrent la comparaison. **Library…** permet de choisir un autre
modèle, y compris un mode utilisateur. Le dialogue compare les affectations
adresse par adresse. Le nom, le FID et l’adresse de départ sont conservés.
Un gradateur virtuel agit sur les émetteurs. En l’absence d’un niveau explicite,
il est ouvert par défaut. Vérifie les niveaux avant de réarmer.

**Delete** en bas de **Patch**, ou **Delete · Supprimer…** dans **Edit Patch**,
ouvre un aperçu pour une seule fixture. **Confirmer la suppression** retire son
FID, ses adresses, sa position et ses réglages fixes de programmeur du spectacle.
Les fiches restent dans la bibliothèque. **Oops** permet d’annuler cette édition.
Un groupe, une cue, un effet ou une autre référence encore liée peut empêcher
le retrait. Le message permet d’identifier le lien. **Déplacer** conserve le FID
et change ses adresses. Le maintien d’un FID sans adresse DMX reste à réaliser.
Dans la sous-page **Fixture Types**, **Delete** vise seulement un brouillon local.

La modification individuelle et la suppression demandent des sorties désarmées,
une lecture à l’arrêt et un aperçu à jour. Une commande refusée n’est jamais relancée
automatiquement. Pour une scène structurée, garde les blocs liés et utilise le parcours
d’import adapté. Fais une copie du spectacle avant de changer de version. Les versions
antérieures peuvent ignorer les nouvelles opérations du journal et refuser de le charger.

## Retrouver un projecteur

Le **FID** est l’identifiant du projecteur dans Lanterne. Le tableau central montre l’univers consulté. **Patch** indique l’univers et la plage occupée. Par exemple, `4.012–028` couvre les adresses 12 à 28 de l’univers 4. **Can.** donne la largeur de cette empreinte, positions réservées comprises.

- **FID → Localiser** recherche un numéro exact dans tout le spectacle. Entrée dans ce champ fait la même chose. Pour un autre univers, Lanterne charge la grille correspondante et propose cet univers comme destination. Vérifie la cible avant tout déplacement. La recherche reste locale au plan de patch.
- **Filtre** réduit le tableau de l’univers courant. Un nombre recherche une partie du FID. Un mode ou un attribut tel que `WASH` ou `PAN` limite la liste. Une adresse comme `4.013` trouve l’appareil qui occupe la case, y compris un octet fin ou un emplacement réservé. Combine les critères avec des espaces. La limite est de 128 caractères.
- **Vue divisée** ouvre ou masque la liste de gauche. **Univers DMX** change d’univers. **Types DMX** regroupe les lignes de cet univers par mode. Les modes personnalisés partagent la catégorie **Sur mesure**. **×** efface les deux filtres.
- Clique sur un en-tête pour trier les lignes, puis de nouveau pour inverser l’ordre. Les opérations sur plusieurs appareils gardent l’ordre des adresses. Un filtre retire les lignes masquées de la sélection. La grille conserve toutes les empreintes et vérifie les conflits même sur les lignes invisibles.
- **Colonnes** alterne les vues compacte et complète. La vue complète précise la résolution du gradateur ou son caractère virtuel, le nombre d’attributs à 16 bits, les canaux réservés et les attributs principaux. Le nombre après **+** compte les attributs supplémentaires. Si nécessaire, la carte se replie pour laisser la place au tableau. **Carte DMX** permet de la rouvrir.

## Raccourcis

| Geste | Résultat |
| --- | --- |
| Ctrl + F ou ⌘ + F | Saisir un filtre. Entrée dans ce champ sélectionne la première ligne visible. |
| Ctrl + G ou ⌘ + G | Saisir le FID exact. |
| Ctrl + A ou ⌘ + A dans le tableau | Sélectionner toutes les lignes visibles. |
| Entrée ou F2 sur une ligne, double-clic sur son adresse | Reprendre sa destination dans les champs de déplacement. Aucune écriture. |
| Double-clic ailleurs dans la ligne | Ouvrir le détail des canaux. |
| F5 | Actualiser le patch. |
| Échap | Annuler d’abord l’aperçu, puis la recherche ou les filtres selon le contexte. |

## Lire la grille

La grille présente les 512 adresses de l’univers, par rangées de 32. Le jaune repère la sélection. Le bandeau supérieur résume l’occupation lorsque la largeur le permet. Chaque trait clair en haut d’une case marque le début d’un appareil. Le bleu indique une empreinte occupée. Une case barrée en ambre appartient à une empreinte même quand le mode ne lui affecte aucun attribut. Survole une adresse pour lire son ID, son mode et son attribut, y compris l’octet fin.

La liste **Univers** propose les univers occupés. Pour en consulter un vide, saisis un numéro de 1 à 32 768 puis appuie sur **Afficher** ou sur Entrée. Les flèches passent à l’univers voisin. **Actualiser** relit le patch affiché.

- Un clic sur une case libre fixe l’univers cible et l’adresse de départ.
- Un clic sur une empreinte sélectionne son projecteur dans le tableau **Patch actuel**. Maj + clic sur la grille ajoute ou retire un ID. Si l’appareil est masqué, ce clic lève les filtres pour le montrer.
- **Attributs** détaille le mode de la ligne choisie du patch actuel ou de l’aperçu. Lis chaque décalage, son adresse, l’attribut et le rôle de l’octet. Les lignes réservées et les paires fort et fin espacées ou inversées restent visibles. **Carte DMX** revient à la grille.
- **Copier pour ajout** copie le mode du projecteur sélectionné pour les prochains ajouts.
- **Sélectionner au pupitre** envoie immédiatement `SELECT` au programmeur actif dans l’ordre des adresses. Le champ des ID est mis à jour après acquittement si tu n’as pas changé sa saisie entre-temps. La sélection dans la grille reste locale jusqu’à ce geste.

## Ajouter un appareil ou un lot

1. Renseigne le premier ID, la quantité et le mode. Laisse **Pas** vide pour enchaîner les empreintes ou indique la distance entre deux débuts d’appareil. Le pas doit couvrir au moins l’empreinte.
2. Choisis l’univers cible et l’adresse. **Prochaine libre** cherche une place pour un appareil du mode choisi dans l’univers affiché. La recherche revient à 1 si nécessaire.
3. Choisis **Ajouter**. Le tableau **Aperçu** présente chaque ID avec son univers, son intervalle d’adresses et son mode. Sur l’univers affiché, le vert montre les adresses proposées et le rouge signale les chevauchements.
4. Attends le résultat de la vérification. **Confirmer le patch** applique une seule édition. **Annuler l’aperçu** conserve le spectacle. Modifier un champ ou la sélection annule aussi l’aperçu. Pendant cette vérification, les boutons de copie du mode et d’envoi de la sélection restent désactivés.

Le premier appareil doit tenir à l’adresse indiquée. Si un appareil suivant ne tient plus, le lot continue à l’adresse 1 de l’univers suivant. Aucun appareil n’est découpé. Avec 4 WASH de 11 canaux, un départ à 1.500 et un pas de 12, les adresses de départ sont 1.500, 2.001, 2.013 et 2.025.

La quantité est limitée à 1 024, les ID à 65 535 et la ligne d’édition à 60 000 octets. Un lot trop long est refusé dans son ensemble. La vue du journal peut abréger la ligne affichée. L’envoi au moteur et le fichier du spectacle conservent le lot intégral.

## Déplacer ou permuter

Pour déplacer plusieurs univers en une seule édition, ouvre **Lots…** et suis le [guide des déplacements groupés](patch-lots.md). Les positions réservées, les univers affectés aux entrées et les matrices de projecteurs sont vérifiés avant publication.

Dans **Patch actuel**, sélectionne un ou plusieurs appareils, puis fixe la destination. **Déplacer** place le premier à l’adresse indiquée et conserve les écarts entre appareils. Le groupe doit tenir dans l’univers cible. **Permuter deux** échange les débuts des deux appareils sélectionnés sur l’univers affiché. Les tailles des empreintes peuvent différer si le résultat reste sans chevauchement.

Ces boutons préparent d’abord un aperçu. Le déplacement conserve les ID, les modes et les références du spectacle. Il change les canaux de sortie dès la confirmation. Le bouton **Annuler** du pupitre retire une édition complète, y compris un lot ou une permutation.

## Construire un mode

Choisis un des dix modes intégrés comme point de départ puis ouvre **Personnaliser**. Chaque ligne associe un attribut à une position dans l’empreinte, à partir de 1. Renseigne **Fort** pour le premier octet et **Fin** pour un attribut sur 16 bits. Les positions peuvent être éloignées ou inversées.

Valide chaque ligne avec **Ajouter / remplacer**. Pour reprendre une ligne, sélectionne-la dans le tableau. **Retirer la ligne** agit sur cette copie locale. **Utiliser pour les ajouts** ramène le mode sur mesure dans l’éditeur. Les appareils déjà patchés conservent leur personnalité. Un mode ajouté peut ensuite être repris depuis le patch enregistré.

Par exemple, `DIM=1,PAN=5+3,W=7` réserve sept canaux. Les positions 2, 4 et 6 restent à zéro. Voir les [personnalités et le gradateur virtuel](personnalites.md).

## Contrôles et limites

Le dessin et la navigation reprennent des repères du manuel grandMA3 2.5 pour le [menu Patch et les colonnes](https://help.malighting.com/grandMA3/2.5/HTML/patch.html) et la [notation des adresses](https://help.malighting.com/grandMA3/2.5/HTML/keyword_patch.html). Les commandes restent propres à Lanterne. Cette fenêtre propose une vue par univers et par mode. Elle ne gère pas les CID, les multipatchs, la suppression de projecteurs ni une vue 3D intégrée.

Pour localiser un FID hors du tableau, Lanterne lit au plus une page `SCENEGET` depuis l’identifiant précédent. La grille n’effectue la sélection qu’après avoir retrouvé le même FID, le même univers, la même adresse et le même mode dans `PATCHVIEW`. Ce contrôle de correspondance ne verrouille aucune révision. Une autre recherche ou le remplacement du moteur invalide la réponse attendue.

Le [panneau du pupitre](patch-mapper-pupitre.md) peut montrer les adresses en même temps que les vues de lecture.

Pour rapprocher la grille de la scène, envoyer `PATCHVIEW 1 815 REV`. Si l’univers est vide à la révision 9, le moteur répond `OK PATCHVIEW 1 #815 revision=9`. Les entrées `FID@adresse@mode`, triées par identifiant, précèdent la révision. Le ticket de cette variante est un entier décimal non signé strictement positif sur 64 bits. La lecture ne change ni le spectacle ni la révision. N’associer la réponse à un `SCENEGET` que si les deux révisions concordent. La forme sans `REV` reste disponible pour les anciens lecteurs.

Les consultations `PATCHVIEW` et `PATCHCHECK` portent un numéro de requête. Un retour ancien ou destiné à un autre univers ne valide aucun nouvel aperçu. Le moteur vérifie la proposition sur une copie du spectacle, y compris les ID hors écran et les univers réservés à la vidéo. Il revalide au moment d’appliquer `PATCH`, `PATCHSET`, `REPATCH` ou `MOVESET`. Un refus laisse le patch inchangé. Une modification ou une reprise du spectacle provoque une nouvelle lecture de la grille.

Le moteur accepte aussi une édition conditionnelle de plusieurs adresses. On relève la même révision en fin de chaque page de `SCENEGET` et `ROUTES`, puis on envoie `PATCHEDIT révision numéro MOVESET id:univers:adresse …`. La réponse `OK MOVESET count=N revision=R #numéro` identifie le lot publié. Un spectacle modifié entre-temps, même sans chevauchement, donne `ERR PATCHEDIT #numéro` et un motif. Reprendre alors les lectures. Le numéro décimal sert à reconnaître la réponse. Seul le `MOVESET` est enregistré. L’avertissement « commande appliquée » en cas d’échec de la sauvegarde automatique impose de vérifier le spectacle en cours avant toute autre édition.

Après cinq secondes sans réponse, l’éditeur signale l’incertitude. Utilise **Actualiser** pour connaître le résultat avant toute nouvelle tentative. Aucune édition n’est renvoyée automatiquement.

Depuis la racine du projet, après compilation optimisée, lancer les essais dans le répertoire temporaire du laboratoire.

```sh
export TMPDIR="$PWD/.tmp"
python3 -B tests/patch_navigation.py
python3 -B tests/patch_edit_protocol.py
python3 -B tests/patchbay.py
python3 -B tests/patchbay.py --pipes
```

Le premier essai couvre le tri, les filtres, les raccourcis de navigation, les canaux et la recherche de FID. Le suivant vérifie le déplacement conditionnel, la lecture en cours et l’historique. Le premier parcours de la vue utilise la session Unix locale sur POSIX. Le second passe par les flux standard. Les deux contrôlent le pupitre Tk masqué, les réponses périmées, les conflits, les modes personnalisés, la sélection, les déplacements et l’enregistrement puis la relecture de 1 024 appareils répartis sur 16 univers. La grille représente le patch du moteur. Les essais ne vérifient ni le câblage ni les appareils physiques.
