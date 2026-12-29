import { HttpClient } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';
import { Observable, tap } from 'rxjs';
import { environment } from '../../../environments/environment';
import { skipLoadingIndicator } from '../interceptors/loading-indicator.interceptor';
import { Bot, BotContentKind, BotInput, BotListResponse, ChatBot, MyBotsResponse } from '../models/bot.models';
import { LanguageService } from './language.service';

const SELECTED_BOT_KEY = 'vitabot_selected_bot';
const ADMIN_BOT_KEY = 'vitabot_admin_bot';

/**
 * Several bots per tenant (e.g. Customer, CX Team, Business Team), each with
 * its own content. Holds the bots the signed-in user may chat with and the
 * one they picked (remembered in this browser), plus the admin API.
 */
@Injectable({ providedIn: 'root' })
export class BotsService {
  private readonly http = inject(HttpClient);
  private readonly lang = inject(LanguageService);

  /** Bots the user may chat with; just the main bot while multi-bot is off. */
  readonly myBots = signal<ChatBot[]>([]);
  readonly enabled = signal(false);
  private readonly selectedId = signal<string | null>(this.readStoredId());

  /** The chat's current bot: the user's pick if still allowed, else their first bot. */
  readonly selectedBot = computed<ChatBot | null>(() => {
    const bots = this.myBots();
    return bots.find((b) => b.id === this.selectedId()) ?? bots[0] ?? null;
  });

  /** The switcher only appears when there is a real choice. */
  readonly showSwitcher = computed(() => this.enabled() && this.myBots().length > 1);

  /**
   * bot_id for member-facing lists and new chats, or null to let the server
   * decide (multi-bot off, or bots not loaded yet).
   */
  readonly selectedBotId = computed(() => (this.enabled() ? this.selectedBot()?.id ?? null : null));

  loadMine(): Observable<MyBotsResponse> {
    return this.http
      .get<MyBotsResponse>(`${environment.apiBaseUrl}/bots/mine`, { context: skipLoadingIndicator() })
      .pipe(
        tap((res) => {
          this.enabled.set(res.enabled);
          this.myBots.set(res.bots);
        }),
      );
  }

  select(botId: string): void {
    this.selectedId.set(botId);
    try {
      localStorage.setItem(SELECTED_BOT_KEY, botId);
    } catch {
      // Storage blocked: the pick just isn't remembered.
    }
  }

  /** The bot's own welcome text in the current language, if the admin wrote one. */
  welcomeText(bot: ChatBot | null): string | null {
    if (!bot) return null;
    const text = this.lang.lang() === 'ar' ? bot.welcome_message_ar || bot.welcome_message : bot.welcome_message;
    return text?.trim() || null;
  }

  // ── Admin: one bot choice shared by every admin page ──

  /** The tenant's bots, for admin pages. Kept fresh by every list() call. */
  readonly adminBots = signal<Bot[]>([]);
  private adminBotsRequested = false;
  private readonly storedAdminBotId = signal<string>(this.readStored(ADMIN_BOT_KEY) ?? '');

  /** The top bar's switcher only appears when there is more than one bot. */
  readonly showAdminSwitcher = computed(() => this.adminBots().length > 1);

  /** The bot every admin page is showing: '' = all bots (also while there's only one). */
  readonly adminBotId = computed(() => {
    const id = this.storedAdminBotId();
    return this.showAdminSwitcher() && this.adminBots().some((b) => b.id === id) ? id : '';
  });

  readonly adminBotOptions = computed(() => [
    { value: '', label: this.lang.translate('bots.filterAll') },
    ...this.adminBots().map((b) => ({ value: b.id, label: b.name })),
  ]);

  /** Loads the admin bot list once; pages call this on init. */
  ensureAdminBots(): void {
    if (this.adminBotsRequested) return;
    this.adminBotsRequested = true;
    this.list().subscribe({ error: () => (this.adminBotsRequested = false) });
  }

  setAdminBot(botId: string): void {
    this.storedAdminBotId.set(botId);
    this.writeStored(ADMIN_BOT_KEY, botId);
  }

  /** Whether something with these bots shows under the admin's current bot. */
  inAdminBot(botIds: string[] | null | undefined): boolean {
    const id = this.adminBotId();
    return !id || effectiveBotIds(botIds, this.adminBots()).includes(id);
  }

  /** Bots for a new category: the bot the admin is working in, else the main bot. */
  newCategoryBotIds(): string[] {
    const id = this.adminBotId();
    if (id) return [id];
    const main = this.adminBots().find((b) => b.is_default);
    return main ? [main.id] : [];
  }

  list(): Observable<BotListResponse> {
    return this.http
      .get<BotListResponse>(`${environment.apiBaseUrl}/admin/bots`)
      .pipe(tap((res) => this.adminBots.set(res.bots)));
  }

  /** A category's bots; everything in it follows (Knowledge Base or FAQ category). */
  setCategoryBots(kind: 'kb' | 'faq', categoryId: string, botIds: string[]): Observable<{ bot_ids: string[] }> {
    return this.http.put<{ bot_ids: string[] }>(
      `${environment.apiBaseUrl}/admin/categories/${kind}/${categoryId}/bots`,
      { bot_ids: botIds },
    );
  }

  create(input: BotInput): Observable<Bot> {
    return this.http
      .post<Bot>(`${environment.apiBaseUrl}/admin/bots`, input)
      .pipe(tap((bot) => this.adminBots.update((list) => [...list, bot])));
  }

  update(id: string, input: BotInput): Observable<Bot> {
    return this.http
      .patch<Bot>(`${environment.apiBaseUrl}/admin/bots/${id}`, input)
      .pipe(tap((bot) => this.adminBots.update((list) => list.map((b) => (b.id === bot.id ? bot : b)))));
  }

  setUserBots(userId: string, botIds: string[]): Observable<{ bot_ids: string[] }> {
    return this.http.put<{ bot_ids: string[] }>(`${environment.apiBaseUrl}/admin/users/${userId}/bots`, {
      bot_ids: botIds,
    });
  }

  /** set: replace the items' bots; add/remove: change only the given bots. */
  setContentBots(
    kind: BotContentKind,
    ids: string[],
    botIds: string[],
    mode: 'set' | 'add' | 'remove' = 'set',
  ): Observable<{ updated: number }> {
    return this.http.put<{ updated: number }>(`${environment.apiBaseUrl}/admin/content/bots`, {
      kind,
      ids,
      bot_ids: botIds,
      mode,
    });
  }

  private readStoredId(): string | null {
    return this.readStored(SELECTED_BOT_KEY);
  }

  private readStored(key: string): string | null {
    try {
      return localStorage.getItem(key);
    } catch {
      return null;
    }
  }

  private writeStored(key: string, value: string): void {
    try {
      localStorage.setItem(key, value);
    } catch {
      // Storage blocked: the choice just isn't remembered.
    }
  }
}

/** An item's bots: an empty list means the main bot. */
export function effectiveBotIds(botIds: string[] | null | undefined, bots: Bot[]): string[] {
  if (botIds && botIds.length) return botIds;
  const main = bots.find((b) => b.is_default);
  return main ? [main.id] : [];
}
