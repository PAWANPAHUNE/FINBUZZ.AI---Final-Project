"""Settings from the environment or .env."""

from __future__ import annotations

from functools import cached_property
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from finbuzz.core.cluster import APP, FETCHER, OWNER, WORKER, Cluster

ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT / ".env", extra="ignore", env_ignore_empty=True, frozen=True
    )

    finbuzz_data_dir: Path = ROOT / "var"
    finbuzz_database: str = "finbuzz"
    # Each name may hold several keys split by commas. Only the first is used: see `groq_key`.
    groq_api_key: SecretStr = SecretStr("")
    groq_api_keys: SecretStr = SecretStr("")
    monthly_cap_usd: float = 0.0
    # Off in tests, because the fetch program would ask real sources by itself.
    finbuzz_daily_archive: bool = True
    # On: shares that you asked about and that are in no index list are renewed each day too. That
    # tells the provider day after day which shares interest you, such as those you hold.
    finbuzz_daily_own_shares: bool = False
    # Days of futures and options that stay when their table grows past a gigabyte.
    finbuzz_contract_days: int = 90
    # Data sources. An empty one switches its source off. Only the fetch program sends them.
    sec_user_agent: SecretStr = SecretStr("")
    upstox_analytics_token: SecretStr = SecretStr("")
    fyers_app_id: SecretStr = SecretStr("")
    fyers_access_token: SecretStr = SecretStr("")
    angel_api_key: SecretStr = SecretStr("")
    angel_access_token: SecretStr = SecretStr("")
    alpaca_api_key: SecretStr = SecretStr("")
    alpaca_secret_key: SecretStr = SecretStr("")
    fmp_api_key: SecretStr = SecretStr("")
    tavily_api_key: SecretStr = SecretStr("")

    @cached_property
    def cluster(self) -> Cluster:
        return Cluster(self.finbuzz_data_dir.resolve() / "db")

    @property
    def owner_url(self) -> str:
        return self.cluster.url(OWNER, self.finbuzz_database)

    @property
    def app_url(self) -> str:
        """The web app's user: it cannot see other people's rows."""
        return self.cluster.url(APP, self.finbuzz_database)

    @property
    def worker_url(self) -> str:
        """The background worker's user: bound by the same rule, and it can also take new runs."""
        return self.cluster.url(WORKER, self.finbuzz_database)

    @property
    def fetcher_url(self) -> str:
        """The fetch program's user: it sees requests and market data, and nothing of any user."""
        return self.cluster.url(FETCHER, self.finbuzz_database)

    @property
    def import_dir(self) -> Path:
        """Where the founder puts files saved by hand."""
        return self.finbuzz_data_dir / "import"

    @property
    def jobs_url(self) -> str:
        """Where DBOS keeps the progress of jobs. It holds ids, never questions or answers."""
        return self.cluster.url(WORKER, f"{self.finbuzz_database}_jobs")

    @property
    def groq_key(self) -> str:
        """One key only. Groq counts use per account and bars several accounts to get round that."""
        for held in (self.groq_api_key, self.groq_api_keys):
            for key in held.get_secret_value().split(","):
                if key.strip().strip("\"'"):
                    return key.strip().strip("\"'")
        return ""
