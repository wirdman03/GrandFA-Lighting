# Vérifier une sauvegarde après deux coupures

Après chaque rattachement, ouvre **Sauvegardes** et choisis **Vérifier le dernier enregistrement en conduite**. Si la liaison retombe pendant cette vérification, recommence la lecture sur le pupitre rétabli. Aucun nouvel enregistrement ne part tout seul.

- **À vérifier** conserve le blocage de l’enregistrement en conduite. Une réponse tardive de la première liaison ne lève pas cette alerte.
- **Dernier reçu du moteur** décrit la dernière écriture connue de ce moteur. Même un succès ne permet pas d’attribuer cette écriture à une demande dont l’accusé a été perdu. Si le moteur a changé, il ne peut pas renseigner sur l’ancien.
- Si la révision actuelle est plus récente, vérifie le travail en mémoire avant de choisir **Enregistrer en conduite** pour le conserver. En cas d’échec, contrôle le journal principal et la copie précédente.

La réponse à une requête doit arriver **avant 2 secondes**. Le suivi automatique s’arrête **à 60 secondes** à partir du premier constat d’écriture en cours. Une réponse à l’échéance est périmée. L’expiration arrête le suivi et laisse le rédacteur terminer son travail. La vérification manuelle reste possible après rétablissement de la liaison.

Voir aussi [le suivi d’une écriture interrompue](recus-apres-coupure.md) et [la sauvegarde en conduite](enregistrement-conduite.md).

## Rejouer

Dans un dossier de test muni de `.tmp` et du moteur dans `target/release`, exécuter `python3 -B tests/live_save_interruptions.py -v`. Le test utilise des menus Tk retirés et une horloge simulée. Pour le scénario sur disque, le moteur écrit dans un dossier temporaire. Les deux interruptions sont simulées à la livraison des reçus sur le pupitre. Le contrôle compare aussi la copie précédente à la première version enregistrée.
