# Retirer un bouton de vue

Pour libérer une case de la colonne, ouvre l’écran qui a servi à enregistrer la vue. Vérifie que la ligne de commande est vide.

1. Ouvre **F3** et touche **Delete** une fois. La ligne affiche `Delete ViewButton`.
2. Ferme la fenêtre des touches avec sa croix ou avec **F3** lorsque ShCuts est éteint.
3. Touche le bouton à retirer. Vérifie le numéro, le nom et l’écran dans la question.
4. **Échap**, **Cancel** ou **Entrée** sur le choix initial annule. Pour confirmer, touche **OK** ou passe de **Cancel** à **OK** avec **Tab** avant de valider avec **Entrée**.

**Échap** annule aussi la préparation avant le choix du bouton. Un appui prolongé ou une répétition de la touche ne valide rien. Sortir du bouton pendant le contact annule cet appui.

Avec **ShCuts** actif, **Ctrl+D** prépare le même geste sans ouvrir F3. La touche physique **Suppr** garde sa fonction habituelle. Pour choisir la vue avec un clavier seul, la commande complète `Delete View 6` ouvre toujours la confirmation locale de la vue 6.

## Ce qui reste à l’écran

Le retrait confirmé ne change aucune fenêtre affichée. Si le bouton représentait la disposition active, elle reste disponible comme brouillon. Pour la conserver, utilise **Store** et une case libre, ou saisis par exemple `Store View 6 "Face"` puis valide la fenêtre de mémorisation. Un rappel qui ferait perdre le brouillon demande confirmation. La colonne peut se raccourcir si son dernier bouton est retiré.

La banque des vues du poste est commune aux fenêtres. Le retrait libère le bouton pour tout le poste. Le geste depuis F3 vise uniquement un bouton enregistré pour l’écran courant seul. Il refuse une case vide, une vue enregistrée sur un autre écran, une vue qui regroupe plusieurs écrans et le dernier bouton disponible. La commande complète historique `Delete View N` reste une opération sur le bouton entier de la banque, y compris ses éventuelles dispositions multiples.

## Garde-fous

- La préparation reste liée à la fenêtre d’origine. La ligne de commande est commune aux écrans. Une autre fenêtre ne peut pas choisir le bouton à sa place. **Échap** peut annuler la préparation depuis l’autre écran.
- Si la ligne, le moteur ou la grille change, vérifie la nouvelle situation et reprends le geste. Quand la ligne contient déjà une commande, **Delete** laisse son texte intact. Termine cette commande ou efface-la avant de réessayer.
- En cas de modification du fichier par un autre poste, utilise **Reload** pour relire les boutons. Il faut choisir à nouveau la vue à retirer.
- Seul le fichier des vues locales peut changer. Le spectacle, ses cues et son journal restent intacts. **Oops** appartient au spectacle et ne restaure pas le bouton. Le maintien de la disposition à l’écran permet de la mémoriser à nouveau.

## Références de parcours

Le [premier exercice sur les vues](https://help.malighting.com/grandMA3/2.5/HTML/qsg_first_view.html) et les pages [Delete](https://help.malighting.com/grandMA3/2.5/HTML/key_delete.html) et [ViewButton](https://help.malighting.com/grandMA3/2.5/HTML/keyword_viewbutton.html) du manuel grandMA3 2.5 décrivent le choix d’un bouton après fermeture de F3. Lanterne impose une confirmation locale. Les actions successives Remove et Release et l’option [NoConfirmation](https://help.malighting.com/grandMA3/2.5/HTML/ok_noconfirmation.html) ne sont pas proposées pour ce geste.
