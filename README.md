# RAG Agentique

Plateforme RAG documentaire : ingestion de PDF, recherche sémantique et réponses sourcées
(document + page). Backend FastAPI + SQLAlchemy 2.0, PostgreSQL, Qdrant, Redis/Celery.
LLM : **Groq** (en ligne). Embeddings : **fastembed** (local, dans le backend).

Documentation de conception : [`docs/`](docs/) (cahier des charges, architecture, MERISE).

## Démarrage

```bash
# 1. Configuration : renseigner POSTGRES_PASSWORD (choisi par vous) et GROQ_API_KEY
cp .env.example backend/.env

# 2. Infra : PostgreSQL, Qdrant, Redis (lit le mot de passe dans backend/.env)
docker compose --env-file backend/.env -f infra/docker-compose.yml up -d

# 3. Backend
cd backend
python -m venv .venv && .venv/Scripts/activate      # Linux/macOS : source .venv/bin/activate
pip install -r requirements-dev.txt
alembic upgrade head
uvicorn app.main:app --reload
```

`backend/.env` doit se trouver dans `backend/` : c'est le dossier d'où l'API et le worker
sont lancés.

### Secrets

- Aucun mot de passe n'est versionné : `POSTGRES_PASSWORD` et `GROQ_API_KEY` n'existent que dans
  `backend/.env`, ignoré par Git. Sans `POSTGRES_PASSWORD`, Compose refuse de démarrer.
- PostgreSQL n'applique `POSTGRES_PASSWORD` qu'à la **création** du volume. Pour changer le mot
  de passe d'une base existante : `ALTER ROLE rag WITH PASSWORD '...'` (via `psql` dans le
  conteneur), puis mettre à jour `backend/.env`.
- PostgreSQL, Qdrant, Redis et Ollama n'écoutent que sur `127.0.0.1` : rien n'est exposé sur le
  réseau local (Qdrant et Redis n'ont pas d'authentification).

### Qui fait quoi

| Rôle | Fournisseur par défaut | Où |
|---|---|---|
| Génération des réponses, décisions de l'agent | Groq `llama-3.3-70b-versatile` | API en ligne |
| Embeddings (PDF et questions) | fastembed `Qwen/Qwen3-Embedding-0.6B-Q` (dim 1024) | Local, CPU, ONNX |

Groq ne fournit pas d'embeddings : ils sont calculés localement par fastembed, sans Docker
ni service supplémentaire. Le modèle (~1,1 Go) est téléchargé **une seule fois**, au premier
upload ou à la première recherche, dans `backend/.cache/fastembed`.

Changer de modèle d'embedding change la géométrie des vecteurs : il faut alors vider la
collection Qdrant et réingérer les documents (et ajuster `EMBEDDING_DIM` si la dimension diffère).

### Option : tout en local avec Ollama

Pour se passer de Groq (plusieurs Go de modèles) :

```bash
docker compose -f infra/docker-compose.yml --profile ollama up -d
```

puis dans `backend/.env` : `LLM_PROVIDER=ollama` et, pour les embeddings,
`EMBEDDING_PROVIDER=ollama`. Le service `ollama-init` télécharge les modèles listés dans
`OLLAMA_PULL_MODELS` (par défaut `bge-m3 qwen2.5:7b`).

## Worker d'ingestion

Depuis `backend/` (Redis doit tourner) :

```bash
celery -A app.worker.celery_app.celery worker --loglevel=info --pool=solo   # --pool=solo sous Windows
```

Ou dans Docker : `docker compose -f infra/docker-compose.yml --profile worker up -d worker`.

Pipeline d'un document :
`QUEUED → EXTRACTING → CHUNKING → EMBEDDING → INDEXING → COMPLETED` (ou `FAILED`, 3 tentatives).
Un échec ne laisse ni chunks ni vecteurs ; un rejeu ne crée aucun doublon.

## API (`/api/v1`)

| Méthode | Route | Rôle |
|---|---|---|
| `GET` | `/health` | Santé du service |
| `POST` | `/documents` | Upload PDF (multipart `file`, `workspace_id` optionnel) → 202 |
| `GET` | `/documents/{id}/status` | Statut, pages, nombre de chunks, job |
| `DELETE` | `/documents/{id}` | Suppression cohérente : Qdrant, fichier, PostgreSQL (409 si ingestion en cours) |
| `POST` | `/search` | Recherche sémantique top-K filtrée (`query`, `top_k`, `workspace_id`, `document_ids`) |
| `POST` | `/chat` | Réponse citée ou abstention (`question`, `mode`: `simple` \| `agentic`, `conversation_id`, filtres) |
| `GET` | `/conversations/{id}` | Historique d'une conversation et de ses citations |
| `GET` | `/agent-runs/{id}` | Journal d'un run agentique : décisions, recherches, consommation |

Documentation interactive : <http://localhost:8000/docs>.

Le chat refuse de répondre (`abstained: true`) quand aucun passage n'est assez proche
(`RAG_MIN_SCORE`), quand le LLM juge le contexte insuffisant, ou quand la réponse ne cite
aucune source valide.

## RAG agentique (`mode: "agentic"`)

Agent LangGraph : `analyze → plan → retrieve → evaluate → (retrieve | generate)`.
Il découpe les questions complexes en sous-requêtes, relance des recherches si le contexte
est insuffisant, puis génère avec les mêmes règles de citation et d'abstention que le RAG simple.

Garde-fous (variables `AGENT_*`) : 3 tours de recherche, 4 sous-requêtes par tour,
6 appels LLM (dont un toujours réservé à la réponse), 10 recherches, 24 000 tokens et 90 s
au maximum. Le LLM ne fournit que du texte de requête : le périmètre d'accès (workspace,
documents) est figé par le backend et ne peut pas être élargi. Chaque run est journalisé
dans `agent_runs` et `retrieval_logs`, même en cas d'échec.

## Évaluation baseline

Corpus ingéré au préalable, puis :

```bash
cd backend
python -m scripts.eval_baseline eval/questions.example.jsonl            # retrieval + RAG
python -m scripts.eval_baseline eval/questions.example.jsonl --no-llm   # retrieval seul
python -m scripts.eval_baseline eval/questions.example.jsonl --mode agentic  # agent P4
```

Mesures : Recall@K, MRR, taux de réponse, abstention correcte hors corpus,
Citation Accuracy, latence, tokens.

## Tests et qualité

```bash
cd backend
pytest -q                 # aucun service externe requis (Qdrant en mémoire, LLM et embeddings simulés)
ruff check . && ruff format --check .
```
