"""Sozlamalar — .env fayl yoki muhit o'zgaruvchilaridan o'qiladi.

HP_ENV=dev (standart)  — lokal ishlab chiqish: standart sirlar bilan ham ishlaydi (ogohlantirish beradi).
HP_ENV=production       — standart/zaif sirlar bilan server ISHGA TUSHMAYDI (fail-closed).
"""
import logging

from pydantic_settings import BaseSettings, SettingsConfigDict

log = logging.getLogger("config")

# Repo'da ochiq turgan standart qiymatlar — ishlab chiqarishda taqiqlangan
DEFAULT_SECRETS = {"dev-secret-change-me", "dev-agent-key-change-me", "admin123", "change-me", "secret", "password"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    hp_env: str = "dev"                         # dev | production
    database_url: str = "sqlite:///./hp_dlp.db"
    agent_api_key: str = "dev-agent-key-change-me"
    secret_key: str = "dev-secret-change-me"    # token va media havolalarini imzolash uchun
    cors_origins: str = "http://127.0.0.1:5173,http://localhost:5173"
    media_dir: str = "./media"
    max_upload_mb: int = 50                     # agentdan bitta fayl/skrinshot uchun chegara
    max_release_mb: int = 300                   # agent exe relizi uchun chegara
    # Birinchi ishga tushishda yaratiladigan admin
    admin_username: str = "admin"
    admin_password: str = "admin123"

    # ----- Litsenziya (offline imzolangan; air-gap'da ham ishlaydi) -----
    license_file: str = "./license.key"
    license_pubkey: str = ""                    # faqat kodga kalit joylanmagan bo'lsa ishlatiladi (dev)
    license_bind_hardware: bool = True
    license_dev_max_agents: int = 5

    # ----- Agent yangilanishi: reliz imzosini tekshiruvchi OCHIQ kalit (Ed25519, base64) -----
    release_pubkey: str = ""

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.hp_env.lower() not in ("dev", "development", "test")

    def security_problems(self) -> list[str]:
        """Ishlab chiqarish uchun xavfli sozlamalar ro'yxati."""
        p = []
        if self.secret_key in DEFAULT_SECRETS or len(self.secret_key) < 32:
            p.append("SECRET_KEY standart yoki 32 belgidan qisqa")
        if self.agent_api_key in DEFAULT_SECRETS or len(self.agent_api_key) < 24:
            p.append("AGENT_API_KEY standart yoki 24 belgidan qisqa")
        if self.admin_password in DEFAULT_SECRETS or len(self.admin_password) < 10:
            p.append("ADMIN_PASSWORD standart yoki 10 belgidan qisqa")
        if "*" in self.cors_list:
            p.append("CORS_ORIGINS='*' ruxsat etilmaydi")
        return p

    def enforce(self) -> None:
        """Ishga tushishda chaqiriladi: production'da zaif sozlama bo'lsa — to'xtaydi."""
        probs = self.security_problems()
        if not probs:
            return
        if self.is_production:
            raise RuntimeError("Xavfsizlik: server ishga tushirilmadi — " + "; ".join(probs)
                               + ". Kuchli tasodifiy qiymatlar bering (masalan: openssl rand -hex 32).")
        log.warning("DEV rejimi — xavfsiz bo'lmagan sozlamalar: %s (production'da server ishga tushmaydi)", "; ".join(probs))


settings = Settings()
