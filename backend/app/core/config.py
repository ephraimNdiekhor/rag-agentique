from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "RAG Agentique"
    database_url: str = "postgresql://rag:rag@localhost:5433/rag"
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

    # Embeddings (P2) — bge-m3 servi par le conteneur Ollama (infra/docker-compose.yml)
    embedding_model: str = "bge-m3"
    embedding_dim: int = 1024  # verrouillé à la création de la collection Qdrant
    embedding_batch_size: int = 32
    embedding_timeout_s: float = 120.0

    # Qdrant / retriever (P2)
    qdrant_collection: str = "document_chunks"
    retrieval_top_k: int = 5
    retrieval_max_top_k: int = 20

    # LLM / RAG simple (P3) — fournisseur : "ollama" (conteneur Docker) ou "groq" (en ligne)
    llm_provider: str = "ollama"
    llm_model: str = "qwen2.5:7b"  # modèle Ollama
    llm_temperature: float = 0.1
    llm_max_tokens: int = 1024
    # Groq (API compatible OpenAI). La clé ne doit jamais être commitée.
    groq_api_key: SecretStr = SecretStr("")
    groq_model: str = "llama-3.3-70b-versatile"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    llm_num_ctx: int = 8192
    llm_timeout_s: float = 180.0
    # Score cosinus minimal du meilleur passage ; en dessous → abstention sans appel LLM.
    rag_min_score: float = 0.35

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


settings = Settings()
