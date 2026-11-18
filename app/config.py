import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    env: str = os.getenv('APP_ENV', 'development').lower()
    database_url: str = os.getenv('DATABASE_URL', 'sqlite:///./makejob.db')
    jwt_secret: str = os.getenv('JWT_SECRET', 'local-development-only-change-before-deploy')
    token_expire_hours: int = int(os.getenv('TOKEN_EXPIRE_HOURS', '24'))
    # claude-cli (local Claude login) | anthropic (ANTHROPIC_API_KEY) | none
    llm_provider: str = os.getenv('LLM_PROVIDER', 'claude-cli').lower()
    llm_model: str = os.getenv('LLM_MODEL', '')  # empty: CLI default model / claude-opus-5-5 on the API
    llm_effort: str = os.getenv('LLM_EFFORT', 'low')
    llm_timeout_seconds: int = int(os.getenv('LLM_TIMEOUT_SECONDS', '180'))
    llm_concurrency: int = int(os.getenv('LLM_CONCURRENCY', '3'))
    claude_cli_path: str = os.getenv('CLAUDE_CLI_PATH', 'claude')
    agent_daily_message_limit: int = int(os.getenv('AGENT_DAILY_MESSAGE_LIMIT', '60'))
    admin_import_key: str = os.getenv('ADMIN_IMPORT_KEY', '')
    work24_api_key: str = os.getenv('WORK24_API_KEY', '')
    rocketpunch_api_key: str = os.getenv('ROCKETPUNCH_API_KEY', '')
    rocketpunch_sync_pages: int = int(os.getenv('ROCKETPUNCH_SYNC_PAGES', '2'))
    # Background import from configured job sources; 0 turns it off.
    source_sync_interval_hours: float = float(os.getenv('SOURCE_SYNC_INTERVAL_HOURS', '6'))
    allowed_origins: tuple[str, ...] = tuple(x.strip() for x in os.getenv('ALLOWED_ORIGINS', '').split(',') if x.strip())


settings = Settings()
if settings.env == 'production' and (len(settings.jwt_secret) < 32 or settings.jwt_secret == 'local-development-only-change-before-deploy'):
    raise RuntimeError('Set a secure JWT_SECRET (32+ characters) before production deployment')
