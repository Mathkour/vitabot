-- A category decides its bots: Knowledge Base categories and FAQ categories
-- get a bot_ids array (same meaning as on content: EMPTY = the tenant's
-- default bot), and everything filed in a category follows it. A category
-- for one bot (e.g. "CX procedures") can then never show up in another.
--
-- Content keeps its own bot_ids column, kept equal to its category's by the
-- triggers below, so search, chunks and every bot-scoped list keep working
-- unchanged. Content with no category (uncategorized FAQ items and error
-- solutions, Unanswered answers) keeps its own bots.
--
-- Applied automatically on startup; safe to run again.

ALTER TABLE public.categories     ADD COLUMN IF NOT EXISTS bot_ids uuid[] NOT NULL DEFAULT '{}';
ALTER TABLE public.faq_categories ADD COLUMN IF NOT EXISTS bot_ids uuid[] NOT NULL DEFAULT '{}';

-- Content in a category takes the category's bots, whenever it is added,
-- moved to another category, or has its bots changed directly.
CREATE OR REPLACE FUNCTION public.kb_content_follow_category() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.category_id IS NOT NULL THEN
        NEW.bot_ids := COALESCE(
            (SELECT c.bot_ids FROM public.categories c WHERE c.id = NEW.category_id), NEW.bot_ids
        );
    END IF;
    RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION public.faq_content_follow_category() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.category_id IS NOT NULL THEN
        NEW.bot_ids := COALESCE(
            (SELECT c.bot_ids FROM public.faq_categories c WHERE c.id = NEW.category_id), NEW.bot_ids
        );
    END IF;
    RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS documents_follow_category ON public.documents;
CREATE TRIGGER documents_follow_category BEFORE INSERT OR UPDATE OF bot_ids, category_id ON public.documents
    FOR EACH ROW EXECUTE FUNCTION public.kb_content_follow_category();

DROP TRIGGER IF EXISTS media_follow_category ON public.media;
CREATE TRIGGER media_follow_category BEFORE INSERT OR UPDATE OF bot_ids, category_id ON public.media
    FOR EACH ROW EXECUTE FUNCTION public.kb_content_follow_category();

DROP TRIGGER IF EXISTS suggested_questions_follow_category ON public.suggested_questions;
CREATE TRIGGER suggested_questions_follow_category BEFORE INSERT OR UPDATE OF bot_ids, category_id ON public.suggested_questions
    FOR EACH ROW EXECUTE FUNCTION public.kb_content_follow_category();

DROP TRIGGER IF EXISTS faq_items_follow_category ON public.faq_items;
CREATE TRIGGER faq_items_follow_category BEFORE INSERT OR UPDATE OF bot_ids, category_id ON public.faq_items
    FOR EACH ROW EXECUTE FUNCTION public.faq_content_follow_category();

DROP TRIGGER IF EXISTS error_solutions_follow_category ON public.error_solutions;
CREATE TRIGGER error_solutions_follow_category BEFORE INSERT OR UPDATE OF bot_ids, category_id ON public.error_solutions
    FOR EACH ROW EXECUTE FUNCTION public.faq_content_follow_category();

-- Changing a category's bots moves everything in it (documents then pass
-- the change on to their chunks, FAQ items and error solutions to theirs).
CREATE OR REPLACE FUNCTION public.categories_push_bot_ids() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    UPDATE public.documents SET bot_ids = NEW.bot_ids
    WHERE category_id = NEW.id AND tenant_id = NEW.tenant_id AND bot_ids IS DISTINCT FROM NEW.bot_ids;
    UPDATE public.media SET bot_ids = NEW.bot_ids
    WHERE category_id = NEW.id AND tenant_id = NEW.tenant_id AND bot_ids IS DISTINCT FROM NEW.bot_ids;
    UPDATE public.suggested_questions SET bot_ids = NEW.bot_ids
    WHERE category_id = NEW.id AND tenant_id = NEW.tenant_id AND bot_ids IS DISTINCT FROM NEW.bot_ids;
    RETURN NULL;
END $$;

DROP TRIGGER IF EXISTS categories_push_bot_ids ON public.categories;
CREATE TRIGGER categories_push_bot_ids AFTER UPDATE OF bot_ids ON public.categories
    FOR EACH ROW WHEN (OLD.bot_ids IS DISTINCT FROM NEW.bot_ids)
    EXECUTE FUNCTION public.categories_push_bot_ids();

CREATE OR REPLACE FUNCTION public.faq_categories_push_bot_ids() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    UPDATE public.faq_items SET bot_ids = NEW.bot_ids
    WHERE category_id = NEW.id AND tenant_id = NEW.tenant_id AND bot_ids IS DISTINCT FROM NEW.bot_ids;
    UPDATE public.error_solutions SET bot_ids = NEW.bot_ids
    WHERE category_id = NEW.id AND tenant_id = NEW.tenant_id AND bot_ids IS DISTINCT FROM NEW.bot_ids;
    RETURN NULL;
END $$;

DROP TRIGGER IF EXISTS faq_categories_push_bot_ids ON public.faq_categories;
CREATE TRIGGER faq_categories_push_bot_ids AFTER UPDATE OF bot_ids ON public.faq_categories
    FOR EACH ROW WHEN (OLD.bot_ids IS DISTINCT FROM NEW.bot_ids)
    EXECUTE FUNCTION public.faq_categories_push_bot_ids();

-- Existing categories start in every bot their content is already in (an
-- empty bot_ids counts as the default bot); a category that only holds
-- default-bot content stays '{}'. The push triggers then line its content up.
DO $$
DECLARE
    t record;
    default_id uuid;
BEGIN
    FOR t IN SELECT id FROM public.tenants LOOP
        PERFORM set_config('app.current_tenant', t.id::text, true);
        SELECT id INTO default_id FROM public.bots WHERE tenant_id = t.id AND is_default LIMIT 1;
        CONTINUE WHEN default_id IS NULL;

        UPDATE public.categories c SET bot_ids = u.ids
        FROM (
            SELECT category_id, array_agg(DISTINCT b ORDER BY b) AS ids
            FROM (
                SELECT category_id, unnest(CASE WHEN bot_ids = '{}' THEN ARRAY[default_id] ELSE bot_ids END) AS b
                FROM public.documents WHERE tenant_id = t.id AND category_id IS NOT NULL
                UNION ALL
                SELECT category_id, unnest(CASE WHEN bot_ids = '{}' THEN ARRAY[default_id] ELSE bot_ids END)
                FROM public.media WHERE tenant_id = t.id AND category_id IS NOT NULL
                UNION ALL
                SELECT category_id, unnest(CASE WHEN bot_ids = '{}' THEN ARRAY[default_id] ELSE bot_ids END)
                FROM public.suggested_questions WHERE tenant_id = t.id AND category_id IS NOT NULL
            ) x
            GROUP BY category_id
        ) u
        WHERE c.id = u.category_id AND c.tenant_id = t.id AND u.ids <> ARRAY[default_id];

        UPDATE public.faq_categories c SET bot_ids = u.ids
        FROM (
            SELECT category_id, array_agg(DISTINCT b ORDER BY b) AS ids
            FROM (
                SELECT category_id, unnest(CASE WHEN bot_ids = '{}' THEN ARRAY[default_id] ELSE bot_ids END) AS b
                FROM public.faq_items WHERE tenant_id = t.id AND category_id IS NOT NULL
                UNION ALL
                SELECT category_id, unnest(CASE WHEN bot_ids = '{}' THEN ARRAY[default_id] ELSE bot_ids END)
                FROM public.error_solutions WHERE tenant_id = t.id AND category_id IS NOT NULL
            ) x
            GROUP BY category_id
        ) u
        WHERE c.id = u.category_id AND c.tenant_id = t.id AND u.ids <> ARRAY[default_id];

        -- Categories left at '{}' never fired the push trigger: line up any
        -- content in them that was in other bots.
        UPDATE public.documents d SET bot_ids = '{}' FROM public.categories c
        WHERE d.category_id = c.id AND d.tenant_id = t.id AND c.bot_ids = '{}' AND d.bot_ids <> '{}';
        UPDATE public.media m SET bot_ids = '{}' FROM public.categories c
        WHERE m.category_id = c.id AND m.tenant_id = t.id AND c.bot_ids = '{}' AND m.bot_ids <> '{}';
        UPDATE public.suggested_questions q SET bot_ids = '{}' FROM public.categories c
        WHERE q.category_id = c.id AND q.tenant_id = t.id AND c.bot_ids = '{}' AND q.bot_ids <> '{}';
        UPDATE public.faq_items f SET bot_ids = '{}' FROM public.faq_categories c
        WHERE f.category_id = c.id AND f.tenant_id = t.id AND c.bot_ids = '{}' AND f.bot_ids <> '{}';
        UPDATE public.error_solutions e SET bot_ids = '{}' FROM public.faq_categories c
        WHERE e.category_id = c.id AND e.tenant_id = t.id AND c.bot_ids = '{}' AND e.bot_ids <> '{}';
    END LOOP;
END $$;
