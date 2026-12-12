# Arbre généalogique

Logiciel de généalogie pour Windows et macOS : l'arbre se construit à la main, avec de nombreuses
propositions tirées de l'open data (fichier des décès INSEE, noms et prénoms, catalogue des archives…).

Créé par Aurélien Lefebvre.

## Télécharger

Dernière version : onglet **Releases** à droite (fichier `ArbreGenealogique-windows.zip`,
`ArbreGenealogique-macos-arm64.zip` pour les Mac M1/M2/M3/M4, ou `ArbreGenealogique-macos-intel.zip`).
Dézippe puis lance l'application. Ensuite, les mises à jour s'installent depuis l'application.

Installation depuis les sources : voir `INSTALLATION.txt` (scripts `installer.bat` et `installer-mac.command`).

## Publier une nouvelle version

1. Mettre à jour `VERSION` dans `app/version.py` et ajouter une section dans `NOUVEAUTES.md`.
2. `git tag vX.Y.Z && git push origin vX.Y.Z`
3. GitHub construit les versions Windows et macOS et crée la release ; les applications installées
   la proposent au démarrage suivant.

Les données de l'utilisateur (arbre, photos) ne sont jamais dans ce dépôt : elles restent sur son ordinateur.
