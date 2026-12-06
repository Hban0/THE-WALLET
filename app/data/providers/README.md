# Fournisseurs de données

Un client HTTP API-Sports est disponible dans `api_sports.py`. La clé vient uniquement de `API_SPORTS_KEY`; le nom des sports et leurs hôtes indépendants sont configurés via `API_SPORTS_BASE_URLS` (par exemple `football=https://v3.football.api-sports.io,basketball=https://v1.basketball.api-sports.io`). Seuls les comptes qui ont accès à ces APIs peuvent les utiliser.

Lancez `python -m app.data.providers.api_sports --sport football` pour tester l'accès à `/status` sans afficher la clé. Cette vérification n'importe aucune sélection, ne lit pas de match et ne branche pas encore le fournisseur au cycle de production. Le client actuel expose les réponses GET brutes; les adaptateurs propres à chaque sport doivent convertir les réponses en contrats `Fixture` et `DataCoverage` après validation des champs et de la couverture disponibles.

Les API-Sports ont des hôtes et schémas distincts selon le sport. Respecter les quotas, licences et conditions d'utilisation de chaque produit activé. Ne jamais présenter des cotes, statistiques, compositions ou blessures absentes comme disponibles. Chaque futur adaptateur devra exposer la couverture et la fraîcheur des données, et les prédictions resteront désactivées tant que ces contrôles ne sont pas validés.
