# Installation et configuration

## Local — Windows (PowerShell)

Prérequis : Git, Python 3.13.3, Node.js 22, npm, Docker Desktop avec Compose pour la stack locale. Cloner le dépôt (accès GitHub requis s'il est privé) :

```powershell
git clone https://github.com/ChihebBorji/DreamVision-TraceNova.git
cd DreamVision-TraceNova
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
New-Item -ItemType Directory -Force logs,data/secrets | Out-Null
```

Dans un terminal à la racine, générer le secret local Grafana si absent (ne pas écraser un secret existant), puis démarrer le monitoring :

```powershell
if (!(Test-Path data/secrets/grafana_admin_password.txt)) {
    [IO.File]::WriteAllText((Join-Path (Get-Location) 'data/secrets/grafana_admin_password.txt'), [guid]::NewGuid().ToString('N')+[guid]::NewGuid().ToString('N'))
}
docker compose up -d
$env:TRACENOVA_ENV='development'
$env:TRACENOVA_DEMO='1'
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Dans un autre terminal à la racine :

```powershell
cd frontend
npm ci
npm run dev
```

DreamVision : http://127.0.0.1:5173/ ; TraceNova : http://127.0.0.1:5173/tracenova ; API : http://127.0.0.1:8000/docs ; Grafana : http://127.0.0.1:3300 (admin et secret du fichier local). Loki : http://127.0.0.1:3310. En local, SQLite et JSONL sont initialisés par le backend. Alloy lit `logs/tracenova.jsonl`, Loki stocke les logs ; Grafana provisionne les dashboards. Rétention locale configurée : 168 h. Arrêter seulement la stack du projet avec `docker compose down` (sans `-v`).

## Cloud — Render et Grafana Cloud

Créer PostgreSQL et le Web Service Python dans la même région (Frankfurt dans notre déploiement). Racine du dépôt, branche main. Build : `pip install -r backend/requirements.txt`. Start : `uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT --no-access-log`. Health check : `/api/v1/health`. Une instance/un worker.

Dans Grafana Cloud, créer une politique limitée à la stack de logs avec `logs:read` et `logs:write` (idéalement des jetons distincts si l'architecture est adaptée). Utiliser l'URL Loki publique sans `/loki/api/v1/push`, l'identifiant utilisateur Loki, et la valeur secrète du jeton, non son nom. Configurer uniquement dans Render :

| Variable | Valeur |
|---|---|
| TRACENOVA_ENV | production |
| TRACENOVA_CLOUD_WRITE | 1 |
| TRACENOVA_LOKI_URL | URL HTTPS publique Loki, sans suffixe de route |
| TRACENOVA_LOKI_USER | Identifiant utilisateur Loki |
| TRACENOVA_LOKI_TOKEN | Secret Grafana autorisant lecture et écriture |
| DATABASE_URL | URL interne PostgreSQL fournie par Render |
| TRACENOVA_ADMIN_TOKEN | Secret aléatoire fort, distinct de Loki |
| TRACENOVA_ALLOWED_ORIGINS | Origine HTTPS Vercel exacte, sans slash final |
| TRACENOVA_PRODUCTION_DEMO | 1 pendant la démonstration autorisée, 0 ensuite |

La base cloud initialise son schéma ; les lignes SQLite existantes ne sont pas migrées automatiquement.

## Cloud — Vercel

Importer uniquement `frontend` (Vite), build `npm run build`, install `npm ci`, sortie `dist`. Variables de build : `VITE_API_BASE_URL=https://dreamvision-api.onrender.com`, `VITE_BROWSER_COLLECTOR=1`, `VITE_DEMO_ENABLED=1` pendant la démonstration. Aucun secret dans les variables VITE_. Une fois le domaine public connu, ajouter son origine exacte à Render et redéployer. `frontend/vercel.json` assure les routes SPA. Vérifier les deux interfaces et l'API.

## Vérifier / consulter les erreurs

TraceNova : saisir le jeton administrateur (cloud), choisir Overview, Live Logs, filtrer ERROR et sélectionner la période disponible ; ouvrir un Trace ID pour lire les événements horodatés et leur diagnostic ; consulter Incidents. Grafana Explore : sélectionner Loki et exécuter `{job="tracenova",level="ERROR"}` ; ajuster la période. L'API `/api/v1/monitoring/overview`, `/logs`, `/traces/{trace_id}`, `/incidents` sous le préfixe `/api/v1/monitoring` expose les données protégées en production par Authorization: Bearer.

Tests locaux : `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` ; frontend : `npm run build` dans frontend.

## Exploitation et limites

UptimeRobot : moniteurs HTTP à 5 min sur `/api/v1/health` du backend et la racine Vercel. Le statut UP ne garantit pas la disponibilité continue. Render Free peut se mettre en veille ; PostgreSQL gratuit expire (3 janvier 2027 pour cette instance, selon le portail). Vérifier les quotas et la rétention Cloud effective ; ne pas confondre avec la rétention locale. Les logs déjà acceptés par Loki persistent selon sa rétention ; file d'attente bornée et stockage Render éphémère ne garantissent pas la livraison de tous les événements en cas de panne. Les événements navigateur sont des signaux non fiables par nature ; contrôle Origin et quota ne constituent pas une authentification. Ne jamais exposer les secrets. Révoquer les jetons inutilisés et désactiver les fonctions de démonstration après le jury.
