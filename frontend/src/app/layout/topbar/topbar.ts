import { Component, OnDestroy, OnInit, computed, inject, input, output, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router, RouterLink } from '@angular/router';
import { filter, map } from 'rxjs';
import { AuthService } from '../../core/services/auth.service';
import { BotsService } from '../../core/services/bots.service';
import { DropdownSelect } from '../../shared/dropdown-select/dropdown-select';
import { LanguageService } from '../../core/services/language.service';
import { OdooAccessService } from '../../core/services/odoo-access.service';
import { UnseenSupportTicket } from '../../core/models/support-ticket.models';
import { AnsweredQuestionNotice } from '../../core/models/unanswered-question.models';
import { SupportTicketsService } from '../../core/services/support-tickets.service';
import { TenantThemeService } from '../../core/services/tenant-theme.service';
import { UnansweredQuestionsService } from '../../core/services/unanswered-questions.service';
import { ThemeService } from '../../core/services/theme.service';

const VITA_CARE_TENANT_NAME = 'Vita Care';
const UNSEEN_TICKETS_POLL_MS = 45000;

@Component({
  selector: 'app-topbar',
  imports: [RouterLink, DropdownSelect],
  templateUrl: './topbar.html',
  styleUrl: './topbar.scss',
})
export class Topbar implements OnInit, OnDestroy {
  readonly showBrand = input(false);
  /** Shows a hamburger button (mobile widths only) that emits menuToggle when clicked. */
  readonly showMenuToggle = input(false);
  readonly menuToggle = output<void>();

  readonly auth = inject(AuthService);
  readonly theme = inject(ThemeService);
  readonly lang = inject(LanguageService);
  readonly tenantTheme = inject(TenantThemeService);
  private readonly supportTicketsService = inject(SupportTicketsService);
  private readonly odooAccess = inject(OdooAccessService);
  private readonly unansweredQuestions = inject(UnansweredQuestionsService);
  private readonly router = inject(Router);
  readonly bots = inject(BotsService);
  private unseenTicketsPollTimer: ReturnType<typeof setInterval> | null = null;

  private readonly url = toSignal(
    this.router.events.pipe(
      filter((e): e is NavigationEnd => e instanceof NavigationEnd),
      map((e) => e.urlAfterRedirects),
    ),
    { initialValue: this.router.url },
  );
  /**
   * The bot every admin page works in (Knowledge Base, FAQ, reports). Not on
   * the chat page, which has its own switcher for the bot being tested.
   */
  readonly showAdminBotSwitcher = computed(
    () => this.auth.isAdmin() && this.bots.showAdminSwitcher() && !this.url().startsWith('/chat'),
  );

  readonly isProfileMenuOpen = signal(false);

  // Vita Care-only quick link, shown only when the backend says this user
  // may use Ask Odoo (their company's own Odoo, or Vita Care's for staff
  // without a company) — see OdooAccessService. company_admin is denied
  // the page by sharedPageGuard, so hidden for them too.
  readonly showAskOdoo = computed(
    () =>
      this.tenantTheme.tenantName() === VITA_CARE_TENANT_NAME &&
      !this.auth.isCompanyAdmin() &&
      this.odooAccess.allowed(),
  );
  readonly unseenResolvedTicketsCount = signal(0);
  readonly isNotificationsOpen = signal(false);
  readonly unseenTickets = signal<UnseenSupportTicket[]>([]);
  /** The user's own questions an admin has since answered (not yet seen). */
  readonly newAnswers = signal<AnsweredQuestionNotice[]>([]);
  readonly notificationCount = computed(() => this.unseenResolvedTicketsCount() + this.newAnswers().length);

  readonly showSupportBell = computed(
    () => !this.auth.isAdmin() && !this.auth.isSuperadmin() && !this.auth.isCompanyAdmin(),
  );

  // End-user video library ("الفيديوهات") — Vita Care only, same
  // topbar-quick-link pattern as Ask Odoo above (regular users have
  // no sidebar, so this is how they reach it under /chat). The /videos
  // route is memberGuard-gated (admin/superadmin/company_admin all denied,
  // same as /faq), so the link is hidden for those roles rather than
  // dead-ending at /access-denied — admins already browse the same YouTube
  // links via the Library > Videos tab on the knowledge-base management page.
  readonly showVideos = computed(
    () =>
      this.tenantTheme.tenantName() === VITA_CARE_TENANT_NAME &&
      !this.auth.isAdmin() &&
      !this.auth.isSuperadmin() &&
      !this.auth.isCompanyAdmin(),
  );

  toggleLanguage(): void {
    this.lang.toggle();
  }

  toggleTheme(): void {
    this.theme.toggle();
  }

  get displayName(): string {
    const user = this.auth.currentUser();
    return user.username || user.email || '';
  }

  get initials(): string {
    const name = this.displayName;
    return name.charAt(0).toUpperCase() || '?';
  }

  toggleProfileMenu(): void {
    this.isProfileMenuOpen.set(!this.isProfileMenuOpen());
  }

  closeProfileMenu(): void {
    this.isProfileMenuOpen.set(false);
  }

  goToProfile(): void {
    this.closeProfileMenu();
    this.router.navigate(['/profile']);
  }

  goToFaq(): void {
    this.closeProfileMenu();
    this.router.navigate([this.auth.isAdmin() ? '/faq-management' : '/faq']);
  }

  logout(): void {
    this.closeProfileMenu();
    this.auth.logout();
    this.router.navigate(['/auth']);
  }

  goToSupportTickets(): void {
    this.closeNotifications();
    this.router.navigate(['/support-tickets']);
  }

  toggleNotifications(): void {
    const next = !this.isNotificationsOpen();
    this.isNotificationsOpen.set(next);
    if (next) {
      this.closeProfileMenu();
      this.pollUnseenTickets();
    }
  }

  closeNotifications(): void {
    this.isNotificationsOpen.set(false);
  }

  /** Marks the answer seen and opens the conversation it was asked in
   * (chat History), where the admin's answer was added as a reply. */
  openAnswerFromNotification(notice: AnsweredQuestionNotice): void {
    this.closeNotifications();
    this.newAnswers.update((items) => items.filter((n) => n.id !== notice.id));
    this.unansweredQuestions.markAnswersSeen([notice.id]).subscribe({ error: () => {} });
    this.router.navigate(['/chat'], notice.conversation_id ? { queryParams: { history: notice.conversation_id } } : {});
  }

  openTicketFromNotification(ticket: UnseenSupportTicket): void {
    this.closeNotifications();
    this.router.navigate(['/support-tickets'], { queryParams: { ticketId: ticket.id } });
  }

  ngOnInit(): void {
    if (this.tenantTheme.tenantName() === VITA_CARE_TENANT_NAME && !this.auth.isCompanyAdmin()) {
      this.odooAccess.refresh();
    }
    if (this.auth.isAdmin()) this.bots.ensureAdminBots();
    if (!this.showSupportBell()) return;
    this.pollUnseenTickets();
    this.unseenTicketsPollTimer = setInterval(() => this.pollUnseenTickets(), UNSEEN_TICKETS_POLL_MS);
  }

  ngOnDestroy(): void {
    if (this.unseenTicketsPollTimer) clearInterval(this.unseenTicketsPollTimer);
  }

  private pollUnseenTickets(): void {
    this.supportTicketsService.myUnseenCount().subscribe({
      next: (res) => this.unseenResolvedTicketsCount.set(res.count),
      error: () => {},
    });
    this.supportTicketsService.myUnseenTickets().subscribe({
      next: (tickets) => this.unseenTickets.set(tickets),
      error: () => {},
    });
    this.unansweredQuestions.myNewAnswers().subscribe({
      next: (answers) => this.newAnswers.set(answers),
      error: () => {},
    });
  }
}
