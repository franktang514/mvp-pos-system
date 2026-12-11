import { Component, OnDestroy, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ApiService } from '../../core/api.service';
import { A11yService, ListenHandle } from '../../core/a11y.service';
import { ToastService } from '../../core/toast.service';
import { A11yToolbarComponent } from '../../shared/a11y-toolbar.component';
import { MachineJob, Order, OrderStats, Product, SupportSession, TaskCard } from '../../core/models';

type Tab = 'service' | 'machine' | 'products';
interface EventRow { id: number; event_type?: string; type?: string; created_at?: string; payload?: unknown; [k: string]: unknown; }

@Component({
  selector: 'app-manager',
  imports: [FormsModule, A11yToolbarComponent],
  templateUrl: './manager.component.html',
})
export class ManagerComponent implements OnInit, OnDestroy {
  private api = inject(ApiService);
  a11y = inject(A11yService);
  private toast = inject(ToastService);

  tab = signal<Tab>('service');
  tabs: { id: Tab; label: string }[] = [
    { id: 'service', label: '現場服務' }, { id: 'machine', label: '機器與佇列' }, { id: 'products', label: '產品管理' },
  ];
  private timer?: ReturnType<typeof setInterval>;

  // ---- service ----
  orders = signal<Order[]>([]);
  stats = signal<OrderStats>({});
  sessions = signal<SupportSession[]>([]);
  selected = signal<SupportSession | null>(null);
  autoAnnounce = true;
  reply = '';
  chatStatus = signal('');
  listening = signal(false);
  private known = new Set<number>();
  private msgCounts = new Map<number, number>();
  private handle: ListenHandle | null = null;

  // ---- machine ----
  held = signal(false);
  errorStreak = signal(0);
  cards = signal<TaskCard[]>([]);
  jobs = signal<MachineJob[]>([]);
  events = signal<EventRow[]>([]);

  // ---- products ----
  products = signal<Product[]>([]);
  form: Partial<Product> & { name: string; price: number } = { name: '', price: 0, category: '咖啡', is_active: true };
  editingId: number | null = null;

  async ngOnInit() {
    try { for (const o of (await this.api.get<{ orders: Order[] }>('/api/customer/orders?active_only=true&limit=40')).orders ?? []) this.known.add(o.id); } catch { /* backend not up yet */ }
    await this.pollAll(false);
    this.timer = setInterval(() => this.pollAll(true), 3000);
    this.loadProducts();
  }
  ngOnDestroy() { clearInterval(this.timer); this.handle?.stop(); }

  setTab(t: Tab) { this.tab.set(t); if (t === 'products') this.loadProducts(); this.pollAll(false); }
  private async pollAll(announce: boolean) {
    if (this.tab() === 'service') await this.loadService(announce);
    else if (this.tab() === 'machine') await this.loadMachine();
  }

  // ===== service =====
  async loadService(announce: boolean) {
    try {
      const [o, s] = await Promise.all([
        this.api.get<{ orders: Order[]; stats: OrderStats }>('/api/customer/orders?active_only=true&limit=40'),
        this.api.get<{ sessions: SupportSession[] }>('/api/support/sessions?status=open&limit=40'),
      ]);
      const orders = o.orders ?? [];
      for (const ord of orders) {
        if (announce && !this.known.has(ord.id) && !ord.announced) {
          if (this.autoAnnounce) this.a11y.speak(this.a11y.formatOrderSpeech(ord));
          this.api.post(`/api/customer/orders/${ord.id}/announce`).catch(() => undefined);
          this.toast.show(`新訂單 ${ord.order_no}`);
        }
        this.known.add(ord.id);
      }
      this.orders.set(orders); this.stats.set(o.stats ?? {}); this.sessions.set(s.sessions ?? []);
      if (this.selected()) await this.openSession(this.selected()!.id, true);
    } catch { /* polling errors are silent */ }
  }
  activeCount() { const s = this.stats(); return (s.paid ?? 0) + (s.preparing ?? 0) + (s.ready ?? 0) + (s.pending_payment ?? 0); }

  actions(o: Order): { status: string; label: string; danger?: boolean }[] {
    const a: { status: string; label: string; danger?: boolean }[] = [];
    if (o.status === 'paid' || o.status === 'pending_payment') a.push({ status: 'preparing', label: '開始製作' });
    if (o.status === 'preparing') a.push({ status: 'ready', label: '可取餐' });
    if (o.status === 'ready') a.push({ status: 'completed', label: '完成取餐' });
    if (['paid', 'preparing', 'ready', 'pending_payment'].includes(o.status)) a.push({ status: 'cancelled', label: '取消', danger: true });
    return a;
  }
  async setStatus(o: Order, status: string) {
    try {
      await this.api.patch(`/api/customer/orders/${o.id}/status`, { status });
      const l = this.a11y.statusLabel(status);
      this.toast.show(`已更新為 ${l}`); this.a11y.speak(`訂單已更新為 ${l}`);
      await this.loadService(false);
    } catch (e) { this.toast.show((e as Error).message, true); }
  }
  speakOrder(o: Order) { this.a11y.speak(this.a11y.formatOrderSpeech({ ...o, items: o.items })); }

  async openSession(id: number, detectNew: boolean) {
    try {
      const s = await this.api.get<SupportSession>(`/api/support/sessions/${id}`);
      const msgs = s.messages ?? [];
      const prev = this.msgCounts.get(id) ?? 0;
      if (detectNew && msgs.length > prev) {
        const last = msgs[msgs.length - 1];
        if (last.sender === 'customer') { this.a11y.speak(`顧客${last.mode === 'voice' ? '語音' : ''}訊息：${last.content}`); this.toast.show('顧客新訊息'); }
      }
      this.msgCounts.set(id, msgs.length);
      this.selected.set(s);
    } catch (e) { this.chatStatus.set((e as Error).message); }
  }
  async sendReply(text: string, mode = 'text') {
    const s = this.selected(); const content = text.trim();
    if (!s) { this.toast.show('請先選擇對話', true); return; }
    if (!content) { this.toast.show('請輸入或說出回覆', true); return; }
    try {
      const res = await this.api.post<{ session: SupportSession }>(`/api/support/sessions/${s.id}/messages`, { sender: 'manager', content, mode });
      this.selected.set(res.session); this.msgCounts.set(s.id, res.session.messages?.length ?? 0);
      this.reply = ''; this.chatStatus.set('已回覆顧客');
      if (mode === 'voice') this.a11y.speak('回覆已送出');
    } catch (e) { this.toast.show((e as Error).message, true); }
  }
  async closeSession() {
    const s = this.selected(); if (!s || !confirm('確定結束此支援對話？')) return;
    try { await this.api.post(`/api/support/sessions/${s.id}/close`); this.toast.show('已結束對話'); this.selected.set(null); await this.loadService(false); }
    catch (e) { this.toast.show((e as Error).message, true); }
  }
  toggleVoice() {
    if (!this.a11y.canListen()) { this.toast.show('此瀏覽器不支援語音辨識，請改用打字', true); return; }
    if (this.handle) { this.handle.stop(); return; }
    this.listening.set(true); this.chatStatus.set('正在聆聽…');
    this.handle = this.a11y.startListening({
      lang: 'zh-HK', onResult: t => (this.reply = t),
      onError: e => { this.handle = null; this.listening.set(false); this.chatStatus.set('語音錯誤：' + e); },
      onEnd: f => { this.handle = null; this.listening.set(false); if (f) this.sendReply(f, 'voice'); else this.chatStatus.set('未偵測到語音'); },
    });
  }
  who(s: string) { return s === 'customer' ? '顧客' : s === 'manager' ? '我（店長）' : '系統'; }
  time(s?: string) { return (s ?? '').slice(11, 19); }

  // ===== machine =====
  async loadMachine() {
    try {
      const [q, c, j, e] = await Promise.all([
        this.api.get<{ held: boolean; error_streak: number }>('/api/queue/control'),
        this.api.get<{ task_cards: TaskCard[] }>('/api/task-cards?limit=30'),
        this.api.get<{ jobs: MachineJob[] }>('/api/jobs?limit=20'),
        this.api.get<{ events: EventRow[] }>('/api/event-log?limit=20'),
      ]);
      this.held.set(q.held); this.errorStreak.set(q.error_streak ?? 0);
      this.cards.set(c.task_cards ?? []); this.jobs.set(j.jobs ?? []); this.events.set(e.events ?? []);
    } catch { /* silent */ }
  }
  async hold() { try { await this.api.post('/api/queue/hold?reason=manager'); this.toast.show('佇列已暫停'); await this.loadMachine(); } catch (e) { this.toast.show((e as Error).message, true); } }
  async resume() { try { await this.api.post('/api/queue/resume'); this.toast.show('佇列已恢復'); await this.loadMachine(); } catch (e) { this.toast.show((e as Error).message, true); } }
  async completeCard(c: TaskCard) { try { await this.api.post(`/api/task-cards/${c.id}/complete`); this.toast.show('已處理'); await this.loadMachine(); } catch (e) { this.toast.show((e as Error).message, true); } }
  steps(c: TaskCard): string[] { if (Array.isArray(c.steps)) return c.steps; try { return c.steps_json ? JSON.parse(c.steps_json) : []; } catch { return []; } }
  json(v: unknown) { return JSON.stringify(v); }

  // ===== products =====
  async loadProducts() {
    try { this.products.set((await this.api.get<{ products: Product[] }>('/api/products')).products ?? []); }
    catch (e) { this.toast.show((e as Error).message, true); }
  }
  edit(p: Product) { this.editingId = p.id; this.form = { ...p }; }
  resetForm() { this.editingId = null; this.form = { name: '', price: 0, category: '咖啡', is_active: true }; }
  async saveProduct() {
    const f = this.form;
    if (!f.name.trim()) { this.toast.show('請輸入產品名稱', true); return; }
    const body = { name: f.name.trim(), price: Number(f.price) || 0, cost: f.cost === undefined || f.cost === null || (f.cost as unknown) === '' ? null : Number(f.cost), category: f.category || '咖啡', is_active: f.is_active !== false, sort_order: Number(f.sort_order) || 0 };
    try {
      if (this.editingId) await this.api.put(`/api/products/${this.editingId}`, body); else await this.api.post('/api/products', body);
      this.toast.show(this.editingId ? '已更新產品' : '已新增產品'); this.resetForm(); await this.loadProducts();
    } catch (e) { this.toast.show((e as Error).message, true); }
  }
  async toggleActive(p: Product) { try { await this.api.put(`/api/products/${p.id}`, { is_active: !p.is_active }); await this.loadProducts(); } catch (e) { this.toast.show((e as Error).message, true); } }
  async deleteProduct(p: Product) {
    if (!confirm(`刪除「${p.name}」？`)) return;
    try { await this.api.delete(`/api/products/${p.id}`); this.toast.show('已刪除'); await this.loadProducts(); } catch (e) { this.toast.show((e as Error).message, true); }
  }
  margin(p: Product) { return p.cost != null ? p.price - p.cost : null; }
}
