-- Several bots per tenant (e.g. Vita Care: Customer, CX Team, Business Team),
-- each answering from its own content.
--
-- Content <-> bots is many-to-many, stored as a bot_ids array on each content
-- row. Chunks carry a copy of their source's bot_ids, because FAQ items,
-- error solutions and Unanswered answers all share hidden per-tenant
-- documents, so only the chunk knows which entry (and bots) it came from.
--
-- An EMPTY bot_ids means "the tenant's default bot". Existing content and
-- users therefore need no backfill and keep working exactly as before, and
-- anything created by code that doesn't know about bots yet still lands in
-- the default bot instead of disappearing.
--
-- Bots are deactivated, never deleted: bot_ids has no foreign key.
--
-- Applied automatically on startup; safe to run again.

ALTER TABLE public.bots
    ADD COLUMN IF NOT EXISTS slug text,
    ADD COLUMN IF NOT EXISTS persona_prompt text,
    ADD COLUMN IF NOT EXISTS welcome_message text,
    ADD COLUMN IF NOT EXISTS welcome_message_ar text,
    ADD COLUMN IF NOT EXISTS is_default boolean NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS is_active boolean NOT NULL DEFAULT true,
    ADD COLUMN IF NOT EXISTS display_order integer NOT NULL DEFAULT 0;

CREATE UNIQUE INDEX IF NOT EXISTS bots_tenant_slug_key
    ON public.bots (tenant_id, slug) WHERE slug IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS bots_one_default_per_tenant
    ON public.bots (tenant_id) WHERE is_default;

ALTER TABLE public.documents           ADD COLUMN IF NOT EXISTS bot_ids uuid[] NOT NULL DEFAULT '{}';
ALTER TABLE public.chunks              ADD COLUMN IF NOT EXISTS bot_ids uuid[] NOT NULL DEFAULT '{}';
ALTER TABLE public.media               ADD COLUMN IF NOT EXISTS bot_ids uuid[] NOT NULL DEFAULT '{}';
ALTER TABLE public.faq_items           ADD COLUMN IF NOT EXISTS bot_ids uuid[] NOT NULL DEFAULT '{}';
ALTER TABLE public.error_solutions     ADD COLUMN IF NOT EXISTS bot_ids uuid[] NOT NULL DEFAULT '{}';
ALTER TABLE public.suggested_questions ADD COLUMN IF NOT EXISTS bot_ids uuid[] NOT NULL DEFAULT '{}';
-- Which bots a user may chat with (empty = the default bot only).
ALTER TABLE public.users               ADD COLUMN IF NOT EXISTS bot_ids uuid[] NOT NULL DEFAULT '{}';

-- The bot a question was asked in, so it reaches that bot's team. NULL (older
-- rows whose conversation is gone) means the default bot.
ALTER TABLE public.unanswered_questions
    ADD COLUMN IF NOT EXISTS bot_id uuid REFERENCES public.bots(id) ON DELETE SET NULL;

-- Each tenant's existing (oldest) bot becomes its default bot.
DO $$
DECLARE
    t record;
BEGIN
    FOR t IN SELECT id FROM public.tenants LOOP
        PERFORM set_config('app.current_tenant', t.id::text, true);

        IF NOT EXISTS (SELECT 1 FROM public.bots WHERE tenant_id = t.id AND is_default) THEN
            UPDATE public.bots SET is_default = true, slug = COALESCE(slug, 'customer')
            WHERE id = (
                SELECT id FROM public.bots WHERE tenant_id = t.id ORDER BY created_at, id LIMIT 1
            );
        END IF;

        UPDATE public.unanswered_questions uq
        SET bot_id = c.bot_id
        FROM public.conversations c
        WHERE uq.tenant_id = t.id AND uq.bot_id IS NULL
          AND c.id = uq.conversation_id AND c.tenant_id = t.id;
    END LOOP;
END $$;

-- Chunks follow their source's bots, whichever code path writes them:
-- a new chunk takes its document's bot_ids (unless set explicitly), and
-- changing a document's bot_ids updates its chunks. FAQ items and error
-- solutions share one hidden document, so they push their own bot_ids to
-- their single chunk instead.
CREATE OR REPLACE FUNCTION public.chunks_inherit_bot_ids() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.bot_ids = '{}' THEN
        NEW.bot_ids := COALESCE(
            (SELECT d.bot_ids FROM public.documents d WHERE d.id = NEW.document_id), '{}'
        );
    END IF;
    RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS chunks_inherit_bot_ids ON public.chunks;
CREATE TRIGGER chunks_inherit_bot_ids BEFORE INSERT ON public.chunks
    FOR EACH ROW EXECUTE FUNCTION public.chunks_inherit_bot_ids();

CREATE OR REPLACE FUNCTION public.documents_push_bot_ids() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    UPDATE public.chunks SET bot_ids = NEW.bot_ids
    WHERE document_id = NEW.id AND tenant_id = NEW.tenant_id;
    RETURN NULL;
END $$;

DROP TRIGGER IF EXISTS documents_push_bot_ids ON public.documents;
CREATE TRIGGER documents_push_bot_ids AFTER UPDATE OF bot_ids ON public.documents
    FOR EACH ROW WHEN (OLD.bot_ids IS DISTINCT FROM NEW.bot_ids)
    EXECUTE FUNCTION public.documents_push_bot_ids();

CREATE OR REPLACE FUNCTION public.entry_push_bot_ids() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.chunk_id IS NOT NULL THEN
        UPDATE public.chunks SET bot_ids = NEW.bot_ids
        WHERE id = NEW.chunk_id AND tenant_id = NEW.tenant_id;
    END IF;
    RETURN NULL;
END $$;

DROP TRIGGER IF EXISTS faq_items_push_bot_ids ON public.faq_items;
CREATE TRIGGER faq_items_push_bot_ids AFTER INSERT OR UPDATE OF bot_ids, chunk_id ON public.faq_items
    FOR EACH ROW EXECUTE FUNCTION public.entry_push_bot_ids();

DROP TRIGGER IF EXISTS error_solutions_push_bot_ids ON public.error_solutions;
CREATE TRIGGER error_solutions_push_bot_ids AFTER INSERT OR UPDATE OF bot_ids, chunk_id ON public.error_solutions
    FOR EACH ROW EXECUTE FUNCTION public.entry_push_bot_ids();
