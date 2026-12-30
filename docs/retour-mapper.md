# Comparer une cue aux valeurs OSCQuery publiées

Si tu changes de séquence, fermes la fenêtre ou recharges le spectacle au moment où le serveur répond, vérifie la [validité du catalogue](catalogue-osc-conflit.md) avant d’admettre d’autres paramètres.

**Relire via OSCQuery** compare les paramètres enregistrés dans une cue à un relevé ponctuel du serveur choisi. Cette lecture ne lance aucune cue, n’active aucun paramètre et ne transmet aucune correction.

Une concordance signifie que **la valeur publiée correspond à la valeur attendue**. Elle ne prouve ni la réception d’un datagramme, ni l’exécution d’une commande, ni l’apparition d’une image. Un autre opérateur, une automatisation ou une autre cue ont pu produire la même valeur. Un serveur peut aussi conserver une ancienne valeur.

## En conduite

1. Dans [Liaison OSC et catalogue](mapper-link-ui.md), lire le catalogue de l’adresse IPv4 numérique choisie, vérifier le nom annoncé et les ports HTTP et UDP, puis confirmer la cible. L’état **Cible prête** suffit pour lire. Une cible déjà armée peut également être consultée.
2. Dans [Paramètres de cue](mapper-bindings.md), ouvrir une cue possédant entre 1 et 32 lignes enregistrées. Le relevé porte sur toutes les lignes, indépendamment du choix de la prochaine activation et des admissions actuelles.
3. Choisir **Relire via OSCQuery**. Contrôler le numéro de ligne, son chemin, l’attendu, le relevé et son âge. Plusieurs lignes vers le même chemin donnent des comparaisons distinctes avec la même valeur publiée.
4. Utiliser **Masquer les concordances** pour examiner uniquement les écarts et les résultats non vérifiés. Sélectionner une ligne pour lire le chemin et les valeurs en entier. **Toutes les lignes** rétablit la liste et **Relire maintenant** demande un nouveau relevé.
5. En cas d’écart, vérifier la cible, le projet et les réglages avant toute nouvelle action. Un chemin contenant `selected` dépend de la banque ou de la surface sélectionnée au moment de la lecture. La sélection peut avoir changé depuis le départ.

Le relevé reste ponctuel tant que tu n’as pas demandé **Suivre 60 s**. Ni le relevé ni le suivi ne renouvellent la validité du catalogue de commande. Les admissions déjà présentes dans le moteur restent en place. Si une ancienne autorisation est devenue inadaptée, la couper explicitement dans le pupitre.

### Si le pupitre traite une réponse tardive

Le pupitre contrôle les trois secondes de chaque demande locale dès la réception de l’accusé ou de la page, même si l’interface a pris du retard. Une page tardive interrompt la lecture de la cue. Un accusé de passerelle tardif ou le dépassement du délai de vérification d’une édition avec admissions retire l’accord local. **Couper puis relire** ne lance aucune lecture HTTP sur une confirmation tardive.

Une commande déjà transmise peut avoir été appliquée. Vérifie **État** avant toute nouvelle demande. **Arrêt total** reste disponible si le moteur est joignable. Le pupitre ne renvoie aucune écriture de lui-même.

## Suivre les écarts pendant une minute

Après un relevé, choisir **Suivre 60 s** dans la fenêtre des valeurs. Cette action ne demande aucun armement. Elle laisse la cible et les paramètres de la cue inchangés. La fenêtre doit disposer d’au moins une ligne comparable. Toutes les autres lignes doivent aussi être comparables ou être des impulsions compatibles. Une méthode en écriture seule dépourvue de valeur lisible permet le diagnostic ponctuel et empêche le suivi.

- **Suivi** indique le temps écoulé depuis ce geste et le nombre de nouveaux relevés complets. Le relevé déjà affiché sert de référence. Il ne compte pas parmi les nouveaux relevés.
- **Relevé** donne l’âge de la dernière mesure affichée. Pendant la lecture suivante, les valeurs précédentes restent visibles avec leur âge. Dès cinq secondes, **Relevé ancien** apparaît en jaune. Ce seuil additionne l’intervalle minimal de deux secondes et les trois secondes accordées à la remise du résultat. Le compteur ne permet pas de dater le contenu vidéo.
- **Écart** et **Retour** indiquent la première ligne concernée et le premier instant d’observation de chaque changement. Un écart déjà présent au départ est repéré à zéro. Si plusieurs lignes changent ensemble, le premier numéro apparaît dans le bilan.
- **Historique** remplace le tableau par les huit derniers changements, du plus récent au plus ancien. Chaque ligne regroupe les nouveaux écarts et les retours à concordance d’un même relevé. Sélectionner une ligne pour lire les listes complètes. Le numéro zéro indique la référence de départ si elle comportait des écarts. **Valeurs** revient au tableau.

Par exemple, la ligne 2 diffère dès le premier relevé. Trois secondes après le lancement du suivi, la ligne 2 concorde et la ligne 7 diffère. L’historique montre à cet instant la ligne 7 dans les écarts et la ligne 2 dans les retours. Si la valeur de la ligne 7 varie encore en restant différente, le tableau s’actualise sans ajouter de changement d’état. Les impulsions n’entrent dans aucun de ces comptes.

**Les temps affichés mesurent l’observation locale.** Ils ne fournissent aucun accusé de réception OSC et ne mesurent pas le délai optique. Un changement entre deux relevés peut passer inaperçu. Un retour à concordance peut provenir d’une autre commande. Seule une mesure indépendante sur le rendu permet de qualifier la latence vidéo.

### Arrêts et limites

**Arrêter** met fin au suivi. Le suivi s’arrête aussi au bout de 60 secondes ou au masquage de la fenêtre, de la cue ou de la passerelle. Le dernier relevé et l’historique restent consultables tant que leur contexte est valable. Les données ne sont inscrites dans aucun journal. Une autre relecture, un nouveau suivi ou la fermeture remplace ou efface ce bilan. Afficher de nouveau la fenêtre ne redémarre rien.

Une modification de la cue, de la révision, de la cible ou du contrat, un changement de moteur, une erreur HTTP ou une valeur devenue illisible arrêtent le suivi et effacent les données affichées. Une confirmation du serveur arrivée à expiration interrompt aussi le suivi, même avant la fin de la minute. Vérifier la destination et demander une nouvelle lecture pour reprendre. Aucun échec n’entraîne de nouvelle tentative automatique.

Un seul travail HTTP peut être en cours, y compris la lecture du catalogue de la passerelle. Le suivi attend au moins deux secondes après la fin du relevé précédent, y compris le relevé de référence. Si le serveur répond lentement, la fréquence diminue sans rattrapage. La minute permet au maximum 30 nouveaux relevés.

Pendant le suivi, **Relire maintenant** reste indisponible. Pour reprendre la main, choisir **Arrêter**. Dans la passerelle, **Lire** donne la priorité à l’actualisation explicite du catalogue. Ce clic interrompt le suivi et efface le relevé, même si une réponse attendait déjà son affichage. Si la requête précédente occupe encore le lecteur, la fenêtre le signale. Attendre la fin du travail en cours et appuyer à nouveau sur **Lire**. Aucune demande n’est mise en attente.

La dernière révision connue reste associée à la connexion locale au moteur, même après fermeture et réouverture du volet ou de la passerelle. Seul ce numéro est conservé sur la connexion. Rouvrir une fenêtre ne reprend aucun relevé ni suivi. Rouvrir la passerelle elle-même exige une nouvelle confirmation de cible. Fermer seulement le relevé ne modifie aucune autorisation de la passerelle restée ouverte.

Lors d’un changement de connexion au moteur, même à adresse, numéro de processus et génération identiques, une ancienne confirmation ne permet ni lecture de cue via HTTP ni armement. Le nouveau moteur peut repartir à une révision inférieure. Utiliser **État**, vérifier la cible, la confirmer de nouveau et rouvrir la cue. **Arrêt total** reste accessible en priorité si le moteur est joignable.

Avant une [correction groupée de chemins](mapper-remap.md), fermer la fenêtre de retour. Une correction signalée par le moteur rend caducs les résultats de l’ancienne révision, y compris si la sauvegarde automatique signale un échec après application. Dans ce cas, vérifier la sauvegarde puis rouvrir la cue pour contrôler le résultat. Ne pas répéter la correction sur la seule foi de ce message d’erreur.

## Interpréter le relevé

| État | Signification |
| --- | --- |
| Concordante · `MATCH` | Valeur publiée de même type et égale après conversion au format OSC. |
| Différente · `DIFFERENT` | Valeur publiée valide différente de l’attendu. |
| Chemin absent · `MISSING` | Méthode introuvable à cette adresse exacte. Aucune recherche d’un éventuel nouveau nom. |
| Non lisible · `UNREADABLE` | Écriture seule, champ `VALUE` absent, illisible, hors type ou hors de la plage ou des choix publiés. |
| Contrat modifié · `CHANGED` | Contrat différent depuis le début de la lecture, identifiant de contrat absent ou incompatible avec la ligne ou la méthode. |
| Hôte incohérent · `HOST` | Identité HTTP ou OSC absente, incohérente ou différente. Une ligne visant un autre couple IP et port UDP reçoit aussi cet état. |
| Impulsion non vérifiable · `IMPULSE` | Une impulsion compatible ne fournit aucun état persistant à comparer. |

Seuls les deux premiers états exposent une valeur observée. Un échec de la lecture HTTP de l’arbre entier termine la demande en erreur. Le lecteur ne réutilise pas les anciennes valeurs en cache. Un changement d’identité masque toutes les valeurs de la réponse. Pour le même hôte, le contrat est vérifié séparément pour chaque ligne. Par exemple, la disparition du droit de lecture est un changement de contrat. Une méthode déjà enregistrée en écriture seule est non lisible.

Le relevé conserve les entiers signés sur 32 bits, les booléens et le texte ASCII imprimable. **Zéro, faux et la chaîne vide sont trois valeurs valides et distinctes.** Les espaces et la casse d’un texte comptent. Le changement de balise booléenne `T` ou `F` conserve le type booléen. Un nombre décimal est comparé après arrondi en flottant binaire 32 bits, sans seuil de tolérance. Ainsi, pour l’attendu `0.3`, la publication `0.300000012` concorde et `0.30000004` diffère. Les deux zéros du format flottant sont numériquement égaux.

La méthode relue doit conserver le chemin, le type, les droits, les bornes, les choix, l’unité, le type étendu et l’exigence de livraison. Les bornes sont comparées avant arrondi. Le texte descriptif, l’ordre d’une liste de choix et la valeur instantanée peuvent changer. Le contrôle reprend aussi le [contrat Q1 de la ligne](mapper-bindings.md#identifiant-de-contrat-q1), qui associe l’index, le type et l’argument attendu à l’hôte et à la méthode. Une ligne modifiée ou ancienne sans contrat ne donne aucune concordance.

Les résultats non vérifiés sont les lignes sans valeur comparable. Dans le bilan, seule une valeur observée valide et différente compte comme écart. Une impulsion ou un contrat modifié ne comptent jamais comme concordance.

## Origine et âge

L’âge, en secondes, est compté depuis le départ de la requête concernée sur l’horloge monotone locale. Il inclut l’attente du réseau et du traitement. Ce compteur ne renseigne pas sur le moment où MadMapper a calculé ou mis à jour ses données. Les temps des changements dans l’historique partent du lancement du suivi et s’arrêtent à la fin de chaque comparaison locale.

La demande conserve l’adresse de cue, son identité, la révision du spectacle et toutes les lignes, ainsi que les contrats pertinents au départ. Elle conserve aussi l’état de la passerelle, la génération confirmée, l’identité du catalogue et son instant de lecture. Un changement de contexte local invalide le rattachement du résultat à la vue. Une confirmation de catalogue âgée de cinq minutes ou plus exige une nouvelle vérification. Le mode manuel reste exclu.

Chaque relevé effectue au plus deux GET depuis [le lecteur de catalogue](catalogue.md), vers `/` puis `/?HOST_INFO` sur le même couple IP et port **HTTP** confirmé. Il n’utilise ni DNS ni redirection ni découverte. Il n’ouvre aucune sortie OSC. Les deux lectures partagent un délai réseau de deux secondes. Un résultat remis au pupitre trois secondes ou plus après la demande est écarté. L’abandon de la lecture revient immédiatement. Dès la première lecture ponctuelle et pendant tout le suivi, le lecteur vérifie l’annulation et les échéances avant chacun des GET. Une opération HTTP déjà engagée peut encore finir sous son délai, sans publier son résultat.

Ces deux GET ne constituent pas un instantané atomique du serveur. L’identité obtenue par HTTP reste déclarative. Un serveur ou un projet remplacé qui reproduit les mêmes métadonnées peut passer inaperçu.

## Contrat Python hors écran

Le module `ui/mapper_feedback.py` ne dépend pas de Tk. La préparation et la comparaison d’un catalogue fourni sont indépendantes du réseau. Les objets `Request`, `Observation` et `Report` sont immuables.

~~~python
from ui import mapper_feedback as fb

# Une fois lors du geste explicite, après vérification de la vue.
req = fb.request(snapshot, source, status, bound, authorized_generation, read_at)
job = fb.start(req, gate=WORKER)
~~~

Les arguments sont la vue complète `mapper_bindings.Snapshot`, le catalogue de référence, l’état du moteur, la destination locale confirmée, sa génération et l’instant initial de lecture du catalogue. `WORKER` est le sémaphore partagé avec la lecture du catalogue dans `MapperLink`. Un second départ concurrent échoue immédiatement. Le lecteur n’accepte aucune adresse HTTP indépendante en paramètre.

- `job.poll()` rend la main immédiatement. Il renvoie `None` tant que la lecture est en cours, puis une seule fois un `Report` ou une erreur `ValueError`. Après remise du résultat, erreur ou `job.cancel()`, il renvoie toujours `None`.
- `report.matches(snapshot, source, status, bound, authorized_generation, read_at)` contrôle les données **locales actuelles**. Reconstituer les arguments depuis le pupitre avant d’afficher la réponse. Un contexte local toujours valable permet d’afficher un diagnostic `HOST` ou `CHANGED` reçu du serveur. Une perte de contexte impose d’écarter le relevé.
- `report.request.started`, `report.finished` et `report.age()` utilisent la même horloge monotone. `report.rows` est un tuple dans l’ordre des indices, y compris les indices non consécutifs. Chaque élément donne `binding`, `state`, `observed` et `reason`. Lire l’attendu avec `binding.value` et le libellé avec `fb.LABELS[state]`. Vérifier `observed is not None` pour conserver les valeurs nulles valides.
- `fb.compare(req, fresh_catalog, now=instant)` permet une comparaison sur un catalogue déjà fourni. Un instant simulé peut également être passé à `request`, `age` et `matches`. Une horloge antérieure à la demande ou un délai atteint invalident la comparaison.

Pour une observation temporaire, `watch = fb.Watch.begin(report)` fixe la référence après vérification locale par `report.matches(...)`. L’objet est immuable et ne démarre aucun traitement. `watch.next_read` indique le prochain départ possible et `watch.cutoff` la première des deux échéances, fin de minute ou expiration de l’identité. La vue contrôle à nouveau le contexte avant chaque travail `fb.start(req, gate=WORKER, until=watch.cutoff)` et avant de publier le résultat. `watch = watch.record(report)` accepte une observation complète et vérifiée. Le compteur `watch.samples` et les transitions `watch.history` sont calculés à partir de ces observations. Chaque transition conserve uniquement le numéro du relevé, le temps écoulé et les indices des lignes concernées.

## Références et essais

La proposition OSCQuery expose les droits de lecture et d’écriture ainsi que les valeurs publiées. [OSCQuery Proposal de Vidvox](https://github.com/Vidvox/OSCQueryProposal) Les types numériques et les balises booléennes ou sans argument suivent le format OSC. [Spécification OSC 1.0](https://opensoundcontrol.stanford.edu/spec-1_0.html) Lanterne interprète la balise `I` comme une impulsion pour ce profil.

`python3 -B tests/mapper_feedback.py` vérifie les comparaisons, les contrats, les changements d’identité, les délais, les annulations et les requêtes HTTP. Le banc utilise des doubles en mémoire et un répondeur sur des ports éphémères privés de `127.0.0.1`. Aucun essai n’a interrogé une instance de MadMapper ou un équipement réel.

`python3 -B tests/mapper_watch.py` contrôle la minute en temps simulé, les 32 lignes d’une cue, l’historique, les changements de contexte et la fermeture de la vue Tk masquée. Des réponses HTTP sur `127.0.0.1` vérifient notamment l’arrêt entre les deux GET, le refus des requêtes simultanées, la libération du lecteur et l’absence de relance après échec. `python3 -B tests/mapper_review_ui.py` vérifie la relecture ponctuelle depuis le pupitre.

### Régressions du retour OSCQuery

Les contrôles de `tests/mapper_watch.py` couvrent en particulier ces trois situations.

- **Révision remplacée.** Un accusé `MAPCHANGE`, une erreur de sauvegarde après application, un état du moteur ou une page acceptée par la revue multi-cues révèle une nouvelle révision. Le pupitre interrompt le lecteur et son minuteur, efface les valeurs et refuse la page précédente. Le bandeau transmet aussi la révision de chaque retour `DESKVIEW` accepté pour la connexion et les deux pistes en cours. Une nouvelle révision invalide les lectures partielles, sans émettre de commande ni relancer l’observation. Les réponses tardives, mal formées ou sans requête correspondante sont ignorées. Un accusé reçu entre deux ouvertures de cue protège aussi l’ouverture suivante. Un double simule le remplacement du moteur, le refus de l’ancien accord et une nouvelle confirmation explicite pour la nouvelle connexion. Il vérifie aussi la coupure prioritaire et la libération des anciennes fenêtres.
- **Deux lecteurs.** L’actualisation du catalogue arrive pendant le travail HTTP ou après la libération du lecteur, avant l’affichage de la réponse. Le premier relevé est abandonné dans les deux cas. Une lecture manuelle du relevé ne peut pas se superposer au suivi.
- **Annulation dès le premier relevé.** Le serveur local retient sa réponse à `/`. Si le volet est fermé, la révision remplacée ou le délai atteint avant de libérer cette réponse, il ne reçoit aucune demande `/?HOST_INFO`. Le test hors écran vérifie aussi le contrôle d’annulation transmis au lecteur, avant et après utilisation.

Une cue de 32 chemins distincts vérifie que deux GET suffisent pour un relevé complet. Un écart de la dernière ligne est visible. Une valeur hors type à la même ligne interrompt ensuite le suivi entier. Les contrôles emploient une horloge simulée et un pair HTTP local. Ils ne qualifient ni le réseau de spectacle ni le rendu de MadMapper.

### Après interruption d’une revue

Une notification de révision antérieure à celle déjà lue sur la même connexion ne ferme plus le suivi et ne relance aucune lecture de cue. Une nouvelle révision interrompt toujours le suivi. Les chargements de spectacle et les erreurs de sauvegarde après application gardent leurs contrôles. Si le moteur est remplacé, la [revue multi-cues](mapper-plan.md) peut rester ouverte. Vérifie l’état, confirme de nouveau la cible puis relance la revue. Le nouveau moteur possède son propre compteur de révision. Les pages de la lecture abandonnée ne valent pas réponse à la suivante.

Le banc masqué `python3 -B tests/mapper_watch.py Bridge` vérifie notamment ces cas avec deux processus simulés de même numéro, une cue au millième et une réponse OSCQuery en attente de traitement.
