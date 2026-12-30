# Reprendre la conduite sous Windows

Le bouton **Détacher** ou la commande `DETACH` ferme le pupitre après confirmation et laisse le moteur actif. En cas de fermeture brutale de la fenêtre, la reprise suit le même chemin. Rouvrir le **même dossier de spectacle**, avec le même compte Windows et le même exécutable. Le journal doit afficher le même PID. Le pupitre demande `STATUS` et reprend les valeurs du moteur. Vérifier l’état et la capture avant la prochaine commande. Un autre pupitre déjà connecté garde la main.

Utiliser **Enregistrer** avant de quitter. La fermeture avec arrêt confirmé envoie `QUIT` et termine le moteur. Si le moteur lui-même s’est arrêté, le prochain lancement ouvre une session vide. Choisir explicitement la sauvegarde à charger ou la récupération disponible. Le pupitre ne renvoie aucune commande interrompue. Si une commande complète a été reçue juste avant la coupure, son effet peut être présent même sans accusé de réception.

Pour lancer depuis les sources sur un poste Windows de bureau équipé de Rust, Python et Tk, utiliser un dossier existant, local et accessible en écriture.

```powershell
cargo build --offline --locked --release
py -3 -B ui/console.py
```

Choisir le dossier dans la boîte de dialogue. Une fois le moteur lancé, conserver le volume branché et le dossier en place. Éviter de déplacer ou de remplacer l’exécutable. Cette liaison n’installe aucun service, n’ouvre aucun port TCP et ne configure aucun démarrage automatique.

## Effets d’une déconnexion

- Les séquences et les fondus en cours restent dans le moteur. Les commandes momentanées maintenues sont relâchées par `RELEASE`. Le moteur coupe le pont OSC, les sorties réseau pilotées et la liaison MIDI avant d’accepter un nouveau pupitre. Une reprise demande de vérifier puis de réarmer explicitement les sorties voulues.
- Un seul pupitre peut lire et écrire. Une fenêtre figée mais encore connectée garde la main tant que le canal reste utilisable. Si nécessaire, fermer ce pupitre avant de reprendre. La perte d’une réponse ne vaut jamais autorisation de rejouer la commande.
- Si la session est verrouillée et inaccessible, vérifier le dossier, le compte, le fichier du moteur et l’état du premier pupitre. Ne pas effacer le verrou ni forcer un nouveau moteur dans ce dossier. Le verrou vide peut rester en place après un arrêt normal ou brutal.

## Identité et droits

Les deux côtés recalculent la même clé de dossier. Elle combine le GUID du volume local, son numéro de série sur 64 bits et les 16 octets de l’identité du dossier dans l’ordre transmis par Windows. Les deux derniers champs occupent respectivement 16 et 32 chiffres hexadécimaux, séparés du GUID et entre eux par un tiret. Le moteur refuse tout décalage entre la clé fournie et le répertoire courant. Le client rejette les partages UNC et les lecteurs réseau. Un pilote qui ne fournit pas ces identités ne permet pas cette reprise. Voir [l’identité de fichier Windows](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-file_id_info) et [le chemin final par GUID de volume](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-getfinalpathnamebyhandlew).

Le moteur ouvre `.lanterne-session.lock` dans le dossier en excluant le partage, sans tronquer ni supprimer le fichier. Un point de réanalyse ou un fichier non vide est refusé. Ce fichier ne contient aucune donnée du spectacle. Le processus garde le descripteur jusqu’à la sortie. Le noyau le libère aussi après une panne. Des lancements simultanés peuvent démarrer plusieurs candidats très brièvement, un seul obtient le verrou. Ce dispositif couvre les sessions `--local-session`. Les outils directs et les autres éditeurs ne participent pas au verrouillage. Les modes d’ouverture et de partage suivent [CreateFileW](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew).

L’adresse est construite exclusivement sous `\\.\pipe\Lanterne-v1-` avec la clé validée. Le moteur impose une première instance unique et `PIPE_REJECT_REMOTE_CLIENTS`. Le descripteur de sécurité contient une liste de droits protégée avec une autorisation pour le seul SID du compte du processus. Le masque `0x0012019b` exclut la création d’autres instances. Le client utilise les droits individuels de lecture, écriture, consultation des attributs et synchronisation. Il refuse l’usurpation de son identité par le serveur avec `SECURITY_SQOS_PRESENT` et `SECURITY_ANONYMOUS`. Ces choix s’appuient sur [la sécurité des canaux nommés](https://learn.microsoft.com/en-us/windows/win32/ipc/named-pipe-security-and-access-rights) et [CreateNamedPipeW](https://learn.microsoft.com/en-us/windows/win32/api/namedpipeapi/nf-namedpipeapi-createnamedpipew).

Avant d’émettre, le client demande au noyau [le PID du serveur](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-getnamedpipeserverprocessid), compare [son exécutable](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-queryfullprocessimagenamew) au fichier choisi et vérifie le SID de son [jeton de processus](https://learn.microsoft.com/en-us/windows/win32/api/securitybaseapi/nf-securitybaseapi-gettokeninformation). Il exige ensuite la ligne exacte `LANTERNE/1 <PID>` terminée par LF. La clé sert à identifier le dossier. Un programme exécuté avec le même compte dispose des mêmes droits locaux. Ce mécanisme ne protège ni contre un compte déjà compromis ni contre un administrateur de la machine.

### Rattacher un client à une session connue

Un outil qui possède déjà l’identité d’une liaison peut exiger le même moteur sans autoriser de lancement. Conserver le PID et la clé de la liaison vérifiée pendant que le moteur reste en vie.

```python
from supervisor_windows import Connection

pid, key = client.pid, client.key
client.detach()
client = Connection(engine, directory, expected_pid=pid, expected_key=key)
```

Un `expected_pid` entier entre 1 et 4 294 967 295 interdit tout démarrage, même en cas de disparition du canal. Les options de lancement sont refusées dans ce mode. Si la clé précédente est fournie, le dossier doit correspondre dès le départ. Le client applique les contrôles du SID et du fichier, exige le PID demandé et la salutation concordante puis vérifie de nouveau l’identité du dossier avant de rendre la liaison utilisable. Aucun ordre ne part pendant ces vérifications. L’attente bornée d’un canal occupé ne permet aucun lancement de remplacement.

Le bouton [Rattacher](reconnexion.md) utilise ce mode et vérifie en plus la marque de vie `LOCALID` du moteur. L’appel Python seul se limite aux identités du canal, du dossier et du processus. Le démarrage normal du pupitre, qui ne conserve pas le PID à sa fermeture, reste capable de créer une session vide si le moteur a quitté. Un PID peut être réutilisé après l’arrêt d’un processus. Les essais de rattachement conservent le descripteur du processus lancé et vérifient qu’il reste actif. Le couple PID et clé ne constitue pas un identifiant durable de démarrage.

## Transport et limites

- Le serveur Rust emploie un fil dédié aux commandes et aux trames d’affichage. Le rendu n’attend jamais la lecture du pupitre. Les trames d’un ancien rattachement sont écartées. Les réponses et les trames complètes sont écrites dans l’ordre.
- Le flux est en UTF-8, une commande par ligne de 65 536 octets au plus, LF compris. Le serveur oublie toute ligne incomplète à la coupure. Une ligne trop longue ou de l’UTF-8 invalide ferme la liaison. Le lecteur Python rejette aussi les réponses mal formées et borne chaque ligne à 8 Mio.
- Le client attend au plus 4 secondes au démarrage, avec une courte tolérance de 350 ms pour un canal encore occupé après détachement. Le moteur demande l’annulation d’une écriture bloquée après 250 ms et le pupitre après 750 ms. Le client et le serveur attendent ensuite la fin effective de l’opération avant de libérer ses tampons. Ces délais ne bornent pas la durée d’une commande, d’un accès disque ou d’une annulation par Windows.
- Les opérations utilisent des événements distincts et `OVERLAPPED`. Le serveur traite le cas où le client s’est connecté avant [ConnectNamedPipe](https://learn.microsoft.com/en-us/windows/win32/api/namedpipeapi/nf-namedpipeapi-connectnamedpipe). Après [CancelIoEx](https://learn.microsoft.com/en-us/windows/win32/api/ioapiset/nf-ioapiset-cancelioex), les deux côtés attendent [GetOverlappedResult](https://learn.microsoft.com/en-us/windows/win32/api/ioapiset/nf-ioapiset-getoverlappedresult). Le serveur [déconnecte le canal](https://learn.microsoft.com/en-us/windows/win32/api/namedpipeapi/nf-namedpipeapi-disconnectnamedpipe) sans vidage bloquant.
- L’exécutable est détaché de la console avec les [options de création Windows](https://learn.microsoft.com/en-us/windows/win32/procthread/process-creation-flags). La survie à une fermeture de session Windows, à l’arrêt de la machine ou à une politique d’entreprise qui termine les processus enfants n’est pas garantie.
