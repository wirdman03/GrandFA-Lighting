# Variantes de macros

Une variante mémorise les valeurs des paramètres d’un modèle de l’[atelier de macros](extensions.md). On peut ainsi comparer plusieurs préparations sans créer de macro dans le spectacle. **Rappeler au brouillon** change uniquement les valeurs locales. Le rappel n’exécute aucune ligne et ne modifie ni la sélection du pupitre, ni les sorties, ni le mode direct ou aveugle.

Pour répartir des valeurs de plusieurs variantes sur une liste d’ID, ouvrir [Série](series-macros.md). L’atelier permet d’enregistrer le résultat en une seule macro.

## Préparer deux variantes

1. Dans **Macros → Atelier et extensions…**, utiliser **Importer JSON…** avec un modèle à paramètres. On peut aussi préparer un modèle dans le brouillon. Chaque paramètre doit apparaître dans au moins une ligne.
2. Dans **Paramètres**, choisir les valeurs de départ. Ouvrir **Variantes…** à côté du nom du modèle. Saisir un nom comme **Entrée** puis choisir **Ajouter les valeurs du brouillon**.
3. Fermer le panneau. Régler les valeurs suivantes dans l’atelier, rouvrir **Variantes…** et ajouter **Final**. La collection reste en mémoire tant que l’atelier est ouvert.
4. Choisir **Entrée** dans la liste. **Lignes résolues** affiche chaque ligne qui changerait, son numéro, sa portée et ses deux versions. Cocher **Afficher aussi les lignes inchangées** pour relire le lot entier. L’onglet **Paramètres** détaille les valeurs et les clés.
5. Pour retrouver ces réglages, choisir **Rappeler au brouillon…** et confirmer. Le panneau se ferme sur les paramètres du brouillon. Les valeurs précédentes sont remplacées. Pour les garder, les mémoriser d’abord comme variante.

Avec le [modèle d’exemple](extensions.md#exemple-de-modèle), on peut conserver le même ID et changer uniquement le niveau. L’aperçu compare alors la deuxième ligne.

| Ligne | Brouillon actuel | Après rappel |
| --- | --- | --- |
| 1, inchangée | `SELECT 1` | `SELECT 1` |
| 2, programmeur | `SET DIM 40000` | `SET DIM 12345` |

Un seul paramètre employé sur trois lignes peut modifier ces trois lignes. Chaque occurrence est comparée après substitution. Un nom de variante n’intervient jamais dans le texte d’une commande.

**Remplacer…** fait l’opération inverse du rappel. Il copie les valeurs du brouillon vers la variante sélectionnée en conservant son nom. **Retirer…** enlève la variante choisie. **Vider…** libère toute la collection pour travailler avec un autre modèle. Ces trois opérations demandent confirmation et ne touchent à aucun fichier déjà exporté.

## Garder les variantes pour une autre séance

Dans **Variantes…**, exporter deux fichiers JSON locaux sous des noms distincts, par exemple `face-modele.json` et `face-variantes.json`.

| Bouton | Ce qu’il conserve |
| --- | --- |
| **Exporter le modèle lié…** | La définition qui a servi à créer la collection, avec ses valeurs proposées d’origine. Le fichier conserve le format habituel `lanterne.actions` v1. |
| **Exporter les variantes…** | Les jeux nommés, le nom du modèle et l’empreinte de sa définition. Le fichier ne contient pas les actions. |

Pour les retrouver, rouvrir le modèle avec **Importer JSON…** dans l’atelier, puis choisir **Variantes… → Importer…** pour le second fichier. L’import des variantes laisse les valeurs du brouillon intactes. Si une autre collection est déjà ouverte, l’atelier demande confirmation avant de la remplacer en mémoire.

Le bouton **Exporter…** de l’atelier principal utilise les valeurs courantes comme nouvelles valeurs proposées. Si elles ont changé, ce nouveau modèle a une autre définition. Le bouton **Exporter le modèle lié…** permet de conserver la bonne version tant que la collection est disponible. Le nom du fichier et son emplacement peuvent changer.

Le panneau indique **à exporter** tant que des modifications de la collection restent en mémoire. La fermeture volontaire de l’atelier demande confirmation si des changements ne sont pas exportés. La sauvegarde du spectacle ne contient pas ces jeux. Les exporter avant de quitter le pupitre ou de changer de poste. Les fichiers existants sont préservés, y compris si l’on choisit leur nom par erreur.

## Pourquoi le rappel peut être indisponible

- **Définition différente.** Le nom, les lignes, l’ordre des mots, les clés et leur ordre, les libellés, les types, les bornes, les choix et les valeurs proposées doivent correspondre. Le formatage du JSON et les espaces entre les mots saisis dans le brouillon n’ont pas d’incidence sur la définition. Rouvrir le modèle lié pour rétablir la correspondance. La collection reste exportable.
- **Brouillon invalide.** Fermer le panneau et corriger la saisie avant de reprendre la comparaison. Un modèle sans paramètre n’a aucun jeu de valeurs à conserver.
- **Aucune différence.** Lorsque la variante contient déjà les valeurs du brouillon, le rappel et le remplacement sont désactivés.
- **Opération sur une macro lue.** Le rappel est disponible pour **Appliquer le brouillon** ou **Mémoriser une macro**. Les opérations d’exécution et de suppression d’une macro lue utilisent sa définition mémorisée dans le spectacle.
- **Contexte modifié.** Une confirmation vieille de 60 secondes, un changement de variante, de brouillon, de révision ou de liaison pendant la confirmation imposent une nouvelle comparaison. Une vérification moteur en attente ou acceptée est annulée à l’ouverture du panneau. Les réponses tardives ne la rétablissent pas.
- **Contexte à relire.** Le travail local reste possible hors connexion. Pour appliquer ou mémoriser un brouillon, revenir à l’atelier, actualiser le contexte puis utiliser **Vérifier** et confirmer séparément. Certaines éditions globales peuvent modifier le direct même en aveugle.

## Contrat du fichier local

Le document `lanterne.action-variants` version 1 est limité à 65 536 octets en UTF-8. Les cinq champs de tête sont `format`, `version`, `model`, `fingerprint` et `variants`. L’empreinte SHA-256 est calculée sur le modèle v1 normalisé, en JSON UTF-8 compact, clés d’objets triées, sans échappement ASCII des caractères Unicode ni saut de ligne final. Elle permet une comparaison de définition, sans garantie d’authenticité.

La liste contient de 1 à 32 variantes. Chacune a exactement deux champs, `name` et `values`. Les noms de 1 à 48 caractères imprimables ne peuvent avoir d’espace de bord. Deux noms qui diffèrent uniquement par la casse ou la composition Unicode d’un accent sont refusés. Le tableau des valeurs est un objet contenant chaque clé de paramètre une fois. Les entiers bornés restent des nombres entiers JSON. Les choix restent des chaînes unitaires autorisées. Aucun champ de commande, chemin, programme ou modèle supplémentaire n’est pris en charge.

Le lecteur refuse les fichiers sur chemin UNC, les liens en dernier composant, les fichiers de variantes possédant plusieurs liens physiques, les objets trop profonds, les champs répétés ou inattendus et les valeurs hors définition. Il ne sonde pas la nature physique des volumes déjà montés. Une erreur d’import laisse le brouillon et la collection en place. L’écriture est exclusive et le fichier de variantes est relu avant d’indiquer le succès.

## Vérifications reproductibles

Depuis la racine du projet, avec un dossier `.tmp` existant, un affichage Tk disponible et le moteur optimisé déjà compilé pour les deux derniers essais, exécuter les commandes suivantes.

```sh
TMPDIR="$PWD/.tmp" python3 -B tests/action_variants.py -v
TMPDIR="$PWD/.tmp" python3 -B tests/action_variants.py --moteur
TMPDIR="$PWD/.tmp" python3 -B tests/actions_ui.py
```

Le premier banc vérifie les documents, l’affichage, les confirmations interrompues et les erreurs de lecture ou d’écriture. Le deuxième utilise un pupitre masqué et un projecteur fictif DIM16. La trame interne reste à 9 876 au rappel. Après vérification et application explicites, elle passe à 12 345. Une annulation ramène 9 876. Le rappel en aveugle laisse également cette sortie intacte. Le troisième banc rejoue les contrôles de l’atelier existant. Tous les essais utilisent des données éphémères sans port physique.
