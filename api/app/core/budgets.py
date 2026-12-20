from __future__ import annotations

from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import ProviderUsage


class BudgetExceeded(Exception):
    def __init__(self, provider: str, message: str = "budget exhausted"):
        super().__init__(f"{provider}: {message}")
        self.provider = provider


DEFAULT_LIMITS: dict[str, dict[str, int]] = {
    "llm": {"daily_calls": settings.LLM_DAILY_CALL_BUDGET, "daily_units": settings.LLM_DAILY_TOKEN_BUDGET},
    "tavily": {"daily_calls": settings.TAVILY_DAILY_BUDGET, "monthly_calls": settings.TAVILY_MONTHLY_BUDGET},
    "firecrawl": {"daily_calls": settings.FIRECRAWL_DAILY_BUDGET},
    "x": {"daily_calls": settings.X_MAX_REQUESTS_PER_DAY},
    "github_dispatch": {"daily_calls": settings.DISCOVERY_DISPATCH_MAX_PER_DAY},
}


def limits_for(provider: str) -> dict[str, int]:
    base = dict(DEFAULT_LIMITS.get(provider, {}))
    if provider == "llm":
        base["daily_calls"] = settings.LLM_DAILY_CALL_BUDGET
        base["daily_units"] = settings.LLM_DAILY_TOKEN_BUDGET
    elif provider == "tavily":
        base["daily_calls"] = settings.TAVILY_DAILY_BUDGET
        base["monthly_calls"] = settings.TAVILY_MONTHLY_BUDGET
    elif provider == "firecrawl":
        base["daily_calls"] = settings.FIRECRAWL_DAILY_BUDGET
    elif provider == "x":
        base["daily_calls"] = settings.X_MAX_REQUESTS_PER_DAY
    elif provider == "github_dispatch":
        base["daily_calls"] = settings.DISCOVERY_DISPATCH_MAX_PER_DAY
    return base


async def get_usage(session: AsyncSession, provider: str, day: date | None = None) -> ProviderUsage | None:
    day = day or datetime.now(UTC).date()
    return await session.get(ProviderUsage, (provider, day))


async def usage_totals(session: AsyncSession, provider: str) -> dict[str, int]:
    day = datetime.now(UTC).date()
    today = await session.get(ProviderUsage, (provider, day))
    month_start = day.replace(day=1)
    rows = (
        await session.execute(
            select(ProviderUsage).where(
                ProviderUsage.provider == provider,
                ProviderUsage.day >= month_start,
                ProviderUsage.day <= day,
            )
        )
    ).scalars().all()
    return {
        "today_calls": today.calls if today else 0,
        "today_units": today.units if today else 0,
        "month_calls": sum(r.calls for r in rows),
        "month_units": sum(r.units for r in rows),
    }


async def check_budget(session: AsyncSession, provider: str, calls: int = 1, units: int = 0) -> None:
    limits = limits_for(provider)
    totals = await usage_totals(session, provider)
    if "daily_calls" in limits and totals["today_calls"] + calls > limits["daily_calls"]:
        raise BudgetExceeded(provider, "daily call budget exhausted")
    if "daily_units" in limits and totals["today_units"] + units > limits["daily_units"]:
        raise BudgetExceeded(provider, "daily token budget exhausted")
    if "monthly_calls" in limits and totals["month_calls"] + calls > limits["monthly_calls"]:
        raise BudgetExceeded(provider, "monthly call budget exhausted")


async def record_usage(
    session: AsyncSession, provider: str, calls: int = 1, units: int = 0, *, commit: bool = True
) -> None:
    day = datetime.now(UTC).date()
    stmt = (
        pg_insert(ProviderUsage)
        .values(provider=provider, day=day, calls=calls, units=units)
        .on_conflict_do_update(
            index_elements=[ProviderUsage.provider, ProviderUsage.day],
            set_={
                "calls": ProviderUsage.calls + calls,
                "units": ProviderUsage.units + units,
            },
        )
    )
    await session.execute(stmt)
    if commit:
        await session.commit()


async def consume_budget(
    session: AsyncSession, provider: str, *, calls: int = 1, units: int = 0, commit: bool = True
) -> None:
    """Check then record a call (use before the external request)."""
    await check_budget(session, provider, calls=calls, units=units)
    await record_usage(session, provider, calls=calls, units=units, commit=commit)


async def reserve_budget(session: AsyncSession, provider: str, *, calls: int = 1, units: int = 0) -> None:
    """Atomic check + increment used by the API (which commits its own transaction)."""
    await check_budget(session, provider, calls=calls, units=units)
    await record_usage(session, provider, calls=calls, units=units, commit=False)
