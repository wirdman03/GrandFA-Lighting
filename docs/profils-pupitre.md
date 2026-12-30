# Profils opérateur du pupitre

Dans **F2 → Settings → User Configuration**, choisir l’une des 16 cases. Le point vert indique le profil par défaut. **Le défaut présélectionne une case à l’ouverture. Seul un rappel confirmé change le pupitre.**

Un profil réunit les raccourcis personnalisés, le thème, l’éclairage de l’interface, les unités, la visibilité des encodeurs et de la colonne latérale, ainsi que les quatre affectations de F7. Il ne contient ni niveaux de sortie, ni macro, ni ligne de commande. Les [vues du pupitre](vues-console.md) restent indépendantes.

## Préparer et retrouver ses réglages

1. Régler le pupitre, y compris les commandes de F7. Dans les profils, toucher une case libre puis **Créer**. Saisir un nom unique de 1 à 36 caractères sur le clavier physique ou sur celui de l’écran.
2. Vérifier le brouillon. Toucher les cases **Thème**, **Éclairage**, **Unité**, **Encodeurs** ou **Colonne latérale** pour faire défiler leurs valeurs. **Copier F7 actuel** reprend uniquement les quatre affectations en cours.
3. Choisir **Enregistrer**, vérifier le numéro et le nom, puis confirmer. Le profil est disponible sur ce poste. Le pupitre garde ses réglages actuels.
4. Choisir **Rappeler** et confirmer pour appliquer le profil. **ShCuts reste désactivé après le rappel.** Vérifier les affectations puis utiliser F10 pour réactiver les raccourcis si nécessaire.

Sur une case occupée, **Modifier** repart du profil mémorisé. **Mémoriser** repart des réglages actuels du pupitre et conserve le nom de la case. **Renommer**, **Par défaut**, **Sans défaut** et **Supprimer** demandent aussi confirmation. Supprimer le profil par défaut retire sa présélection. Une suppression laisse les réglages en cours intacts.

Au clavier, se déplacer avec les flèches et Tab. Entrée valide le bouton encadré. La vérification commence sur **Annuler**. Passer sur la confirmation avec la flèche droite puis appuyer sur Entrée. Échap remonte d’un niveau. La croix ferme le dialogue et abandonne le brouillon. Une perte de focus interrompt la confirmation ou la capture d’une touche.

## Personnaliser ShCuts

Dans **Modifier → ShCuts**, parcourir les trois pages de fonctions. Toucher une fonction puis une lettre ou appuyer sur le raccourci voulu. La légende mauve indique l’affectation dans le brouillon. Un conflit indique la fonction qui détient déjà la touche.

- **Sans touche** libère un raccourci. Pour déplacer une lettre, la libérer d’abord sur son ancienne fonction.
- Dans le choix d’une touche, **Standard** rétablit le raccourci de cette seule fonction. Dans la liste des fonctions, **Standard** remet tous les raccourcis du brouillon à leur valeur initiale.
- **Terminer** revient au brouillon. Enregistrer puis rappeler le profil pour utiliser les nouvelles touches.

Exemple pour passer **Fixture** de F à J. Choisir **Fixture**, toucher **J**, puis **Terminer**. Enregistrer, rappeler le profil et fermer. Après activation de ShCuts, J insère Fixture dans la ligne du pupitre. La validation de cette ligne reste une action distincte.

Les 27 fonctions proposées concernent la sélection, la saisie et l’ouverture d’outils déjà présents. Les nouveaux raccourcis acceptent les lettres A à Z, Ctrl avec B, E, K ou R et Alt avec J, K ou R, sous réserve de disponibilité. Les touches déjà utilisées restent réservées jusqu’à leur libération. Le clavier et le système peuvent intercepter certaines combinaisons. Les affectations standard plus étendues restent accessibles avec **Standard**.

Les [commandes fixes du pupitre](surface.md), dont F1 à F12, Pause, Entrée, Échap, Ctrl+L, les raccourcis d’arrêt et les touches de macros, gardent leur rôle. Les commandes du système ne sont pas proposées. La personnalisation par profil et les légendes suivent les principes des [raccourcis clavier du manuel grandMA3 2.5](https://help.malighting.com/grandMA3/2.5/HTML/do_shortcuts_keyboard.html). Lanterne conserve les profils sur le poste et refuse les doublons.

## Vérifier F7 et reprendre après une erreur

Une affectation F7 désigne un numéro de master de lecture ou de groupe. Le même numéro peut désigner d’autres appareils dans un autre spectacle. **Groupe absent ou vide** signale qu’aucun membre n’est indiqué pour ce groupe dans la page visible. **À vérifier hors page** signale une information indisponible, y compris hors connexion. Vérifier le FID dans F7. Le rappel ne crée aucun groupe et n’agit sur aucun niveau. Attendre la fin d’un contact ou d’un réglage F7 en cours avant de rappeler.

Le fichier local `surface-operators.json` se trouve à côté de `surface-views-panes.json`, hors du journal du spectacle. L’ouverture seule ne crée rien. L’enregistrement vérifie les données, prend le verrou du fichier, synchronise un fichier temporaire puis remplace et relit le fichier final. Si les profils ont changé ailleurs, **Relire** avant de refaire une modification. Si le résultat d’une écriture reste inconnu, vérifier la version effectivement relue. Aucune écriture n’est rejouée automatiquement.

Les tests des profils utilisent des préférences fictives et un canevas Tk masqué. Ils vérifient entre autres les collisions de touches, les conflits entre deux lecteurs, la reprise après interruption et l’absence de commande moteur.
