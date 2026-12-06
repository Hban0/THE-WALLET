# État d'implémentation

## Fonctionnel dans le socle
- Planification quotidienne à minuit, heure Europe/Brussels
- Schéma SQLite (cycles, matchs, pronostics, résultats)
- Calcul des probabilités implicites et espérance de valeur
- Contrôle minimum de qualité des données
- Bot Telegram optionnel : /start, /status, /preview
- Docker et tests unitaires
- Gestion LE WALLET VIP à 15 € pour 30 jours, activation manuelle
- Enregistrement d'un paiement carte/crypto comme pending_review, sans traitement ni vérification automatique
- Demandes de jonction Telegram acceptées seulement pour les abonnements actifs
- Expiration, révocation avec réessai, rappels de renouvellement manuel
- États pending_payment, pending_review, active, expired, cancelled et refunded
- Journal d'audit des paiements consignés, décisions et actions d'accès
- Contrôle administrateur via TELEGRAM_ADMIN_IDS et canal configuré via VIP_CHANNEL_ID
- Configuration sécurisée API-Sports via API_SPORTS_KEY et hôtes séparés par sport
- Client API-Sports GET, vérification /status et validations HTTP mockées
- Saisie manuelle de paris pour huit sports avec brouillons NORMAL et VIP
- Prévisualisation enregistrée et validation par le même administrateur avant publication
- Envoi des deux canaux configurable, désactivé par défaut, avec reprise partielle idempotente
- Résultats saisis manuellement et bilans quotidiens qui excluent les résultats inconnus

## Non implémenté
- Collecte de données sportives réelles
- Modèles de prévision calibrés par sport
- Vérification des compositions et blessures
- Suivi des cotes et publication automatique
- Déploiement cloud
- Paiement carte ou crypto en direct, page de vente, ou validation automatique
- Revue juridique belge avant encaissement ou messages promotionnels publics
- Adaptateurs normalisés fixtures/statistiques/cotes par sport et branchement du pipeline quotidien
- Génération automatique de pronostics à partir des données API-Sports

Sans fournisseur, les cycles enregistrent no_provider_configured et produisent zéro sélection.
