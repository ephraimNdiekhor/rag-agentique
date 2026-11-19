from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "RAG Agentique"
    # PostgreSQL — aucun mot de passe par défaut : POSTGRES_PASSWORD vient de backend/.env.
    # DATABASE_URL, s'il est fourni, est prioritaire (ex. base hébergée).
    database_url: SecretStr = SecretStr("")
    postgres_user: str = "rag"
    postgres_password: SecretStr = SecretStr("")
    postgres_host: str = "localhost"
    postgres_port: int = 5433
    postgres_db: str = "rag"
    qdrant_url: str = "http://localhost:6333"
    redis_url: str = "redis://localhost:6379/0"
    ollama_url: str = "http://localhost:11434"

    # Upload / stockage
    storage_dir: str = "./storage"
    max_file_size_mb: int = 50
    max_pages: int = 500

    # Extraction / OCR
    min_chars_for_text: int = 10
    ocr_enabled: bool = True
    ocr_languages: str = "fra+eng"
    ocr_dpi: int = 300

    # Chunking (tokens estimés)
    chunk_size_tokens: int = 600
    chunk_overlap_tokens: int = 100

    # Embeddings (P2) — "fastembed" (local, ONNX, dans le backend) ou "ollama" (conteneur)
    embedding_provider: str = "fastembed"
    embedding_dim: int = 1024  # verrouillé à la création de la collection Qdrant
    embedding_batch_size: int = 16
    embedding_timeout_s: float = 120.0
    # fastembed : modèle téléchargé une fois (~1,1 Go) dans fastembed_cache_dir.
    # Plus léger (0,5 Go, moins précis, dim 256) : minishlab/potion-multilingual-128M
    fastembed_model: str = "Qwen/Qwen3-Embedding-0.6B-Q"
    fastembed_cache_dir: str = "./.cache/fastembed"
    # Ollama (optionnel, profil docker "ollama")
    ollama_embedding_model: str = "bge-m3"

    # Qdrant / retriever (P2)
    qdrant_collection: str = "document_chunks"
    retrieval_top_k: int = 5
    retrieval_max_top_k: int = 20

    # LLM / RAG simple (P3) — fournisseur : "groq" (en ligne) ou "ollama" (conteneur Docker)
    llm_provider: str = "groq"
    llm_model: str = "qwen2.5:7b"  # modèle Ollama (si llm_provider=ollama)
    llm_temperature: float = 0.1
    llm_max_tokens: int = 1024
    # Groq (API compatible OpenAI). La clé ne doit jamais être commitée.
    groq_api_key: SecretStr = SecretStr("")
    groq_model: str = "llama-3.3-70b-versatile"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    llm_num_ctx: int = 8192
    llm_timeout_s: float = 180.0
    # Score cosinus minimal du meilleur passage ; en dessous → abstention sans appel LLM.
    # Calibré pour Qwen3-Embedding : hors sujet ~0,27, pertinent >= 0,36.
    rag_min_score: float = 0.30

    # Agent RAG (P4) — garde-fous : toute boucle est bornée
    agent_max_iterations: int = 3  # tours recherche -> évaluation
    agent_max_subqueries: int = 4  # sous-requêtes par tour
    agent_max_llm_calls: int = 6  # analyse + évaluations + génération
    agent_max_tool_calls: int = 10  # appels au retriever
    agent_max_total_tokens: int = 24000
    agent_timeout_s: float = 90.0
    agent_max_context_passages: int = 8  # passages transmis à la génération

    # Celery (vide => même Redis que redis_url)
    celery_broker_url: str = ""
    celery_result_backend: str = ""

    @model_validator(mode="after")
    def _default_celery_urls(self) -> "Settings":
        if not self.celery_broker_url:
            self.celery_broker_url = self.redis_url
        if not self.celery_result_backend:
            self.celery_result_backend = self.redis_url
        return self

    @property
    def sqlalchemy_url(self) -> URL:
        """URL de connexion (driver psycopg). Construite par SQLAlchemy : les caractères
        spéciaux d'un mot de passe fort (@ : / %) sont échappés correctement."""
        explicit = self.database_url.get_secret_value()
        if explicit:
            return make_url(explicit).set(drivername="postgresql+psycopg")
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value() or None,
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


settings = Settings()
