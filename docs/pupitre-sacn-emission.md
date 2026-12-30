# Piloter la sortie Sync sACN

Le pupitre peut envoyer des niveaux puis un repère vers **un seul pair sACN unicast**. Le récepteur doit accepter la synchronisation E1.31 sur l’adresse choisie. Le numéro du repère, l’adresse IP de destination et les univers DMX sont trois réglages distincts. Un repère n’active ni route, ni équipement, ni découverte.

## Préparer et confirmer

1. Dans **Sorties locales → Art-Net et sACN…**, vérifier **Identité sACN**. Chaque producteur doit utiliser son propre CID.
2. Enregistrer une ligne **Sortie** de protocole **sACN**. Vérifier les deux adresses et ports, la priorité et la plage de 1 à 16 univers. Préparer le récepteur sur le CID du producteur et sur le même numéro de synchronisation.
3. Sélectionner la ligne prête et choisir **Préparer l’armement…**. Pour envoyer des repères, cocher volontairement **Émettre Sync**. Saisir l’adresse de 1 à 63 999, sans zéro initial. Le champ est vide à chaque nouvelle préparation.
4. Choisir **Vérifier**. La touche Entrée dans le champ a le même effet de lecture. Contrôler la ligne, les univers, l’adresse de synchronisation, le CID, les deux points réseau, la priorité et la mention **Émission réelle**. Choisir **Émettre Sync nº …** uniquement pour autoriser l’envoi. La préparation expire après dix secondes. **Annuler** ou Échap abandonne la préparation avant l’envoi.
5. Dans **Sync sACN**, choisir **Sortie** puis **Lire Sync sACN** ou **Suivre 60 s**. Contrôler également le [récepteur](pupitre-sacn-sync.md). Le compteur de repères indique une remise à la pile UDP locale. La livraison chez le destinataire reste à vérifier.

Une seule ligne peut produire des repères à la fois. Couper au préalable toute autre sortie sACN active recouvrant ces univers et toute sortie avec annonce de découverte. Une ligne qui garde sa case décochée conserve le parcours ordinaire. Une entrée affiche **Sync sACN** à la place de **Émettre Sync**. Le profil ne s’applique ni à Art-Net, ni au multicast.

**Force 0** est envoyé dans les données. Après une perte de synchronisation, le récepteur compatible doit attendre un nouveau repère pour appliquer les données de ce groupe. Un autre récepteur peut ignorer la synchronisation. Vérifier le comportement du pair avant d’utiliser la liaison en conduite.

## Lire les compteurs

| Indication | Sens |
| --- | --- |
| Attente | La ligne est armée mais aucun univers actif n’est présent dans le dernier rendu traité. |
| Émission | Au moins un univers est présent. Chaque lot contenant des niveaux est suivi d’un repère si toutes les écritures locales ont réussi. |
| Défaut | L’envoi des niveaux et des repères est interrompu. Vérifier la cause puis couper la ligne. |
| Âge ms, Repères, Nº | Ancienneté du dernier repère, nombre de repères remis depuis cet armement et dernier numéro de 0 à 255. Un tiret indique que le premier repère reste attendu. |
| Présents | Univers du rendu sur la largeur de la ligne, même si un seul vient de changer. Sélectionner la ligne pour voir les numéros exacts dans le champ copiable. |
| Abandons, Sans repère | Lots interrompus pendant l’envoi et datagrammes de niveaux déjà remis avant l’abandon. Examiner aussi les pertes, indisponibilités et remplacements dans **Cadence**. |

La lecture simple disparaît après dix secondes hors préparation. Le suivi attend au moins 500 ms après une réponse avant de demander la suivante. Changer le sélecteur **Entrées / Sortie** interrompt le suivi et efface la lecture précédente, sans modifier la liaison. Ce changement n’envoie aucun ordre.

## Couper et reprendre

**Couper la ligne** retire l’autorisation et conserve la configuration. **TOUT COUPER** retire les lignes et le CID configuré. La fermeture de la fenêtre seule laisse les flux en service. Après une coupure propre, un nouvel armement volontaire peut reprendre immédiatement les numéros de séquence dans le même processus. Le récepteur peut exiger un réarmement séparé de ses routes après une terminaison.

En cas de protection de reprise, la durée affichée est celle relevée dans le moteur. Attendre ce délai puis relire et reprendre la préparation. L’écoulement du temps ne réactive rien. Un défaut pendant l’émission requiert d’abord une coupure et peut imposer jusqu’à 2 500 ms de protection après celle-ci.

Le pupitre associe les réponses de `NET STATUS` et `NET SACNSEND` au même moteur, à la génération et à la révision attendues. Une adresse modifiée impose une nouvelle vérification. Une réponse tardive ou la réponse de `NET SACNSYNC` pour les entrées ne peut pas valider une émission. Un moteur sans ce profil ne reçoit aucun armement de substitution. Si l’accusé ordinaire d’armement arrive sans confirmation du profil, **l’émission peut être active**. Relire et couper au besoin.

Le [contrat du moteur](sacn-emission.md) précise les délais, la réduction de cadence, les compteurs et les limites liées à UDP. Les tests ci-dessous utilisent Tk masqué, des doubles et un témoin privé limité à une adresse de boucle locale. Le binaire optimisé doit inclure le profil de sortie.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_TARGET_DIR="$PWD/target" CARGO_INCREMENTAL=0
cargo build --locked --offline -j2 --release --bin lanterne
for test in sacn_send_ui sacn_sync_ui sacn_send_live sacn_sync_live net_dmx_ui net_timing artsync_ui artsync_live
do
    env -i HOME="$HOME" PATH="$PATH" TMPDIR="$TMPDIR" python3 -B "tests/$test.py" || exit 1
done
```
