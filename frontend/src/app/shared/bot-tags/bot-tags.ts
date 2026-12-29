import { HttpErrorResponse } from '@angular/common/http';
import { Component, computed, inject, input, output, signal } from '@angular/core';
import { Bot, BotContentKind } from '../../core/models/bot.models';
import { BotsService, effectiveBotIds } from '../../core/services/bots.service';
import { LanguageService } from '../../core/services/language.service';
import { BotPicker } from '../bot-picker/bot-picker';

/**
 * Which bots a content item is in, shown as small tags. Admins click the
 * pencil to change them in place (saved straight away).
 */
@Component({
  selector: 'app-bot-tags',
  imports: [BotPicker],
  template: `
    @if (!editing()) {
      <span class="bt">
        @for (name of names(); track name) {
          <span class="bt__tag">{{ name }}</span>
        }
        <button
          type="button"
          class="bt__edit"
          [title]="lang.translate('bots.editAvailability')"
          [attr.aria-label]="lang.translate('bots.editAvailability')"
          (click)="$event.stopPropagation(); startEdit()"
        >
          <span class="material-symbols-outlined">edit</span>
        </button>
      </span>
    } @else {
      <span class="bt bt--editing" (click)="$event.stopPropagation()">
        <app-bot-picker
          [bots]="bots()"
          [value]="draft()"
          [disabled]="saving()"
          [label]="lang.translate('bots.availableIn')"
          (valueChange)="draft.set($event)"
        />
        <button type="button" class="btn btn-primary bt__btn" [disabled]="saving() || draft().length === 0" (click)="save()">
          {{ lang.translate('common.save') }}
        </button>
        <button type="button" class="btn btn-secondary bt__btn" [disabled]="saving()" (click)="editing.set(false)">
          {{ lang.translate('common.cancel') }}
        </button>
        @if (error()) {
          <span class="error-text">{{ error() }}</span>
        }
      </span>
    }
  `,
  styles: `
    :host { display: inline-flex; max-width: 100%; }
    .bt { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 4px; }
    .bt--editing { gap: 8px; }
    .bt__tag {
      font-size: 11px; font-weight: 600;
      padding: 2px 8px; border-radius: 999px;
      background: var(--color-info-bg); color: var(--color-info);
      white-space: nowrap;
    }
    .bt__edit {
      display: inline-flex; padding: 2px; border: none; border-radius: 6px;
      background: transparent; color: var(--color-text-secondary); cursor: pointer;
      .material-symbols-outlined { font-size: 15px; }
      &:hover { color: var(--color-accent); background: var(--color-bg); }
    }
    .bt__btn { padding: 5px 12px; font-size: 13px; }
  `,
})
export class BotTags {
  private readonly service = inject(BotsService);
  readonly lang = inject(LanguageService);

  readonly bots = input.required<Bot[]>();
  readonly botIds = input<string[] | null | undefined>([]);
  readonly kind = input.required<BotContentKind>();
  readonly itemId = input.required<string>();
  /** The item's new bot ids after a save. */
  readonly changed = output<string[]>();

  readonly editing = signal(false);
  readonly saving = signal(false);
  readonly draft = signal<string[]>([]);
  readonly error = signal<string | null>(null);

  readonly names = computed(() => {
    const ids = effectiveBotIds(this.botIds(), this.bots());
    return this.bots().filter((b) => ids.includes(b.id)).map((b) => b.name);
  });

  startEdit(): void {
    this.draft.set(effectiveBotIds(this.botIds(), this.bots()));
    this.error.set(null);
    this.editing.set(true);
  }

  save(): void {
    const ids = this.draft();
    this.saving.set(true);
    this.service.setContentBots(this.kind(), [this.itemId()], ids).subscribe({
      next: () => {
        this.saving.set(false);
        this.editing.set(false);
        this.changed.emit(ids);
      },
      error: (err: HttpErrorResponse) => {
        this.saving.set(false);
        const detail = err.error?.detail;
        this.error.set(typeof detail === 'string' ? detail : this.lang.translate('common.somethingWrong'));
      },
    });
  }
}
