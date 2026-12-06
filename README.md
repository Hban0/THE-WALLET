# THE WALLET 😈

Moteur de pronostics sportifs — socle technique expérimental, avec une première gestion privée des abonnements Telegram VIP.

## État

Le planificateur et la base SQLite fonctionnent. Aucun fournisseur de données sportives, modèle prédictif calibré, ou publication automatique de pronostics n'est encore opérationnel. **Aucune sélection ne doit être inventée.**

LE WALLET VIP est configuré comme un abonnement manuel de 15 € pour 30 jours. Cette phase n'encaisse et ne vérifie aucun paiement : un administrateur consigne une référence puis confirme hors du bot que le paiement a été vérifié. Aucun numéro de carte, code de sécurité, clé privée, phrase de récupération, ou secret de portefeuille ne doit être saisi dans le bot.

Aucune page publique de vente ou de paiement n'est fournie. N'ajoutez pas de revendication promotionnelle ou d'encaissement avant la revue juridique belge et la sélection des prestataires.

## Démarrage

1. Copier `.env.example` vers `.env` et renseigner les identifiants dans l'environnement du serveur (ne jamais les committer).
2. Installer les dépendances : `pip install -r requirements.txt`.
3. Tester un cycle : `python -m app.main --once`.
4. Démarrer le bot et le planificateur : `python -m app.main`.

Le cycle s'exécute tous les jours à minuit, fuseau Europe/Brussels. Sans fournisseur de données il consigne `no_provider_configured` et ne publie rien. La gestion VIP utilise SQLite dans `DATABASE_PATH`; conserver ce fichier et ses sauvegardes sur un volume persistant.

## Telegram VIP

- `TELEGRAM_BOT_TOKEN` : token du bot, fourni par BotFather.
- `VIP_CHANNEL_ID` : identifiant numérique du canal privé (souvent `-100…`). Le bot doit être administrateur et pouvoir gérer les demandes d'adhésion, exclure et réinviter des membres.
- `TELEGRAM_ADMIN_IDS` : identifiants numériques des administrateurs autorisés, séparés par des virgules.
- `DATABASE_PATH` : chemin de la base persistante.

Commandes membres : `/vip` affiche leur état; `/renew` consigne une demande de renouvellement manuel. Un utilisateur doit avoir démarré le bot pour recevoir les rappels privés.

Commandes administrateur (en message privé avec le bot) :

- `/record_payment <telegram_user_id> <card|crypto> <référence>` consigne un paiement en `pending_review`. La référence est un identifiant de reçu ou de transaction, jamais des données sensibles.
- Vérifier le paiement manuellement hors du bot, puis `/approve_payment <telegram_user_id>` active l'accès pour 30 jours. **L'approbation est une action administrative, pas une vérification automatique.**
- `/vip_list` liste les abonnements; `/cancel_vip <telegram_user_id>` annule; `/refund_vip <telegram_user_id>` consigne le remboursement et révoque l'accès.

Les demandes d'adhésion Telegram sont acceptées uniquement si l'abonnement est actif et non expiré. Les autres sont refusées. Une tâche horaire expire les abonnements, retire les membres expirés, et envoie un rappel quotidien pendant les trois derniers jours. Les échecs de révocation sont réessayés.

## Publications Telegram manuelles

Les paris sont saisis manuellement; le bot ne récupère pas encore automatiquement les matchs et n'invente ni cotes, ni analyses, ni résultats. Les modèles produisent des brouillons NORMAL (sélection) et VIP (marché, mise et note fournie). Aucune accroche de vente ou promesse de gain n'est générée.

Configurez `NORMAL_CHANNEL_ID` et `VIP_CHANNEL_ID` sur le serveur. L'envoi reste désactivé avec `TELEGRAM_PUBLISH_ENABLED=false`. Après revue de conformité, l'administrateur peut l'activer côté serveur. Pour chaque pari, il faut d'abord appeler `/preview_pick <id>`, vérifier les deux textes, puis confirmer avec `/confirm_publish <id>`; seul l'administrateur ayant prévisualisé le contenu peut le publier. Si l'envoi vers un canal échoue après l'autre, la commande mémorise le canal déjà livré et peut reprendre sans le renvoyer.

Commande de saisie en message privé avec le bot :

`/new_pick sport | événement | marché | sélection | cote décimale | mise % | analyse facultative`

Sports acceptés : football, basketball, tennis, hockey, baseball, american football, rugby et combat sports. Exemple : `/new_pick football | Équipe A - Équipe B | 1X2 | Équipe A | 1.85 | 1.0 | Note vérifiée à ajouter`. Cette note vient de l'administrateur; elle n'est pas produite par une analyse automatique.

`/set_pick_result <id> <won|lost|void> [note]` consigne le résultat manuellement. `/daily_summary` prépare en privé un bilan fondé uniquement sur ces résultats enregistrés et compte séparément les publications sans résultat saisi. Le bilan n'est pas publié automatiquement.

## API-Sports (connexion et connecteurs)

La clé se configure uniquement sur le serveur, dans son `.env` privé : `API_SPORTS_KEY`. N'ajoutez jamais sa valeur à Git, une commande partagée, ou un message. `API_SPORTS_BASE_URLS` associe un sport à son hôte API-Sports, par exemple `football=https://v3.football.api-sports.io`. Pour ajouter un autre sport, ajoutez son hôte officiel séparé par une virgule, uniquement si ce produit API est activé dans votre compte.

Vérifier sans afficher la clé : `python -m app.data.providers.api_sports --sport football`. Le client envoie la clé dans l'en-tête `x-apisports-key`, autorise uniquement les hôtes HTTPS `api-sports.io`, et limite les appels à GET. Les réponses sportives restent brutes : les schémas, calendriers, statistiques et couvertures varient par API. Cette connexion ne branche pas encore de rencontres au cycle quotidien et ne produit pas de pronostics.

## Tests

`pip install -r requirements-dev.txt && python -m pytest -q`

## Prochaines étapes

Brancher des fournisseurs autorisés de calendriers, statistiques et cotes; mesurer la qualité et la fraîcheur des données; construire des modèles par sport et les backtester; implémenter validation humaine et publication contrôlée; déployer sur une machine cloud avec volume persistant.

Les catégories de confiance ne garantissent aucun gain. Les mises en pourcentage de bankroll ne sont pas des probabilités.
