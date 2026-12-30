# Boîtiers DMX et pilotes

Dans GrandFA, ouvre **Sorties locales → Boîtiers DMX…** ou **F2 → Connector Configuration → Boîtiers DMX**. La recherche reste sur ton poste. Tu peux essayer un nom, une référence comme 70304 ou les filtres de marque et de liaison. Les variantes proches ont des fiches distinctes.

## Ce que fait le sélecteur

- **Testé sur Mac** concerne la sortie directe du DMX USB Pro 70304 en DMX, firmware 1.44. Lors des essais avec le moteur de la 11 et le pupitre de la 12, un PAR et une lyre SHEHDS ont répondu. Le blanc, le triangle et le rond bleu ont été reconnus sur la lyre. La découverte RDM reste à vérifier séparément.
- **Sortie intégrée** indique que GrandFA dispose du protocole et peut préparer la configuration. La compatibilité avec la révision de ton boîtier reste à essayer.
- **Via OLA** demande Open Lighting Architecture installé et configuré sur le poste. GrandFA prépare une ligne locale. Aucun installateur ou service OLA n’est lancé.
- **Après une sortie DMX** correspond à un répartiteur, un émetteur ou un accessoire côté projecteur. Choisis le boîtier qui délivre le DMX à l’entrée de la chaîne.
- **Via un émetteur PixLite** te propose uniquement les émetteurs associés au récepteur longue distance sélectionné.
- **Intégration à étudier** indique qu’aucune liaison exploitable n’a été établie pour cet usage. Une interface USB propriétaire ou une console qui émet de l’Art-Net peut nécessiter un autre logiciel.

**Préparer la sortie** ouvre la fenêtre du transport et peut lire l’état du moteur. Tu gardes la main sur la sélection du port, les adresses, l’enregistrement et l’armement. Un formulaire déjà modifié reste intact. La recherche n’ouvre aucun port et ne modifie ni le spectacle ni le boîtier.

## Raccorder un projecteur

Le boîtier transporte des niveaux DMX. Le [patch](patchbay.md) décrit les projecteurs. Fais correspondre l’univers, le mode et l’adresse de chaque appareil. Pour deux sorties d’un répartiteur, les adresses sont partagées. Une entrée de boîtier, une sortie de projecteur et le nombre d’univers indépendants sont trois caractéristiques différentes.

Avant d’armer, vérifie le câblage, l’absence d’autre émetteur sur la ligne, le mode de chaque port et les niveaux du spectacle. Une ligne à zéro peut déplacer une lyre. Prévois une coupure sur place et une zone de mouvement dégagée. L’arrêt du transport peut laisser le dernier état actif. Vérifie l’extinction sur place avant de déconnecter.

## USB direct

- **ENTTEC DMX USB Pro** utilise le protocole du boîtier à mémoire. Dans USB DMX, vérifie le port série du modèle 70304 et son sens. La version du firmware ne donne pas l’adresse d’une lampe.
- **ENTTEC Open DMX USB** utilise le signal généré par l’ordinateur. Le port et le pilote doivent accepter 250 000 bit/s, 8N2 et BREAK. Le nom FTDI à lui seul n’identifie pas le modèle.
- Pour une répétition sans câble, consulte le [guide USB du pupitre](usb-pupitre.md) et la [sortie Open DMX](usb-direct.md). Utilise le [pilote série recommandé par ENTTEC](https://support.enttec.com/dmx/usbdmx/install-ftdi-drivers) si le système en a besoin. Ne laisse jamais deux logiciels ouvrir la même interface.

## Réseau et pixels

1. Choisis le protocole que **le boîtier reçoit**. Le boîtier doit convertir les univers reçus dans le sens voulu. Sur un nœud MA, sélectionne son mode réseau standard. La session MA-Net et le déverrouillage de paramètres sont indépendants.
2. Renseigne le premier univers de GrandFA et le nombre d’univers consécutifs. **Copier le routage** donne la correspondance complète. Sur le fil, U1 devient Art-Net 0, tandis que U1 reste sACN 1. Le boîtier peut afficher des numéros décalés.
3. Pour plus de 16 univers, la liste près du bouton de préparation te permet de choisir une plage à la fois. Par exemple, un PixLite A4-S à 24 univers donne U1 à U16 puis U17 à U24. Vérifie et enregistre la première ligne avant de sélectionner la suivante. Une préparation ne réserve aucune des autres lignes. Le moteur accepte 16 lignes et 128 univers cumulés, destinations multiples comprises.
4. Dans [DMX réseau](net-dmx-ui.md), complète l’adresse IPv4 de la carte locale, le préfixe et l’adresse du destinataire. Les deux adresses doivent se trouver sur le même sous-réseau. Le brouillon propose un envoi unicast. Si le récepteur exige une diffusion sACN multicast, règle ce mode explicitement dans DMX réseau et vérifie les groupes et leur portée. Définis d’abord ton CID dans Identité sACN si nécessaire. La priorité proposée est 100.
5. Pour les contrôleurs [Advatek](https://www.advateklighting.com/products) et [CLENLED](https://www.clenled.com/controller/an804pro-artnet%26rdm-controller.html), règle aussi le type de ruban, l’ordre des couleurs, le premier canal et la capacité par port dans le contrôleur. Le calcul CLENLED prend 170 pixels RVB complets par univers. Revois cette valeur pour le RVBW et les puces à profondeur différente. Pour un projecteur DMX sur un PixLite Mk3, affecte la prise AUX en sortie à un seul univers.
6. Une fois la ligne vérifiée, l’enregistrement la laisse désarmée. Vérifie le destinataire puis décide séparément de l’armement. Une réponse RDM ou une détection automatique n’est pas nécessaire pour émettre des niveaux vers un projecteur correctement réglé.

## USB avec Open Lighting Architecture

Choisis **OLA** et copie le routage avant de préparer. Dans [la passerelle OLA](passerelle-ola.md), le trajet va de GrandFA à l’entrée Art-Net d’OLA sur la même machine, puis d’un univers interne d’OLA vers un port du pilote. Le mode local a été testé sur un banc Linux isolé avec des périphériques simulés. La disponibilité du greffon et du pilote dépend de la version et du système.

- Le [greffon série](https://docs.openlighting.org/ola/conf/ola-usbserial.conf.html) vise notamment l’ENTTEC Pro Mk2 et le LumenRadio Nova TX USB. Pour les deux prises du Mk2, prépare deux univers distincts du même Net et Sub-Net. Dans OLA, associe-les aux ports distincts proposés par le pilote. Pour U1 et U2, le calcul donne les univers internes 16 et 1. GrandFA n’ouvre pas les deux ports directement.
- Le [greffon USB](https://docs.openlighting.org/ola/conf/ola-usbdmx.conf.html) couvre notamment Eurolite PRO, PRO MK2 et l’ancien Sunlite USBDMX2. Vérifie la référence exacte. Pour le PRO MK2, la [notice du greffon](https://github.com/OpenLightingProject/ola/blob/master/plugins/usbdmx/README.md) décrit le paramètre eurolite_mk2_serial. Réserve ce choix à l’appareil identifié sur ton poste. Une détection FTDI générale pourrait prendre la place d’un autre pilote. Le PRO Cable reste une variante distincte.
- L’[alternative FTDI](https://docs.openlighting.org/ola/conf/ola-ftdidmx.conf.html) s’applique à l’Open DMX. Choisis une seule voie pour ce port, USB direct ou OLA.

## Partager un essai

Choisis le résultat et clique sur **Copier le retour**. Complète le modèle exact, le système, la version du pilote, le mode, les gestes et le résultat que tu as observé. Précise si tu as contrôlé le signal sur le boîtier, la lumière sur un projecteur ou seulement l’affichage du logiciel. Ne joins ni adresse IP, ni numéro de série, ni spectacle privé. Le texte va dans le presse-papiers et rien n’est envoyé automatiquement.
