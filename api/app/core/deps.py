from __future__ import annotations

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.llm import BudgetedLLM, build_llm
from app.core.storage import Storage, get_storage


async def get_llm(session: AsyncSession = Depends(get_session)) -> BudgetedLLM:
    return build_llm(session)


def get_storage_dep() -> Storage:
    return get_storage()
