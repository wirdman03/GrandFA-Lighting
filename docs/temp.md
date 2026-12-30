# Temp, activation et retrait d’une séquence

Pour utiliser le geste depuis **F5**, consulter le [réglage du bouton et du retrait](temp-pupitre.md).

Le [manuel grandMA3 2.5](https://help.malighting.com/grandMA3/2.5/HTML/keyword_temp.html) décrit un exécuteur actif pendant l’appui, avec le temps de la cue, celui du retrait et la position du fader. Les règles ci-dessous précisent les choix propres à Lanterne. La première version de ce geste concerne les séquences affectées à une touche de lecture.

## En conduite

- Sur une séquence au repos, l’appui lance exactement la cue affectée. Un départ vidéo associé suit les mêmes règles d’autorisation qu’un GO. Il peut donc partir dès l’appui. Le retrait lumière ne revient pas sur une commande vidéo déjà transmise.
- Un deuxième appui sur une séquence active est refusé, même depuis une autre voie. Une autre séquence peut jouer et garder son propre contact. Temp, Flash et Solo se partagent le plafond de 32 contacts par moteur, commandes distantes comprises. Temp et les impulsions s’excluent sur la même case.
- Le fader, le temps d’exécution, les priorités HTP et LTP, SWAP, SUPER et les FOLLOW suivent la conduite habituelle. Après un FOLLOW le relâchement retire la lecture en cours. Un nouveau GO indépendant reprend le contrôle. L’ancien relâchement ne peut plus agir sur ce départ.
- Relâcher pendant une montée démarre le retrait au niveau courant. À chaque instant, les valeurs qui réapparaissent sous cette lecture sont recalculées avec leurs faders et leurs effets. Un maintien de l’horloge de séquence ne prolonge pas l’appui. Si le moteur traite l’expiration en retard, il calcule la partie déjà écoulée du retrait à partir de la limite initiale.
- Changer de page, désaffecter la case ou retirer le pupitre déclenche la libération. `RELEASE` libère les gestes. `STOP ALL` coupe aussi les retraits et les séquences.
- Le geste reste transitoire. Sauvegarder n’inscrit aucun appui dans la conduite. Recharger une sauvegarde repart sans maintien. À chaud, une annulation qui conserve la même lecture et la même affectation conserve la date limite. Le moteur suit l’identité de la cue même si son numéro change. Le pupitre peut libérer le geste plus tôt lorsqu’il constate que l’adresse affichée a changé. Un changement de cible met fin au maintien.

## Commandes du pupitre

Le pupitre lit la banque avec `PLAYBACKS demande WINGID banque CUES3`, puis son bloc de gestes par `WING demande WINGID banque CUES3`. La fenêtre couvre 15 cases. Le numéro de case est absolu. Le relevé historique sans WingID ne permet pas de créer de maintien Temp.

```text
EXEC page:case TEMP durée retrait séquence:cue compteur révision identifiant
EXEC page:case UP identifiant
```

La durée est un entier de 1 à 5 000 ms. Le retrait va de 0 à 60 000 ms. La cible est celle de la case. Le compteur provient du dernier champ de la ligne de la case dans WING. Une lecture modifiée entre-temps, même revenue au repos, impose un nouveau relevé. Le numéro de geste s’utilise dans l’ordre du bloc attribué par le moteur. Un refus renvoie `ERR EXEC #identifiant`. Un relâchement n’exige pas une nouvelle lecture. Il ne vise que son contact, y compris après invalidation du bloc. Un relâchement reçu en avance consomme le numéro pour empêcher un déclenchement retardé. Un doublon reste sans effet.

La réponse PLAYBACKS indique `TEMP` et les millisecondes restantes dans les colonnes réservées au contact. Cette durée est un relevé ponctuel. Il n’est pas nécessaire de rafraîchir l’affichage pour que le moteur libère la lecture.

## Vérifier

Le [banc Rust](../src/control/wing/tests/temp.rs) avance une horloge simulée milliseconde par milliseconde. Il vérifie notamment huit combinaisons de priorité et de mode sur DIM et PAN 16 bits, avec deux changements de fader pendant le retrait. Les essais d’historique lisent les 512 octets de deux trames consécutives par étape et comparent le journal à la sauvegarde et contrôlent la réouverture après un arrêt brutal. Les trois connexions portent sur le même processus. Les gestes du pupitre utilisent Tk masqué.

```sh
mkdir -p .tmp
cargo test --offline --locked --bin lanterne control::wing::
cargo build --offline --locked --release
python3 -B tests/temp_history.py
python3 -B tests/wing_reconnect.py
python3 -B tests/surface_temp.py
python3 -B tests/surface_temp_live.py
```
