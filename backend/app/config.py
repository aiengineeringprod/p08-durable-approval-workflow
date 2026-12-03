"""Process configuration. Secrets come from the environment, never from source."""

import json
import os
from dataclasses import dataclass, field

from .contracts import Principal

PROVIDERS = frozenset({"fixture", "azure"})


@dataclass(frozen=True)
class Settings:
    database_url: str
    auth_keys: dict[str, Principal]
    provider: str = "fixture"
    azure_endpoint: str = ""
    azure_deployment: str = ""
    azure_api_version: str = "2024-10-21"
    azure_api_key: str = field(default="", repr=False)
    # Policy thresholds are versioned with POLICY_VERSION in policies/__init__.py.
    default_deadline_seconds: float = 10.0
    ledger_max_retries: int = 2
    approval_ttl_seconds: int = 24 * 3600
    model_call_budget: int = 1

    @classmethod
    def from_env(cls) -> "Settings":
        keys = json.loads(os.environ["AUTH_KEYS"])
        if not isinstance(keys, dict) or not keys:
            raise ValueError("AUTH_KEYS must be a non-empty object")
        if any(len(key) < 32 or key.startswith("replace-") for key in keys):
            raise ValueError("Every API key must be random and at least 32 characters")
        provider = os.getenv("MODEL_PROVIDER", "fixture")
        if provider not in PROVIDERS:
            raise ValueError("MODEL_PROVIDER must be fixture or azure")
        endpoint = os.getenv("AZURE_OPENAI_ENDPOINT", "")
        deployment = os.getenv("AZURE_OPENAI_CHAT_DEPLOYMENT", "")
        if provider == "azure" and not (endpoint and deployment):
            raise ValueError("Azure provider requires endpoint and chat deployment")
        return cls(
            database_url=os.environ["DATABASE_URL"],
            auth_keys={key: Principal.model_validate(value) for key, value in keys.items()},
            provider=provider,
            azure_endpoint=endpoint,
            azure_deployment=deployment,
            azure_api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-10-21"),
            azure_api_key=os.getenv("AZURE_OPENAI_API_KEY", ""),
        )
