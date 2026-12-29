from services.bots import Bot, in_bot_sql


async def search_chunk(
    conn,
    query_embedding,
    tenant_id,
    category_id=None,
    limit: int = 3,
    threshold: float = 0.85,
    *,
    bot: Bot,
) -> list[dict]:
    embedding_str = "[" + ",".join(str(x) for x in query_embedding) + "]"

    rows = await conn.fetch(
        """
        SELECT content, document_id, slide_number, slide_title, embedding <=> $1 AS distance
        FROM chunks
        WHERE tenant_id = $2
          -- A chunk with no category applies to every category: that's how
          -- an admin's answer from Unanswered Questions without a category
          -- is found whichever category the user asks in. (Uploaded
          -- documents always have a category, so this only affects those.)
          AND ($3::uuid IS NULL OR category_id = $3 OR category_id IS NULL)
          AND {in_bot}
        ORDER BY embedding <=> $1
        LIMIT $4
        """.format(in_bot=in_bot_sql("bot_ids", 5, 6)),
        embedding_str, tenant_id, category_id, limit, bot.id, bot.is_default,
    )

    return [dict(r) for r in rows if r["distance"] < threshold]

async def search_media(
    conn,
    query_embedding,
    tenant_id,
    category_id=None,
    threshold: float = 0.20,
    *,
    bot: Bot,
):
    embedding_str = "[" + ",".join(str(x) for x in query_embedding) + "]"

    row = await conn.fetchrow(
        """
        SELECT id, filename, display_name, file_path, media_type, description, url,
               embedding <=> $1 AS distance
        FROM media
        WHERE tenant_id = $2
          AND ($3::uuid IS NULL OR category_id = $3)
          AND {in_bot}
        ORDER BY embedding <=> $1
        LIMIT 1
        """.format(in_bot=in_bot_sql("bot_ids", 4, 5)),
        embedding_str, tenant_id, category_id, bot.id, bot.is_default,
    )

    if row and row["distance"] < threshold:
        return dict(row)
    return None


def like_pattern(text: str | None) -> str | None:
    """Admin search text -> an ILIKE "contains" pattern, or None when empty.
    %, _ and backslash are escaped so they match literally (searching "50%"
    must not match everything); backslash is Postgres' default LIKE escape."""
    if not text or not text.strip():
        return None
    escaped = text.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"
