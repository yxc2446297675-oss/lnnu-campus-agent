import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


class Settings:
    # Provider switches: "ollama" (local) or "openai_compatible" (cloud: SiliconFlow / DashScope / DeepSeek)
    llm_provider: str = os.getenv("LLM_PROVIDER", "ollama").strip().lower()
    embed_provider: str = os.getenv("EMBED_PROVIDER", os.getenv("LLM_PROVIDER", "ollama")).strip().lower()

    # Local Ollama settings
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    llm_model: str = os.getenv("LLM_MODEL", "qwen2.5:3b")
    embed_model: str = os.getenv("EMBED_MODEL", "bge-m3")

    # OpenAI-compatible cloud API settings (e.g., SiliconFlow https://api.siliconflow.cn/v1)
    openai_base_url: str = os.getenv("OPENAI_BASE_URL", "https://api.siliconflow.cn/v1").rstrip("/")
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "").strip()
    openai_llm_model: str = os.getenv("OPENAI_LLM_MODEL", "Qwen/Qwen2.5-7B-Instruct")
    openai_embed_model: str = os.getenv("OPENAI_EMBED_MODEL", "BAAI/bge-m3")

    # Storage paths
    chroma_dir: Path = (BASE_DIR / os.getenv("CHROMA_DIR", "./data/chroma_db")).resolve()
    chroma_collection: str = os.getenv("CHROMA_COLLECTION", "campus_policies")
    url_index_path: Path = (BASE_DIR / os.getenv("URL_INDEX_PATH", "./data/urls.json")).resolve()
    docs_dir: Path = (BASE_DIR / "data" / "docs").resolve()

    # Server & security
    app_host: str = os.getenv("APP_HOST", "0.0.0.0")
    app_port: int = int(os.getenv("PORT", os.getenv("APP_PORT", "8000")))
    rate_limit_per_min: int = int(os.getenv("RATE_LIMIT_PER_MIN", "30"))
    auto_build_index: bool = os.getenv("AUTO_BUILD_INDEX", "true").strip().lower() == "true"


settings = Settings()
