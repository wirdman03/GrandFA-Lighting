# Répétition vidéo à blanc

Après le relevé, **[Cibles communes](recouvrements-video.md)** rapproche les appels de plusieurs cues vers la même commande. Les valeurs différentes et les autorisations d’envoi sont indiquées séparément.

Dans **MadMapper → Répétition à blanc**, saisir une liste comme `1:1-8 2:3 4:1` puis **Examiner**. La limite est de 64 adresses distinctes. Un clic sur une ligne détaille la programmation de la cue, y compris les rangs non admis. **Effacer** retire le relevé de la fenêtre et annule les lectures encore à demander. L'ouverture n'émet aucune requête.

- **LINK MM** donne le numéro vidéo enregistré. Le détail indique si la passerelle OSC locale accepte les départs liés.
- **MAP** compte les paramètres admis sur les paramètres enregistrés. Le détail donne les indices, chemins, types et valeurs. Un paramètre sans contrat de cible n'est pas admis.
- **MIDI** indique le nombre de rangs admis sur le total. Chaque rang précise la sortie logique, sa génération si disponible, le canal et les octets. Une note ON puis OFF forme un seul rang.
- **?** indique une information d'admission indisponible. Une adresse lumière absente est distinguée d'une cue existante sans liaison vidéo.

Les lignes à contrôler sont surlignées. Le détail affiche la destination OSC si elle est connue. Le signal de double départ possible repère la coexistence de messages MIDI avec LINK MM ou le chemin OSC de départ par numéro. Deux départs OSC programmés sont aussi signalés. Une autre combinaison de paramètres OSC et de MIDI appelle une vérification manuelle. Seul le projet vidéo permet de déterminer les affectations réelles. Aucun numéro de note ou de programme n'est assimilé à un numéro vidéo.

## Parcourir les cues à vérifier

Quand une ou plusieurs cues sont surlignées, la rangée **Alertes** permet de passer directement de l’une à l’autre. Utiliser **‹** et **›**, ou **Maj+↑** et **Maj+↓** dans le tableau des cues. Le parcours suit l’ordre affiché et revient au début après la dernière alerte. Les flèches seules du clavier continuent à parcourir toutes les lignes.

Avec **Toutes**, le compteur indique la position de la cue sélectionnée parmi les cues à vérifier et la raison prioritaire de la colonne **Contrôle**. Le menu permet de cibler un motif sans déplacer la sélection. Il propose uniquement les motifs présents. Par exemple, choisir **Accès MIDI** puis **›** pour trouver la prochaine cue dont une commande MIDI est bloquée ou d’admission inconnue.

| Motif | Cues incluses |
|---|---|
| Accès OSC ou Accès MIDI | Au moins un rang de la famille n’est pas admis ou son état est inconnu. Accès OSC inclut LINK MM et MAP. Le détail donne chaque rang et son état. |
| Cumuls | Plusieurs départs OSC ou une combinaison OSC et MIDI à vérifier. En Conduite, ce motif inclut aussi les cues pour lesquelles plusieurs familles d’envois sont admises. |
| Répétitions | Plusieurs rangs de la cue pour une même cible. |
| Partages | Une cible de la cue est commune à plusieurs cues du relevé. |
| Absentes ou Sans liaison | L’adresse est introuvable, ou la cue existe et n’a ni LINK MM, ni MAP, ni rang MIDI. |

Chaque cue compte une fois dans **Toutes**, même si elle relève de plusieurs motifs. **— / 3** indique que les flèches parcourent trois cues et que la sélection actuelle est en dehors de ce parcours. Si la seule cue du parcours est déjà sélectionnée, les deux flèches deviennent inactives.

Les motifs s’appliquent aux déplacements entre alertes. Toutes les cues restent consultables, y compris depuis **Cibles communes**. Une adresse soulignée retrouve la cue et son rang même hors motif. **Examiner** réinitialise le parcours. Parcourir les alertes ne relit rien et n’autorise aucun nouvel envoi.

## Plusieurs rangs vers une même cible dans une cue

La colonne **Contrôle** indique combien de cibles reviennent au moins deux fois dans cette cue. Trois réglages du même paramètre comptent pour une cible répétée. Le bouton **Cibles communes** peut donc rester à zéro. Il compare les cues entre elles.

Sélectionner la cue. Le détail présente d’abord les écarts de type, de valeur ou de vélocité, puis les commandes identiques. Les numéros sont ceux de la programmation, y compris sur plusieurs pages MAP. Les chemins longs sont abrégés dans ce résumé et restent complets dans les lignes qui suivent. **Admis 2/3** signifie que deux rangs sur trois sont autorisés localement. Un écart dans la programmation peut coexister avec des rangs admis identiques. Une admission inconnue reste signalée.

- **Vidéo** réunit LINK MM et les MAP vers le même numéro de départ. Deux numéros différents peuvent produire l’alerte **Départs OSC multiples** sans répéter une cible. Le [regroupement du pont](mapper-bindings.md) concerne les départs admis vers le même numéro tant qu’aucun autre numéro admis ne les sépare.
- **OSC** compare le chemin exact, sa destination et les arguments à la précision du message. Deux impulsions identiques méritent aussi un contrôle. Une ligne sans destination établie peut être rapprochée de la seule destination connue pour cette cible dans cette cue. En présence de plusieurs destinations connues, seuls les rangs sans destination sont rapprochés entre eux.
- **MIDI** compare la sortie logique, le canal, la famille et le numéro. Une paire NOTE ON et OFF compte pour un seul rang. Une même valeur numérique de note, de contrôleur et de programme désigne trois cibles différentes.

Par exemple, une cue contient LINK MM 9, MAP 1 vers la vidéo 9, puis MAP 5 et MAP 21 vers `/x` avec deux valeurs différentes. Si les destinations concordent, **2 cibles répétées** invite à vérifier le départ et les valeurs de `/x`. Le relevé ne déclenche aucune action et ne prédit ni la réception ni l’ordre de traitement chez le destinataire.

## Portée du relevé

L'heure, la session moteur, la révision du spectacle et la génération OSC qualifient le relevé local. Ce relevé ponctuel ne vérifie ni connexion distante, ni réception, ni rendu. Relancer **Examiner** après une modification extérieure. Une perte de processus, un changement de révision ou une modification d'admission observée invalide l'affichage.

Les lectures privées du processus sont SHEET, MAPVIEW, MCVIEW, BRIDGE STATUS, BRIDGE MAPPED, MIDI STATUS et `MCLIVE STATUS <ticket> PLANS`. Chaque ticket est à usage unique dans la plage décimale de 19 chiffres commençant par 72. Quatre demandes peuvent être en attente, chacune limitée à trois secondes. Les états de passerelle, plans et sorties sont comparés en début et fin de lecture, hors compteurs de trafic. Les deux réponses privées sur les plans doivent fournir le même numéro d’armement pour chaque sortie. Une réponse historique non numérotée d’une autre fenêtre permet de repérer une contradiction sur les champs communs, sans modifier ces numéros. Des compteurs de trafic différents sont admis. Un plan annoncé valide doit aussi avoir des rangs sur la bonne sortie pour chaque cue examinée qu’il référence. Une dernière lecture MCVIEW contrôle la révision et la première cue. La comparaison de ces relevés ne garantit pas de détecter une modification momentanée entre deux observations.

Aucun chargement de catalogue, recensement de ports, envoi de données de conduite ou changement d'autorisation n'est demandé. La fenêtre ne suspend aucune conduite en cours.

## Quand deux vues donnent des indications différentes

Le volet MadMapper et la répétition autonome partagent la dernière révision du spectacle effectivement lue sur le moteur courant. Ils suivent aussi la génération de la passerelle OSC. Une modification de la cible ou des autorisations peut invalider un ancien accord. Le changement de compteurs de trafic seul ne l’annule pas. La fermeture puis la réouverture du volet n’effacent pas ces repères. Un autre moteur peut repartir d’une génération différente.

La répétition peut retirer une concordance devenue périmée. Pour confirmer une action du volet, Lanterne attend toujours le reçu de la commande et sa propre relecture. Un ancien reçu **Arrêt total** ne valide pas une nouvelle coupure. En cas de liaison perdue ou de doute sur la cible, relire l’état puis vérifier l’adresse avant d’armer les sorties.

Si **Conduite** et **Répétition à blanc** sont ouvertes ensemble, un relevé complet plus récent peut retirer le précédent. Cela vaut aussi à révision identique si un plan MIDI est remplacé, si une sortie change ou si un même paramètre OSC perd son autorisation. Une simple évolution du trafic ou une autorisation inconnue ne suffit pas. Chaque fenêtre conserve ses propres réponses. Après une coupure, les demandes restantes sont abandonnées. Relire manuellement les cues.

Le contrôle des retours croisés impose des retards et des duplications en simulation. Il couvre aussi le remplacement du moteur, le retour à une révision plus basse dans la nouvelle session et la reprise d’une édition normale. Ces essais ne confirment pas le rendu par MadMapper.

## Vérification de développement

Depuis la racine de la copie de travail, après compilation optimisée du moteur, exécuter `python3 -B tests/mapper_rehearsal.py` puis `python3 -B tests/mapper_rehearsal_changes.py` et `python3 -B tests/mapper_repeated.py`. Pour le parcours des alertes, exécuter `python3 -B tests/mapper_alerts.py`. L'essai sur double Tk masqué couvre les admissions, changements de génération, délais et sessions remplacées. Un moteur privé isolé vérifie 64 adresses, la pagination des paramètres et la conservation du journal et de la capture DMX.
