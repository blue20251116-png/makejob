import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    env: str = os.getenv('APP_ENV', 'development').lower()
    database_url: str = os.getenv('DATABASE_URL', 'sqlite:///./makejob.db')
    jwt_secret: str = os.getenv('JWT_SECRET', 'local-development-only-change-before-deploy')
    token_expire_hours: int = int(os.getenv('TOKEN_EXPIRE_HOURS', '24'))
    openai_api_key: str = os.getenv('OPENAI_API_KEY', '')
    openai_model: str = os.getenv('OPENAI_MODEL', 'gpt-4.1-mini')
    admin_import_key: str = os.getenv('ADMIN_IMPORT_KEY', '')
    work24_api_key: str = os.getenv('WORK24_API_KEY', '')
    allowed_origins: tuple[str, ...] = tuple(x.strip() for x in os.getenv('ALLOWED_ORIGINS', '').split(',') if x.strip())


settings = Settings()
if settings.env == 'production' and (len(settings.jwt_secret) < 32 or settings.jwt_secret == 'local-development-only-change-before-deploy'):
    raise RuntimeError('Set a secure JWT_SECRET (32+ characters) before production deployment')
