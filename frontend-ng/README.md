# AI Coffee — Angular frontend (`frontend-ng`)

Angular 22 (standalone components + signals) port of the original `frontend/` pages.
The original `frontend/` and the backend are **not modified**. This folder talks to the same FastAPI backend.

## Run in VS Code

1. Terminal 1 — backend (project root): `./be`   (http://127.0.0.1:8000)
2. Terminal 2 — this folder:
   ```
   cd frontend-ng
   npm install
   npm start          # ng serve, http://localhost:4200
   ```
   (or press F5 / Run Task "npm: start" — `.vscode/` is included)

`/api/*` is proxied to port 8000 by `proxy.conf.json`, so no backend CORS change is needed.
To point at another backend, run in the browser console: `localStorage.setItem('ai_coffee_api_base','http://host:8000')`
(note: a remote base bypasses the proxy and needs that origin allowed in backend CORS).

## Routes
| Route | Original page | Status |
|---|---|---|
| `/` | index.html | ported |
| `/customer` | customer.html | ported: menu, cart, checkout, AI chat + voice ordering, my orders (polling + spoken status), manager support chat, WhatsApp complaint |
| `/staff` | staff.html | ported, plus NEW: queue-held banner and task-card alerts (these were not shown in the original) |
| `/manager` | manager.html | PARTIAL: 現場服務 (orders + support desk), 機器與佇列 (queue hold/resume, task cards, jobs, event log — new), 產品管理 (CRUD) |

Not yet ported from manager.html: 防衝突屏障 (WhatsApp complaint desk), 儀表板, 每日整理, 收據/POS, AI Agent, 每日數據, 歷史預測, 36 月模型, Monte Carlo. Keep using the old `frontend/manager.html` for those.

## Notes
- `src/styles.css` is the original `style.css` (same look and class names).
- `A11yService` replaces `a11y.js`: font scale (100/125/150), high contrast, TTS, speech recognition, live-region announcements. The original's elaborate TTS-echo filtering is simplified (the app stops speaking before it starts listening).
- Build: `npm run build` → `dist/frontend-ng/`.

## Structure
```
src/app/core     api.service, a11y.service, toast.service, models
src/app/shared   a11y-toolbar, toast
src/app/pages    home, customer, staff, manager
```
