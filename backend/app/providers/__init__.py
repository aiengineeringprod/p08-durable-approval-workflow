"""Model provider selection. Fixture is the default and needs no network."""

from ..config import Settings
from .fixture import FixturePlanner


def build_planner(settings: Settings):
    if settings.provider == "azure":
        from .azure_chat import AzureChatPlanner

        return AzureChatPlanner(
            endpoint=settings.azure_endpoint,
            deployment=settings.azure_deployment,
            api_version=settings.azure_api_version,
            api_key=settings.azure_api_key,
        )
    return FixturePlanner()
