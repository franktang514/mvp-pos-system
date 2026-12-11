import { Injectable, signal } from '@angular/core';

export const FONT_SCALES = [100, 125, 150];
const STATUS: Record<string, string> = {
  pending_payment: '待付款', paid: '已付款', preparing: '製作中', ready: '可取餐', completed: '已完成', cancelled: '已取消',
};

interface Recognition {
  lang: string; interimResults: boolean; continuous: boolean;
  onresult: ((e: any) => void) | null; onerror: ((e: any) => void) | null; onend: (() => void) | null;
  start(): void; stop(): void;
}
export interface ListenHandle { stop(): void; }

/**
 * Angular port of a11y.js: font scale, high contrast, text-to-speech, speech recognition.
 * Simplified vs. the original: the TTS-echo guard (ignoring the mic while the app is speaking) is a
 * plain "don't listen while speaking" check instead of the original multi-layer filter.
 */
@Injectable({ providedIn: 'root' })
export class A11yService {
  readonly fontScale = signal(100);
  readonly highContrast = signal(false);
  readonly ttsEnabled = signal(true);
  readonly recognizing = signal(false);
  readonly liveMessage = signal('');
  private rec: Recognition | null = null;

  constructor() {
    const fs = Number(this.read('ai_coffee_font_scale'));
    this.setFont(FONT_SCALES.includes(fs) ? fs : 100, false);
    this.setContrast(this.read('ai_coffee_high_contrast') === '1', false);
    this.ttsEnabled.set(this.read('ai_coffee_tts') !== '0');
  }

  private read(k: string) { try { return localStorage.getItem(k); } catch { return null; } }
  private write(k: string, v: string) { try { localStorage.setItem(k, v); } catch { /* ignore */ } }

  statusLabel(s: string) { return STATUS[s] ?? s; }

  setFont(pct: number, announce = true) {
    this.fontScale.set(pct);
    const root = document.documentElement;
    root.style.fontSize = (pct / 100) * 16 + 'px';
    root.setAttribute('data-font-scale', String(pct));
    this.write('ai_coffee_font_scale', String(pct));
    if (announce) this.announce(`字體 ${pct}%`);
  }
  stepFont(dir: 1 | -1) {
    const i = FONT_SCALES.indexOf(this.fontScale());
    this.setFont(FONT_SCALES[Math.max(0, Math.min(FONT_SCALES.length - 1, i + dir))]);
  }
  setContrast(on: boolean, announce = true) {
    this.highContrast.set(on);
    document.documentElement.classList.toggle('a11y-high-contrast', on);
    this.write('ai_coffee_high_contrast', on ? '1' : '0');
    if (announce) this.announce(on ? '高對比已開啟' : '高對比已關閉');
  }
  setTts(on: boolean) {
    this.ttsEnabled.set(on); this.write('ai_coffee_tts', on ? '1' : '0');
    if (!on) this.stopSpeak();
  }

  announce(msg: string) { this.liveMessage.set(''); setTimeout(() => this.liveMessage.set(msg), 30); }

  speak(text: string) {
    if (!this.ttsEnabled() || !text || !('speechSynthesis' in window)) return;
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = 'zh-HK';
    window.speechSynthesis.speak(u);
  }
  stopSpeak() { if ('speechSynthesis' in window) window.speechSynthesis.cancel(); }
  get speaking() { return 'speechSynthesis' in window && window.speechSynthesis.speaking; }

  formatOrderSpeech(o: { order_no: string; customer_name?: string; items?: { product_name: string; quantity: number }[]; accessibility_needs?: string; notes?: string }) {
    const items = (o.items ?? []).map(i => `${i.product_name} ${i.quantity} 杯`).join('，');
    let s = `新訂單 ${o.order_no}。${o.customer_name ?? '顧客'}。${items}。`;
    if (o.accessibility_needs) s += `無障礙需求：${o.accessibility_needs}。`;
    if (o.notes) s += `備註：${o.notes}。`;
    return s;
  }

  canListen() { const w = window as any; return !!(w.SpeechRecognition || w.webkitSpeechRecognition); }

  startListening(opts: { lang?: string; onResult?: (t: string) => void; onError?: (e: string) => void; onEnd?: (final: string) => void }): ListenHandle {
    const w = window as any;
    const Ctor = w.SpeechRecognition || w.webkitSpeechRecognition;
    this.stopSpeak();
    const rec: Recognition = new Ctor();
    this.rec = rec;
    rec.lang = opts.lang ?? 'zh-HK'; rec.interimResults = true; rec.continuous = false;
    let finalText = '';
    rec.onresult = (e: any) => {
      let t = '';
      for (let i = 0; i < e.results.length; i++) t += e.results[i][0].transcript;
      finalText = t; opts.onResult?.(t);
    };
    rec.onerror = (e: any) => { this.recognizing.set(false); opts.onError?.(e.error ?? 'error'); };
    rec.onend = () => { this.recognizing.set(false); opts.onEnd?.(finalText.trim()); };
    this.recognizing.set(true);
    rec.start();
    return { stop: () => rec.stop() };
  }
}
