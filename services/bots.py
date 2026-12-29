"""Several bots per tenant, each answering from its own content.

Content rows (documents, chunks, media, faq_items, error_solutions,
suggested_questions) and users carry a bot_ids array: the bots that content
belongs to, or the bots a user may chat with. An EMPTY bot_ids means "the
tenant's default bot", so content and users created before bots existed (or
by code that doesn't set bot_ids) belong to the default bot.

While MULTI_BOT_ENABLED is off, every chat uses the default bot, which still
sees all content that has no bot_ids, i.e. everything: behaviour is exactly
as before bots existed.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from fastapi import HTTPException


def multi_bot_enabled() -> bool:
    return os.environ.get("MULTI_BOT_ENABLED", "").strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Bot:
    id: str
    is_default: bool
    name: str = ""
    persona_prompt: str | None = None


def in_bot_sql(column: str, bot_param: int, default_param: int) -> str:
    """SQL condition: the row in `column` (a bot_ids array) belongs to the bot
    passed as $bot_param, whose is_default flag is $default_param."""
    return (
        f"(${bot_param}::uuid = ANY({column}) "
        f"OR ({column} = '{{}}' AND ${default_param}::boolean))"
    )


def _to_bot(row) -> Bot:
    return Bot(
        id=str(row["id"]), is_default=row["is_default"],
        name=row["name"], persona_prompt=row["persona_prompt"],
    )


async def default_bot(conn, tenant_id: str) -> Bot:
    row = await conn.fetchrow(
        "SELECT id, is_default, name, persona_prompt FROM bots "
        "WHERE tenant_id = $1 ORDER BY is_default DESC, created_at, id LIMIT 1",
        tenant_id,
    )
    if row is None:
        raise HTTPException(status_code=400, detail="No bot found for this tenant")
    return _to_bot(row)


async def allowed_bots(conn, tenant_id: str, user_id: str) -> list[Bot]:
    """Active bots the user may chat with, default bot first."""
    if not multi_bot_enabled():
        return [await default_bot(conn, tenant_id)]
    rows = await conn.fetch(
        """
        SELECT b.id, b.is_default, b.name, b.persona_prompt
        FROM bots b
        JOIN users u ON u.id = $2 AND u.tenant_id = b.tenant_id
        WHERE b.tenant_id = $1 AND b.is_active
          AND (b.id = ANY(u.bot_ids) OR (u.bot_ids = '{}' AND b.is_default))
        ORDER BY b.is_default DESC, b.display_order, b.created_at
        """,
        tenant_id, user_id,
    )
    return [_to_bot(r) for r in rows]


async def resolve_chat_bot(conn, tenant_id: str, user_id: str, requested_bot_id: str | None) -> Bot:
    """The bot a new or continued chat uses. A requested bot the user may not
    use is a 403, never a silent fallback to another bot's content."""
    bots = await allowed_bots(conn, tenant_id, user_id)
    if not multi_bot_enabled():
        return bots[0]
    if requested_bot_id:
        for b in bots:
            if b.id == str(requested_bot_id):
                return b
        raise HTTPException(status_code=403, detail="You don't have access to this bot")
    if not bots:
        raise HTTPException(status_code=403, detail="You don't have access to any bot")
    return bots[0]
