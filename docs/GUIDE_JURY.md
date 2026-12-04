# Guide jury — Trois erreurs. Une trace. Un incident.

Défi « Un café, deux sucres, trois erreurs dans les logs ».

## Démonstration

1. Ouvrir [DreamVision](https://dream-vision-trace-nova.vercel.app/), puis [TraceNova](https://dream-vision-trace-nova.vercel.app/tracenova). Saisir le jeton administrateur fourni séparément (aucun secret dans le dépôt). Si le backend gratuit se réveille, la première requête peut être lente.
2. Montrer Overview puis Live Logs, sélectionner ERROR et la période disponible. Chaque événement contient date/heure, composant et message ; les détails JSON sont consultables.
3. Dans DreamVision → Démonstration, saisir le jeton et cliquer sur Déclencher erreur SQL. La violation de contrainte est contrôlée, sans ligne invalide enregistrée. Une réponse HTTP 500 et un Trace ID sont attendus.
4. Cliquer sur Examiner la trace. Appliquer le jeton à nouveau si nécessaire. Observer les trois événements et le diagnostic. Laisser quelques secondes à la transmission asynchrone si nécessaire.
5. Ouvrir Incidents : un incident regroupe les erreurs du même Trace ID. Présenter les recommandations (contraintes, validation, rollback, réponse contrôlée). Cliquer sur Vérifier le service dans DreamVision pour confirmer la récupération.

## Preuve réelle, 4 décembre 2026

Trace ID `00984f7254a44a41932036d4af558fc7`.

| UTC | Composant | Erreur |
|---|---|---|
| 04:05:26.624091 | PostgreSQL | SQL_CONSTRAINT_VIOLATION |
| 04:05:26.624923 | FastAPI | HTTP_500 |
| 04:05:27.000517 | Navigateur | API_ERROR |

Écart entre horodatages : 376,426 ms (ce n'est pas une mesure de latence réseau). Cause probable : violation de contrainte d'intégrité. Diagnostic par règles déterministes, non IA. Le dashboard a ensuite affiché 620 événements dont 599 INFO, 18 WARNING et 3 ERROR, regroupées en 1 incident. Ces chiffres sont un instantané réel, non des valeurs de démonstration figées.

### Captures de production

[Déclenchement contrôlé](preuves/demo-sql.webp) · [Trace et diagnostic](preuves/trace-correlation.webp) · [Dashboard après incident](preuves/overview.webp).

![Trace et diagnostic](preuves/trace-correlation.webp)

Le scénario SQL est validé de bout en bout. Les tests JavaScript et promesse rejetée indépendants ainsi que la rétention réelle sur plusieurs jours restent à confirmer. L'ancienne trace peut expirer : reproduire le scénario avec un nouvel identifiant.
