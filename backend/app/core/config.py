from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Enterprise AI Operations Copilot"
    app_version: str = "0.1.0"
    environment: str = "development"
    database_url: str
    vector_database_url: str

    groq_api_key: str
    groq_model: str = "openai/gpt-oss-20b"

    jwt_secret_key: str
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60

    mcp_server_url: str = "http://127.0.0.1:8001/mcp"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
    )


settings = Settings()