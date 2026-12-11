import { Injectable } from '@angular/core';
import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { firstValueFrom } from 'rxjs';

/** Thin typed wrapper over HttpClient. Dev server proxies /api -> FastAPI (see proxy.conf.json). */
@Injectable({ providedIn: 'root' })
export class ApiService {
  constructor(private http: HttpClient) {}

  get base(): string {
    try { return (localStorage.getItem('ai_coffee_api_base') || '').replace(/\/$/, ''); } catch { return ''; }
  }
  private url(p: string) { return this.base + p; }

  get<T>(path: string) { return this.run<T>(this.http.get<T>(this.url(path))); }
  post<T>(path: string, body: unknown = {}) { return this.run<T>(this.http.post<T>(this.url(path), body)); }
  put<T>(path: string, body: unknown = {}) { return this.run<T>(this.http.put<T>(this.url(path), body)); }
  patch<T>(path: string, body: unknown = {}) { return this.run<T>(this.http.patch<T>(this.url(path), body)); }
  delete<T>(path: string) { return this.run<T>(this.http.delete<T>(this.url(path))); }

  private async run<T>(obs: import('rxjs').Observable<T>): Promise<T> {
    try { return await firstValueFrom(obs); }
    catch (e) { throw new Error(this.message(e)); }
  }

  private message(e: unknown): string {
    if (e instanceof HttpErrorResponse) {
      const d = (e.error as { detail?: unknown } | null)?.detail;
      if (typeof d === 'string') return d;
      if (Array.isArray(d)) return d.map((x: { msg?: string }) => x.msg ?? JSON.stringify(x)).join('; ');
      if (e.status === 0) return '連不上後端，請確認 ./be 已啟動（port 8000）';
      return e.statusText || 'API 錯誤';
    }
    return e instanceof Error ? e.message : 'API 錯誤';
  }
}
