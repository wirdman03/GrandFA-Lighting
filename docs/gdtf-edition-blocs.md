# Programmer un projecteur GDTF dont les canaux sont liés entre plusieurs blocs

Un projecteur peut avoir une roue commune et plusieurs pixels dont le fonctionnement
dépend de cette roue. Tu peux régler les valeurs de la roue et des pixels dans la
même opération et les annuler ensemble. La lecture et la simulation restent séparées
des commandes du spectacle.

Pour explorer ce parcours, le bouton [Atelier Trio](atelier-blocs.md) ouvre un exemple sans boîtier.

## Ajouter l’appareil

1. Ouvre le lecteur GDTF du pupitre, puis **Liens GDTF…** et **Ouvrir un GDTF…**.
2. Choisis un mode et une ligne **Entre blocs**. Ouvre **Préparer les blocs…**.
   Si le lien est ambigu ou si le fichier ne passe pas les contrôles, lis le diagnostic.
3. Dans **1 Patch**, indique le premier ID libre de la série. Cet ID sert d’ancre.
   Saisis un départ par univers logique du fichier dans l’ordre indiqué. Sépare-les
   par une espace, par exemple `3.1 9.101`. Vérifie les adresses et les ID du tableau.
4. Clique sur **Préparer l’ajout** puis **Confirmer**. Attends le reçu du moteur.
   Un conflit d’ID ou d’adresse empêche l’ajout. Chaque bloc occupe un ID consécutif.

Si l’appareil a déjà été ajouté depuis cette archive et ce mode, indique son ancre
et passe directement à **2 Niveaux**. Le pupitre contrôle les blocs du patch,
y compris ceux qui ne participent pas au réglage.

## Régler les niveaux

1. Regarde si la fenêtre indique **Direct** ou **Aveugle**. En direct, changer
   les valeurs peut agir sur les sorties déjà armées. Le tableau ne les arme pas.
2. **Sélectionner ces ID…** prépare le remplacement de ta sélection par les seuls
   ID du groupe lié. Confirme si nécessaire. Les autres branches dépendant du
   même maître figurent aussi dans le tableau.
3. Choisis chaque ligne, entre le code DMX dans la plage affichée puis utilise
   **Entrée** ou **Suivant**. **Copier aux mêmes canaux** propage le code aux
   autres occurrences de ce canal dans ce groupe. Cette copie est locale.
4. Vérifie les fonctions calculées et la colonne **Niveau**. Un code de 128 sur
   8 bits correspond au niveau 32 896 sur 65 535. Un code sur 16 bits est repris tel quel.
5. Clique sur **Préparer les niveaux** puis **Confirmer**. Le moteur applique toute la
   série en une fois. Contrôle le résultat du mélange dans le moniteur DMX.
   Un seul **Undo** revient sur les niveaux. Le patch et la sélection sont des opérations
   distinctes. Sauvegarde ensuite le spectacle.

Une confirmation expire après quinze secondes, vérifications comprises.
Changer le fichier, la sélection ou le spectacle peut invalider la proposition.
En cas de doute sur un reçu, utilise **Relire le patch** avant toute nouvelle
action. Aucune commande n’est renvoyée automatiquement.

## Limites

Ce parcours traite les groupes résolus de 2 à 128 valeurs de 8 ou 16 bits,
dans la limite de taille d’une commande. Les codes et les fonctions sont ceux
du fichier, avant les corrections et le mélange. Le pupitre refuse une chaîne
ambiguë, une sélection partielle ou une archive modifiée. Il conserve le lien
par empreinte, sans réécrire le GDTF.

Voir [l’examen des liens](gdtf-liens.md), [le calcul des adresses](gdtf-projection.md)
et [la vérification des cibles](gdtf-cibles.md).

## Passer par un fichier MVR

Pour retrouver ces réglages, conserve le GDTF source et les ID du MVR. Le [guide de retour des blocs](gdtf-mvr-blocs.md) précise ce qu’une réécriture par un logiciel tiers peut changer.
