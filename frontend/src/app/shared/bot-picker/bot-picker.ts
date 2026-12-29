import { Component, input, output } from '@angular/core';
import { Bot } from '../../core/models/bot.models';

/**
 * "Available in" chips: pick which bots something belongs to (content) or
 * may use (users). Inactive bots are still listed so existing links show.
 */
@Component({
  selector: 'app-bot-picker',
  template: `
    <div class="bp" role="group" [attr.aria-label]="label()">
      @for (bot of bots(); track bot.id) {
        <button
          type="button"
          class="bp__chip"
          [class.bp__chip--on]="value().includes(bot.id)"
          [class.bp__chip--inactive]="!bot.is_active"
          [attr.aria-pressed]="value().includes(bot.id)"
          [disabled]="disabled()"
          (click)="toggle(bot.id)"
        >
          <span class="material-symbols-outlined">{{ value().includes(bot.id) ? 'check' : 'add' }}</span>
          {{ bot.name }}
        </button>
      }
    </div>
  `,
  styles: `
    .bp { display: flex; flex-wrap: wrap; gap: 6px; }
    .bp__chip {
      display: inline-flex; align-items: center; gap: 4px;
      font: inherit; font-size: 13px; font-weight: 600;
      padding: 5px 10px 5px 8px;
      border-radius: 999px;
      border: 1px solid var(--color-border);
      background: var(--color-card);
      color: var(--color-text-secondary);
      cursor: pointer;
      transition: border-color 0.15s ease, background 0.15s ease, color 0.15s ease;
      .material-symbols-outlined { font-size: 16px; }
      &:hover:not(:disabled) { border-color: var(--color-accent); color: var(--color-accent); }
      &:disabled { opacity: 0.6; cursor: default; }
    }
    .bp__chip--on {
      background: var(--color-info-bg);
      border-color: var(--color-accent);
      color: var(--color-accent);
    }
    .bp__chip--inactive { font-style: italic; }
  `,
})
export class BotPicker {
  readonly bots = input.required<Bot[]>();
  readonly value = input.required<string[]>();
  readonly disabled = input(false);
  readonly label = input('');
  readonly valueChange = output<string[]>();

  toggle(id: string): void {
    const current = this.value();
    this.valueChange.emit(current.includes(id) ? current.filter((v) => v !== id) : [...current, id]);
  }
}
