# Nouveautés

## 4.16.0

- **Frise de tout l'arbre** (menu Outils) : une ligne de vie par personne, avec les mariages, les guerres et grands événements de l'histoire de France.
- Filtres : toutes les personnes ou seulement les ascendants (Sosa), tri par naissance, par nom ou par génération, recherche par nom.
- Les dates inconnues sont estimées et affichées en pâle ; un clic sur une ligne ouvre la fiche. Impression possible.
- La frise d'une seule personne reste disponible (bouton sur la fiche et menu Outils).

## 4.15.1
- Les liens et mentions vers les sites et logiciels de généalogie concurrents ont été retirés : seules restent les sources publiques (archives, INSEE, Mémoire des hommes, presse ancienne…) et les associations.
- Import et export GEDCOM inchangés : le format reste compatible avec les autres logiciels.

## 4.15.0
- Recherches sur le terrain, dans la page Actes à chercher :
  - « Où chercher ? » à côté de chaque commune : mairie (adresse, téléphone, courriel, horaires d'ouverture), archives communales et archives départementales (adresse, horaires, site), d'après l'annuaire officiel de service-public.gouv.fr et l'annuaire des services d'archives du ministère de la Culture, avec des conseils sur l'endroit où se trouvent les registres.
  - « Feuille de route terrain » : un PDF à emporter, avec les actes regroupés par lieu, les coordonnées et horaires de chaque mairie et service d'archives, des cases à cocher et de la place pour les notes.
  - « Courrier » sur les actes récents : une demande d'acte à la mairie pré-remplie, à copier ou à ouvrir dans la messagerie, avec le courriel de la mairie et le rappel des règles de délivrance.
- Les coordonnées sont gardées 30 jours pour fonctionner aussi hors connexion ; à vérifier par téléphone avant un déplacement.

## 4.14.0
- Page d'accueil au démarrage (et via le logo ou le bouton « Accueil ») : nombre de personnes, part de fiches sourcées, actes à chercher, personnes épinglées, dernières fiches ajoutées, anniversaires de la semaine, avancement de l'ascendance Sosa par génération, date de la dernière sauvegarde.
- Navigation : boutons « Précédente » et « Suivante » entre les fiches consultées, Alt + ← / → (et boutons latéraux de la souris). Raccourcis : Ctrl + F pour rechercher, Ctrl + N pour une nouvelle personne, Alt + Début pour l'accueil (liste dans Outils › Raccourcis clavier).
- Âges calculés sur la fiche : au décès, au mariage (et celui du conjoint), à la naissance de chaque enfant, avec une alerte en cas d'âge improbable ou d'événement après le décès.
- Personnes épinglées : ☆ sur la fiche, elles restent en haut de la liste et sur l'accueil.
- Affiche grand format (Outils, ou Imprimer / Exporter) : arbre d'ascendance ou éventail en A3, A2, A1 ou A0, sur une seule page PDF à confier à un imprimeur, avec titre et sous-titre, aperçu en direct ; les cases vides montrent les ancêtres à trouver.

## 4.13.0
- Numéros Sosa : sur une fiche, « Définir comme Sosa 1 » ; chaque ancêtre reçoit alors son numéro (père = 2 × n, mère = 2 × n + 1), affiché sur sa fiche avec le lien (« mère du père de… ») et la génération, et dans la liste des personnes. Les ancêtres présents plusieurs fois (implexe) ont tous leurs numéros.
- Recherche par numéro : tape « 13 » ou « sosa 13 » dans la recherche.
- Liste d'ascendance par Sosa (Outils, ou depuis la fiche) : classée par génération avec le nombre d'ancêtres trouvés sur le nombre possible, export PDF et impression.
- Les numéros Sosa apparaissent aussi sur le site web de l'arbre.

## 4.12.0
- Actes à chercher (bouton dans la colonne de gauche) : page listant tous les événements renseignés mais sans source, classés par département, commune et date, avec l'endroit où chercher (état civil ou registres paroissiaux aux archives départementales, catholicité, mairie pour les actes récents) et la table décennale à consulter. Filtres par département, type d'acte et lieu de recherche ; « Chercher » et « + source » sur chaque ligne ; la liste se met à jour dès qu'une source est ajoutée.
- Export PDF et impression de cette liste, avec une case à cocher par acte pour aller aux archives ou à la mairie.

## 4.11.0
- Saisie rapide d'un acte par IA (Outils, ou « Saisir un acte avec l'IA… » sur une fiche) : colle le texte de l'acte ou donne une image / un PDF. L'IA repère la personne, les parents, les époux et leurs parents, les parrains, marraines et témoins. Avant toute création, le logiciel cherche chaque personne dans l'arbre (nom, prénoms, âge, liens déjà connus) et propose de compléter la fiche existante : seuls les champs vides sont remplis, rien n'est écrasé. Les autres personnes sont créées et reliées (parents, union avec date et lieu du mariage), métiers et domiciles datés ajoutés, témoins enregistrés, source créée avec le texte, image de l'acte jointe. Tout est vérifiable avant validation et annulable.
- Site web de l'arbre (Outils) : un dossier avec une page index.html à ouvrir dans n'importe quel navigateur, plus un .zip à envoyer à la famille. Recherche, fiches avec photos, événements, famille, ascendance, notes et sources (au choix), option pour masquer les personnes probablement vivantes. En lecture seule et sans Internet.
- Apparence (Réglages) : thème clair, sombre ou selon le système, et taille du texte de 90 à 140 %.

## 4.10.0
- Transcription des actes manuscrits par IA (Google Gemini) : ajoute ta clé dans les Réglages, puis « lire le texte » › « Transcrire avec l'IA » sur un acte scanné. Transcription ligne par ligne (mots douteux marqués [?]) et informations lues (type d'acte, date, lieu, parents, parrain, marraine, témoins), avec ajout des parrains, marraines et témoins à la fiche.
- Rapports imprimables (Imprimer / Exporter) : fiche individuelle, fiche familiale (couple, parents, enfants), liste détaillée des descendants (dates, lieux, métiers, conjoints).
- Anniversaires (Outils) : naissances, mariages et décès d'aujourd'hui, des 7 ou 31 prochains jours, avec « il y a N ans » ; rappel du jour au démarrage (option dans les Réglages).
- Copie de sécurité dans un dossier synchronisé (OneDrive, Google Drive, Dropbox, iCloud) : choisi dans les Réglages ; à chaque démarrage, copie de l'arbre (10 dernières) et des nouvelles photos.

## 4.9.0
- Glisser-déposer : dépose une ou plusieurs photos, images d'actes ou PDF sur une fiche ou sur une personne de la vue famille ; choix « photos » ou « documents ».
- Recherche avancée (lien sous la recherche, ou Outils) : nom, prénom, sexe, années de naissance et de décès, commune et type d'événement, département, profession, avec ou sans photo, sans source, lien INSEE ; export du résultat en tableau CSV (Excel).
- Statistiques par branche (Outils) : 2 branches (parents) ou 4 (grands-parents) : nombre d'ancêtres, générations, plus ancienne naissance, âge moyen au décès, part sourcée, départements, communes, noms et professions, ancêtre le plus ancien.
- Lecture automatique du texte (OCR) d'une photo d'acte ou d'un PDF (« lire le texte » sur le document), avec le moteur de Windows ou de macOS, sans Internet ; texte modifiable, enregistré comme transcription ou dans une source. Efficace sur l'imprimé et le dactylographié, faible sur l'écriture manuscrite ancienne.

## 4.8.0
- Arbre complet interactif (bouton « Arbre complet ») : tout l'arbre sur une seule vue, disposé automatiquement génération par génération ; zoom à la molette, déplacement à la souris, bouton « tout voir » ; recherche d'une personne (mise en évidence et centrage) ; affichage de tout l'arbre ou seulement des ancêtres et descendants de la personne choisie ; clic sur une case pour ouvrir sa fiche ; enregistrement en image SVG.

## 4.7.0
- Fusion de doublons : bouton « Fusionner… » sur la fiche, menu Outils, ou bouton « Fusionner » sur les doublons du contrôle de cohérence. Les deux fiches côte à côte, choix de la bonne valeur champ par champ ; tous les liens (parents, conjoints, enfants, sources, photos, témoins, tâches) sont conservés. Annulable avec Ctrl+Z.
- Liste « à faire » : tâches par personne (à faire, demandé, trouvé, abandonné, prioritaire), vue d'ensemble dans Outils, ajout direct depuis « Chercher l'acte ».
- Livre de famille en PDF (Imprimer / Exporter) : couverture, sommaire par génération, une page par personne avec photo, chronologie, famille avec renvois, témoins, notes et sources ; ascendance (Sosa) ou descendance.
- Beaux-enfants : enfants du conjoint nés d'une autre union, affichés à part (pointillés) dans la vue famille et sur la fiche.
- Frise : demi-frères et demi-sœurs nommés comme tels.

## 4.6.0
- Remariages : les conjoints sont classés par date de mariage (« 1re union », « 2e union »).
- Ajout d'un enfant : choix de l'autre parent parmi les conjoints (ou « autre personne ou inconnu »).
- Vue famille : enfants regroupés par union (« avec Odile Codevelle », « avec Sylvie Martin ») et reliés au bon couple, une couleur par union.
- Demi-frères et demi-sœurs signalés (« demi-frère (même père) »).

## 4.5.0
- Frise chronologique d'une vie (bouton sur la fiche ou Outils) : naissance, baptême, mariages, naissances des enfants et des frères et sœurs, décès des proches, professions et domiciles, avec l'âge à chaque étape ; grands événements de l'histoire de France en arrière-plan (guerres, épidémies, changements de régime) ; tableau chronologique détaillé ; impression.

## 4.4.0
- Sources : sur chaque fiche, l'état de chaque information (naissance, baptême, mariage, décès, inhumation) — sourcée ✓ ou non ✗ — avec un bouton « Chercher l'acte » : texte de recherche à copier, conseils (registres paroissiaux avant 1793, actes de moins de 75 ans en mairie, tables décennales), lien vers les archives du département.
- Liste des personnes : filtre « fiches sans source », « naissance non sourcée », etc.
- Source INSEE ajoutée automatiquement quand une proposition est acceptée (date, commune et numéro d'acte de décès) ; ajoutée aussi aux personnes déjà liées.
- Témoins, parrains, marraines, déclarants : par acte, reliés ou non à une fiche de l'arbre ; la fiche de la personne reliée indique « Parrain de… ». Repris dans les exports et imports GEDCOM.
- Recensements (Socface) : années de recensement où chercher la personne.
- Cimetières : sépultures de guerre.

## 4.3.2
- Le numéro de version est affiché en bas de la fenêtre.
- Version de test de la mise à jour automatique.

## 4.3.1
- Mise à jour automatique (Windows) : corrige le blocage sur une fenêtre noire « find » pendant l'installation. L'application se ferme désormais complètement, l'attente est limitée à 30 secondes et la fenêtre n'apparaît plus.

## 4.3.0
- Lieux : la saisie d'une commune (naissance, baptême, décès, inhumation, mariage, domicile…) propose l'orthographe officielle avec le code postal, ex. « Montreuil-sur-Mer (62170) », via l'API de géocodage de l'IGN (ex-API Adresse). Hors connexion ou pour une commune disparue, les communes du fichier INSEE restent proposées.
- Propositions : boutons pour n'afficher que l'identité, le père, la mère, les frères, les sœurs ou les enfants.
- Propositions : recherche par prénom (ex. « Marcel ») dans toutes les propositions.
- Nouveau : propositions pour la mère, dès que son nom de jeune fille est saisi.

## 4.2.0
- Nouveau nom : « Mon arbre généalogique », affiché dans la fenêtre, la barre des tâches (Windows) et le menu (Mac).
- Vraie icône d'application (arbre d'ascendance vert et doré) pour Windows et macOS.

## 4.1.1
- Windows : correction du démarrage quand le zip téléchargé a été extrait avec l'Explorateur (erreur « Python.Runtime.dll »). L'application retire elle-même le blocage « fichier venant d'Internet ».

## 4.1.0
- Mises à jour automatiques : l'application vérifie au démarrage si une nouvelle version existe et l'installe en un clic (sauvegarde de l'arbre avant, retour à l'ancienne version en cas d'échec).
- Menu Outils > Rechercher une mise à jour ; option dans les Réglages.

## 4.0.0
- Annuler la dernière action (Ctrl+Z) et sauvegardes automatiques.
- Carte des lieux, vue éventail, statistiques, contrôle de cohérence, calcul de parenté.

## 3.0.0
- Fiche complète : nom d'usage, surnom, baptême, inhumation, mariages et divorces, professions et domiciles datés, sources détaillées, plusieurs photos et documents.
