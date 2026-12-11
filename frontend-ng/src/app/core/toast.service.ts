import { Injectable, signal } from '@angular/core';

@Injectable({ providedIn: 'root' })
export class ToastService {
  readonly message = signal('');
  readonly isError = signal(false);
  readonly visible = signal(false);
  private t?: ReturnType<typeof setTimeout>;

  show(msg: string, error = false) {
    this.message.set(msg); this.isError.set(error); this.visible.set(true);
    clearTimeout(this.t);
    this.t = setTimeout(() => this.visible.set(false), 2800);
  }
}
