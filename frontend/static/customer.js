/* AI Coffee — 顧客端 */

const API_BASE = (window.API_BASE || "http://127.0.0.1:8000").replace(/\/$/, "");
const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => document.querySelectorAll(sel);

const cart = new Map(); // product_id -> { product, quantity }
let products = [];
let myOrderIds = [];
let supportSessionId = null;
let voiceHandle = null; // 店長支援語音
let orderVoiceHandle = null; // 語音點餐（僅 listening 階段）
/** idle | speaking | armed | listening | thinking */
let orderVoicePhase = "idle";
let orderVoiceSession = 0;
let supportVoicePhase = "idle";
let supportVoiceSession = 0;
let pollTimer = null;
let checkoutInFlight = false;
/** DeepSeek 對話點餐歷史 {role, content}[] */
let aiOrderHistory = [];
let aiOrderBusy = false;

/** 中英文品名別名 → 方便語音辨識（含粵語／普通話常見說法） */
const PRODUCT_ALIASES = {
  americano: ["americano", "美式", "美式咖啡", "黑咖啡"],
  latte: ["latte", "拿鐵", "拿铁", "那鐵", "鮮奶咖啡", "牛奶咖啡"],
  cappuccino: ["cappuccino", "卡布奇諾", "卡布奇诺", "卡布", "卡布奇諾咖啡"],
  espresso: ["espresso", "意式", "濃縮", "浓缩", "意式濃縮", "特濃"],
  "flat white": ["flat white", "flatwhite", "澳白", "白咖啡", "馥芮白"],
  mocha: ["mocha", "摩卡", "朱古力咖啡", "巧克力咖啡"],
  "cold brew": ["cold brew", "coldbrew", "冷萃", "冷泡", "冷釀"],
  "tea latte": ["tea latte", "tealatte", "茶拿鐵", "茶拿铁", "奶茶"],
  "matcha latte": ["matcha latte", "matchalatte", "抹茶拿鐵", "抹茶拿铁", "抹茶"],
};

const CN_NUM = {
  零: 0,
  一: 1,
  壹: 1,
  二: 2,
  兩: 2,
  两: 2,
  三: 3,
  四: 4,
  五: 5,
  六: 6,
  七: 7,
  八: 8,
  九: 9,
  十: 10,
};

function normalizeSpeech(text) {
  return String(text || "")
    .toLowerCase()
    .replace(/[，。！？、,.!?;:：；「」『』"'`]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function parseChineseOrArabicQty(token) {
  if (token == null || token === "") return null;
  const t = String(token).trim();
  if (/^\d+$/.test(t)) return Math.min(99, Math.max(1, parseInt(t, 10)));
  if (CN_NUM[t] != null) return CN_NUM[t] || 1;
  // 十一～十九、二十、廿一…
  if (t === "十") return 10;
  if (/^十[一二三四五六七八九]$/.test(t)) return 10 + CN_NUM[t[1]];
  if (/^[二三四五六七八九]十$/.test(t)) return CN_NUM[t[0]] * 10;
  if (/^[二三四五六七八九]十[一二三四五六七八九]$/.test(t)) {
    return CN_NUM[t[0]] * 10 + CN_NUM[t[2]];
  }
  if (t === "廿" || t === "念") return 20;
  return null;
}

function productMatchKey(name) {
  return String(name || "")
    .toLowerCase()
    .replace(/[\s_-]+/g, " ")
    .trim();
}

/** 依語音文字找菜單產品（最長別名優先） */
function findProductBySpeech(rawText) {
  const text = normalizeSpeech(rawText);
  if (!text || !products.length) return null;

  const candidates = [];
  for (const p of products) {
    const key = productMatchKey(p.name);
    const aliases = new Set([key, key.replace(/\s+/g, "")]);
    const aliasList = PRODUCT_ALIASES[key] || PRODUCT_ALIASES[key.replace(/\s+/g, " ")] || [];
    aliasList.forEach((a) => aliases.add(normalizeSpeech(a)));
    // 也加入去空白版本
    [...aliases].forEach((a) => aliases.add(a.replace(/\s+/g, "")));

    for (const alias of aliases) {
      if (!alias) continue;
      if (text.includes(alias) || text.replace(/\s+/g, "").includes(alias.replace(/\s+/g, ""))) {
        candidates.push({ product: p, alias, len: alias.length });
      }
    }
  }
  if (!candidates.length) return null;
  candidates.sort((a, b) => b.len - a.len);
  return candidates[0].product;
}

/** 從句子擷取數量（預設 1） */
function extractQuantity(rawText) {
  const text = normalizeSpeech(rawText);
  // 「兩杯」「3 杯」「x2」「2個」
  const patterns = [
    /(\d+)\s*(杯|份|個|个|支|件|x|×)/i,
    /(零|一|壹|二|兩|两|三|四|五|六|七|八|九|十|十一|十二|十三|十四|十五|二十|廿)\s*(杯|份|個|个|支|件)/,
    /(?:要|來|来|加|點|点)\s*(\d+)/,
    /(?:要|來|来|加|點|点)\s*(零|一|壹|二|兩|两|三|四|五|六|七|八|九|十)/,
    /x\s*(\d+)/i,
    /(\d+)\s*$/,
  ];
  for (const re of patterns) {
    const m = text.match(re);
    if (m) {
      const q = parseChineseOrArabicQty(m[1]);
      if (q != null && q > 0) return q;
    }
  }
  return 1;
}

/** 擷取備註（少冰、外帶等） */
function extractNotesFromSpeech(rawText) {
  const text = String(rawText || "");
  const notes = [];
  const map = [
    [/少冰|少少冰/i, "少冰"],
    [/去冰|無冰|无冰/i, "去冰"],
    [/多冰/i, "多冰"],
    [/熱|烫|燙|hot/i, "熱"],
    [/冰|冻|凍|iced/i, "冰"],
    [/少糖|半糖/i, "少糖"],
    [/無糖|无糖|不加糖/i, "無糖"],
    [/多糖/i, "多糖"],
    [/外帶|take\s*away|to\s*go/i, "外帶"],
    [/堂食|在店/i, "堂食"],
    [/少奶|脫脂|脱脂/i, "少奶"],
    [/燕麥奶|oat/i, "燕麥奶"],
  ];
  for (const [re, label] of map) {
    if (re.test(text) && !notes.includes(label)) notes.push(label);
  }
  return notes;
}

function matchPaymentMethod(text) {
  const t = normalizeSpeech(text);
  if (/stripe|信用卡|credit|visa|master|刷卡/.test(t)) return "Stripe";
  if (/現金|现金|cash|轉數快|转数快|fps|八達通|八达通|octopus|支付寶|支付宝|alipay|微信|wechat|weixin/.test(t)) {
    return "unsupported";
  }
  return null;
}

function isCheckoutCommand(text) {
  const t = normalizeSpeech(text);
  return /確認下單|确认下单|下單|下单|結帳|结账|结帳|付款|付錢|付钱|checkout|送出訂單|送出订单|幫我下單|帮我下单|完成訂單|完成订单/.test(
    t
  );
}

function isClearCartCommand(text) {
  const t = normalizeSpeech(text);
  return /清空|清除購物車|清除购物车|取消全部|全部取消|不要了|清空購物車|清空购物车/.test(t);
}

function isReadMenuCommand(text) {
  const t = normalizeSpeech(text);
  return /讀出菜單|读出菜单|有什麼|有什么|菜單|菜单|有咩|介紹菜單|介绍菜单|有哪些|點什麼|点什么/.test(t);
}

function isReadCartCommand(text) {
  const t = normalizeSpeech(text);
  return /購物車|购物车|我點了|我点了|目前訂單|目前订单|讀出購物車|读出购物车|有咩喺車/.test(t);
}

function cartSpeechSummary() {
  if (!cart.size) return "購物車是空的。";
  const parts = [...cart.values()].map(
    ({ product, quantity }) => `${product.name} ${quantity} 杯`
  );
  let total = 0;
  for (const { product, quantity } of cart.values()) total += product.price * quantity;
  return `購物車有：${parts.join("，")}。合計 ${fmt(total)} 元。`;
}

function menuSpeechSummary() {
  if (!products.length) return "目前沒有菜單。";
  const list = products
    .slice(0, 12)
    .map((p) => `${p.name} ${fmt(p.price, 0)} 元`)
    .join("，");
  return `今日菜單：${list}。可說例如兩杯美式，或一杯拿鐵。`;
}

/** 收集所有可匹配別名（最長優先），避免「抹茶拿鐵」被「拿鐵」搶走 */
function allAliasEntries() {
  const entries = [];
  for (const p of products) {
    const key = productMatchKey(p.name);
    const aliases = new Set([key, key.replace(/\s+/g, "")]);
    const list = PRODUCT_ALIASES[key] || [];
    list.forEach((a) => {
      const n = normalizeSpeech(a);
      aliases.add(n);
      aliases.add(n.replace(/\s+/g, ""));
    });
    for (const alias of aliases) {
      if (alias && alias.length >= 2) {
        entries.push({ product: p, alias, len: alias.length });
      }
    }
  }
  entries.sort((a, b) => b.len - a.len);
  return entries;
}

/**
 * 從一句話解析多個品項並加入購物車。
 * 例：「兩杯美式和一杯拿鐵」「latte 兩杯 再加 mocha」
 */
function parseAndAddProductsFromSpeech(rawText) {
  const text = normalizeSpeech(rawText);
  if (!text) return [];

  // 純指令句（只下單／清空）不要硬加品項
  if (
    (isCheckoutCommand(text) || isClearCartCommand(text) || isReadCartCommand(text)) &&
    !findProductBySpeech(text)
  ) {
    return [];
  }

  const added = [];
  const usedRanges = []; // {start,end}
  const entries = allAliasEntries();
  const compact = text.replace(/\s+/g, "");

  function overlaps(start, end) {
    return usedRanges.some((r) => start < r.end && end > r.start);
  }

  // 在原文（含空白）與去空白字串上找別名
  for (const { product, alias } of entries) {
    const aliasCompact = alias.replace(/\s+/g, "");
    let idx = text.indexOf(alias);
    let useCompact = false;
    let matchLen = alias.length;
    if (idx < 0) {
      idx = compact.indexOf(aliasCompact);
      useCompact = true;
      matchLen = aliasCompact.length;
    }
    if (idx < 0) continue;
    if (overlaps(idx, idx + matchLen)) continue;

    // 取別名前後片段估數量（避免多品時把同一個「兩杯」套到全部）
    const src = useCompact ? compact : text;
    const windowStart = Math.max(0, idx - 10);
    const windowEnd = Math.min(src.length, idx + matchLen + 8);
    const nearby = src.slice(windowStart, windowEnd);
    let qty = extractQuantity(nearby);
    // 僅在目前只會加這一個品項時，才回退用整句數量
    if (!qty && !added.length && usedRanges.length === 0) {
      qty = extractQuantity(text);
    }
    qty = qty || 1;

    usedRanges.push({ start: idx, end: idx + matchLen });
    addToCart(product, qty, { silent: true });
    added.push(`${product.name} ${qty} 杯`);
  }

  // 若全域匹配失敗，用連接詞分段再試
  if (!added.length) {
    const segments = text
      .split(/(?:和|同|跟|與|与|以及|還有|还有|另外|再加|再要|再來|再来|[,，、])/)
      .map((s) => s.trim())
      .filter((s) => s.length >= 2);
    const seen = new Set();
    for (const seg of segments.length ? segments : [text]) {
      const product = findProductBySpeech(seg);
      if (!product || seen.has(product.id)) continue;
      seen.add(product.id);
      const qty = extractQuantity(seg);
      addToCart(product, qty, { silent: true });
      added.push(`${product.name} ${qty} 杯`);
    }
  }

  return added;
}

function toast(msg, isError = false) {
  const el = $("#toast");
  el.textContent = msg;
  el.classList.toggle("error", isError);
  el.classList.add("show");
  setTimeout(() => el.classList.remove("show"), 2800);
}

function fmt(n, digits = 0) {
  if (n == null || Number.isNaN(n)) return "—";
  return Number(n).toLocaleString("zh-HK", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

async function api(path, options = {}) {
  const url = path.startsWith("http") ? path : `${API_BASE}${path}`;
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    const detail = err.detail;
    const msg =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((d) => d.msg || JSON.stringify(d)).join("; ")
          : res.statusText;
    throw new Error(msg || "API 錯誤");
  }
  return res.json();
}

function loadMyOrdersFromStorage() {
  try {
    myOrderIds = JSON.parse(localStorage.getItem("ai_coffee_my_orders") || "[]");
  } catch (_) {
    myOrderIds = [];
  }
}

function saveMyOrders() {
  try {
    localStorage.setItem("ai_coffee_my_orders", JSON.stringify(myOrderIds.slice(0, 20)));
  } catch (_) {
    /* ignore */
  }
}

// ---------- Menu / Cart ----------
/** 依分類給產品圖示（角色為 img + 替代文字，讀屏友善） */
function productIcon(category, name) {
  const cat = (category || "").toLowerCase();
  const n = (name || "").toLowerCase();
  if (/茶|tea|matcha|綠/.test(cat + n)) return { emoji: "🍵", alt: "茶飲" };
  if (/糕|餅|cake|甜|dessert|麵包|吐司/.test(cat + n)) return { emoji: "🍰", alt: "甜點" };
  if (/冰|smoothie|沙冰/.test(cat + n)) return { emoji: "🧊", alt: "冰品" };
  return { emoji: "☕", alt: "咖啡" };
}

async function loadMenu() {
  const data = await api("/api/menu");
  products = data.products || [];
  const grid = $("#menu-grid");
  if (!products.length) {
    grid.innerHTML = '<p class="muted" role="status">目前沒有上架產品，請稍後再試。</p>';
    return;
  }
  grid.innerHTML = products
    .map((p) => {
      const icon = productIcon(p.category, p.name);
      const label = `加入 ${p.name}，分類 ${p.category || "咖啡"}，售價 ${fmt(p.price, 1)} 元`;
      return `
    <button type="button" class="pos-product" role="listitem"
      data-id="${p.id}"
      aria-label="${escapeHtml(label)}">
      <span class="pos-icon" aria-hidden="true" title="${escapeHtml(icon.alt)}">${icon.emoji}</span>
      <span class="pos-name" aria-hidden="true">${escapeHtml(p.name)}</span>
      <span class="pos-price" aria-hidden="true">$${fmt(p.price, 1)}</span>
      <span class="pos-cat" aria-hidden="true">${escapeHtml(p.category || "咖啡")}</span>
    </button>`;
    })
    .join("");

  grid.querySelectorAll(".pos-product").forEach((btn) => {
    const activate = () => {
      const id = Number(btn.dataset.id);
      const p = products.find((x) => x.id === id);
      if (!p) return;
      addToCart(p);
    };
    btn.addEventListener("click", activate);
    // 鍵盤：Enter / Space（button 原生已支援，此處確保自訂行為一致）
    btn.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        activate();
      }
    });
  });

  // 方向鍵在菜單網格內導航（單指／鍵盤友善）
  grid.addEventListener("keydown", (e) => {
    const items = [...grid.querySelectorAll(".pos-product")];
    const i = items.indexOf(document.activeElement);
    if (i < 0) return;
    const cols = Math.max(1, Math.floor(grid.clientWidth / 120));
    let next = -1;
    if (e.key === "ArrowRight") next = Math.min(items.length - 1, i + 1);
    else if (e.key === "ArrowLeft") next = Math.max(0, i - 1);
    else if (e.key === "ArrowDown") next = Math.min(items.length - 1, i + cols);
    else if (e.key === "ArrowUp") next = Math.max(0, i - cols);
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = items.length - 1;
    if (next >= 0 && next !== i) {
      e.preventDefault();
      items[next].focus();
    }
  });
}

async function loadMenuRecommendations() {
  const button = $("#btn-menu-recommendations");
  const grid = $("#menu-recommendations");
  const summary = $("#menu-recommendations-summary");
  if (!button || !grid || !summary) return;

  button.disabled = true;
  button.textContent = "推薦中…";
  summary.textContent = "正在分析菜單和你的購物車…";
  grid.innerHTML = "";
  try {
    const result = await api("/api/customer/menu-recommendations", {
      method: "POST",
      body: JSON.stringify({
        cart: [...cart.values()].map(({ product, quantity }) => ({
          product_id: product.id,
          quantity,
        })),
        preferences: $("#cust-notes")?.value || "",
      }),
    });
    const recommendations = result.recommendations || [];
    const source = result.fallback ? "本地精選" : "DeepSeek AI";
    summary.textContent = `${result.summary || "為你挑選幾款商品。"}（${source}）`;
    if (!recommendations.length) {
      grid.innerHTML = '<p class="muted" role="status">目前沒有其他商品推薦。</p>';
      return;
    }

    grid.innerHTML = recommendations
      .map((item) => {
        const label = `加入推薦 ${item.name}，${item.reason || "店內精選"}`;
        return `
          <button type="button" class="pos-product" role="listitem"
            data-recommendation-id="${Number(item.product_id)}"
            data-recommendation-quantity="${Number(item.suggested_quantity) || 1}"
            aria-label="${escapeHtml(label)}">
            <span class="pos-icon" aria-hidden="true">✨</span>
            <span class="pos-name" aria-hidden="true">${escapeHtml(item.name || "店家推薦")}</span>
            <span class="pos-price" aria-hidden="true">$${fmt(item.price, 1)}</span>
            <span class="pos-cat" aria-hidden="true">${escapeHtml(item.reason || "店內精選")}</span>
          </button>`;
      })
      .join("");

    grid.querySelectorAll("[data-recommendation-id]").forEach((recommendationButton) => {
      recommendationButton.addEventListener("click", () => {
        const product = products.find(
          (item) => item.id === Number(recommendationButton.dataset.recommendationId)
        );
        if (!product) return;
        addToCart(product, Number(recommendationButton.dataset.recommendationQuantity) || 1);
      });
    });
  } catch (err) {
    summary.textContent = "暫時無法取得智慧推薦，請稍後再試。";
    grid.innerHTML = `<p class="muted" role="status">${escapeHtml(err.message)}</p>`;
  } finally {
    button.disabled = false;
    button.textContent = "更新推薦";
  }
}

function addToCart(product, qty = 1, { silent = false } = {}) {
  const n = Math.max(1, Math.min(99, Number(qty) || 1));
  const existing = cart.get(product.id);
  if (existing) existing.quantity += n;
  else cart.set(product.id, { product, quantity: n });
  renderCart();
  const totalQty = cart.get(product.id).quantity;
  const msg =
    n === 1
      ? `已加入 ${product.name}，目前 ${totalQty} 杯`
      : `已加入 ${product.name} ${n} 杯，目前 ${totalQty} 杯`;
  if (!silent) {
    toast(msg);
    if (window.A11y) {
      A11y.speak(msg);
      A11y.announce(msg);
    }
  }
  return msg;
}

function setQty(productId, qty) {
  if (qty <= 0) {
    cart.delete(productId);
  } else {
    const row = cart.get(productId);
    if (row) row.quantity = qty;
  }
  renderCart();
}

function renderCart() {
  const tbody = $("#cart-tbody");
  if (!cart.size) {
    tbody.innerHTML = '<tr><td colspan="4" class="muted">尚未選取產品</td></tr>';
    $("#cart-subtotal").textContent = "$0";
    $("#cart-total").textContent = "$0";
    return;
  }
  let subtotal = 0;
  tbody.innerHTML = "";
  for (const [id, { product, quantity }] of cart) {
    const line = product.price * quantity;
    subtotal += line;
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>
        <strong id="cart-item-name-${id}">${escapeHtml(product.name)}</strong>
        <div class="sub">單價 $${fmt(product.price, 1)}</div>
      </td>
      <td>
        <div class="qty-controls" role="group" aria-labelledby="cart-item-name-${id}">
          <button type="button" class="qty-btn" data-dec="${id}" aria-label="減少 ${escapeHtml(product.name)} 數量">−</button>
          <input class="qty-input" type="number" min="0" inputmode="numeric" value="${quantity}" data-qty="${id}"
            aria-label="${escapeHtml(product.name)} 數量，目前 ${quantity}" />
          <button type="button" class="qty-btn" data-inc="${id}" aria-label="增加 ${escapeHtml(product.name)} 數量">+</button>
        </div>
      </td>
      <td aria-label="小計 ${fmt(line)} 元">$${fmt(line)}</td>
      <td><button type="button" class="btn btn-danger" data-rm="${id}" aria-label="從購物車移除 ${escapeHtml(product.name)}">刪</button></td>
    `;
    tbody.appendChild(tr);
  }
  $("#cart-subtotal").textContent = "$" + fmt(subtotal);
  $("#cart-total").textContent = "$" + fmt(subtotal);
  $("#cart-subtotal")?.setAttribute("aria-label", `小計 ${fmt(subtotal)} 元`);
  $("#cart-total")?.setAttribute("aria-label", `應付 ${fmt(subtotal)} 元`);

  tbody.querySelectorAll("[data-inc]").forEach((b) =>
    b.addEventListener("click", () => {
      const id = Number(b.dataset.inc);
      const row = cart.get(id);
      if (row) {
        const next = row.quantity + 1;
        const name = row.product.name;
        setQty(id, next);
        if (window.A11y) A11y.announce(`${name} 數量改為 ${next}`);
      }
    })
  );
  tbody.querySelectorAll("[data-dec]").forEach((b) =>
    b.addEventListener("click", () => {
      const id = Number(b.dataset.dec);
      const row = cart.get(id);
      if (row) {
        const next = row.quantity - 1;
        const name = row.product.name;
        setQty(id, next);
        if (window.A11y) {
          A11y.announce(next <= 0 ? `已移除 ${name}` : `${name} 數量改為 ${next}`);
        }
      }
    })
  );
  tbody.querySelectorAll("[data-qty]").forEach((inp) =>
    inp.addEventListener("change", () => {
      setQty(Number(inp.dataset.qty), Number(inp.value) || 0);
    })
  );
  tbody.querySelectorAll("[data-rm]").forEach((b) =>
    b.addEventListener("click", () => {
      const id = Number(b.dataset.rm);
      const row = cart.get(id);
      setQty(id, 0);
      if (window.A11y && row) A11y.announce(`已移除 ${row.product.name}`);
    })
  );
}

$("#btn-clear-cart")?.addEventListener("click", () => {
  cart.clear();
  renderCart();
  toast("購物車已清空");
  if (window.A11y) A11y.speak("購物車已清空");
});

async function doCheckout({ fromVoice = false } = {}) {
  if (checkoutInFlight) return { ok: false, reason: "busy" };
  if (!cart.size) {
    toast("請先選擇咖啡", true);
    if (window.A11y) A11y.speak("請先選擇咖啡，可說例如兩杯美式");
    return { ok: false, reason: "empty" };
  }
  const items = [...cart.values()].map(({ product, quantity }) => ({
    product_id: product.id,
    quantity,
  }));
  const body = {
    items,
    customer_name: $("#cust-name").value.trim(),
    notes: $("#cust-notes").value.trim(),
    accessibility_needs: $("#cust-a11y").value.trim() || (fromVoice ? "語音點餐" : ""),
    payment_method: $("#cust-pay").value,
    pay_now: $("#cust-pay").value !== "Stripe",
  };
  const stripePayment = body.payment_method === "Stripe";
  let createdOrder = null;
  const btn = $("#btn-checkout");
  checkoutInFlight = true;
  if (btn) btn.disabled = true;
  try {
    const res = await api("/api/customer/orders", {
      method: "POST",
      body: JSON.stringify(body),
    });
    const order = res.order;
    createdOrder = order;
    myOrderIds.unshift(order.id);
    saveMyOrders();
    cart.clear();
    renderCart();
    showOrderResult(order);
    await refreshMyOrders();
    if (stripePayment) {
      toast(`訂單 ${order.order_no} 已建立，正在前往 Stripe 付款`);
      setVoiceStatus(`訂單 ${order.order_no} 已建立，請完成 Stripe 付款`);
      await startStripeCheckout(order.id);
      return { ok: true, order };
    }
    const speech = window.A11y
      ? A11y.formatOrderSpeech(order) + " 訂單已成立，感謝。"
      : "訂單已成立";
    toast(`訂單 ${order.order_no} 已付款成功`);
    if (window.A11y) A11y.speak(speech);
    setVoiceStatus(`訂單 ${order.order_no} 已成立`);
    return { ok: true, order };
  } catch (err) {
    toast(err.message, true);
    if (window.A11y) A11y.speak("下單失敗：" + err.message);
    setVoiceStatus("下單失敗：" + err.message);
    if (createdOrder) showOrderResult(createdOrder);
    return { ok: false, reason: err.message, order: createdOrder };
  } finally {
    checkoutInFlight = false;
    if (btn) btn.disabled = false;
  }
}

$("#btn-checkout")?.addEventListener("click", () => doCheckout());

// ---------- 語音點餐 ----------
function setVoiceTranscript(text, isFinal = false) {
  const el = $("#voice-transcript");
  if (!el) return;
  if (!text) {
    el.innerHTML = '<span class="muted">辨識內容會顯示在這裡</span>';
    return;
  }
  el.innerHTML = `<span class="voice-heard">${isFinal ? "<strong>已辨識：</strong>" : "<strong>聆聽中：</strong>"}${escapeHtml(text)}</span>`;
}

function setVoiceStatus(msg) {
  const el = $("#voice-order-status");
  if (el) el.textContent = msg || "";
}

function setVoiceOrderBtn(phase) {
  const btn = $("#btn-voice-order");
  if (!btn) return;
  const panel = $(".voice-order-panel");
  const p = phase || "idle";
  orderVoicePhase = p;
  panel?.classList?.remove("is-listening", "is-speaking", "is-armed");
  if (p === "idle") {
    btn.setAttribute("aria-pressed", "false");
    btn.textContent = "🎤 跟 AI 說話";
    return;
  }
  btn.setAttribute("aria-pressed", "true");
  if (p === "speaking") {
    btn.textContent = "⏹ 停止";
    panel?.classList?.add("is-speaking");
  } else if (p === "armed") {
    btn.textContent = "⏹ 停止";
    panel?.classList?.add("is-armed");
  } else if (p === "listening") {
    btn.textContent = "⏹ 停止錄音";
    panel?.classList?.add("is-listening");
  } else if (p === "thinking") {
    btn.textContent = "⏳ AI 思考中…";
    btn.setAttribute("aria-pressed", "true");
  }
}

/** 錄音結束時短暫視覺提示（短語音特別容易錯過） */
function flashVoiceEnded(target = ".voice-order-panel") {
  const el = typeof target === "string" ? $(target) : target;
  if (!el || !el.classList) return;
  el.classList.remove("is-listening", "is-speaking", "is-armed", "voice-just-ended");
  // reflow 以重播 animation
  void el.offsetWidth;
  el.classList.add("voice-just-ended");
  const key = el.id || el.className || "default";
  flashVoiceEnded._timers = flashVoiceEnded._timers || {};
  window.clearTimeout(flashVoiceEnded._timers[key]);
  flashVoiceEnded._timers[key] = window.setTimeout(() => {
    el.classList.remove("voice-just-ended");
  }, 1600);
}

/**
 * 解析並執行一句語音點餐指令。
 * 可同時處理：加品項、付款方式、下單、清空、讀菜單／購物車。
 */
async function processVoiceOrder(rawText) {
  const text = String(rawText || "").trim();
  if (!text) {
    setVoiceStatus("未聽到內容，請再試一次。");
    if (window.A11y) A11y.speak("未聽到內容，請再說一次");
    return;
  }

  setVoiceTranscript(text, true);
  const replies = [];

  // 1) 讀菜單
  if (isReadMenuCommand(text) && !findProductBySpeech(text)) {
    const msg = menuSpeechSummary();
    setVoiceStatus(msg);
    if (window.A11y) A11y.speak(msg);
    return;
  }

  // 2) 讀購物車（若同時有品名則先加再讀）
  const wantCart = isReadCartCommand(text);

  // 3) 清空
  if (isClearCartCommand(text)) {
    cart.clear();
    renderCart();
    toast("購物車已清空");
    replies.push("購物車已清空");
    setVoiceStatus(replies.join("。"));
    if (window.A11y) A11y.speak(replies.join("。"));
    return;
  }

  // 4) 付款方式
  const pay = matchPaymentMethod(text);
  if (pay === "unsupported") {
    const message = "目前只支援 Stripe 測試信用卡付款；這次沒有送出訂單。";
    setVoiceStatus(message);
    toast(message, true);
    if (window.A11y) A11y.speak(message);
    return;
  }
  if (pay) {
    const sel = $("#cust-pay");
    if (sel) {
      sel.value = pay;
      replies.push("付款方式設為 Stripe 測試付款");
    }
  }

  // 5) 備註
  const notes = extractNotesFromSpeech(text);
  if (notes.length) {
    const field = $("#cust-notes");
    if (field) {
      const prev = field.value.trim();
      const merged = [...new Set([...(prev ? prev.split(/[,，、]/) : []), ...notes])].join("、");
      field.value = merged;
      replies.push(`備註：${notes.join("、")}`);
    }
  }

  // 6) 加購品項（支援一句多品）
  const added = parseAndAddProductsFromSpeech(text);

  if (added.length) {
    replies.push(`已加入 ${added.join("、")}`);
  }

  if (wantCart) {
    replies.push(cartSpeechSummary());
  }

  // 7) 下單
  const wantCheckout = isCheckoutCommand(text);
  if (wantCheckout) {
    if (!cart.size && !added.length) {
      replies.push("購物車是空的，請先說要點的飲品");
      const msg = replies.join("。");
      setVoiceStatus(msg);
      toast(msg, true);
      if (window.A11y) A11y.speak(msg);
      return;
    }
    if (window.A11y) A11y.speak(replies.length ? replies.join("。") + "。正在為您下單。" : "正在為您下單。");
    setVoiceStatus((replies.join("。") || "正在下單") + "…");
    await doCheckout({ fromVoice: true });
    return;
  }

  if (!replies.length) {
    const help =
      "未能辨識品項。可說：兩杯美式、一杯拿鐵、確認下單、讀出菜單。現有：" +
      products
        .slice(0, 6)
        .map((p) => p.name)
        .join("、");
    setVoiceStatus(help);
    toast("未能辨識點餐內容", true);
    if (window.A11y) A11y.speak(help);
    return;
  }

  const msg = replies.join("。");
  setVoiceStatus(msg);
  toast(msg);
  if (window.A11y) {
    A11y.speak(msg + (cart.size ? "。" + cartSpeechSummary() : ""));
    A11y.announce(msg);
  }
}

function stopOrderVoice({ flash = false } = {}) {
  orderVoiceSession += 1;
  if (orderVoiceHandle) {
    try {
      orderVoiceHandle.stop();
    } catch (_) {
      /* ignore */
    }
    orderVoiceHandle = null;
  }
  if (window.A11y) {
    try {
      A11y.stopSpeak();
    } catch (_) {
      /* ignore */
    }
  }
  setVoiceOrderBtn("idle");
  if (flash) flashVoiceEnded();
}

function appendAiOrderBubble(role, text) {
  const box = $("#ai-order-chat");
  if (!box) return;
  const who = role === "user" ? "你" : "AI 店員";
  const cls = role === "user" ? "sender-customer" : "sender-manager";
  const div = document.createElement("div");
  div.className = `chat-bubble ${cls}`;
  div.innerHTML = `<div class="chat-meta">${escapeHtml(who)}</div><div class="chat-text">${escapeHtml(text)}</div>`;
  box.appendChild(div);
  box.scrollTop = box.scrollHeight;
}

function cartSnapshotForAi() {
  return [...cart.values()].map(({ product, quantity }) => ({
    product_id: product.id,
    name: product.name,
    quantity,
    unit_price: Number(product.price) || 0,
  }));
}

/**
 * 套用 DeepSeek 回傳的 actions 到購物車／表單／下單
 */
async function applyAiOrderActions(actions, { fromVoice = true } = {}) {
  const list = Array.isArray(actions) ? actions : [];
  let place = false;
  let speakExtra = [];

  for (const a of list) {
    const t = a && a.type;
    if (t === "add_item") {
      const p = products.find((x) => Number(x.id) === Number(a.product_id));
      if (!p) continue;
      const q = Math.max(1, Math.min(20, Number(a.quantity) || 1));
      const row = cart.get(p.id) || { product: p, quantity: 0 };
      row.quantity += q;
      row.product = p;
      cart.set(p.id, row);
    } else if (t === "set_item") {
      const p = products.find((x) => Number(x.id) === Number(a.product_id));
      if (!p) continue;
      const q = Math.max(0, Math.min(20, Number(a.quantity) || 0));
      if (q <= 0) cart.delete(p.id);
      else cart.set(p.id, { product: p, quantity: q });
    } else if (t === "remove_item") {
      cart.delete(Number(a.product_id));
    } else if (t === "clear_cart") {
      cart.clear();
    } else if (t === "set_payment") {
      const sel = $("#cust-pay");
      if (sel && a.method === "Stripe") {
        const opt = [...sel.options].find((o) => o.value === a.method || o.textContent.includes(a.method));
        if (opt) sel.value = opt.value;
        else {
          // try set if option exists by value
          const vals = [...sel.options].map((o) => o.value);
          if (vals.includes(a.method)) sel.value = a.method;
        }
      }
    } else if (t === "set_notes") {
      if ($("#cust-notes")) $("#cust-notes").value = String(a.notes || "");
    } else if (t === "set_customer_name") {
      if ($("#cust-name")) $("#cust-name").value = String(a.name || "");
    } else if (t === "place_order") {
      place = true;
    } else if (t === "read_menu") {
      speakExtra.push(menuSpeechSummary());
    } else if (t === "read_cart") {
      speakExtra.push(cartSpeechSummary());
    }
  }

  renderCart();

  if (place) {
    const res = await doCheckout({ fromVoice });
    return { placed: !!res.ok, order: res.order, speakExtra };
  }
  return { placed: false, speakExtra };
}

/**
 * 送一句話給 DeepSeek 對話點餐 API
 */
async function sendAiOrderMessage(text, { fromVoice = false } = {}) {
  const msg = String(text || "").trim();
  if (!msg || aiOrderBusy) return;
  aiOrderBusy = true;
  setVoiceOrderBtn("thinking");
  setVoiceStatus("AI 正在理解並回覆…");
  appendAiOrderBubble("user", msg);
  aiOrderHistory.push({ role: "user", content: msg });

  try {
    const res = await api("/api/customer/order-chat", {
      method: "POST",
      body: JSON.stringify({
        message: msg,
        history: aiOrderHistory.slice(0, -1).slice(-8),
        cart: cartSnapshotForAi(),
        payment_method: $("#cust-pay")?.value || "Stripe",
        customer_name: $("#cust-name")?.value || "",
        notes: $("#cust-notes")?.value || "",
      }),
    });

    const reply = String(res.reply || "好的。").trim();
    appendAiOrderBubble("assistant", reply);
    aiOrderHistory.push({ role: "assistant", content: reply });

    const meta = $("#ai-order-meta");
    if (meta) {
      const m = res.meta || {};
      meta.hidden = false;
      meta.textContent = res.fallback
        ? "目前為離線規則模式（請確認 .env 的 DEEPSEEK_API_KEY 並重啟 ./be）"
        : `模型：${m.provider || "deepseek"} · ${m.model || ""}`;
    }

    const applied = await applyAiOrderActions(res.actions || [], { fromVoice });
    // place_order 時 doCheckout 已播報訂單，避免重複長播
    let toSpeak = reply;
    if (applied.speakExtra && applied.speakExtra.length) {
      toSpeak = reply + "。" + applied.speakExtra.join("。");
    }
    if (!applied.placed && window.A11y) {
      await A11y.speak(toSpeak, { rate: 1.08, tailMs: 200, reverbMs: 250 });
    } else if (!applied.placed) {
      toast(reply);
    }

    setVoiceStatus(applied.placed ? "訂單已處理" : "可以繼續跟 AI 說，或再按麥克風");
  } catch (err) {
    const em = err.message || String(err);
    appendAiOrderBubble("assistant", "抱歉，連線失敗：" + em);
    setVoiceStatus("對話失敗：" + em);
    toast(em, true);
    // 後備：用本地關鍵字規則
    try {
      await processVoiceOrder(msg);
    } catch (_) {
      /* ignore */
    }
  } finally {
    aiOrderBusy = false;
    setVoiceOrderBtn("idle");
  }
}

/**
 * 語音 → 辨識 → DeepSeek 對話（嗶聲後才收音，不先長篇播報）
 */
function startOrderVoice() {
  if (!window.A11y || !A11y.canListen()) {
    toast("此瀏覽器不支援語音辨識，請改用打字跟 AI 說", true);
    setVoiceStatus("不支援語音辨識（建議 Chrome / Edge），可用下方輸入框。");
    return;
  }

  if (voiceHandle) {
    try {
      voiceHandle.stop();
    } catch (_) {
      /* ignore */
    }
    voiceHandle = null;
    supportVoicePhase = "idle";
  }

  const ua = navigator.userAgent || "";
  const isSafari =
    /^((?!chrome|android).)*safari/i.test(ua) ||
    (/iPad|iPhone|iPod/.test(ua) && !window.MSStream);

  const session = ++orderVoiceSession;
  setVoiceTranscript("");
  setVoiceOrderBtn("armed");
  setVoiceStatus("準備中…聽到嗶聲後請說話");

  // 不先長篇 TTS：直接提示音 → 開麥（DeepSeek 回覆才朗讀）
  const startMic = () => {
    if (!A11y.startListening) return;
    if (session !== orderVoiceSession) return;
    orderVoiceHandle = A11y.startListening({
      lang: "zh-HK",
      continuous: !isSafari,
      waitForTts: true,
      cues: true, // kickoff：嗶完再開麥
      postTtsDelayMs: 0,
      echoGuardMs: 250,
      silenceTimeoutMs: 1400,
      onReady: () => {
        if (session !== orderVoiceSession) return;
        setVoiceOrderBtn("listening");
        setVoiceStatus("錄音中 — 請說，停一下交給 AI");
      },
      onResult: (text, isFinal) => {
        setVoiceTranscript(text, !!isFinal);
        if (text) setVoiceStatus("聆聽中…");
      },
      onSpeechEnd: () => setVoiceStatus("辨識結束，送出給 AI…"),
      onError: (err) => {
        stopOrderVoice({ flash: true });
        setVoiceStatus("語音錯誤：" + err);
        toast(String(err), true);
      },
      onEnd: (finalText) => {
        orderVoiceHandle = null;
        setVoiceOrderBtn("idle");
        flashVoiceEnded();
        const payload = String(finalText || "").trim();
        if (payload) {
          setVoiceTranscript(payload, true);
          void sendAiOrderMessage(payload, { fromVoice: true });
        } else {
          setVoiceStatus("未偵測到語音，可再按麥克風或打字。");
        }
      },
    });
  };

  // 若 AI 正在朗讀上一句，等它說完再收
  void (async () => {
    if (A11y.isSpeechPlaying && A11y.isSpeechPlaying()) {
      setVoiceStatus("等 AI 說完…");
      await A11y.waitUntilSpeechIdle({ stableMs: 300, maxMs: 60000 });
    }
    if (session !== orderVoiceSession) return;
    startMic();
  })();
}

$("#btn-voice-order")?.addEventListener("click", () => {
  if (orderVoicePhase !== "idle" || aiOrderBusy) {
    stopOrderVoice({ flash: true });
    setVoiceStatus("已停止");
    return;
  }
  startOrderVoice();
});

$("#btn-ai-order-send")?.addEventListener("click", () => {
  const input = $("#ai-order-input");
  const text = (input?.value || "").trim();
  if (!text) return;
  if (input) input.value = "";
  void sendAiOrderMessage(text, { fromVoice: false });
});

$("#ai-order-input")?.addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    e.preventDefault();
    $("#btn-ai-order-send")?.click();
  }
});

$("#btn-ai-order-clear")?.addEventListener("click", () => {
  stopOrderVoice();
  aiOrderHistory = [];
  const box = $("#ai-order-chat");
  if (box) {
    box.innerHTML = `
      <div class="chat-bubble sender-manager">
        <div class="chat-meta">AI 店員</div>
        <div class="chat-text">對話已清除。想喝點什麼？例如「兩杯美式」。</div>
      </div>`;
  }
  setVoiceTranscript("");
  setVoiceStatus("對話已清除");
  toast("已清除 AI 對話");
});

function showOrderResult(order) {
  const el = $("#order-result");
  el.hidden = false;
  const items = (order.items || [])
    .map((i) => `${escapeHtml(i.product_name)} × ${i.quantity}`)
    .join("、");
  const pending = order.status === "pending_payment";
  el.innerHTML = `
    <div class="order-success">
      <strong>${pending ? "⏳ 等待付款" : "✅ 付款成功"}</strong>
      <div>訂單編號：<code>${escapeHtml(order.order_no)}</code></div>
      <div>品項：${items}</div>
      <div>合計：$${fmt(order.total)} · ${escapeHtml(order.payment_method || "")}</div>
      <div class="sub">狀態：${escapeHtml(A11y.statusLabel(order.status))}${pending ? " · 完成付款後才會送交製作" : " · 店長端會收到此單"}</div>
    </div>
  `;
}

async function startStripeCheckout(orderId) {
  const session = await api(`/api/customer/orders/${orderId}/stripe-checkout`, {
    method: "POST",
    body: JSON.stringify({}),
  });
  window.location.assign(session.checkout_url);
}

async function refreshMyOrders() {
  const box = $("#my-orders");
  if (!myOrderIds.length) {
    box.innerHTML = '<p class="muted">下單後會顯示在這裡</p>';
    return;
  }
  const orders = [];
  for (const id of myOrderIds.slice(0, 8)) {
    try {
      orders.push(await api(`/api/customer/orders/${id}`));
    } catch (_) {
      /* 可能已刪除 */
    }
  }
  if (!orders.length) {
    box.innerHTML = '<p class="muted">尚無可顯示訂單</p>';
    return;
  }
  box.innerHTML = orders
    .map((o) => {
      const items = (o.items || [])
        .map((i) => `${escapeHtml(i.product_name)}×${i.quantity}`)
        .join("、");
      return `
      <div class="order-chip status-${escapeHtml(o.status)}">
        <div class="order-chip-top">
          <strong>${escapeHtml(o.order_no)}</strong>
          <span class="tag">${escapeHtml(A11y.statusLabel(o.status))}</span>
        </div>
        <div class="sub">${items}</div>
        <div>$${fmt(o.total)} · ${escapeHtml(o.created_at || "")}</div>
        ${
          o.status === "pending_payment" && o.payment_method === "Stripe"
            ? `<button type="button" class="btn btn-primary btn-sm" data-stripe-pay="${Number(o.id)}">继续 Stripe 付款</button>`
            : ""
        }
      </div>`;
    })
    .join("");
  box.querySelectorAll("[data-stripe-pay]").forEach((button) => {
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        await startStripeCheckout(Number(button.dataset.stripePay));
      } catch (err) {
        toast(err.message, true);
        button.disabled = false;
      }
    });
  });
}

// ---------- Support ----------
let supportFocusRelease = null;

function openSupport() {
  $("#support-modal").hidden = false;
  $("#btn-open-support")?.setAttribute("aria-expanded", "true");
  if (supportSessionId) loadSupportSession();
  if (window.A11y) {
    supportFocusRelease = A11y.trapFocus($("#support-modal"), {
      onEscape: closeSupport,
    });
    A11y.announce("已開啟店長支援對話");
  } else {
    $("#sup-input")?.focus();
  }
}

function closeSupport() {
  $("#support-modal").hidden = true;
  $("#btn-open-support")?.setAttribute("aria-expanded", "false");
  if (voiceHandle) {
    voiceHandle.stop();
    voiceHandle = null;
    $("#btn-sup-voice").setAttribute("aria-pressed", "false");
    $("#btn-sup-voice").textContent = "🎤 語音輸入";
  }
  if (supportFocusRelease) {
    supportFocusRelease();
    supportFocusRelease = null;
  } else if (window.A11y) {
    A11y.releaseFocusTrap();
  }
  $("#btn-open-support")?.focus();
  if (window.A11y) A11y.announce("已關閉支援視窗");
}

$("#btn-open-support")?.addEventListener("click", openSupport);
$("#btn-close-support")?.addEventListener("click", closeSupport);
$("#support-modal")?.addEventListener("click", (e) => {
  if (e.target === $("#support-modal")) closeSupport();
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !$("#support-modal").hidden) closeSupport();
});

function renderSupportChat(session) {
  const box = $("#support-chat");
  const msgs = session?.messages || [];
  if (!msgs.length) {
    box.innerHTML = '<p class="muted">輸入訊息或按麥克風，開始請求支援。</p>';
    return;
  }
  box.innerHTML = msgs
    .map((m) => {
      const who =
        m.sender === "customer"
          ? "我"
          : m.sender === "manager"
            ? "店長"
            : "系統";
      const mode = m.mode === "voice" ? "🎤" : "💬";
      return `
      <div class="chat-bubble sender-${escapeHtml(m.sender)}">
        <div class="chat-meta">${mode} ${who} · ${escapeHtml((m.created_at || "").slice(11, 19))}</div>
        <div class="chat-text">${escapeHtml(m.content)}</div>
      </div>`;
    })
    .join("");
  box.scrollTop = box.scrollHeight;
}

async function loadSupportSession() {
  if (!supportSessionId) return;
  try {
    const session = await api(`/api/support/sessions/${supportSessionId}`);
    renderSupportChat(session);
    if (session.status === "closed") {
      $("#sup-status").textContent = "此對話已結束，可按「開始新對話」。";
      $("#btn-sup-start").hidden = false;
    } else {
      $("#btn-sup-start").hidden = true;
    }
  } catch (err) {
    $("#sup-status").textContent = err.message;
  }
}

async function ensureSupportSession(initialMessage, mode) {
  if (supportSessionId) return supportSessionId;
  const body = {
    customer_name: $("#cust-name").value.trim() || "顧客",
    preferred_mode: $("#sup-mode").value,
    subject: $("#sup-subject").value.trim() || "需要店長協助",
    message: initialMessage || "",
    mode: mode || "text",
    order_id: myOrderIds[0] || null,
  };
  const res = await api("/api/support/sessions", {
    method: "POST",
    body: JSON.stringify(body),
  });
  supportSessionId = res.session.id;
  try {
    localStorage.setItem("ai_coffee_support_id", String(supportSessionId));
  } catch (_) {
    /* ignore */
  }
  renderSupportChat(res.session);
  return supportSessionId;
}

async function sendSupportMessage(text, mode = "text") {
  const content = (text || "").trim();
  if (!content) {
    toast("請輸入或說出訊息", true);
    return;
  }
  try {
    if (!supportSessionId) {
      await ensureSupportSession(content, mode);
    } else {
      const res = await api(`/api/support/sessions/${supportSessionId}/messages`, {
        method: "POST",
        body: JSON.stringify({ sender: "customer", content, mode }),
      });
      renderSupportChat(res.session);
    }
    $("#sup-input").value = "";
    $("#sup-status").textContent = "已送出，店長端會即時看到。";
    if (window.A11y && mode === "voice") A11y.speak("訊息已送出");
  } catch (err) {
    toast(err.message, true);
    $("#sup-status").textContent = err.message;
  }
}

$("#btn-sup-send")?.addEventListener("click", () => {
  sendSupportMessage($("#sup-input").value, "text");
});

$("#sup-input")?.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendSupportMessage($("#sup-input").value, "text");
  }
});

$("#btn-sup-start")?.addEventListener("click", () => {
  supportSessionId = null;
  try {
    localStorage.removeItem("ai_coffee_support_id");
  } catch (_) {
    /* ignore */
  }
  $("#support-chat").innerHTML =
    '<p class="muted">輸入訊息或按麥克風，開始新的支援請求。</p>';
  $("#btn-sup-start").hidden = true;
  $("#sup-status").textContent = "已準備新對話。";
});

function stopSupportVoice({ flash = true } = {}) {
  supportVoiceSession += 1;
  supportVoicePhase = "idle";
  if (window.A11y) {
    try {
      A11y.stopSpeak();
    } catch (_) {
      /* ignore */
    }
  }
  if (voiceHandle) {
    try {
      voiceHandle.stop();
    } catch (_) {
      /* ignore */
    }
    voiceHandle = null;
  }
  const btn = $("#btn-sup-voice");
  const wrap = btn?.closest(".support-compose") || btn?.parentElement || btn;
  if (btn) {
    btn.setAttribute("aria-pressed", "false");
    btn.textContent = "🎤 語音輸入";
  }
  wrap?.classList?.remove("is-listening", "is-speaking", "is-armed");
  if (flash) flashVoiceEnded(wrap);
}

function startSupportVoice() {
  if (!window.A11y || !A11y.canListen()) {
    toast("此瀏覽器不支援語音辨識，請改用打字", true);
    $("#sup-status").textContent = "不支援語音辨識，請打字。";
    return;
  }
  if (!A11y.speakThenListen) {
    toast("請強制重新整理頁面（Cmd+Shift+R）", true);
    return;
  }
  if (orderVoiceHandle || orderVoicePhase !== "idle") {
    stopOrderVoice();
  }

  const btn = $("#btn-sup-voice");
  const wrap = btn?.closest(".support-compose") || btn?.parentElement || btn;
  const ua = navigator.userAgent || "";
  const isSafari =
    /^((?!chrome|android).)*safari/i.test(ua) ||
    (/iPad|iPhone|iPod/.test(ua) && !window.MSStream);
  const isChrome = /Chrome|Chromium|CriOS|Edg/i.test(ua) && !/OPR/i.test(ua);

  supportVoiceSession += 1;
  supportVoicePhase = "speaking";
  btn.setAttribute("aria-pressed", "true");
  btn.textContent = "⏹ 停止";
  wrap?.classList?.remove("is-listening", "is-armed");
  wrap?.classList?.add("is-speaking");
  $("#sup-status").textContent = "① AI 播報中 — 此時不會錄音";
  if ($("#sup-input")) $("#sup-input").value = "";

  voiceHandle = A11y.speakThenListen("請說出需要的協助。", {
    lang: "zh-HK",
    continuous: !isSafari,
    silenceTimeoutMs: 1400,
    onSpeakStart: () => {
      supportVoicePhase = "speaking";
      wrap?.classList?.remove("is-listening", "is-armed");
      wrap?.classList?.add("is-speaking");
      $("#sup-status").textContent = "① AI 播報中 — 此時不會錄音";
    },
    onBeforeCue: () => {
      supportVoicePhase = "armed";
      wrap?.classList?.remove("is-speaking");
      wrap?.classList?.add("is-armed");
      $("#sup-status").textContent = "② 即將響起提示音…聽到嗶聲後才請說話";
    },
    onMicOpen: () => {
      supportVoicePhase = "listening";
      wrap?.classList?.remove("is-speaking", "is-armed");
      wrap?.classList?.add("is-listening");
      $("#sup-status").textContent = "③ 提示音已響，正在開麥…";
    },
    onReady: () => {
      supportVoicePhase = "listening";
      $("#sup-status").textContent = "③ 錄音中 — 請現在說話，停 2 秒自動送出";
    },
    onResult: (text) => {
      $("#sup-input").value = text;
      if (text) $("#sup-status").textContent = "聆聽中…停約 2 秒會自動送出";
    },
    onSpeechEnd: () => {
      $("#sup-status").textContent = "已偵測停頓…若 2 秒內沒再說，將自動送出";
    },
    onError: (err) => {
      stopSupportVoice({ flash: true });
      $("#sup-status").textContent = "語音錯誤：" + err;
      toast(String(err), true);
    },
    onEnd: (finalText) => {
      voiceHandle = null;
      supportVoicePhase = "idle";
      btn.setAttribute("aria-pressed", "false");
      btn.textContent = "🎤 語音輸入";
      wrap?.classList?.remove("is-listening", "is-speaking", "is-armed");
      flashVoiceEnded(wrap);
      const text = String(finalText || "").trim();
      if (text) {
        $("#sup-input").value = text;
        $("#sup-status").textContent = "錄音已結束，正在送出…";
        window.setTimeout(
          () => sendSupportMessage(text, "voice"),
          isSafari ? 200 : isChrome ? 500 : 400
        );
      } else {
        $("#sup-status").textContent = "未偵測到語音，請再試或改用打字。";
      }
    },
  });
}

$("#btn-sup-voice")?.addEventListener("click", () => {
  if (!window.A11y || !A11y.canListen()) {
    toast("此瀏覽器不支援語音辨識，請改用打字", true);
    $("#sup-status").textContent = "不支援語音辨識，請打字。";
    return;
  }
  if (supportVoicePhase !== "idle") {
    stopSupportVoice({ flash: true });
    $("#sup-status").textContent = "已停止";
    return;
  }
  startSupportVoice();
});

// ---------- TTS toggle ----------
function syncTtsBtn() {
  const btn = $("#btn-toggle-tts");
  if (!btn || !window.A11y) return;
  const on = A11y.isTtsEnabled();
  btn.setAttribute("aria-pressed", on ? "true" : "false");
  btn.textContent = on ? "🔊 語音朗讀：開" : "🔇 語音朗讀：關";
}

$("#btn-toggle-tts")?.addEventListener("click", () => {
  if (!window.A11y) return;
  A11y.setTtsEnabled(!A11y.isTtsEnabled());
  syncTtsBtn();
  toast(A11y.isTtsEnabled() ? "語音朗讀已開啟" : "語音朗讀已關閉");
});

// ---------- WhatsApp AI 客訴（防衝突屏障）----------
let waFocusRelease = null;

function openWaComplaint() {
  const modal = $("#wa-complaint-modal");
  if (!modal) return;
  modal.hidden = false;
  $("#btn-open-wa-complaint")?.setAttribute("aria-expanded", "true");
  if (window.A11y) {
    waFocusRelease = A11y.trapFocus(modal, {
      onEscape: closeWaComplaint,
    });
  }
  $("#wa-cust-msg")?.focus();
}

function closeWaComplaint() {
  const modal = $("#wa-complaint-modal");
  if (!modal) return;
  modal.hidden = true;
  $("#btn-open-wa-complaint")?.setAttribute("aria-expanded", "false");
  if (typeof waFocusRelease === "function") {
    waFocusRelease();
    waFocusRelease = null;
  }
  $("#btn-open-wa-complaint")?.focus();
}

$("#btn-open-wa-complaint")?.addEventListener("click", openWaComplaint);
$("#btn-close-wa")?.addEventListener("click", closeWaComplaint);
$("#wa-complaint-modal")?.addEventListener("click", (e) => {
  if (e.target === $("#wa-complaint-modal")) closeWaComplaint();
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && $("#wa-complaint-modal") && !$("#wa-complaint-modal").hidden) {
    closeWaComplaint();
  }
});

$("#btn-wa-cust-send")?.addEventListener("click", async () => {
  const message = ($("#wa-cust-msg")?.value || "").trim();
  if (!message) {
    toast("請描述您的問題", true);
    return;
  }
  const btn = $("#btn-wa-cust-send");
  if (btn) btn.disabled = true;
  try {
    const res = await api("/api/whatsapp/complaints", {
      method: "POST",
      body: JSON.stringify({
        customer_name: ($("#wa-cust-name")?.value || "顧客").trim() || "顧客",
        customer_phone: ($("#wa-cust-phone")?.value || "").trim(),
        message,
        auto_ai: true,
      }),
    });
    const reply = res.ai?.reply || res.complaint?.ai_reply || "我們已收到您的反映。";
    const box = $("#wa-cust-result");
    if (box) {
      box.hidden = false;
      box.innerHTML = `
        <strong>WhatsApp AI 已回覆</strong>
        <p style="margin-top:0.5rem">${escapeHtml(reply)}</p>
        <p class="hint" style="margin-top:0.5rem">您無需到櫃檯爭論；現場員工只負責製作飲品。</p>
      `;
    }
    if ($("#wa-cust-msg")) $("#wa-cust-msg").value = "";
    toast("AI 客服已回覆");
    if (window.A11y) A11y.speak("AI 客服已回覆：" + reply);
  } catch (err) {
    toast(err.message, true);
  } finally {
    if (btn) btn.disabled = false;
  }
});

// ---------- Poll support replies ----------
function startPolling() {
  if (pollTimer) clearInterval(pollTimer);
  pollTimer = setInterval(async () => {
    await refreshMyOrders();
    if (supportSessionId && !$("#support-modal").hidden) {
      try {
        const prevCount = $("#support-chat")?.querySelectorAll(".chat-bubble")?.length || 0;
        const session = await api(`/api/support/sessions/${supportSessionId}`);
        const msgs = session.messages || [];
        renderSupportChat(session);
        if (msgs.length > prevCount) {
          const last = msgs[msgs.length - 1];
          if (last.sender === "manager" && window.A11y) {
            A11y.speak("店長回覆：" + last.content);
          }
        }
      } catch (_) {
        /* ignore */
      }
    }
  }, 3000);
}

// ---------- Init ----------
(async function init() {
  loadMyOrdersFromStorage();
  try {
    const sid = localStorage.getItem("ai_coffee_support_id");
    if (sid) supportSessionId = Number(sid);
  } catch (_) {
    /* ignore */
  }
  syncTtsBtn();
  try {
    await loadMenu();
    $("#btn-menu-recommendations")?.addEventListener("click", loadMenuRecommendations);
    loadMenuRecommendations();
    await refreshMyOrders();
    const params = new URLSearchParams(window.location.search);
    const stripeResult = params.get("stripe");
    let clearStripeResult = false;
    if (stripeResult === "success") {
      const sessionId = params.get("session_id");
      if (!sessionId) {
        toast("Stripe 回跳缺少付款 Session ID，订单仍待确认。", true);
      } else {
        try {
          const result = await api("/api/payments/stripe/confirm", {
            method: "POST",
            body: JSON.stringify({ session_id: sessionId }),
          });
          clearStripeResult = true;
          toast(
            result.dispatch_needs_attention
              ? "付款已確認，但訂單派工未完成；請聯絡店員。"
              : "Stripe 付款已確認。"
          );
        } catch (err) {
          toast(`尚未能確認 Stripe 付款：${err.message}。可刷新頁面重試。`, true);
        }
      }
      await refreshMyOrders();
    } else if (stripeResult === "cancelled") {
      toast("付款已取消；订单仍待付款，可从订单状态区继续付款。", true);
      clearStripeResult = true;
    }
    if (clearStripeResult) {
      params.delete("stripe");
      params.delete("session_id");
      const query = params.toString();
      window.history.replaceState(
        {},
        "",
        `${window.location.pathname}${query ? `?${query}` : ""}${window.location.hash}`
      );
    }
  } catch (err) {
    toast("無法連線後端：" + err.message, true);
  }
  startPolling();
  setVoiceOrderBtn(false);
  if (window.A11y) {
    A11y.speak(
      "歡迎來到 AI Coffee 顧客點餐。可按語音點餐按鈕說話下單，例如兩杯美式，再說確認下單。"
    );
  }
})();
