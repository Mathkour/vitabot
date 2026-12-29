export interface Category {
  id: string;
  name: string;
  is_published?: boolean;
  /** Bots this category, and everything in it, is in; empty = the main bot. */
  bot_ids?: string[];
}

export type LinkType = 'youtube' | 'google_drive' | 'other';

export interface CategoryDocument {
  id: string;
  filename: string;
  display_name?: string | null;
  display_name_ar?: string | null;
  status: string;
  has_file?: boolean;
  is_spreadsheet?: boolean;
  /** Bots that use this document; empty = the main bot. */
  bot_ids?: string[];
}

export interface CategoryMediaItem {
  id: string;
  filename: string;
  display_name?: string | null;
  display_name_ar?: string | null;
  media_type: string;
  description: string;
  description_ar?: string | null;
  url?: string | null;
  link_type?: LinkType;
  category_id?: string;
  /** Bots that use this item; empty = the main bot. */
  bot_ids?: string[];
}

export interface CategoryContent {
  documents: CategoryDocument[];
  media: CategoryMediaItem[];
}

export interface SuggestedQuestion {
  id: string;
  question: string;
  answer: string;
  question_ar?: string | null;
  answer_ar?: string | null;
  /** Starred by an admin to show on the /chat welcome screen. */
  is_featured?: boolean;
  /** Bots that offer this question; empty = the main bot. */
  bot_ids?: string[];
  /** Only on /suggested-questions/featured results. */
  category_name?: string;
  category_name_ar?: string | null;
  /** Which pool a featured card came from: Knowledge Base or the FAQ. */
  source?: 'suggested' | 'faq';
}
