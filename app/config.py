from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings
from dotenv import load_dotenv

load_dotenv()


class Settings(BaseSettings):
    app_env: str = Field(default="development", alias="APP_ENV")
    database_url: str = Field(alias="DATABASE_URL")
    redis_url: str = Field(alias="REDIS_URL")
    api_port: int = Field(default=8000, alias="API_PORT")

    class Config:
        extra = "ignore"
        env_file = ".env"


@lru_cache
def get_settings() -> Settings:
    return Settings()
