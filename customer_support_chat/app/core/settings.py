from os import environ
from dotenv import load_dotenv

load_dotenv()

class Config:
    OPENAI_API_KEY: str = environ.get("OPENAI_API_KEY", "")
    OPENAI_BASE_URL: str = environ.get("OPENAI_BASE_URL", "")
    
    # Model configuration for cost optimization
    OPENAI_MODEL: str = environ.get("OPENAI_MODEL", "gpt-3.5-turbo")
    GUARDRAIL_MODEL: str = environ.get("GUARDRAIL_MODEL") or environ.get("OPENAI_MODEL", "gpt-4o-mini")
    MAX_TOKENS: int = int(environ.get("MAX_TOKENS", "1000"))  # Limit tokens to control costs
    
    DATA_PATH: str = "./customer_support_chat/data"
    LOG_LEVEL: str = environ.get("LOG_LEVEL", "DEBUG")
    SQLITE_DB_PATH: str = environ.get(
        "SQLITE_DB_PATH", "./customer_support_chat/data/travel2.sqlite"
    )
    QDRANT_URL: str = environ.get("QDRANT_URL", "http://localhost:6333")
    QDRANT_KEY: str = environ.get("QDRANT_KEY", "")
    # Working memory uses the LangGraph checkpointer; durable memories use Chroma.
    MEMORY_CHECKPOINT_BACKEND: str = environ.get("MEMORY_CHECKPOINT_BACKEND", "redis")
    REDIS_URL: str = environ.get("REDIS_URL", "redis://localhost:6379/0")
    MEMORY_TTL_SECONDS: int = int(environ.get("MEMORY_TTL_SECONDS", "86400"))
    MEMORY_CHECKPOINT_HISTORY_LIMIT: int = int(environ.get("MEMORY_CHECKPOINT_HISTORY_LIMIT", "64"))
    MEMORY_MESSAGE_THRESHOLD: int = int(environ.get("MEMORY_MESSAGE_THRESHOLD", "15"))
    MEMORY_KEEP_MESSAGES: int = int(environ.get("MEMORY_KEEP_MESSAGES", "5"))
    MEMORY_RECALL_LIMIT: int = int(environ.get("MEMORY_RECALL_LIMIT", "3"))
    MEMORY_MODEL_MAX_TOKENS: int = int(environ.get("MEMORY_MODEL_MAX_TOKENS", "2048"))
    CHROMA_MEMORY_PATH: str = environ.get("CHROMA_MEMORY_PATH", "./customer_support_chat/data/chroma_memory")
    MEMORY_EMBEDDING_MODEL: str = environ.get("MEMORY_EMBEDDING_MODEL") or environ.get("EMBEDDING_MODEL", "text-embedding-3-small")
    EMBEDDING_API_KEY: str = environ.get("EMBEDDING_API_KEY", "")
    EMBEDDING_BASE_URL: str = environ.get("EMBEDDING_BASE_URL", "")
    RECREATE_COLLECTIONS: bool = environ.get("RECREATE_COLLECTIONS", "False")
    LIMIT_ROWS: int = environ.get("LIMIT_ROWS", "100")
    
    # WooCommerce API Settings
    # WOOCOMMERCE_API_URL should be the WordPress base URL (e.g., "https://yourstore.com")
    # The system will automatically append "/wp-json/wc/v3" to create the full API endpoint
    WOOCOMMERCE_CONSUMER_KEY: str = environ.get("WOOCOMMERCE_CONSUMER_KEY", "")
    WOOCOMMERCE_CONSUMER_SECRET: str = environ.get("WOOCOMMERCE_CONSUMER_SECRET", "")
    WOOCOMMERCE_API_URL: str = environ.get("WOOCOMMERCE_API_URL", "")
    
    # Form Submission API Settings
    FORM_SUBMISSION_API_URL: str = environ.get("FORM_SUBMISSION_API_URL", "")
    
    # Blog Search API Settings
    BLOG_SEARCH_API_URL: str = environ.get("BLOG_SEARCH_API_URL", "")

def get_settings():
    return Config()
