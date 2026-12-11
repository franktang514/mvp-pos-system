import { Component, OnDestroy, OnInit, inject, signal } from '@angular/core';
import { ApiService } from '../../core/api.service';
import { A11yService } from '../../core/a11y.service';
import { ToastService } from '../../core/toast.service';
import { A11yToolbarComponent } from '../../shared/a11y-toolbar.component';
import { StaffQueue, StaffTask, TaskCard } from '../../core/models';

@Component({
  selector: 'app-staff',
  imports: [A11yToolbarComponent],
  template: `
  <div class="staff-body">
    <a class="skip-link" href="#staff-main">跳到任務</a>
    <header class="staff-header" role="banner">
      <div class="staff-header-left">
        <div class="logo-icon" role="img" aria-label="咖啡">☕</div>
        <div><h1>紅綠燈排單</h1><p class="staff-tagline">看顏色 · 按數字 · 不用記食譜</p></div>
      </div>
      <div class="staff-header-actions">
        <div class="staff-counts" aria-live="polite">
          <span class="staff-count red">紅 {{ counts().red }}</span>
          <span class="staff-count yellow">黃 {{ counts().yellow }}</span>
          <span class="staff-count green">綠 {{ counts().green }}</span>
        </div>
        <button type="button" class="btn btn-secondary btn-sm" (click)="load()">重新整理</button>
        <app-a11y-toolbar />
      </div>
    </header>

    <div class="staff-legend" role="note">
      <span><strong class="light-red">🔴 紅</strong> 第 1 杯且急（立刻做）</span>
      <span><strong class="light-yellow">🟡 黃</strong> 第 2～4 杯（接著做）</span>
      <span><strong class="light-green">🟢 綠</strong> 現在做／更後面排隊</span>
      <span class="staff-barrier-pill">🛡️ 客訴由 WhatsApp AI · 你不用面對爭執</span>
    </div>

    <main id="staff-main" class="staff-main">
      @if (held()) {
        <div class="staff-alert" role="alert" style="grid-column:1/-1;background:#7a1f1f;color:#fff;padding:.9rem 1.1rem;border-radius:12px;margin-bottom:1rem">
          ⛔ 機器佇列已暫停（連續錯誤）。請通知店長處理，暫時改為手動製作。
        </div>
      }
      @for (c of cards(); track c.id) {
        <div class="staff-alert" role="alert" [style.background]="c.priority_color === 'red' ? '#7a1f1f' : '#6b5410'" style="grid-column:1/-1;color:#fff;padding:.9rem 1.1rem;border-radius:12px;margin-bottom:.75rem">
          <strong>{{ c.title }}</strong>
          @if (stepsOf(c).length) {
            <ol style="margin:.4rem 0 .6rem 1.2rem">@for (s of stepsOf(c); track $index) { <li>{{ s }}</li> }</ol>
          }
          <button type="button" class="btn btn-secondary btn-sm" (click)="completeCard(c)">已處理 ✓</button>
        </div>
      }

      <section class="staff-focus-wrap" aria-labelledby="focus-title">
        <h2 id="focus-title" class="sr-only">現在這一杯</h2>
        @if (focus(); as t) {
          <div class="staff-focus" [class]="'staff-focus light-' + t.light">
            <div class="staff-focus-badge">{{ t.light_emoji }} {{ t.light_label }}</div>
            <div class="staff-machine-num" [attr.aria-label]="'機器按鍵 ' + btn(t)">{{ btn(t) }}</div>
            <p class="staff-machine-hint">{{ t.machine_hint || '請按鍵' }}</p>
            <h3 class="staff-product">{{ t.product_name }}</h3>
            <p class="staff-meta">{{ t.order_no }} · 第 {{ t.cup_index || 1 }}/{{ t.total_cups || 1 }} 杯 · 等 {{ t.wait_min ?? '—' }} 分</p>
            @if (t.accessibility_needs) { <p class="staff-a11y">♿ {{ t.accessibility_needs }}</p> }
            <button type="button" class="btn staff-done-btn" [disabled]="busy()" (click)="done(t)">做完了 ✓</button>
          </div>
        } @else {
          <div class="staff-focus empty"><p class="staff-empty-msg">目前沒有要做的咖啡<br />休息一下 ☕</p></div>
        }
      </section>

      <section class="staff-queue-wrap" aria-labelledby="queue-title">
        <h2 id="queue-title">接下來</h2>
        <div class="staff-queue" aria-live="polite">
          @for (t of rest(); track t.task_id) {
            <article class="staff-card" [class]="'staff-card light-' + t.light">
              <div class="staff-card-light">{{ t.light_emoji }} {{ t.light_label }}</div>
              <div class="staff-card-btn">{{ btn(t) }}</div>
              <div class="staff-card-body"><strong>{{ t.product_name }}</strong><span>{{ t.order_no }} · {{ t.cup_index }}/{{ t.total_cups }} 杯</span></div>
            </article>
          } @empty { <p class="muted">沒有下一杯</p> }
        </div>
      </section>
    </main>

    <footer class="staff-footer">
      <p>AI 已排好優先次序 · 只需跟著顏色指示操作全自動咖啡機</p>
      <p class="muted" aria-live="polite">{{ updated() ? '更新：' + updated() : '' }}</p>
    </footer>
  </div>`,
})
export class StaffComponent implements OnInit, OnDestroy {
  private api = inject(ApiService);
  private a11y = inject(A11yService);
  private toast = inject(ToastService);

  tasks = signal<StaffTask[]>([]);
  focus = signal<StaffTask | null>(null);
  counts = signal({ red: 0, yellow: 0, green: 0 });
  cards = signal<TaskCard[]>([]);
  held = signal(false);
  updated = signal('');
  busy = signal(false);
  private timer?: ReturnType<typeof setInterval>;

  ngOnInit() { this.load(); this.timer = setInterval(() => this.load(true), 4000); }
  ngOnDestroy() { clearInterval(this.timer); }

  rest() { const f = this.focus()?.task_id; return this.tasks().filter(t => t.task_id !== f); }
  btn(t: StaffTask) { return Number(t.machine_button) > 0 ? String(t.machine_button) : '?'; }
  stepsOf(c: TaskCard): string[] {
    if (Array.isArray(c.steps)) return c.steps;
    try { return c.steps_json ? JSON.parse(c.steps_json) : []; } catch { return []; }
  }

  private apply(q: StaffQueue) {
    const tasks = q.tasks ?? [];
    this.tasks.set(tasks);
    this.focus.set(q.focus ?? tasks[0] ?? null);
    this.counts.set({ red: q.counts?.red ?? 0, yellow: q.counts?.yellow ?? 0, green: q.counts?.green ?? 0 });
    if (q.task_cards) this.cards.set(q.task_cards);
    if (q.queue_held !== undefined) this.held.set(!!q.queue_held);
    if (q.generated_at) this.updated.set(q.generated_at);
  }

  async load(silent = false) {
    try { this.apply(await this.api.get<StaffQueue>('/api/staff/queue?limit=20')); }
    catch (e) { if (!silent) this.toast.show((e as Error).message, true); }
  }

  async done(t: StaffTask) {
    if (this.busy() || !t.order_id) return;
    this.busy.set(true);
    try {
      const res = await this.api.post<{ order?: { all_cups_done?: boolean; order_no?: string }; queue?: StaffQueue }>(`/api/staff/orders/${t.order_id}/complete-cup`);
      if (res.order?.all_cups_done) {
        this.toast.show(`完成 ${res.order.order_no ?? ''} · 可取餐`); this.a11y.speak('完成，可以取餐');
      } else {
        this.toast.show('這杯好了 · 看下一杯'); this.a11y.speak('這杯好了，看下一杯');
      }
      if (res.queue) this.apply(res.queue); else await this.load();
    } catch (e) { this.toast.show((e as Error).message, true); }
    finally { this.busy.set(false); }
  }

  async completeCard(c: TaskCard) {
    try { await this.api.post(`/api/task-cards/${c.id}/complete`); this.cards.update(l => l.filter(x => x.id !== c.id)); this.toast.show('已處理'); }
    catch (e) { this.toast.show((e as Error).message, true); }
  }
}
