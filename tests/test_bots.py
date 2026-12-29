"""Which bot a chat uses, and who may use it (services/bots.py)."""
import asyncio

import pytest
from fastapi import HTTPException

from services import bots

DEFAULT = {"id": "b-customer", "is_default": True, "name": "Customer", "persona_prompt": None}
CX = {"id": "b-cx", "is_default": False, "name": "CX Team", "persona_prompt": "Help CX agents."}


class FakeConn:
    def __init__(self, allowed_rows):
        self.allowed_rows = allowed_rows  # what allowed_bots' query returns for the user

    async def fetchrow(self, sql, *args):
        assert "FROM bots" in sql
        return DEFAULT

    async def fetch(self, sql, *args):
        assert "FROM bots" in sql and "u.bot_ids" in sql
        return self.allowed_rows


def resolve(conn, requested=None):
    return asyncio.run(bots.resolve_chat_bot(conn, "t", "u", requested))


def test_flag_off_always_uses_default_bot(monkeypatch):
    monkeypatch.delenv("MULTI_BOT_ENABLED", raising=False)
    # Even a requested bot the user has (or a CX conversation) resolves to the default bot.
    assert resolve(FakeConn([CX]), requested="b-cx").id == "b-customer"


def test_flag_on_new_chat_uses_first_allowed_bot(monkeypatch):
    monkeypatch.setenv("MULTI_BOT_ENABLED", "true")
    assert resolve(FakeConn([DEFAULT, CX])).id == "b-customer"
    assert resolve(FakeConn([CX])).id == "b-cx"


def test_flag_on_requested_allowed_bot(monkeypatch):
    monkeypatch.setenv("MULTI_BOT_ENABLED", "true")
    bot = resolve(FakeConn([DEFAULT, CX]), requested="b-cx")
    assert bot.id == "b-cx" and not bot.is_default and bot.persona_prompt == "Help CX agents."


def test_flag_on_requested_bot_without_access_is_403(monkeypatch):
    # A customer asking for the CX bot must be refused, never quietly
    # answered from another bot's content.
    monkeypatch.setenv("MULTI_BOT_ENABLED", "true")
    with pytest.raises(HTTPException) as e:
        resolve(FakeConn([DEFAULT]), requested="b-cx")
    assert e.value.status_code == 403


def test_flag_on_user_with_no_bots_is_403(monkeypatch):
    monkeypatch.setenv("MULTI_BOT_ENABLED", "true")
    with pytest.raises(HTTPException) as e:
        resolve(FakeConn([]))
    assert e.value.status_code == 403


def test_in_bot_sql_treats_empty_bot_ids_as_default_bot():
    assert bots.in_bot_sql("bot_ids", 5, 6) == "($5::uuid = ANY(bot_ids) OR (bot_ids = '{}' AND $6::boolean))"


# ── PUT /admin/content/bots ──

import re

from routers import bots as bots_router


class BulkConn:
    """Checks every query's $N placeholders match the arguments passed:
    Postgres rejects a query whose arguments it doesn't use."""

    def __init__(self, result_bot_ids, categorized=False):
        self.result_bot_ids = result_bot_ids
        self.categorized = categorized

    def _check(self, sql, args):
        used = {int(n) for n in re.findall(r"\$(\d+)", sql)}
        assert used == set(range(1, len(args) + 1)), (sql, len(args))

    async def fetchval(self, sql, *args):
        self._check(sql, args)
        if "count(*)" in sql:
            return len(args[1])
        if "category_id IS NOT NULL" in sql:
            return 1 if self.categorized else None
        return "b-customer"

    async def fetch(self, sql, *args):
        self._check(sql, args)
        return [{"id": "item-1", "bot_ids": self.result_bot_ids}]


def run_bulk(monkeypatch, mode, result_bot_ids, categorized=False):
    import contextlib
    conn = BulkConn(result_bot_ids, categorized)

    @contextlib.asynccontextmanager
    async def fake_tc(_tenant):
        yield conn

    async def no_log(*_a, **_k):
        pass

    monkeypatch.setattr(bots_router.db, "tenant_connection", fake_tc)
    monkeypatch.setattr(bots_router, "log_detached", no_log)
    body = bots_router.ContentBotsRequest(
        kind="documents", ids=["11111111-1111-1111-1111-111111111111"],
        bot_ids=["22222222-2222-2222-2222-222222222222"], mode=mode,
    )
    return asyncio.run(bots_router.set_content_bots(body, tenant_id="t", actor_id="a"))


@pytest.mark.parametrize("mode", ["set", "add", "remove"])
def test_bulk_bot_change_passes_exactly_the_used_parameters(monkeypatch, mode):
    assert run_bulk(monkeypatch, mode, ["22222222-2222-2222-2222-222222222222"])["updated"] == 1


def test_bulk_bot_change_refuses_to_leave_an_item_without_bots(monkeypatch):
    # An empty bot_ids would silently put the item back in the main bot.
    with pytest.raises(HTTPException) as e:
        run_bulk(monkeypatch, "remove", [])
    assert e.value.status_code == 400


def test_bulk_bot_change_refuses_items_in_a_category(monkeypatch):
    # A category decides its content's bots; per-item changes would be undone.
    with pytest.raises(HTTPException) as e:
        run_bulk(monkeypatch, "set", ["22222222-2222-2222-2222-222222222222"], categorized=True)
    assert e.value.status_code == 409


def test_viewer_bot_is_unfiltered_while_multi_bot_is_off(monkeypatch):
    monkeypatch.delenv("MULTI_BOT_ENABLED", raising=False)
    result = asyncio.run(bots.viewer_bot(request=None, bot_id="b-cx", credentials=None, tenant_id="t", role="member"))
    assert result is None
