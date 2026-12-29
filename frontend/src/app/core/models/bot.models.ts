export interface Bot {
  id: string;
  name: string;
  slug: string | null;
  persona_prompt: string | null;
  welcome_message: string | null;
  welcome_message_ar: string | null;
  is_default: boolean;
  is_active: boolean;
  display_order: number;
  created_at: string;
}

/** A bot as the chat switcher sees it (GET /bots/mine). */
export type ChatBot = Pick<Bot, 'id' | 'name' | 'slug' | 'welcome_message' | 'welcome_message_ar' | 'is_default'>;

export interface BotListResponse {
  /** MULTI_BOT_ENABLED on the server. While off, every chat uses the main bot. */
  enabled: boolean;
  bots: Bot[];
}

export interface MyBotsResponse {
  enabled: boolean;
  bots: ChatBot[];
}

export interface BotInput {
  name?: string;
  persona_prompt?: string | null;
  welcome_message?: string | null;
  welcome_message_ar?: string | null;
  display_order?: number | null;
  is_active?: boolean;
}

export type BotContentKind = 'documents' | 'media' | 'faq_items' | 'error_solutions' | 'suggested_questions';
