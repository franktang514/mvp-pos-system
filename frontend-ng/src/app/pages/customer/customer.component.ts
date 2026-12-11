import { Component, HostListener, OnDestroy, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ApiService } from '../../core/api.service';
import { A11yService, ListenHandle } from '../../core/a11y.service';
import { ToastService } from '../../core/toast.service';
import { A11yToolbarComponent } from '../../shared/a11y-toolbar.component';
import { AiAction, ChatTurn, Order, Product, SupportSession } from '../../core/models';

interface CartLine { product: Product; quantity: number; }
const LS_ORDERS = 'ai_coffee_my_orders';
const LS_SUPPORT = 'ai_coffee_support_id';

@Component({
  selector: 'app-customer',
  imports: [FormsModule, A11yToolbarComponent],
  templateUrl: './customer.component.html',
})
export class CustomerComponent implements OnInit, OnDestroy {
  private api = inject(ApiService);
  a11y = inject(A11yService);
  private toast = inject(ToastService);

  products = signal<Product[]>([]);
  cart = signal<CartLine[]>([]);
  total = computed(() => this.cart().reduce((s, l) => s + l.product.price * l.quantity, 0));
  name = ''; notes = ''; needs = ''; payment = '現金';
  placing = signal(false);
  result = signal<Order | null>(null);
  myOrders = signal<Order[]>([]);
  private myIds: number[] = [];
  private timer?: ReturnType<typeof setInterval>;
  private lastStatus = new Map<number, string>();

  // AI chat
  chat = signal<{ role: 'user' | 'assistant'; text: string }[]>([
    { role: 'assistant', text: '你好！想喝點什麼？跟我說品名與數量即可，例如「兩杯美式」。' },
  ]);
  aiInput = '';
  aiBusy = signal(false);
  transcript = signal('');
  voiceStatus = signal('');
  private aiHandle: ListenHandle | null = null;
  private fromVoice = false;

  // support
  supportOpen = signal(false);
  supSession = signal<SupportSession | null>(null);
  supInput = ''; supMode = 'either'; supSubject = '需要店長協助';
  supStatus = signal('');
  private supId: number | null = null;
  private supHandle: ListenHandle | null = null;
  supListening = signal(false);

  // whatsapp
  waOpen = signal(false);
  waName = ''; waPhone = ''; waMsg = '';
  waBusy = signal(false);
  waReply = signal('');

  async ngOnInit() {
    try { this.myIds = JSON.parse(localStorage.getItem(LS_ORDERS) || '[]'); } catch { this.myIds = []; }
    try { const s = localStorage.getItem(LS_SUPPORT); this.supId = s ? Number(s) : null; } catch { this.supId = null; }
    try { this.products.set((await this.api.get<{ products: Product[] }>('/api/menu')).products ?? []); }
    catch (e) { this.toast.show((e as Error).message, true); }
    await this.refreshOrders();
    this.timer = setInterval(() => { this.refreshOrders(); if (this.supportOpen()) this.loadSupport(); }, 4000);
  }
  ngOnDestroy() { clearInterval(this.timer); this.aiHandle?.stop(); this.supHandle?.stop(); this.a11y.stopSpeak(); }

  icon(p: Product) {
    const s = ((p.category || '') + (p.name || '')).toLowerCase();
    if (/茶|tea|matcha|綠/.test(s)) return { emoji: '🍵', alt: '茶飲' };
    if (/糕|餅|cake|甜|dessert|麵包|吐司/.test(s)) return { emoji: '🍰', alt: '甜點' };
    if (/冰|smoothie|沙冰/.test(s)) return { emoji: '🧊', alt: '冰品' };
    return { emoji: '☕', alt: '咖啡' };
  }

  // ---- cart ----
  add(p: Product, q = 1) {
    this.cart.update(c => {
      const i = c.findIndex(l => l.product.id === p.id);
      if (i < 0) return [...c, { product: p, quantity: Math.min(99, q) }];
      const n = [...c]; n[i] = { ...n[i], quantity: Math.min(99, n[i].quantity + q) }; return n;
    });
    this.a11y.announce(`已加入 ${p.name}`);
  }
  setQty(l: CartLine, q: number) {
    const v = Math.max(1, Math.min(99, Math.floor(Number(q) || 1)));
    this.cart.update(c => c.map(x => x.product.id === l.product.id ? { ...x, quantity: v } : x));
  }
  remove(l: CartLine) { this.cart.update(c => c.filter(x => x.product.id !== l.product.id)); }
  clear() { this.cart.set([]); }

  cartSummary() {
    const c = this.cart();
    return c.length ? '購物車有 ' + c.map(l => `${l.product.name} ${l.quantity} 杯`).join('，') + `，合計 ${this.total()} 元。` : '購物車是空的。';
  }
  menuSummary() { return '菜單：' + this.products().map(p => `${p.name} ${p.price} 元`).join('，'); }

  // ---- checkout ----
  async checkout(fromVoice = false) {
    if (!this.cart().length) { this.toast.show('購物車是空的', true); return null; }
    if (this.placing()) return null;
    this.placing.set(true);
    try {
      const res = await this.api.post<{ order: Order }>('/api/customer/orders', {
        items: this.cart().map(l => ({ product_id: l.product.id, quantity: l.quantity })),
        customer_name: this.name.trim(), notes: this.notes.trim(),
        accessibility_needs: this.needs.trim() || (fromVoice ? '語音點餐' : ''),
        payment_method: this.payment, pay_now: true,
      });
      const o = res.order;
      this.result.set(o);
      this.myIds = [o.id, ...this.myIds.filter(x => x !== o.id)].slice(0, 20);
      try { localStorage.setItem(LS_ORDERS, JSON.stringify(this.myIds)); } catch { /* ignore */ }
      this.cart.set([]);
      this.toast.show(`訂單 ${o.order_no} 已成立`);
      this.a11y.speak(`付款成功。訂單編號 ${o.order_no}，合計 ${o.total} 元。`);
      await this.refreshOrders();
      return o;
    } catch (e) { this.toast.show((e as Error).message, true); this.a11y.speak('下單失敗：' + (e as Error).message); return null; }
    finally { this.placing.set(false); }
  }

  async refreshOrders() {
    const out: Order[] = [];
    for (const id of this.myIds.slice(0, 8)) {
      try { out.push(await this.api.get<Order>(`/api/customer/orders/${id}`)); } catch { /* deleted */ }
    }
    for (const o of out) {
      const prev = this.lastStatus.get(o.id);
      if (prev && prev !== o.status) this.a11y.speak(`訂單 ${o.order_no} ${this.a11y.statusLabel(o.status)}`);
      this.lastStatus.set(o.id, o.status);
    }
    this.myOrders.set(out);
  }

  // ---- AI order chat ----
  async sendAi(text: string, fromVoice = false) {
    const msg = text.trim();
    if (!msg || this.aiBusy()) return;
    const history: ChatTurn[] = this.chat().slice(-8).map(t => ({ role: t.role, content: t.text }));
    this.chat.update(c => [...c, { role: 'user', text: msg }]);
    this.aiInput = ''; this.aiBusy.set(true); this.fromVoice = fromVoice;
    try {
      const res = await this.api.post<{ reply: string; actions?: AiAction[]; fallback?: boolean }>('/api/customer/order-chat', {
        message: msg, history,
        cart: this.cart().map(l => ({ product_id: l.product.id, name: l.product.name, quantity: l.quantity, unit_price: l.product.price })),
        payment_method: this.payment, customer_name: this.name, notes: this.notes,
      });
      this.chat.update(c => [...c, { role: 'assistant', text: res.reply }]);
      const extra = await this.applyActions(res.actions ?? [], fromVoice);
      const spoken = [res.reply, ...extra].filter(Boolean).join(' ');
      this.a11y.speak(spoken);
    } catch (e) {
      this.chat.update(c => [...c, { role: 'assistant', text: '抱歉，AI 暫時無法回應：' + (e as Error).message }]);
    } finally { this.aiBusy.set(false); }
  }

  private async applyActions(actions: AiAction[], fromVoice: boolean): Promise<string[]> {
    const extra: string[] = []; let place = false;
    const find = (id?: number) => this.products().find(p => Number(p.id) === Number(id));
    for (const a of actions) {
      switch (a.type) {
        case 'add_item': { const p = find(a.product_id); if (p) this.add(p, Math.max(1, Math.min(20, Number(a.quantity) || 1))); break; }
        case 'set_item': {
          const p = find(a.product_id); if (!p) break;
          const q = Math.max(0, Math.min(20, Number(a.quantity) || 0));
          if (q <= 0) this.cart.update(c => c.filter(l => l.product.id !== p.id));
          else this.cart.update(c => c.some(l => l.product.id === p.id) ? c.map(l => l.product.id === p.id ? { ...l, quantity: q } : l) : [...c, { product: p, quantity: q }]);
          break; }
        case 'remove_item': this.cart.update(c => c.filter(l => l.product.id !== Number(a.product_id))); break;
        case 'clear_cart': this.clear(); break;
        case 'set_payment': if (a.method && this.payments.some(p => p.value === a.method || p.label.includes(a.method!))) this.payment = this.payments.find(p => p.value === a.method || p.label.includes(a.method!))!.value; break;
        case 'set_notes': this.notes = String(a.notes ?? ''); break;
        case 'set_customer_name': this.name = String(a.name ?? ''); break;
        case 'place_order': place = true; break;
        case 'read_menu': extra.push(this.menuSummary()); break;
        case 'read_cart': extra.push(this.cartSummary()); break;
      }
    }
    if (place) await this.checkout(fromVoice);
    return extra;
  }

  toggleAiVoice() {
    if (!this.a11y.canListen()) { this.toast.show('此瀏覽器不支援語音辨識，請改用打字', true); return; }
    if (this.aiHandle) { this.aiHandle.stop(); return; }
    this.voiceStatus.set('正在聆聽…');
    this.aiHandle = this.a11y.startListening({
      lang: 'zh-HK',
      onResult: t => this.transcript.set(t),
      onError: e => { this.voiceStatus.set('語音錯誤：' + e); this.aiHandle = null; },
      onEnd: final => {
        this.aiHandle = null;
        if (final) { this.voiceStatus.set(''); this.sendAi(final, true); } else this.voiceStatus.set('未偵測到語音');
      },
    });
  }
  clearChat() {
    this.chat.set([{ role: 'assistant', text: '你好！想喝點什麼？跟我說品名與數量即可，例如「兩杯美式」。' }]);
    this.transcript.set(''); this.toast.show('已清除 AI 對話');
  }

  payments = [
    { value: '現金', label: '現金（到店）' }, { value: '信用卡', label: '信用卡' }, { value: '轉數快', label: '轉數快' },
    { value: '八達通', label: '八達通' }, { value: 'Alipay/WeChat', label: 'Alipay/WeChat' }, { value: '線上付款', label: '線上付款（示範）' },
  ];

  // ---- support ----
  async openSupport() {
    this.supportOpen.set(true);
    await this.loadSupport();
    if (!this.supSession()) this.supStatus.set('');
  }
  closeSupport() { this.supportOpen.set(false); this.supHandle?.stop(); this.supHandle = null; this.supListening.set(false); }
  async loadSupport() {
    if (!this.supId) return;
    try {
      const s = await this.api.get<SupportSession>(`/api/support/sessions/${this.supId}`);
      this.supSession.set(s);
      if (s.status === 'closed') this.supStatus.set('此對話已結束，可按「開始新對話」。');
    } catch (e) { this.supStatus.set((e as Error).message); }
  }
  async sendSupport(text: string, mode = 'text') {
    const content = text.trim();
    if (!content) { this.toast.show('請輸入或說出訊息', true); return; }
    try {
      if (!this.supId) {
        const res = await this.api.post<{ session: SupportSession }>('/api/support/sessions', {
          customer_name: this.name.trim() || '顧客', preferred_mode: this.supMode, subject: this.supSubject.trim() || '需要店長協助',
          message: content, mode, order_id: this.myIds[0] ?? null,
        });
        this.supId = res.session.id;
        try { localStorage.setItem(LS_SUPPORT, String(this.supId)); } catch { /* ignore */ }
        this.supSession.set(res.session);
      } else {
        const res = await this.api.post<{ session: SupportSession }>(`/api/support/sessions/${this.supId}/messages`, { sender: 'customer', content, mode });
        this.supSession.set(res.session);
      }
      this.supInput = ''; this.supStatus.set('已送出，店長端會即時看到。');
      if (mode === 'voice') this.a11y.speak('訊息已送出');
    } catch (e) { this.toast.show((e as Error).message, true); this.supStatus.set((e as Error).message); }
  }
  newSupport() { this.supId = null; this.supSession.set(null); try { localStorage.removeItem(LS_SUPPORT); } catch { /* ignore */ } this.supStatus.set(''); }
  toggleSupVoice() {
    if (!this.a11y.canListen()) { this.toast.show('此瀏覽器不支援語音辨識，請改用打字', true); return; }
    if (this.supHandle) { this.supHandle.stop(); return; }
    this.supListening.set(true); this.supStatus.set('正在聆聽…');
    this.supHandle = this.a11y.startListening({
      lang: 'zh-HK', onResult: t => (this.supInput = t),
      onError: e => { this.supStatus.set('語音錯誤：' + e); this.supHandle = null; this.supListening.set(false); },
      onEnd: final => { this.supHandle = null; this.supListening.set(false); if (final) this.sendSupport(final, 'voice'); else this.supStatus.set('未偵測到語音'); },
    });
  }

  // ---- whatsapp complaint ----
  async sendComplaint() {
    const message = this.waMsg.trim();
    if (!message) { this.toast.show('請描述您的問題', true); return; }
    this.waBusy.set(true);
    try {
      const res = await this.api.post<{ ai?: { reply?: string }; complaint?: { ai_reply?: string } }>('/api/whatsapp/complaints', {
        customer_name: this.waName.trim() || '顧客', customer_phone: this.waPhone.trim(), message, auto_ai: true,
      });
      const reply = res.ai?.reply || res.complaint?.ai_reply || '我們已收到您的反映。';
      this.waReply.set(reply); this.waMsg = ''; this.a11y.speak(reply);
    } catch (e) { this.toast.show((e as Error).message, true); }
    finally { this.waBusy.set(false); }
  }

  @HostListener('document:keydown.escape')
  onEsc() { if (this.supportOpen()) this.closeSupport(); if (this.waOpen()) this.waOpen.set(false); }

  who(s: string) { return s === 'customer' ? '我' : s === 'manager' ? '店長' : '系統'; }
  time(s?: string) { return (s ?? '').slice(11, 19); }
}
