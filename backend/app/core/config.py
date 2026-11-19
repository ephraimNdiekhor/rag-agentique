from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "RAG Agentique"
    database_url: str = "postgresql://rag:rag@localhost:5432/rag"
    qdrant_url: str = "http://localhost:6333"
    redis_url: str = "redis://localhost:6379/0"
    ollama_url: str = "http://localhost:11434"


settings = Settings()
