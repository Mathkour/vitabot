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
