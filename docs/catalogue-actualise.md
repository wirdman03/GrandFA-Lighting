# Catalogue public et fiches locales

La fenêtre **OFL…** concerne Open Fixture Library. Les modes constructeur, les cellules livrées et les compléments QLC+ sont fournis avec GrandFA. Les imports de [fichiers QXF, GDTF ou JSON](bibliotheque-projecteurs.md) passent par **Fiches…**.

Dans **Patch → Insert New Fixtures → Library**, ouvre **OFL…**. **Vérifier maintenant** lit le catalogue public. **Auto** autorise une tentative à l’ouverture du sélecteur de projecteurs si la dernière remonte à au moins 24 heures. Ce réglage est propre à l’utilisateur, désactivé à l’installation. **Interrompre** met fin à l’attente locale et bloque l’application du résultat en retard. **Catalogue fourni** revient aux données livrées et désactive Auto. Il ne supprime pas les fichiers.

Lanterne interroge uniquement les hôtes HTTPS de [GitHub](https://docs.github.com/en/rest/commits/commits#list-commits) et codeload.github.com pour le [dépôt public Open Fixture Library](https://github.com/OpenLightingProject/open-fixture-library). Aucune connexion à un compte n’est nécessaire. Aucune fiche, donnée de spectacle, adresse DMX ou référence recherchée n’est envoyée. La connexion informe l’hébergeur de l’adresse IP et du client. Le téléchargement, la conversion et la relecture se font en dehors de la fenêtre graphique.

Le dossier `public-ofl` est placé à côté des réglages du pupitre. Les archives restent des données. Lanterne contrôle le format, la taille et la licence avant d’utiliser un nouveau catalogue. Deux emplacements et un manifeste protègent la dernière copie valide en cas d’interruption. Le contrôle de cohérence locale ne garantit pas la provenance en cas de remplacement simultané du manifeste et des données. La licence et les crédits restent dans les données d’origine. Les profils fournis et les quatre exemples SHEHDS restent disponibles hors ligne.

Une actualisation publique peut ajouter un modèle ou corriger la description d’un mode public. Elle ne remplace pas les profils de base, les fiches utilisateur ni les appareils du patch. Un nom ambigu ou un mode devenu illisible ne remplace pas un mode installé. Le spectacle garde son plan DMX. Pour changer un appareil, vérifie son mode physique et utilise explicitement le remplacement du patch.

Pour transporter une fiche personnelle, ouvre **Library → Fiches…**, choisis ses modes puis exporte le fichier. Sur l’autre poste, utilise **Fiches… → Importer**. Les fichiers personnels restent indépendants de la copie du spectacle. Le catalogue public ne certifie pas le matériel branché.

Les tests `fixture_ofl_import`, `fixture_ofl_update` et `fixture_catalog` emploient des données locales et un transport simulé. Aucune connexion n’est requise pour la suite de vérification.
