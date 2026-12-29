import { NgTemplateOutlet } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Bot, BotInput } from '../../../core/models/bot.models';
import { BotsService } from '../../../core/services/bots.service';
import { LanguageService } from '../../../core/services/language.service';

interface BotForm {
  name: string;
  persona_prompt: string;
  welcome_message: string;
  welcome_message_ar: string;
}

const EMPTY_FORM: BotForm = { name: '', persona_prompt: '', welcome_message: '', welcome_message_ar: '' };

/**
 * Bots: several assistants per tenant (e.g. Customer, CX Team, Business
 * Team), each answering only from content marked for it.
 */
@Component({
  selector: 'app-bots-page',
  imports: [FormsModule, NgTemplateOutlet],
  templateUrl: './bots-page.html',
  styleUrl: './bots-page.scss',
})
export class BotsPage implements OnInit {
  private readonly service = inject(BotsService);
  readonly lang = inject(LanguageService);

  readonly bots = signal<Bot[]>([]);
  readonly enabled = signal(false);
  readonly isLoading = signal(true);
  readonly loadError = signal<string | null>(null);

  /** 'new' for the add form, a bot id while editing that bot, else null. */
  readonly editingId = signal<string | null>(null);
  readonly form = signal<BotForm>({ ...EMPTY_FORM });
  readonly saving = signal(false);
  readonly saveError = signal<string | null>(null);

  ngOnInit(): void {
    this.load();
  }

  private load(): void {
    this.service.list().subscribe({
      next: (res) => {
        this.bots.set(res.bots);
        this.enabled.set(res.enabled);
        this.isLoading.set(false);
      },
      error: (err: HttpErrorResponse) => {
        this.isLoading.set(false);
        this.loadError.set(this.errorText(err));
      },
    });
  }

  startNew(): void {
    this.form.set({ ...EMPTY_FORM });
    this.saveError.set(null);
    this.editingId.set('new');
  }

  startEdit(bot: Bot): void {
    this.form.set({
      name: bot.name,
      persona_prompt: bot.persona_prompt ?? '',
      welcome_message: bot.welcome_message ?? '',
      welcome_message_ar: bot.welcome_message_ar ?? '',
    });
    this.saveError.set(null);
    this.editingId.set(bot.id);
  }

  cancel(): void {
    this.editingId.set(null);
  }

  patchForm(field: keyof BotForm, value: string): void {
    this.form.update((f) => ({ ...f, [field]: value }));
  }

  save(): void {
    const f = this.form();
    if (!f.name.trim()) {
      this.saveError.set(this.lang.translate('bots.nameRequired'));
      return;
    }
    const input: BotInput = {
      name: f.name.trim(),
      persona_prompt: f.persona_prompt.trim() || null,
      welcome_message: f.welcome_message.trim() || null,
      welcome_message_ar: f.welcome_message_ar.trim() || null,
    };
    const id = this.editingId();
    const request = id === 'new' ? this.service.create(input) : this.service.update(id!, input);
    this.saving.set(true);
    request.subscribe({
      next: (bot) => {
        this.saving.set(false);
        this.editingId.set(null);
        this.bots.update((list) =>
          id === 'new' ? [...list, bot] : list.map((b) => (b.id === bot.id ? bot : b)),
        );
      },
      error: (err: HttpErrorResponse) => {
        this.saving.set(false);
        this.saveError.set(this.errorText(err));
      },
    });
  }

  toggleActive(bot: Bot): void {
    this.service.update(bot.id, { is_active: !bot.is_active }).subscribe({
      next: (updated) => this.bots.update((list) => list.map((b) => (b.id === updated.id ? updated : b))),
      error: (err: HttpErrorResponse) => this.loadError.set(this.errorText(err)),
    });
  }

  private errorText(err: HttpErrorResponse): string {
    const detail = err.error?.detail;
    return typeof detail === 'string' ? detail : this.lang.translate('common.somethingWrong');
  }
}
