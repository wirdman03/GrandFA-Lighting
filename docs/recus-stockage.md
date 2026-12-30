# E6 · Reçus tardifs et points de retour

Si le moteur reste joignable pendant une écriture, le délai peut expirer
avant l’arrivée du reçu. **Vérifie le dernier état avant de recommencer.**
Le pupitre ne relance aucune écriture automatiquement.

Le délai d’une demande d’historique est de **15 secondes**. À l’échéance, le pupitre arrête d’attendre. Un accusé tardif ne déclenche aucune nouvelle demande de vérification et ne vide pas le nom du point. Le délai de suivi d’un enregistrement en conduite est distinct.

## Retrouver une sauvegarde

- Pour la sauvegarde manuelle et la sauvegarde automatique, consulte les deux
  indicateurs du pupitre après actualisation. Ils sont indépendants. Un ancien
  retour `OK SAVE` ou `OK AUTOSAVE ON` demande une actualisation. Seul le relevé
  courant du moteur établit l’état affiché. Une sauvegarde manuelle réussie
  peut ainsi coexister avec **Auto suspendu**.
- Pour [l’enregistrement en conduite](enregistrement-conduite.md), choisis
  **Vérifier le dernier enregistrement en conduite**. Si le moteur a déjà
  signalé la révision 4, un reçu disant que la révision courante est encore
  3 ne permet ni de démarrer une écriture ni de la confirmer. Un reçu
  actualisé peut confirmer une copie de la révision 3 avec un travail
  courant à la révision 4. Les changements plus récents restent à vérifier.
- Dans [Historique et points de retour](historique-ui.md), une commande
  peut avoir abouti après les quinze secondes d’attente. Relis les lignes
  et vérifie les points. Une annulation appliquée malgré une panne de
  sauvegarde automatique a déjà modifié le spectacle en mémoire.

## Confirmer un point

Après l’acquittement, la fenêtre relit la même page de 64 points si elle
était ouverte. Elle annonce la création si le nom apparaît à la révision
demandée avec une taille supérieure à zéro. **Vérifier le point** reste
nécessaire pour faire contrôler le contenu par le moteur avant restauration.
Un point vide ou absent de la liste complète déclenche un avertissement.
Si la liste comporte plusieurs pages, consulte les autres pages classées
par nom. La saisie reste en place en cas de doute ou si elle a été retouchée.

La fenêtre garde les identifiants des 32 dernières opérations susceptibles
de modifier la révision, leur type, la génération de la liaison et la
révision attendue. Elle écarte les réponses déjà couvertes par une relecture
ou rattachées à un ancien moteur. Une application impossible à attribuer
impose une relecture sans récupérer sa révision ni son nom de retour.

## Rejouer sur une copie de travail

Avec Tk et le moteur local déjà construit dans `target/release`, depuis
la racine de la copie, exécute les deux contrôles.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp"
python3 -B tests/history_save_receipts.py
python3 -B tests/live_save_revision.py
```

Les tests utilisent des dossiers jetables, des fenêtres Tk retirées, des
tubes et une horloge simulée. Ils retiennent certaines réponses avant
livraison au pupitre. Ils ne supposent aucun réordonnancement spontané
des tubes et ne reproduisent ni une panne physique ni un retrait de disque.
