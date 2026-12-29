"""Bots: several assistants per tenant (e.g. Customer, CX Team, Business
Team), each answering from its own content. See services/bots.py for how
content and users are tied to bots (bot_ids arrays, empty = default bot)."""
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

import db
from core.auth import get_current_tenant, get_current_user_id, require_admin
from services.activity import log_detached
from services.bots import allowed_bots, clean_bot_ids, multi_bot_enabled

router = APIRouter(tags=["bots"])

_BOT_COLUMNS = (
    "id, name, slug, persona_prompt, welcome_message, welcome_message_ar, "
    "is_default, is_active, display_order, created_at"
)

# Content kinds whose bots the admin can change in bulk -> their table.
_CONTENT_TABLES = {
    "documents": "documents",
    "media": "media",
    "faq_items": "faq_items",
    "error_solutions": "error_solutions",
    "suggested_questions": "suggested_questions",
}


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "bot"


class BotRequest(BaseModel):
    name: str
    persona_prompt: str | None = None
    welcome_message: str | None = None
    welcome_message_ar: str | None = None
    display_order: int | None = None


class BotUpdateRequest(BaseModel):
    name: str | None = None
    persona_prompt: str | None = None
    welcome_message: str | None = None
    welcome_message_ar: str | None = None
    display_order: int | None = None
    is_active: bool | None = None


class BotIdsRequest(BaseModel):
    bot_ids: list[str]


class ContentBotsRequest(BaseModel):
    kind: str
    ids: list[str]
    bot_ids: list[str]
    # set: replace the items' bots; add/remove: change just these bots.
    mode: str = "set"


@router.get("/bots/mine")
async def my_bots(
    tenant_id: str = Depends(get_current_tenant),
    user_id: str = Depends(get_current_user_id),
):
    """The bots the chat page's switcher offers (just the default bot while
    multi-bot is off)."""
    async with db.tenant_connection(tenant_id) as conn:
        bots = await allowed_bots(conn, tenant_id, user_id)
        rows = await conn.fetch(
            "SELECT id, name, slug, welcome_message, welcome_message_ar, is_default FROM bots "
            "WHERE tenant_id = $1 AND id = ANY($2::uuid[])",
            tenant_id, [b.id for b in bots],
        )
    by_id = {str(r["id"]): dict(r) for r in rows}
    return {
        "enabled": multi_bot_enabled(),
        "bots": [by_id[b.id] for b in bots if b.id in by_id],
    }


@router.get("/admin/bots")
async def list_bots(tenant_id: str = Depends(require_admin)):
    async with db.tenant_connection(tenant_id) as conn:
        rows = await conn.fetch(
            f"SELECT {_BOT_COLUMNS} FROM bots WHERE tenant_id = $1 "
            "ORDER BY is_default DESC, display_order, created_at",
            tenant_id,
        )
    return {"enabled": multi_bot_enabled(), "bots": [dict(r) for r in rows]}


@router.post("/admin/bots")
async def create_bot(
    body: BotRequest,
    tenant_id: str = Depends(require_admin),
    actor_id: str = Depends(get_current_user_id),
):
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Name is required")
    async with db.tenant_connection(tenant_id) as conn:
        base = _slugify(name)
        slug, n = base, 2
        while await conn.fetchval("SELECT 1 FROM bots WHERE tenant_id = $1 AND slug = $2", tenant_id, slug):
            slug, n = f"{base}-{n}", n + 1
        row = await conn.fetchrow(
            f"""
            INSERT INTO bots (tenant_id, name, system_prompt, slug, persona_prompt,
                              welcome_message, welcome_message_ar, display_order)
            VALUES ($1, $2, '', $3, $4, $5, $6, COALESCE($7, 0))
            RETURNING {_BOT_COLUMNS}
            """,
            tenant_id, name, slug, body.persona_prompt, body.welcome_message,
            body.welcome_message_ar, body.display_order,
        )
    await log_detached(tenant_id, actor_id, "bot.create", name)
    return dict(row)


@router.patch("/admin/bots/{bot_id}")
async def update_bot(
    bot_id: str,
    body: BotUpdateRequest,
    tenant_id: str = Depends(require_admin),
    actor_id: str = Depends(get_current_user_id),
):
    fields = body.model_dump(exclude_unset=True)
    if "name" in fields:
        fields["name"] = (fields["name"] or "").strip()
        if not fields["name"]:
            raise HTTPException(status_code=400, detail="Name is required")
    async with db.tenant_connection(tenant_id) as conn:
        current = await conn.fetchrow(
            "SELECT is_default FROM bots WHERE id = $1 AND tenant_id = $2", bot_id, tenant_id,
        )
        if current is None:
            raise HTTPException(status_code=404, detail="Bot not found")
        if fields.get("is_active") is False and current["is_default"]:
            raise HTTPException(status_code=400, detail="The main bot can't be deactivated")
        if fields:
            sets = ", ".join(f"{col} = ${i + 3}" for i, col in enumerate(fields))
            row = await conn.fetchrow(
                f"UPDATE bots SET {sets} WHERE id = $1 AND tenant_id = $2 RETURNING {_BOT_COLUMNS}",
                bot_id, tenant_id, *fields.values(),
            )
        else:
            row = await conn.fetchrow(
                f"SELECT {_BOT_COLUMNS} FROM bots WHERE id = $1 AND tenant_id = $2", bot_id, tenant_id,
            )
    await log_detached(tenant_id, actor_id, "bot.update", row["name"])
    return dict(row)


@router.put("/admin/users/{user_id}/bots")
async def set_user_bots(
    user_id: str,
    body: BotIdsRequest,
    tenant_id: str = Depends(require_admin),
    actor_id: str = Depends(get_current_user_id),
):
    async with db.tenant_connection(tenant_id) as conn:
        bot_ids = await clean_bot_ids(conn, tenant_id, body.bot_ids)
        email = await conn.fetchval(
            "UPDATE users SET bot_ids = $1 WHERE id = $2 AND tenant_id = $3 RETURNING email",
            bot_ids, user_id, tenant_id,
        )
    if email is None:
        raise HTTPException(status_code=404, detail="User not found")
    await log_detached(tenant_id, actor_id, "user.bots", email)
    return {"status": "updated", "bot_ids": bot_ids}


@router.put("/admin/content/bots")
async def set_content_bots(
    body: ContentBotsRequest,
    tenant_id: str = Depends(require_admin),
    actor_id: str = Depends(get_current_user_id),
):
    """Which bots one or more content items belong to. Changing a document's
    or FAQ entry's bots also updates its search chunks (database triggers)."""
    table = _CONTENT_TABLES.get(body.kind)
    if table is None:
        raise HTTPException(status_code=400, detail="Unknown content type")
    if body.mode not in ("set", "add", "remove"):
        raise HTTPException(status_code=400, detail="Unknown mode")
    if not body.ids:
        return {"status": "updated", "updated": 0}
    async with db.tenant_connection(tenant_id) as conn:
        bot_ids = await clean_bot_ids(conn, tenant_id, body.bot_ids)
        if body.mode == "set" and not bot_ids:
            raise HTTPException(status_code=400, detail="Choose at least one bot")
        if await conn.fetchval(
            f"SELECT 1 FROM {table} WHERE tenant_id = $1 AND id = ANY($2::uuid[]) AND category_id IS NOT NULL LIMIT 1",
            tenant_id, body.ids,
        ):
            raise HTTPException(
                status_code=409,
                detail="This item follows its category's bots. Change the category's bots instead.",
            )
        default_id = await conn.fetchval(
            "SELECT id FROM bots WHERE tenant_id = $1 AND is_default", tenant_id,
        )
        # An empty bot_ids means the default bot, so add/remove first spell
        # that out before changing the list.
        current = "(CASE WHEN bot_ids = '{}' THEN ARRAY[$4::uuid] ELSE bot_ids END)"
        new_value = {
            "set": "$3::uuid[]",
            "add": f"(SELECT array_agg(DISTINCT b) FROM unnest({current} || $3::uuid[]) b)",
            "remove": f"(SELECT coalesce(array_agg(b), '{{}}') FROM unnest({current}) b WHERE b <> ALL($3::uuid[]))",
        }[body.mode]
        # Postgres rejects unused parameters: only add/remove use $4.
        args = [tenant_id, body.ids, bot_ids] + ([default_id] if body.mode != "set" else [])
        rows = await conn.fetch(
            f"UPDATE {table} SET bot_ids = {new_value} "
            "WHERE tenant_id = $1 AND id = ANY($2::uuid[]) RETURNING id, bot_ids",
            *args,
        )
        if any(not r["bot_ids"] for r in rows):
            # Removing an item's last bot would silently put it back in the
            # default bot (empty = default); refuse instead.
            raise HTTPException(
                status_code=400,
                detail="Every item needs at least one bot. Delete the item instead.",
            )
    await log_detached(tenant_id, actor_id, "content.bots", f"{body.kind} x{len(rows)}")
    return {"status": "updated", "updated": len(rows)}


# Category kinds -> their table (Knowledge Base categories, FAQ categories).
_CATEGORY_TABLES = {"kb": "categories", "faq": "faq_categories"}


@router.put("/admin/categories/{kind}/{category_id}/bots")
async def set_category_bots(
    kind: str,
    category_id: str,
    body: BotIdsRequest,
    tenant_id: str = Depends(require_admin),
    actor_id: str = Depends(get_current_user_id),
):
    """Which bots a category is in. Everything filed in it follows (database
    triggers), down to the search chunks."""
    table = _CATEGORY_TABLES.get(kind)
    if table is None:
        raise HTTPException(status_code=400, detail="Unknown category type")
    async with db.tenant_connection(tenant_id) as conn:
        bot_ids = await clean_bot_ids(conn, tenant_id, body.bot_ids)
        if not bot_ids:
            raise HTTPException(status_code=400, detail="Choose at least one bot")
        name_sql = "name" if kind == "kb" else "COALESCE(NULLIF(name_en, ''), name_ar)"
        row = await conn.fetchrow(
            f"UPDATE {table} SET bot_ids = $1 WHERE id = $2 AND tenant_id = $3 RETURNING {name_sql} AS name",
            bot_ids, category_id, tenant_id,
        )
    if row is None:
        raise HTTPException(status_code=404, detail="Category not found")
    await log_detached(tenant_id, actor_id, "category.bots", row["name"] or "")
    return {"status": "updated", "bot_ids": bot_ids}
