import { Component, inject } from '@angular/core';
import { ToastService } from '../core/toast.service';

@Component({
  selector: 'app-toast',
  template: `<div id="toast" class="toast" role="status" aria-live="polite" [class.show]="t.visible()" [class.error]="t.isError()">{{ t.message() }}</div>`,
})
export class ToastComponent { t = inject(ToastService); }
