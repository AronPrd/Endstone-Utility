# Endstone-Utility

Plugin utilitaire pour serveur Endstone.

## Auto-update

Au chargement, le plugin interroge la derniere release GitHub. Si une version plus recente est disponible, le `.whl` est telecharge dans `plugins/` et applique au prochain redemarrage du serveur.

## Release

Pousser un tag `vX.Y.Z` declenche le build et la publication du wheel via GitHub Actions.
