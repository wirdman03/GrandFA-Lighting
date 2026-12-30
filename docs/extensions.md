# Atelier de macros et modèles locaux

Dans **Macros → Atelier et extensions…**, une macro appartient au spectacle. Le modèle JSON sert à préparer des variantes réutilisables avec des paramètres. Le brouillon reste en mémoire dans l’atelier. **Exporter…** le conserve dans un nouveau fichier. La sauvegarde du spectacle conserve les définitions mémorisées et les lots exécutés.

Un [poste invité peut proposer les actions d’un modèle](modeles-equipe.md) pour la feuille ou une sélection aveugle autorisée. Le profil partagé limite les verbes et la taille du lot. La sélection reste au maître, donc un modèle invité en aveugle doit omettre SELECT, y compris celui de l’exemple local ci-dessous.

Le bouton [Comparer le DMX…](impact-macros.md) montre les changements de valeur, canal par canal, avant de lancer une macro ou d’appliquer un brouillon.

## Première utilisation

1. Ouvrir l’atelier. La bibliothèque affiche 64 numéros par page, en ordre croissant, avec le nombre d’actions et la taille de chaque macro. L’en-tête indique le mode du programmeur, l’effectif, un extrait de la sélection ordonnée et la révision. L’ouverture ne lance aucune action.
2. Utiliser **Importer JSON…** ou saisir une première commande dans le champ numéroté du **Brouillon**. Pour une ligne supplémentaire, choisir un verbe et cliquer sur **Ajouter**. L’insertion se fait après la ligne active. Sélectionner une ligne pour la corriger, la déplacer avec ↑ et ↓ ou la retirer. Les flèches courbes annulent et rétablissent jusqu’à 64 changements de lignes de ce brouillon.
3. Dans **Paramètres**, choisir la valeur courante d’un entier ou d’une liste. Pour créer un paramètre, utiliser **Ajouter**, saisir sa clé sans le signe dollar, ses contraintes et sa valeur proposée. Replacer le curseur dans le champ de l’action voulue, puis utiliser **Insérer la clé dans le brouillon** depuis l’onglet des paramètres. Changer une définition remet ce paramètre à sa valeur proposée. Une clé existante conserve son nom.
4. Choisir l’opération dans le bandeau inférieur. Le volet de droite affiche chaque commande résolue et sa portée. Faire défiler les lignes avant de poursuivre. Une erreur locale indique la correction à effectuer.
5. Cliquer sur **Vérifier**. Attendre la réponse du moteur, puis relire l’aperçu. Pour appliquer l’opération, cliquer sur le bouton de deuxième étape et confirmer. **Annuler** abandonne le contrôle en cours ou son résultat et conserve le brouillon.

| Opération | Contenu utilisé | Effet après confirmation |
| --- | --- | --- |
| Appliquer le brouillon | Valeurs courantes des paramètres | Exécute le lot dans l’ordre affiché. |
| Mémoriser une macro | Brouillon résolu et numéro de 1 à 65 535 | Enregistre les commandes avec les valeurs choisies. Le contrôle porte sur la structure et les verbes. Des cibles peuvent encore manquer au moment de l’exécution. |
| Exécuter la macro lue | Définition de la bibliothèque | Exécute les commandes mémorisées. Les changements du brouillon restent locaux. |
| Supprimer la macro lue | Numéro et définition lus | Retire la définition. Les exécutions passées sont conservées. |

Pour intervenir sur une définition existante, sélectionner son numéro ou le saisir, puis utiliser **Lire**. **Copier vers le brouillon** permet de préparer une variante sans toucher à l’original. Le remplacement exige une lecture de la définition actuelle et une confirmation qui annonce le numéro remplacé. La lecture d’un numéro libre n’efface jamais le brouillon.

Une exécution acceptée produit **un seul lot** dans le journal. Une erreur sur une étape empêche l’application du lot entier. L’annulation et le rétablissement du spectacle portent sur l’ensemble de cette opération. Une définition, son remplacement ou sa suppression disposent de leur propre étape dans le journal.

## Portée des commandes

- La sélection et le programmeur visés dépendent du mode direct ou aveugle au moment de la vérification. SET utilise les appareils sélectionnés par les étapes précédentes ou par le pupitre.
- Un niveau, une priorité, une courbe, un réglage de master ou une modification du spectacle peuvent changer une sortie déjà armée, y compris pendant le travail en aveugle. EXEMPT peut soustraire des appareils au grand master.
- Un preset est partagé. En aveugle, une création est admise uniquement sur un numéro libre. Un remplacement refuse tout le lot, même si le numéro a été créé au début de ce même lot. En direct, un remplacement peut modifier les appareils liés au preset.
- LINK et UNLINK éditent les futurs appels vidéo. Un modèle ne peut pas lancer une cue, armer une sortie ou contacter une application. Les commandes de conduite, de réseau et de fichiers, les appels de macros et les lots imbriqués sont exclus.

La vérification de l’exécution d’une macro ou d’un lot se déroule sur une copie du spectacle. Une simulation acceptée ne prédit ni le résultat physique d’un appareil ni le comportement d’une autre application.

## Exemple de modèle

Avec un projecteur 1 qui dispose de DIM, ce modèle prépare la sélection de cet appareil et un niveau de 12 345 sur 65 535. Les deux lignes de l’aperçu initial sont <code>SELECT 1</code> et <code>SET DIM 12345</code>. Le choix R suppose un appareil qui dispose de cet attribut.

~~~json
{
  "format": "lanterne.actions",
  "version": 1,
  "name": "Réglage de répétition",
  "parameters": [
    {"id": "ID", "kind": "integer", "label": "Projecteur", "min": 1, "max": 65535, "default": 1},
    {"id": "ATTR", "kind": "choice", "label": "Attribut", "choices": ["DIM", "R"], "default": "DIM"},
    {"id": "N", "kind": "integer", "label": "Niveau", "min": 0, "max": 65535, "default": 12345}
  ],
  "actions": [
    ["SELECT", "$ID"],
    ["SET", "$ATTR", "$N"]
  ]
}
~~~

## Format v1

| Élément | Règle |
| --- | --- |
| Fichier | Un objet JSON UTF-8 de 32 768 octets maximum, extension .json. Une marque UTF-8 initiale est tolérée. Quatre niveaux de tableaux et d’objets au plus. Aucun champ supplémentaire ou répété. |
| Identité | Les cinq champs de l’exemple sont obligatoires. La version est l’entier 1. Nom et libellés de 1 à 64 caractères imprimables, sans espaces en début ou en fin. |
| Paramètres | De 0 à 16. Identifiant unique de 1 à 24 caractères, conforme à la forme <code>[A-Z][A-Z_0-9]{0,23}</code>. Tous les paramètres déclarés sont utilisés. |
| Entier | Bornes et valeur proposée entières signées sur 32 bits. La valeur reste entre les deux bornes incluses. Les booléens, calculs et décimaux sont refusés. |
| Liste | De 1 à 32 mots distincts de 64 caractères au plus. La valeur proposée figure dans la liste. Dans l’atelier, séparer les choix par des espaces. |
| Actions | De 1 à 64 tableaux de mots. Le premier mot est un verbe fixe retenu par le [moteur](../src/actions.rs). Les autres mots sont des littéraux ou un paramètre complet, par exemple <code>$ID</code>. |
| Mots littéraux | Lettres ASCII majuscules, chiffres et signes <code>_ . , : = + -</code>. Les espaces et les séparateurs d’actions sont exclus des mots. La saisie manuelle convertit les minuscules ASCII en majuscules. |
| Taille après résolution | Au plus 4 096 octets, séparateurs normalisés compris. Le calcul tient compte de la valeur la plus longue possible de chaque paramètre. |

La substitution est unique et remplace un mot entier. Le paramètre ne peut ni changer le verbe, ni ajouter une ligne ou déclencher une seconde substitution. Le format ne fournit aucun langage de script, appel de programme, boucle ou inclusion de fichier. Les macros existantes contenant des arguments imprimables qui dépassent l’alphabet du modèle restent lisibles et contrôlables depuis la bibliothèque. Leur conversion en modèle exige des arguments compatibles.

L’export prend les valeurs courantes comme nouvelles valeurs proposées. Il refuse de remplacer un fichier existant. Choisir un fichier ordinaire sur un volume local. Les modèles et leurs variantes partagent la même vérification. Les chemins de partage UNC et les flux nommés sont exclus. La lecture refuse un dernier composant qui est un lien symbolique, un point de réanalyse ou un fichier à liens multiples. Elle compare l’identité, la taille et la date de modification à l’ouverture et à la fin de la lecture. L’export crée un fichier neuf, le synchronise puis relit ses octets. En cas d’erreur, il ne tente de retirer que le fichier de cette création. Le logiciel ne sonde pas la nature physique des volumes déjà montés. La fermeture volontaire de la fenêtre demande confirmation pour un brouillon modifié. Exporter avant de quitter le pupitre pour conserver les paramètres.

## Préparer plusieurs jeux de valeurs

Le panneau [Variantes](variantes-macros.md) permet de comparer les lignes résolues, de retrouver des paramètres dans le brouillon et de conserver les jeux de valeurs pour une autre séance.

## Protection des opérations

La vue demande uniquement <code>ACTIONVIEW 0 0 tag</code> à son ouverture. Chaque contrôle compare les commandes renvoyées, leur nombre, la présence de la macro, son numéro et la révision. Le résultat reste valable pendant 60 secondes. Tout changement du contenu, du numéro, de l’opération, de la révision ou de la connexion le rend caduc. Le contrôle est répété au retour de la boîte de confirmation. Le moteur vérifie encore la révision à l’application. Après une modification, **Lire** permet de sélectionner à nouveau une définition à jour.

Un échange sans réponse pendant dix secondes impose une nouvelle lecture. Si la connexion se coupe après l’envoi, l’opération a pu être appliquée. **Actualiser** et contrôler l’état avant de décider de la suite. Le pupitre ne répète aucune écriture sans accord. Les [contrats du moteur](contrats.md) précisent le comportement des lectures, simulations et opérations protégées.

## Vérification reproductible

À la racine du projet, après compilation du moteur optimisé, lancer <code>python3 -B tests/actions_ui.py</code>. Les essais utilisent Tk masqué, des modèles synthétiques et des spectacles temporaires dans le dossier de travail .tmp. Ils vérifient notamment le refus des commandes interdites, les limites, les confirmations périmées, les réponses perdues, les valeurs du programmeur en direct et en aveugle, les collisions de presets, les lectures paginées et l’annulation sur des trames DMX internes de 16 bits. Aucune application vidéo ou sortie matérielle ne participe à ces contrôles.
