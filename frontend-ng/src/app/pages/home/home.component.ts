import { Component } from '@angular/core';
import { RouterLink } from '@angular/router';

@Component({
  selector: 'app-home',
  imports: [RouterLink],
  styleUrl: './home.component.css',
  template: `
  <div class="portal-body">
    <div class="portal-hero">
      <div class="logo-icon" role="img" aria-label="咖啡">☕</div>
      <h1>AI Coffee</h1>
      <p>無障礙友善的 AI 咖啡店 POS。請選擇入口。</p>
    </div>
    <div class="portal-grid">
      <a class="portal-card" routerLink="/customer">
        <div class="portal-emoji">🧑‍🦯</div><h2>顧客點餐</h2>
        <p>語音或打字點餐，追蹤訂單與聯絡店長。</p>
      </a>
      <a class="portal-card" routerLink="/staff">
        <div class="portal-emoji">🚦</div><h2>員工平板</h2>
        <p>紅綠燈排單，看顏色、按數字。</p>
      </a>
      <a class="portal-card" routerLink="/manager">
        <div class="portal-emoji">🧑‍💼</div><h2>店長端</h2>
        <p>現場服務、機器與佇列、產品管理。</p>
      </a>
    </div>
  </div>`,
})
export class HomeComponent {}
