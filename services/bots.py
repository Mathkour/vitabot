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
import uuid
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Query, Request
from fastapi.security import HTTPAuthorizationCredentials

import db
from core.auth import bearer_scheme, get_current_role, get_current_tenant, get_current_user_id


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


def scope_sql(column: str, bot_param: int, default_param: int) -> str:
    """Like in_bot_sql, but a NULL $bot_param means "no bot filter" (an admin
    browsing all content, or multi-bot switched off)."""
    return (
        f"(${bot_param}::uuid IS NULL OR ${bot_param}::uuid = ANY({column}) "
        f"OR ({column} = '{{}}' AND ${default_param}::boolean))"
    )


def scope_args(bot: Bot | None) -> tuple[str | None, bool]:
    return (bot.id, bot.is_default) if bot else (None, False)


async def viewer_bot(
    request: Request,
    bot_id: str | None = Query(default=None),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    tenant_id: str = Depends(get_current_tenant),
    role: str = Depends(get_current_role),
) -> Bot | None:
    """The bot whose content a member-facing list (categories, FAQ, videos,
    suggested questions) shows. None means unfiltered: always while
    multi-bot is off (so nothing changes), and for an admin who didn't pick
    a bot. Everyone else gets the bot they asked for if they may use it
    (403 otherwise), or their first bot."""
    if not multi_bot_enabled():
        return None
    if role in ("admin", "superadmin") and not bot_id:
        return None
    user_id = await get_current_user_id(request, credentials)
    async with db.tenant_connection(tenant_id) as conn:
        return await resolve_chat_bot(conn, tenant_id, user_id, bot_id)


async def clean_bot_ids(conn, tenant_id: str, bot_ids: list[str] | None) -> list[str]:
    """Validated, de-duplicated bot ids for a content row or user. Empty
    means the tenant's default bot."""
    ids: list[str] = []
    for raw in bot_ids or []:
        try:
            value = str(uuid.UUID(str(raw).strip()))
        except (ValueError, AttributeError):
            raise HTTPException(status_code=400, detail="Unknown bot")
        if value not in ids:
            ids.append(value)
    if ids:
        found = await conn.fetchval(
            "SELECT count(*) FROM bots WHERE tenant_id = $1 AND id = ANY($2::uuid[])", tenant_id, ids,
        )
        if found != len(ids):
            raise HTTPException(status_code=400, detail="Unknown bot")
    return ids


def parse_form_bot_ids(value: str | None) -> list[str]:
    """bot_ids sent as a multipart form field: comma-separated ids."""
    return [v for v in (value or "").split(",") if v.strip()]
