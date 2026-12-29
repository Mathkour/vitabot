import { Component, input, output } from '@angular/core';
import { ChatBot } from '../../core/models/bot.models';

/** The chat's bot switcher (Customer / CX Team / ...): one segmented control. */
@Component({
  selector: 'app-bot-switcher',
  template: `
    <div class="bs" role="tablist" [attr.aria-label]="label()">
      @for (bot of bots(); track bot.id) {
        <button
          type="button"
          role="tab"
          class="bs__bot"
          [class.bs__bot--active]="selectedId() === bot.id"
          [attr.aria-selected]="selectedId() === bot.id"
          [disabled]="disabled()"
          (click)="select.emit(bot.id)"
        >
          {{ bot.name }}
        </button>
      }
    </div>
  `,
  styles: `
    .bs {
      display: flex;
      gap: 2px;
      padding: 3px;
      border: 1px solid var(--color-border);
      border-radius: var(--radius-control);
      background: var(--color-card);
      max-width: 100%;
      overflow-x: auto;
    }
    .bs__bot {
      font-family: inherit;
      font-size: 13px;
      font-weight: 600;
      padding: 5px 12px;
      border: none;
      border-radius: calc(var(--radius-control) - 2px);
      background: transparent;
      color: var(--color-text-secondary);
      cursor: pointer;
      white-space: nowrap;
      transition: background 0.15s ease, color 0.15s ease;
    }
    .bs__bot:hover:not(:disabled):not(.bs__bot--active) { color: var(--color-accent); }
    .bs__bot:disabled { cursor: default; opacity: 0.6; }
    .bs__bot--active {
      background: var(--color-accent);
      color: var(--text-on-primary);
    }
  `,
})
export class BotSwitcher {
  readonly bots = input.required<ChatBot[]>();
  readonly selectedId = input<string | null | undefined>(null);
  readonly label = input('');
  readonly disabled = input(false);
  readonly select = output<string>();
}
