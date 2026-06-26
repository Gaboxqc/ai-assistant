from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3"          # or "phi3"
    ollama_timeout: int = 60
    api_host: str = "127.0.0.1"           # NEVER "0.0.0.0" for a local assistant
    api_port: int = 8000
    log_level: str = "info"

    class Config:
        env_file = ".env"

settings = Settings()