# Piloter une entrée sACN synchronisée

Dans **Sorties locales → Art-Net et sACN…**, une entrée unicast peut attendre un repère commun pour remettre ensemble les niveaux de plusieurs univers au moteur. L’option appartient à l’armement de chaque ligne. Elle ne change ni la réception sACN ordinaire, ni le multicast, ni ArtSync.

## Avant la première image

1. Dans **Identité sACN**, vérifier le CID du poste. Dans **Configuration**, enregistrer une **Entrée** de protocole **sACN** en précisant les adresses IPv4, le préfixe local, les deux ports, les univers et le CID de la source. Les deux CID doivent être distincts. La source doit envoyer les niveaux et les repères depuis le même point réseau.
2. Sélectionner la ligne prête, puis **Préparer l’armement…**. La case **Sync sACN** apparaît décochée. La cocher, saisir l’adresse de synchronisation de l’émetteur de **1 à 63 999** en chiffres sans espace ni zéro initial, puis choisir **Vérifier** ou appuyer sur Entrée dans le champ. Cette lecture ne commande aucune ouverture.
3. Comparer la ligne, les univers, l’adresse de synchronisation, les deux points réseau et les deux CID. Choisir **Armer Sync nº …** uniquement si la conduite peut changer. La confirmation reste disponible pendant les dix secondes comptées depuis la préparation. Après expiration, reprendre la préparation. **Échap** ou **Annuler** abandonne la demande en cours avant l’envoi.
4. Pour plusieurs plages, confirmer chaque ligne séparément. Les membres d’un groupe utilisent le même point local, le même pair, le même CID distant et la même adresse de synchronisation. Une ligne ajoutée attend son premier repère. Le nouveau membre ne rejoue aucune image du groupe.
5. Dans **Sync sACN**, sélectionner **Lire Sync sACN** ou **Suivre 60 s**. La lecture ne réarme rien. Vérifier également les niveaux visibles dans le moniteur DMX et les droits dans **Routage des entrées…**. Une autre source peut conserver la priorité.

**Pour rester en réception ordinaire**, laisser la case décochée. Pour changer de profil ou d’adresse après armement, choisir **Couper la ligne** puis préparer un nouvel armement. Aucun choix de synchronisation n’est conservé dans le spectacle. **Fermer la fenêtre laisse les flux déjà armés en service.** La commande **TOUT COUPER** arrête les liaisons DMX réseau et oublie leur configuration et le CID local. Les niveaux déjà pris par le moteur restent soumis aux règles de maintien et de reprise des routes.

## Interpréter le suivi

| Mode | Que vérifier |
| --- | --- |
| Attente | Aucun repère accepté depuis cet armement. Une donnée à l’adresse autorisée attend un repère, même avec le bit Force à un. |
| Synchro | Un repère valide du groupe libère les mises à jour encore fraîches. Un univers inchangé n’a pas à être retransmis à chaque fois. |
| Perdue | Au moins 2 500 ms depuis le dernier repère accepté. Les anciennes données synchronisées sont retirées. Le bit Force de chaque nouvelle trame détermine le repli. |
| Défaut | Examiner la ligne et les compteurs, couper puis recommencer explicitement la préparation après correction. |

Le bit **Force** est fourni par l’émetteur. Avec le profil E1.31-2018 retenu, après perte, **0** impose d’attendre un repère et **1** autorise la donnée à passer directement. Les données dont l’adresse de synchronisation vaut **0** passent en direct quel que soit le mode de l’horloge. Une fin de flux valide retire l’univers sans attendre de repère. Le retour de l’horloge sur une entrée toujours armée reprend la synchronisation sans restaurer de droits de route perdus.

Chaque ligne montre l’âge du dernier repère au moment de la lecture, le nombre d’univers en attente sur la largeur de la ligne, les repères acceptés, les lots remis au rendu, les données écartées, les pertes de synchronisation, le numéro du dernier repère, les repères refusés et l’estimation des repères sautés. Un tiret indique une information encore absente. Un repère vide peut augmenter le compteur sans constituer un lot. Un saut de compteur ne permet pas d’attribuer une cause de panne.

Sélectionner une ligne pour voir le pair et le CID source. Le champ en lecture seule sous le tableau permet de sélectionner et copier les valeurs entières, y compris la génération et les compteurs abrégés dans le tableau. L’âge du relevé affiché en haut est distinct de celui des repères. Le suivi demande au plus un relevé à la fois, avec une pause de 500 ms entre une réponse et la lecture suivante. Changer d’onglet ou arrêter le suivi l’interrompt. Une mesure isolée disparaît au bout de dix secondes hors préparation.

## Contrôles avant et après confirmation

La préparation lit `NET STATUS`, puis `NET SACNSYNC`, avec des étiquettes distinctes. La révision, les générations, les identités, les pairs du groupe et la sélection doivent rester cohérents. Chaque lecture du profil a un délai de deux secondes. Une réponse absente, périmée, tronquée ou incompatible interdit la confirmation. Modifier l’adresse impose une nouvelle vérification, même en revenant à la valeur précédente. Un ancien moteur qui ignore ce profil ne reçoit aucun ordre de repli automatique.

Après la seule commande `NET ARM révision ligne SACNSYNC adresse`, l’accusé ordinaire doit être suivi de deux relevés compatibles. La ligne doit être armée à la génération attendue avec la bonne adresse. Les autres identités et générations doivent être inchangées et les compteurs des lignes déjà synchronisées ne doivent pas reculer. Un changement de moteur ou de spectacle invalide les lectures en cours.

**Si la confirmation de réception manque après l’envoi, la liaison peut être active.** Relire les lignes et couper en cas de doute. Aucun nouvel envoi automatique n’est tenté. La coupure ciblée garde la priorité pendant la vérification du profil. Une coupure générale reste disponible indépendamment d’une révision incertaine.

Les détails du [profil E1.31 du moteur](sacn-sync.md) précisent la limite locale de fraîcheur de 100 ms, la portée du groupe, le filtrage des sources et les références normatives. Le filtrage IP, port et CID ne prouve pas l’identité physique du contrôleur. Le suivi ne mesure ni la simultanéité des sorties physiques ni le résultat d’un logiciel vidéo.

## Vérifications reproductibles

Les essais utilisent Tk masqué et une horloge simulée pour les cas limites. L’intégration utilise le binaire optimisé dans un dossier jetable et deux entrées d’un groupe avec des prises UDP éphémères sur `127.0.0.1`. Les niveaux sont lus dans le moniteur du pupitre. Aucune découverte, adhésion multicast ou émission vers un appareil extérieur n’est nécessaire.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_TARGET_DIR="$PWD/target" CARGO_INCREMENTAL=0
cargo build --locked --offline -j2 --release --bin lanterne
for test in sacn_sync_ui sacn_sync_live net_dmx_ui net_timing artsync_ui artsync_live
do
    env -i HOME="$HOME" PATH="$PATH" TMPDIR="$TMPDIR" python3 -B "tests/$test.py" || exit 1
done
```
