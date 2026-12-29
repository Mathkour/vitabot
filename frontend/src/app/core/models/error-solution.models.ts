export interface ErrorSolutionItem {
  id: string;
  error_text: string;
  solution_text: string;
  error_text_ar?: string | null;
  solution_text_ar?: string | null;
  category_id?: string | null;
  /** Bots that use this entry; empty = the main bot. */
  bot_ids?: string[];
}

export interface ErrorSolutionImportResponse {
  status: string;
  created: number;
  skipped: number;
}
