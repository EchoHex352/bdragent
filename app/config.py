from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # AI
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-opus-4-7"

    # Whisper / TTS
    openai_api_key: str = ""
    whisper_model: str = "whisper-1"
    whisper_local_url: str = ""

    # Twilio
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from_number: str = ""
    public_base_url: str = "http://localhost:8000"

    # Email
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from_email: str = "bdc@irontrailchevrolet.com"
    smtp_from_name: str = "Iron Trail Chevrolet BDC"

    # CRM
    drivecentric_api_base: str = "https://api.drivecentric.com/v1"
    drivecentric_api_key: str = ""
    drivecentric_dealer_id: str = ""

    # DMS
    dms_provider: str = "generic"
    dms_api_base: str = ""
    dms_api_key: str = ""

    # Branding
    dealership_name: str = "Iron Trail Chevrolet"
    dealership_website: str = "https://www.irontrailchevrolet.com"
    dealership_phone: str = "+12182834083"
    dealership_address: str = "2419 Highway 169, Virginia, MN 55792"
    agent_name: str = "Riley"
    timezone: str = "America/Chicago"

    # Compliance
    tcpa_require_consent: bool = True
    quiet_hours_start: int = 21
    quiet_hours_end: int = 8

    @property
    def anthropic_enabled(self) -> bool:
        return bool(self.anthropic_api_key)

    @property
    def whisper_enabled(self) -> bool:
        return bool(self.openai_api_key) or bool(self.whisper_local_url)

    @property
    def twilio_enabled(self) -> bool:
        return bool(self.twilio_account_sid and self.twilio_auth_token and self.twilio_from_number)

    @property
    def smtp_enabled(self) -> bool:
        return bool(self.smtp_host and self.smtp_username)

    @property
    def drivecentric_enabled(self) -> bool:
        return bool(self.drivecentric_api_key and self.drivecentric_dealer_id)

    @property
    def dms_enabled(self) -> bool:
        return bool(self.dms_api_base and self.dms_api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()
