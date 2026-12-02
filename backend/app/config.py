from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./bioaide.db"
    secret_key: str = "change-me"
    token_hours: int = 12
    # First main administrator, created on first start if no users exist.
    admin_email: str = "admin@example.com"
    admin_password: str = "change-me-now"
    admin_name: str = "Main Administrator"
    # Report files: local folder by default, S3 when a bucket is set.
    upload_dir: str = "./uploads"
    s3_bucket: str = ""
    aws_region: str = "ap-south-1"
    max_upload_mb: int = 20
    cors_origins: str = "http://localhost:5173"


settings = Settings()
