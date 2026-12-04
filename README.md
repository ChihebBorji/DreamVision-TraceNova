# TraceNova — Detect. Trace. Resolve.

Nuit de l'Info 2026 · Défi « Un café, deux sucres, trois erreurs dans les logs ».

TraceNova centralise les erreurs d'une application web et les regroupe par identifiant de trace. DreamVision 2046 est le musée fictif de simulation de rêves qui sert de support à la démonstration. Les deux applications partagent ce monorepo : il ne s'agit pas de deux dépôts distincts.

## Accès

- [DreamVision](https://dream-vision-trace-nova.vercel.app/)
- [TraceNova](https://dream-vision-trace-nova.vercel.app/tracenova)
- [API](https://dreamvision-api.onrender.com/docs)
- [Health check](https://dreamvision-api.onrender.com/api/v1/health)
- [Code source](https://github.com/ChihebBorji/DreamVision-TraceNova)

TraceNova requiert un jeton administrateur communiqué séparément et de manière sécurisée au jury. Ne jamais publier ce jeton dans le dépôt.

## Documentation de restitution

- [Installation et configuration](docs/INSTALLATION.md)
- [Intégration dans le projet général : fichiers, lignes et rôles](docs/INTEGRATION.md)
- [Guide de démonstration et preuves](docs/GUIDE_JURY.md)

## Architecture

React / TypeScript / Vite (Vercel) → FastAPI (Render) → PostgreSQL. Le collecteur navigateur transmet les événements à FastAPI. Le middleware attribue un Trace ID, enregistre des événements JSONL et transmet les événements à Grafana Cloud Loki via une file d'attente. L'API de monitoring lit Loki et calcule les statistiques, les traces et les incidents. Grafana et TraceNova proposent deux interfaces de consultation. UptimeRobot surveille indépendamment les deux services HTTP. En local : SQLite, Docker Compose, Alloy, Loki, Grafana.

## Résultat validé

Le 4 décembre 2026 : une violation SQL contrôlée en production a généré trois erreurs (SQL_CONSTRAINT_VIOLATION, HTTP_500, API_ERROR) associées au Trace ID `00984f7254a44a41932036d4af558fc7`. TraceNova les a regroupées en un incident avec cause probable et quatre recommandations. 18 tests backend réussis lors du dernier test de régression documenté. La rétention sur plusieurs jours et la capture indépendante des erreurs JavaScript/promesses rejetées restent à éprouver en production.
