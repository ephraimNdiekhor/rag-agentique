# RAG Agentique

Plateforme RAG documentaire : ingestion de PDF, recherche sémantique et réponses sourcées
(document + page). Backend FastAPI + SQLAlchemy 2.0, PostgreSQL, Qdrant, Redis/Celery, Ollama.

Documentation de conception : [`docs/`](docs/) (cahier des charges, architecture, MERISE).

## Démarrage

Toute l'infrastructure tourne dans Docker, **Ollama compris** : aucune installation locale
d'Ollama n'est nécessaire.

```bash
# 1. Infra : PostgreSQL, Qdrant, Redis, Ollama (+ téléchargement des modèles)
docker compose -f infra/docker-compose.yml up -d

# 2. Configuration
cp .env.example backend/.env        # puis ajuster si besoin

# 3. Backend
cd backend
python -m venv .venv && .venv/Scripts/activate      # Linux/macOS : source .venv/bin/activate
pip install -r requirements-dev.txt
alembic upgrade head
uvicorn app.main:app --reload
```

Au premier `up`, le service `ollama-init` télécharge `bge-m3` (embeddings, ~1,2 Go) et
`qwen2.5:7b` (LLM, ~4,7 Go) dans le volume `ollama_data`, puis s'arrête. Suivre la progression :

```bash
docker compose -f infra/docker-compose.yml logs -f ollama-init
```

Les modèles sont conservés dans le volume : les lancements suivants ne retéléchargent rien.

### LLM en ligne avec Groq

Pour utiliser Groq à la place du LLM local, dans `backend/.env` :

```env
LLM_PROVIDER=groq
GROQ_API_KEY=...            # console.groq.com
GROQ_MODEL=llama-3.3-70b-versatile
```

Groq ne fournit pas d'embeddings : le conteneur Ollama reste nécessaire pour `bge-m3`.
Pour ne pas télécharger le LLM local :

```bash
OLLAMA_PULL_MODELS=bge-m3 docker compose -f infra/docker-compose.yml up -d
```

### GPU

Ollama tourne sur CPU par défaut. Avec une carte NVIDIA et le NVIDIA Container Toolkit,
décommenter le bloc `deploy` du service `ollama` dans `infra/docker-compose.yml`.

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
