# Cues MIDI pour MadMapper

**MadMapper → Cues MIDI…** permet d’associer des messages MIDI aux départs de cues lumière. Le spectacle conserve les messages et les numéros de sortie. L’autorisation d’émettre reste attachée à une sortie ouverte pendant la session. Prévoir une affectation explicite dans MadMapper pour chaque message retenu. La fenêtre ne lit ni les affectations du logiciel destinataire ni son projet vidéo.

## Écrire les messages

1. Ouvre **Messages de cue**. Indique l’adresse de la cue lumière, par exemple `1:12`, puis choisis **Lire**. La cue doit déjà exister.
2. Choisis **Rang libre** ou sélectionne un rang pour le modifier. La sortie est le numéro attribué dans [Ports MIDI](ports-midi-ui.md), entre 1 et 65 535. Tu peux écrire les messages hors connexion.
3. Choisis le type et le canal de 1 à 16. Contrôle les octets affichés avant d’enregistrer. Le remplacement et le retrait d’un rang demandent confirmation.
4. Choisis **Ajouter au plan** pour inclure cette adresse dans la liste de travail. Tu peux compléter la liste dans **Revue et armement**. Enregistre le spectacle pour conserver les rangs au prochain chargement.

| Type | Numéro | Valeur | Messages transmis au départ |
|---|---|---|---|
| Note | 0 à 127 | Vélocité de 1 à 127 | Note On puis Note Off de vélocité nulle, sans maintien programmé |
| Contrôle | CC de 0 à 119 | 0 à 127 | Un Control Change |
| Programme | 0 à 127 | Sans objet | Un Program Change de deux octets |

Les numéros de programme suivent les valeurs MIDI de 0 à 127. Vérifie la numérotation affichée par le destinataire. Chaque cue contient au plus 16 rangs, toutes sorties confondues. Une même sortie accepte au plus 16 messages pour cette cue. Une note en occupe deux. La fenêtre refuse les commandes de mode de canal, les notes sans relâchement et les suites d’octets libres.

Si une autre commande modifie le spectacle, attends le relevé à jour. [Vérifie la cue et le plan sélectionnés](confirmation-cues-midi.md) avant toute nouvelle confirmation, en particulier après une déconnexion.

## Changer une affectation dans plusieurs cues

Utilise **Réattribuer…** pour [comparer les messages puis modifier jusqu’à 64 cues](reattribution-midi-ui.md) en une opération. Conserve une copie si tu dois revenir à une ancienne version. Le lot `BATCH MCSET` sera aussi écrit dans la sauvegarde automatique si elle est active. Les anciennes versions ne peuvent pas le relire. La confirmation désarme tous les plans de départ MIDI.

## Préparer et armer une sortie

Ouvre d’abord volontairement le bon port dans **Sorties et plans actifs → Ports MIDI…**. Les consultations de cette vue ne recherchent aucun appareil. Elles ne changent pas les ports ouverts.

Dans **Revue et armement**, choisis la sortie. Indique les cues séparées par des espaces ou des virgules. Par exemple, `1:1-8 2:3` sélectionne les huit premières cues de la séquence 1 et la cue 3 de la séquence 2. Les plages sont inclusives, les doublons refusés. Un plan accepte 1 à 64 cues. Chaque cue doit comporter au moins un rang pour cette sortie.

**Préparer la revue** relit les cues et les états du moteur. Le tableau rassemble tous les rangs de la sortie retenue, dans leur ordre de transmission pour chaque cue. Leurs octets sont affichés en hexadécimal. Pour une note, la barre oblique sépare l’appui et le relâchement. L’ordre d’affichage des cues n’en programme pas le départ.

Vérifie le numéro de sortie, sa génération, l’identifiant local et les octets de chaque page. Coche **Page vérifiée** sur chacune, puis utilise **Armer la sortie…**. La confirmation est négative par défaut. La fenêtre relit la sortie et la révision juste avant l’armement. Le moteur compare aussi les identités des cues et les groupes complets de messages. Aucun message de test n’est envoyé.

L’armement autorise les départs ultérieurs, y compris automatiques. Évite d’affecter la même action à la fois en MIDI et dans la [passerelle OSC](mapper-link-ui.md). Une double affectation peut provoquer deux déclenchements. Le [simulateur MadMapper](madmapper.md) possède ses propres associations. Aucun comportement du logiciel installé ne se déduit de la simulation.

## Suivre et couper

**Sorties et plans actifs** affiche jusqu’à huit sorties. **En file** compte les groupes acceptés par la file du moteur, **Refusés** ceux rejetés avant admission. Ces nombres ne prouvent ni la réception MIDI ni le déclenchement d’une vidéo. Un défaut, une perte ou un remplacement de port demande de vérifier les liaisons dans **Ports MIDI**.

- **Couper le plan choisi** vise une sortie, sa génération et son armement précis. Si le plan est remplacé, la sélection est retirée, même quand le même groupe de cues revient sur la même sortie. Vérifie sa nouvelle ligne avant de recommencer.
- **Couper tous les plans** est prioritaire, même pendant l’attente d’une réponse. Il retire les autorisations MIDI de cue, sans fermer les ports ni couper l’OSC. Un message déjà transmis ne peut pas être rappelé.
- **Annuler** ou Échap efface la revue locale. Fermer la fenêtre laisse les plans actifs en place. Vérifie leur état avant de quitter la conduite.
- Une édition du spectacle, y compris l’ajout d’un rang, révoque tous les plans. Le remplacement du spectacle, le détachement du pupitre, `RELEASE` et `STOP ALL` les révoquent aussi. Une reconnexion ne les rétablit pas.
- En cas de réponse périmée ou incomplète, vérifie les plans actifs et utilise **Actualiser**. Une commande envoyée a pu aboutir. La fenêtre ne la répète jamais.

## Vérification interne

```sh
TMPDIR="$PWD/.tmp" python3 -B tests/mapper_midi_ui.py
```

Le banc Tk masqué utilise un double pour les créations de rangs, les armements et les coupures. Il couvre les octets, les révisions concurrentes, 64 cues de 16 messages, huit sorties, les refus, la perte du moteur, les délais et les réponses croisées. Le pupitre réel relié au binaire optimisé dans un dossier fictif ne consulte que `MIDI STATUS`, `MCLIVE STATUS` et `MCVIEW` depuis ces deux fenêtres. Aucun inventaire de périphériques, port physique ni logiciel tiers n’intervient. La compatibilité avec une version ou un projet MadMapper donné reste à vérifier sur le poste de destination.
