from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from app.core.config import settings


@dataclass
class ProviderContact:
    name: str | None
    title: str | None
    email: str | None
    linkedin_url: str | None
    source_url: str | None
    verified: bool


class NotConfigured(Exception):
    pass


class EnrichmentProvider(Protocol):
    key: str
    env_key: str

    def enabled(self) -> bool: ...

    async def find_contacts(self, company_name: str, domain: str | None) -> list[ProviderContact]: ...


class _StubProvider:
    """Adapter shell for a paid provider. No vendor calls are made in the MVP (all are paid / off by default).

    The contract that matters is enforced in `usable()`: only results the provider marks *verified* are ever stored,
    and nothing here can guess an address."""

    key = ""
    env_key = ""

    def enabled(self) -> bool:
        return bool(getattr(settings, self.env_key, ""))

    async def find_contacts(self, company_name: str, domain: str | None) -> list[ProviderContact]:
        if not self.enabled():
            raise NotConfigured(f"{self.key}: set {self.env_key} to enable")
        raise NotImplementedError(f"{self.key} integration is not implemented in the MVP")


def _make(key: str, env_key: str) -> type[_StubProvider]:
    return type(f"{key.title().replace('_', '')}Provider", (_StubProvider,), {"key": key, "env_key": env_key})


PROVIDERS: dict[str, _StubProvider] = {
    p.key: p
    for p in (
        _make("context_dev", "CONTEXT_DEV_API_KEY")(),
        _make("mailmeteor", "MAILMETEOR_API_KEY")(),
        _make("leadocean", "LEADOCEAN_API_KEY")(),
        _make("apify", "APIFY_TOKEN")(),
        _make("openenrich", "OPENENRICH_API_KEY")(),
        _make("socialcrawl", "SOCIALCRAWL_API_KEY")(),
    )
}


def usable(contacts: list[ProviderContact]) -> list[ProviderContact]:
    """Only verified provider results may be stored."""
    return [c for c in contacts if c.verified and (c.email or c.linkedin_url)]
