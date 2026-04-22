from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "PCPOS Web Licensing API"
    app_env: str = "dev"
    app_secret: str = "CHANGE_ME_SUPER_SECRET"
    jwt_algorithm: str = "HS256"
    jwt_expire_min: int = 1440
    database_url: str = "postgresql+psycopg2://pcpos:pcpos123@localhost:5434/pcpos_web"
    verify_license_signing_secret: str = "CHANGE_ME_VERIFY_SECRET"
    webhook_stripe_secret: str = "CHANGE_ME_STRIPE_WEBHOOK"
    webhook_iyzico_secret: str = "CHANGE_ME_IYZICO_WEBHOOK"


settings = Settings()

