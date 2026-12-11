import { Component, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { A11yService, FONT_SCALES } from '../core/a11y.service';
import { ToastService } from '../core/toast.service';

@Component({
  selector: 'app-a11y-toolbar',
  imports: [RouterLink],
  template: `
  <nav class="header-actions" aria-label="頁面導覽與無障礙設定">
    <div class="a11y-toolbar" role="toolbar" aria-label="無障礙設定">
      <span class="a11y-toolbar-label">無障礙</span>
      <div class="a11y-font-group" role="group" aria-label="字體大小">
        <button type="button" class="btn btn-secondary btn-sm" aria-label="縮小字體" [disabled]="a11y.fontScale() <= scales[0]" (click)="a11y.stepFont(-1)">A−</button>
        <span aria-live="polite">{{ a11y.fontScale() }}%</span>
        <button type="button" class="btn btn-secondary btn-sm" aria-label="放大字體" [disabled]="a11y.fontScale() >= scales[scales.length-1]" (click)="a11y.stepFont(1)">A+</button>
      </div>
      <button type="button" class="btn btn-secondary btn-sm" [attr.aria-pressed]="a11y.highContrast()" (click)="a11y.setContrast(!a11y.highContrast())">
        高對比：{{ a11y.highContrast() ? '開' : '關' }}
      </button>
    </div>
    <button type="button" class="btn btn-secondary btn-sm" [attr.aria-pressed]="a11y.ttsEnabled()" (click)="toggleTts()">
      {{ a11y.ttsEnabled() ? '🔊 語音朗讀：開' : '🔇 語音朗讀：關' }}
    </button>
    <a class="btn btn-secondary btn-sm" routerLink="/">回入口</a>
    @for (l of links; track l.path) {
      <a class="btn btn-secondary btn-sm" [routerLink]="l.path">{{ l.label }}</a>
    }
  </nav>
  <div class="sr-only" aria-live="polite" role="status">{{ a11y.liveMessage() }}</div>`,
})
export class A11yToolbarComponent {
  a11y = inject(A11yService);
  toast = inject(ToastService);
  scales = FONT_SCALES;
  links = [{ path: '/customer', label: '顧客點餐' }, { path: '/staff', label: '員工端' }, { path: '/manager', label: '店長端' }];
  toggleTts() {
    this.a11y.setTts(!this.a11y.ttsEnabled());
    this.toast.show(this.a11y.ttsEnabled() ? '語音朗讀已開啟' : '語音朗讀已關閉');
  }
}
