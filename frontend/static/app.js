/* AI Coffee Manager — frontend */

const API_BASE = (window.API_BASE || "http://127.0.0.1:8000").replace(/\/$/, "");

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => document.querySelectorAll(sel);

const charts = {};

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

function wan(n) {
  return fmt(n / 10000, 1);
}

// ---------- Tabs ----------
$$(".tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    $$(".tab").forEach((b) => {
      b.classList.remove("active");
      b.setAttribute("aria-selected", "false");
    });
    $$(".panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    btn.setAttribute("aria-selected", "true");
    $(`#panel-${btn.dataset.panel}`)?.classList.add("active");
  });
});

// ---------- API helpers ----------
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

// ---------- Dashboard ----------
let performanceSummaryLoaded = false;
let performanceSummaryInFlight = false;

async function loadPerformanceSummary(force = false) {
  if (performanceSummaryInFlight || (performanceSummaryLoaded && !force)) return;
  performanceSummaryInFlight = true;
  const button = $("#btn-performance-summary-refresh");
  const content = $("#performance-summary-content");
  const summaryText = $("#performance-summary-text");
  const source = $("#performance-summary-source");
  const meta = $("#performance-summary-meta");
  if (button) {
    button.disabled = true;
    button.textContent = "生成中…";
  }
  if (content) content.setAttribute("aria-busy", "true");
  if (meta) meta.textContent = "DeepSeek 正在整理今日 POS 數據…";

  try {
    const result = await api("/api/ai/performance-summary", { method: "POST" });
    const metrics = result.metrics || {};
    if (summaryText) summaryText.textContent = result.summary || "目前沒有摘要內容。";
    if (source) source.textContent = result.fallback ? "本地規則摘要" : "DeepSeek AI";
    if (meta) {
      const generatedAt = result._meta?.generated_at || "";
      meta.textContent = `${result.date || todayISO()}${generatedAt ? ` · 更新於 ${generatedAt}` : ""}`;
    }
    if ($("#performance-summary-metrics")) {
      $("#performance-summary-metrics").textContent =
        `今日截至目前：營收 HK$${fmt(metrics.revenue)} · ${fmt(metrics.cups)} 杯 · ` +
        `${fmt(metrics.receipts)} 張收據 · 毛利 HK$${fmt(metrics.gross_profit)}`;
    }
    const renderPoints = (selector, points, emptyText) => {
      const list = $(selector);
      if (!list) return;
      const validPoints = Array.isArray(points) ? points.filter((point) => typeof point === "string") : [];
      list.innerHTML = validPoints.length
        ? validPoints.map((point) => `<div class="insight">${escapeHtml(point)}</div>`).join("")
        : `<div class="insight">${escapeHtml(emptyText)}</div>`;
    };
    renderPoints("#performance-summary-highlights", result.highlights, "暫無額外觀察");
    renderPoints("#performance-summary-actions", result.actions, "暫無建議");
    performanceSummaryLoaded = true;
  } catch (err) {
    if (source) source.textContent = "摘要載入失敗";
    if (meta) meta.textContent = "無法連接摘要服務，請稍後重試。";
    if (summaryText) summaryText.textContent = err.message;
  } finally {
    performanceSummaryInFlight = false;
    if (content) content.setAttribute("aria-busy", "false");
    if (button) {
      button.disabled = false;
      button.textContent = "重新生成";
    }
  }
}

function destroyChart(key) {
  if (charts[key]) {
    charts[key].destroy();
    delete charts[key];
  }
}

function makeLineChart(canvasId, key, labels, datasets, opts = {}) {
  destroyChart(key);
  const ctx = $(canvasId).getContext("2d");
  charts[key] = new Chart(ctx, {
    type: "line",
    data: { labels, datasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: {
          labels: { color: "#8b9cb3", boxWidth: 12 },
        },
      },
      scales: {
        x: {
          ticks: { color: "#8b9cb3", maxRotation: 0, autoSkip: true, maxTicksLimit: 12 },
          grid: { color: "rgba(45,58,79,0.4)" },
        },
        y: {
          ticks: { color: "#8b9cb3" },
          grid: { color: "rgba(45,58,79,0.4)" },
          ...opts.y,
        },
        ...(opts.y1
          ? {
              y1: {
                position: "right",
                ticks: { color: "#d64545" },
                grid: { drawOnChartArea: false },
                ...opts.y1,
              },
            }
          : {}),
      },
    },
  });
}

async function loadSummary() {
  const s = await api("/api/summary");
  $("#s-days").textContent = fmt(s.days);
  $("#s-cups").textContent = fmt(s.total_cups);
  $("#s-revenue").textContent = fmt(s.total_revenue);
  $("#s-avg-cups").textContent = fmt(s.avg_cups, 1);
  $("#s-avg-price").textContent = "$" + fmt(s.avg_price, 1);
  $("#s-avg-rev").textContent = fmt(s.avg_revenue);

  const recent = [...(s.recent || [])].reverse();
  const labels = recent.map((r) => r.record_date.slice(5));
  const rev = recent.map((r) => r.revenue);
  const cups = recent.map((r) => r.cups);

  makeLineChart(
    "#chart-revenue",
    "revenue",
    labels,
    [
      {
        label: "營業額",
        data: rev,
        borderColor: "#c4a574",
        backgroundColor: "rgba(196,165,116,0.15)",
        fill: true,
        tension: 0.3,
        pointRadius: 2,
      },
    ]
  );

  makeLineChart(
    "#chart-cups",
    "cups",
    labels,
    [
      {
        label: "杯數",
        data: cups,
        borderColor: "#4a9eff",
        backgroundColor: "rgba(74,158,255,0.12)",
        fill: true,
        tension: 0.3,
        pointRadius: 2,
      },
    ]
  );

  // 儀表板 Pie Charts（今日 + 累計）
  await loadDashboardPies();
}

async function loadDashboardPies() {
  if (!$("#chart-dash-qty-pie")) return;
  try {
    const [daily, stats] = await Promise.all([
      api(`/api/analytics/daily?date=${encodeURIComponent(todayISO())}`),
      api("/api/products/stats"),
    ]);
    const items = daily.popular_items || [];
    const pays = daily.by_payment || [];
    const summary = daily.summary || {};

    makePieChart(
      "#chart-dash-qty-pie",
      "dashQtyPie",
      items.map((i) => i.name),
      items.map((i) => i.qty),
      "pie"
    );
    makePieChart(
      "#chart-dash-rev-pie",
      "dashRevPie",
      items.map((i) => i.name),
      items.map((i) => i.revenue),
      "pie"
    );
    makePieChart(
      "#chart-dash-pay-pie",
      "dashPayPie",
      pays.map((p) => p.payment_method),
      pays.map((p) => p.amount),
      "pie"
    );

    // 累計產品銷量（只顯示有銷量的）
    const all = (stats.by_product || []).filter((p) => (p.total_qty || 0) > 0);
    makePieChart(
      "#chart-dash-alltime-pie",
      "dashAllPie",
      all.map((p) => p.name),
      all.map((p) => p.total_qty),
      "pie"
    );

    // 成本結構：毛利 vs COGS
    const cogs = Number(summary.cogs) || 0;
    const gp = Number(summary.gross_profit) || 0;
    if (cogs > 0 || gp > 0) {
      makePieChart(
        "#chart-dash-cost-pie",
        "dashCostPie",
        ["毛利", "變動成本 COGS"],
        [Math.max(0, gp), Math.max(0, cogs)],
        "pie"
      );
    } else {
      makePieChart("#chart-dash-cost-pie", "dashCostPie", [], [], "pie");
    }
  } catch (err) {
    console.warn("dashboard pies", err);
  }
}

// ---------- 每日整理 ----------
const CHART_COLORS = [
  "#c4a574",
  "#4a9eff",
  "#3d9a6a",
  "#e8a54b",
  "#d64545",
  "#9b7ed9",
  "#5ec8c8",
  "#e07a9a",
  "#7aa2f7",
  "#b8c0cc",
];

function makeBarChart(canvasId, key, labels, data, label, color = "#c4a574") {
  destroyChart(key);
  const ctx = $(canvasId).getContext("2d");
  charts[key] = new Chart(ctx, {
    type: "bar",
    data: {
      labels,
      datasets: [
        {
          label,
          data,
          backgroundColor: color,
          borderRadius: 6,
          maxBarThickness: 42,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        x: {
          ticks: { color: "#8b9cb3", maxRotation: 40 },
          grid: { color: "rgba(45,58,79,0.3)" },
        },
        y: {
          ticks: { color: "#8b9cb3" },
          grid: { color: "rgba(45,58,79,0.4)" },
          beginAtZero: true,
        },
      },
    },
  });
}

function chartColors(n) {
  return Array.from({ length: n }, (_, i) => CHART_COLORS[i % CHART_COLORS.length]);
}

/**
 * Pie / Doughnut 圖
 * @param {'pie'|'doughnut'} type
 */
function makePieChart(canvasId, key, labels, data, type = "pie") {
  destroyChart(key);
  const canvas = $(canvasId);
  if (!canvas) return;

  // 過濾 0 值，避免空扇形
  const pairs = labels
    .map((lab, i) => ({ lab, val: Number(data[i]) || 0 }))
    .filter((p) => p.val > 0);
  const labs = pairs.map((p) => p.lab);
  const vals = pairs.map((p) => p.val);
  const total = vals.reduce((a, b) => a + b, 0);

  // 清空 empty 提示
  const parent = canvas.parentElement;
  const empty = parent?.querySelector(".chart-empty");
  if (empty) empty.remove();
  canvas.style.display = "";

  if (!vals.length || total <= 0) {
    canvas.style.display = "none";
    if (parent && !parent.querySelector(".chart-empty")) {
      const msg = document.createElement("div");
      msg.className = "chart-empty";
      msg.textContent = "暫無數據可繪製";
      parent.appendChild(msg);
    }
    return;
  }

  const ctx = canvas.getContext("2d");
  charts[key] = new Chart(ctx, {
    type,
    data: {
      labels: labs,
      datasets: [
        {
          data: vals,
          backgroundColor: chartColors(labs.length),
          borderColor: "#1a2332",
          borderWidth: 2,
          hoverOffset: 8,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          position: "bottom",
          labels: {
            color: "#8b9cb3",
            boxWidth: 12,
            padding: 12,
            font: { size: 11 },
            generateLabels(chart) {
              const ds = chart.data.datasets[0];
              const sum = ds.data.reduce((a, b) => a + b, 0) || 1;
              return chart.data.labels.map((label, i) => {
                const v = ds.data[i];
                const pct = ((v / sum) * 100).toFixed(1);
                return {
                  text: `${label}  ${pct}%`,
                  fillStyle: ds.backgroundColor[i],
                  strokeStyle: ds.borderColor,
                  lineWidth: 1,
                  hidden: false,
                  index: i,
                };
              });
            },
          },
        },
        tooltip: {
          callbacks: {
            label(ctx) {
              const v = ctx.raw || 0;
              const sum = ctx.dataset.data.reduce((a, b) => a + b, 0) || 1;
              const pct = ((v / sum) * 100).toFixed(1);
              return ` ${ctx.label}: ${Number(v).toLocaleString("zh-HK")}（${pct}%）`;
            },
          },
        },
      },
    },
  });
}

/** 相容舊呼叫名稱 */
function makeDoughnutChart(canvasId, key, labels, data) {
  makePieChart(canvasId, key, labels, data, "doughnut");
}

function deltaHtml(pct) {
  if (pct == null || Number.isNaN(pct)) return "—";
  const sign = pct > 0 ? "+" : "";
  const color = pct > 0 ? "#3d9a6a" : pct < 0 ? "#d64545" : "#8b9cb3";
  return `<span style="color:${color}">${sign}${fmt(pct, 1)}%</span>`;
}

async function loadDailyReport(dateStr) {
  const d = dateStr || $("#dr-date")?.value || todayISO();
  if ($("#dr-date")) $("#dr-date").value = d;

  const data = await api(`/api/analytics/daily?date=${encodeURIComponent(d)}`);
  const s = data.summary || {};
  const cmp = data.comparison || {};

  $("#dr-receipts").textContent = fmt(s.paid_count);
  $("#dr-cups").textContent = fmt(s.cups);
  $("#dr-revenue").textContent = "$" + fmt(s.revenue);
  $("#dr-gp").textContent = "$" + fmt(s.gross_profit);
  $("#dr-ticket").textContent = s.avg_ticket ? "$" + fmt(s.avg_ticket, 1) : "—";
  $("#dr-vs").innerHTML = deltaHtml(cmp.revenue?.pct);

  const sourceMap = {
    receipts: "來源：收據",
    daily_sales: "來源：日結產品",
    none: "無銷售數據",
  };
  $("#dr-source-badge").textContent = sourceMap[data.source] || data.source;

  // 重點 insights
  const insights = $("#dr-insights");
  insights.innerHTML = (data.insights || [])
    .map((t) => `<div class="insight">${escapeHtml(t)}</div>`)
    .join("");

  // 熱門卡片
  const hot = $("#dr-hot-picks");
  const cards = [];
  if (data.top_by_qty) {
    cards.push(`
      <div class="hot-card">
        <div class="hot-label">🏆 最受歡迎</div>
        <div class="hot-name">${escapeHtml(data.top_by_qty.name)}</div>
        <div class="hot-meta">${fmt(data.top_by_qty.qty)} 杯 · ${fmt(data.top_by_qty.qty_share_pct, 1)}%</div>
      </div>`);
  }
  if (data.top_by_revenue) {
    cards.push(`
      <div class="hot-card">
        <div class="hot-label">💰 營收最高</div>
        <div class="hot-name">${escapeHtml(data.top_by_revenue.name)}</div>
        <div class="hot-meta">$${fmt(data.top_by_revenue.revenue)} · ${fmt(data.top_by_revenue.revenue_share_pct, 1)}%</div>
      </div>`);
  }
  if (data.peak_hour && data.peak_hour.receipt_count > 0) {
    cards.push(`
      <div class="hot-card">
        <div class="hot-label">⏰ 尖峰時段</div>
        <div class="hot-name">${escapeHtml(data.peak_hour.label)}</div>
        <div class="hot-meta">${fmt(data.peak_hour.receipt_count)} 單 · $${fmt(data.peak_hour.revenue)}</div>
      </div>`);
  }
  if (cmp.cups) {
    cards.push(`
      <div class="hot-card">
        <div class="hot-label">📈 杯數 vs 昨日</div>
        <div class="hot-name">${deltaHtml(cmp.cups.pct)}</div>
        <div class="hot-meta">${cmp.cups.abs >= 0 ? "+" : ""}${fmt(cmp.cups.abs, 0)} 杯</div>
      </div>`);
  }
  hot.innerHTML = cards.length
    ? cards.join("")
    : '<p class="muted">此日尚無數據</p>';

  // 圖表：Pie + Bar
  const items = data.popular_items || [];
  const topN = items.slice(0, 8);
  const pays = data.by_payment || [];
  const sSum = data.summary || {};

  // Pie：杯數 / 營收 / 付款
  makePieChart(
    "#chart-dr-qty-pie",
    "drQtyPie",
    topN.map((i) => i.name),
    topN.map((i) => i.qty),
    "pie"
  );
  makePieChart(
    "#chart-dr-revenue-share",
    "drRevShare",
    topN.map((i) => i.name),
    topN.map((i) => i.revenue),
    "pie"
  );
  makePieChart(
    "#chart-dr-payment",
    "drPay",
    pays.map((p) => p.payment_method),
    pays.map((p) => p.amount),
    "pie"
  );

  // Pie：成本 vs 毛利
  const cogs = Number(sSum.cogs) || 0;
  const gp = Number(sSum.gross_profit) || 0;
  makePieChart(
    "#chart-dr-margin-pie",
    "drMarginPie",
    ["毛利", "變動成本 COGS"],
    [Math.max(0, gp), Math.max(0, cogs)],
    "pie"
  );

  // Pie：各品項毛利
  makePieChart(
    "#chart-dr-gp-pie",
    "drGpPie",
    topN.map((i) => i.name),
    topN.map((i) => Math.max(0, i.gross_profit)),
    "pie"
  );

  // Bar：熱門杯數
  if (topN.length) {
    makeBarChart(
      "#chart-dr-popular",
      "drPopular",
      topN.map((i) => i.name),
      topN.map((i) => i.qty),
      "杯數",
      "rgba(196,165,116,0.85)"
    );
  } else {
    destroyChart("drPopular");
  }

  // 時段：只顯示 7–22 點
  const hourly = (data.hourly || []).filter(
    (h) => h.hour >= 7 && h.hour <= 22
  );
  makeBarChart(
    "#chart-dr-hourly",
    "drHourly",
    hourly.map((h) => h.label),
    hourly.map((h) => h.receipt_count),
    "收據數",
    "rgba(74,158,255,0.75)"
  );

  // 近 7 日
  const week = data.week_trend || [];
  destroyChart("drWeek");
  if (week.length) {
    const ctx = $("#chart-dr-week").getContext("2d");
    charts.drWeek = new Chart(ctx, {
      type: "line",
      data: {
        labels: week.map((w) => w.label),
        datasets: [
          {
            label: "營業額",
            data: week.map((w) => w.revenue),
            borderColor: "#c4a574",
            backgroundColor: "rgba(196,165,116,0.12)",
            fill: true,
            tension: 0.3,
            yAxisID: "y",
          },
          {
            label: "杯數",
            data: week.map((w) => w.cups),
            borderColor: "#4a9eff",
            tension: 0.3,
            yAxisID: "y1",
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        plugins: { legend: { labels: { color: "#8b9cb3" } } },
        scales: {
          x: {
            ticks: { color: "#8b9cb3" },
            grid: { color: "rgba(45,58,79,0.3)" },
          },
          y: {
            position: "left",
            ticks: { color: "#c4a574" },
            grid: { color: "rgba(45,58,79,0.4)" },
            title: { display: true, text: "營業額", color: "#c4a574" },
          },
          y1: {
            position: "right",
            ticks: { color: "#4a9eff" },
            grid: { drawOnChartArea: false },
            title: { display: true, text: "杯數", color: "#4a9eff" },
          },
        },
      },
    });
  }

  // 排行表
  const tbody = $("#dr-rank-tbody");
  tbody.innerHTML = "";
  if (!items.length) {
    tbody.innerHTML =
      '<tr><td colspan="8" class="muted">此日尚無品項銷售</td></tr>';
  } else {
    for (const it of items) {
      const tr = document.createElement("tr");
      const medal =
        it.rank === 1 ? "🥇" : it.rank === 2 ? "🥈" : it.rank === 3 ? "🥉" : it.rank;
      tr.innerHTML = `
        <td>${medal}</td>
        <td><strong>${escapeHtml(it.name)}</strong></td>
        <td>${fmt(it.qty)}</td>
        <td>
          <div class="share-bar-wrap">
            <div class="share-bar" style="width:${Math.min(100, it.qty_share_pct)}%"></div>
            <span>${fmt(it.qty_share_pct, 1)}%</span>
          </div>
        </td>
        <td>$${fmt(it.revenue)}</td>
        <td>${fmt(it.revenue_share_pct, 1)}%</td>
        <td style="color:#3d9a6a">$${fmt(it.gross_profit)}</td>
        <td>${fmt(it.order_count)}</td>
      `;
      tbody.appendChild(tr);
    }
  }
}

function clearCanvasMessage(canvasSel) {
  const canvas = $(canvasSel);
  if (!canvas) return;
  const parent = canvas.parentElement;
  // Chart.js 清空：重畫空圖較簡，略過
}

$("#btn-dr-load")?.addEventListener("click", async () => {
  try {
    await loadDailyReport($("#dr-date").value);
    toast("每日報表已更新");
  } catch (err) {
    toast(err.message, true);
  }
});

$("#btn-dr-today")?.addEventListener("click", async () => {
  $("#dr-date").value = todayISO();
  try {
    await loadDailyReport(todayISO());
    toast("已載入今天");
  } catch (err) {
    toast(err.message, true);
  }
});

// ---------- Products ----------
let productsCache = [];

function productMargin(price, cost) {
  if (!price) return 0;
  return ((price - cost) / price) * 100;
}

function resetProductForm() {
  $("#product-id").value = "";
  $("#product-name").value = "";
  $("#product-price").value = "";
  $("#product-cost").value = "";
  $("#product-category").value = "咖啡";
  $("#product-sort").value = "0";
  $("#product-active").value = "1";
  $("#product-form-title").textContent = "新增產品";
  $("#btn-product-save").textContent = "新增產品";
}

async function loadProducts() {
  const [listRes, statsRes] = await Promise.all([
    api("/api/products"),
    api("/api/products/stats"),
  ]);
  productsCache = listRes.products || [];

  $("#ps-count").textContent = fmt(statsRes.count);
  $("#ps-active").textContent = fmt(statsRes.active_count);
  $("#ps-avg-price").textContent = "$" + fmt(statsRes.avg_price, 1);
  $("#ps-avg-cost").textContent = "$" + fmt(statsRes.avg_cost, 1);
  $("#ps-margin").textContent = fmt(statsRes.catalog_margin_pct, 1) + "%";

  const tbody = $("#products-tbody");
  tbody.innerHTML = "";
  for (const p of productsCache) {
    const margin = productMargin(p.price, p.cost);
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><strong>${escapeHtml(p.name)}</strong></td>
      <td>${escapeHtml(p.category || "—")}</td>
      <td>$${fmt(p.price, 1)}</td>
      <td>$${fmt(p.cost, 1)}</td>
      <td style="color:${margin >= 50 ? "#3d9a6a" : "#e8a54b"}">${fmt(margin, 0)}%</td>
      <td>${p.is_active ? '<span class="tag tag-on">上架</span>' : '<span class="tag tag-off">下架</span>'}</td>
      <td class="row-actions">
        <button type="button" class="btn btn-secondary btn-sm" data-edit="${p.id}">編輯</button>
        <button type="button" class="btn btn-danger" data-del="${p.id}">刪</button>
      </td>
    `;
    tbody.appendChild(tr);
  }

  tbody.querySelectorAll("[data-edit]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const p = productsCache.find((x) => String(x.id) === btn.dataset.edit);
      if (!p) return;
      $("#product-id").value = p.id;
      $("#product-name").value = p.name;
      $("#product-price").value = p.price;
      $("#product-cost").value = p.cost;
      $("#product-category").value = p.category || "咖啡";
      $("#product-sort").value = p.sort_order || 0;
      $("#product-active").value = p.is_active ? "1" : "0";
      $("#product-form-title").textContent = "編輯產品";
      $("#btn-product-save").textContent = "更新產品";
      document.querySelector('.tab[data-panel="products"]')?.click();
    });
  });

  tbody.querySelectorAll("[data-del]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm("確定刪除此產品？相關日銷明細也會一併刪除。")) return;
      try {
        await api(`/api/products/${btn.dataset.del}`, { method: "DELETE" });
        toast("已刪除產品");
        await loadProducts();
        renderByProductRows();
      } catch (err) {
        toast(err.message, true);
      }
    });
  });

  // 銷售累計表
  const stbody = $("#product-sales-tbody");
  stbody.innerHTML = "";
  for (const s of statsRes.by_product || []) {
    const gp = (s.total_revenue || 0) - (s.total_cogs || 0);
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${escapeHtml(s.name)}</td>
      <td>$${fmt(s.price, 1)}</td>
      <td>${fmt(s.total_qty)}</td>
      <td>${fmt(s.total_revenue)}</td>
      <td>${fmt(s.total_cogs)}</td>
      <td style="color:${gp >= 0 ? "#3d9a6a" : "#d64545"}">${fmt(gp)}</td>
    `;
    stbody.appendChild(tr);
  }

  renderByProductRows();
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

$("#form-product").addEventListener("submit", async (e) => {
  e.preventDefault();
  const id = $("#product-id").value;
  const body = {
    name: $("#product-name").value.trim(),
    price: Number($("#product-price").value),
    cost:
      $("#product-cost").value === ""
        ? null
        : Number($("#product-cost").value),
    category: $("#product-category").value.trim() || "咖啡",
    sort_order: Number($("#product-sort").value) || 0,
    is_active: $("#product-active").value === "1",
  };
  try {
    if (id) {
      await api(`/api/products/${id}`, { method: "PUT", body: JSON.stringify(body) });
      toast("已更新產品");
    } else {
      await api("/api/products", { method: "POST", body: JSON.stringify(body) });
      toast("已新增產品");
    }
    resetProductForm();
    await loadProducts();
  } catch (err) {
    toast(err.message, true);
  }
});

$("#btn-product-reset").addEventListener("click", resetProductForm);

// ---------- 依產品輸入每日 ----------
function renderByProductRows(qtyMap = {}) {
  const tbody = $("#bp-products-tbody");
  if (!tbody) return;
  const active = productsCache.filter((p) => p.is_active);
  tbody.innerHTML = "";
  if (!active.length) {
    tbody.innerHTML =
      '<tr><td colspan="6" style="color:#8b9cb3">尚無上架產品，請先到「產品管理」新增。</td></tr>';
    updateByProductTotals();
    return;
  }
  for (const p of active) {
    const qty = qtyMap[p.id] != null ? qtyMap[p.id] : 0;
    const tr = document.createElement("tr");
    tr.dataset.productId = p.id;
    tr.dataset.price = p.price;
    tr.dataset.cost = p.cost;
    tr.innerHTML = `
      <td><strong>${escapeHtml(p.name)}</strong><div class="sub">${escapeHtml(p.category || "")}</div></td>
      <td>$${fmt(p.price, 1)}</td>
      <td>$${fmt(p.cost, 1)}</td>
      <td><input type="number" class="bp-qty" min="0" step="1" value="${qty}" data-id="${p.id}" /></td>
      <td class="bp-line-rev">0</td>
      <td class="bp-line-cogs">0</td>
    `;
    tbody.appendChild(tr);
  }
  tbody.querySelectorAll(".bp-qty").forEach((input) => {
    input.addEventListener("input", updateByProductTotals);
  });
  updateByProductTotals();
}

function updateByProductTotals() {
  let cups = 0;
  let rev = 0;
  let cogs = 0;
  $$("#bp-products-tbody tr[data-product-id]").forEach((tr) => {
    const qty = Number(tr.querySelector(".bp-qty")?.value) || 0;
    const price = Number(tr.dataset.price) || 0;
    const cost = Number(tr.dataset.cost) || 0;
    const lineRev = qty * price;
    const lineCogs = qty * cost;
    cups += qty;
    rev += lineRev;
    cogs += lineCogs;
    const revCell = tr.querySelector(".bp-line-rev");
    const cogsCell = tr.querySelector(".bp-line-cogs");
    if (revCell) revCell.textContent = fmt(lineRev);
    if (cogsCell) cogsCell.textContent = fmt(lineCogs);
  });
  const gp = rev - cogs;
  const avg = cups > 0 ? rev / cups : 0;
  $("#bp-total-cups").textContent = fmt(cups);
  $("#bp-total-rev").textContent = fmt(rev);
  $("#bp-total-cogs").textContent = fmt(cogs);
  $("#bp-total-gp").textContent = fmt(gp);
  $("#bp-avg-price").textContent = "$" + fmt(avg, 1);
}

function collectByProductItems() {
  const items = [];
  $$("#bp-products-tbody tr[data-product-id]").forEach((tr) => {
    const product_id = Number(tr.dataset.productId);
    const quantity = Number(tr.querySelector(".bp-qty")?.value) || 0;
    items.push({ product_id, quantity });
  });
  return items;
}

$("#btn-bp-save")?.addEventListener("click", async () => {
  const record_date = $("#bp-date").value;
  if (!record_date) {
    toast("請選擇日期", true);
    return;
  }
  const items = collectByProductItems();
  if (!items.some((i) => i.quantity > 0)) {
    if (!confirm("全部產品杯數為 0，仍要儲存（當日營收為 0）？")) return;
  }
  try {
    const res = await api("/api/records/by-products", {
      method: "POST",
      body: JSON.stringify({
        record_date,
        items,
        fixed_cost: Number($("#bp-fixed").value) || 0,
        notes: $("#bp-notes").value || "",
      }),
    });
    const t = res.totals || {};
    toast(
      `已儲存：${t.cups || 0} 杯 · 營收 $${fmt(t.revenue)} · 毛利 $${fmt(t.gross_profit)}`
    );
    await refreshData();
  } catch (err) {
    toast(err.message, true);
  }
});

$("#btn-bp-load")?.addEventListener("click", async () => {
  const record_date = $("#bp-date").value;
  if (!record_date) {
    toast("請先選日期", true);
    return;
  }
  try {
    const res = await api(`/api/sales/${record_date}`);
    const qtyMap = {};
    for (const s of res.sales || []) {
      qtyMap[s.product_id] = s.quantity;
    }
    renderByProductRows(qtyMap);
    toast(res.sales?.length ? "已載入當日產品明細" : "當日尚無產品明細");
  } catch (err) {
    toast(err.message, true);
  }
});

$("#btn-bp-clear")?.addEventListener("click", () => {
  $$("#bp-products-tbody .bp-qty").forEach((el) => {
    el.value = 0;
  });
  updateByProductTotals();
});

// ---------- Records ----------
async function loadRecords() {
  const data = await api("/api/records?limit=60");
  const tbody = $("#records-tbody");
  tbody.innerHTML = "";
  for (const r of data.records) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${r.record_date}</td>
      <td>${fmt(r.cups)}</td>
      <td>${fmt(r.avg_price, 1)}</td>
      <td>${fmt(r.revenue)}</td>
      <td>${fmt(r.cogs)}</td>
      <td><button class="btn btn-danger" data-id="${r.id}">刪</button></td>
    `;
    tbody.appendChild(tr);
  }
  tbody.querySelectorAll(".btn-danger").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm("確定刪除這筆資料？")) return;
      await api(`/api/records/${btn.dataset.id}`, { method: "DELETE" });
      toast("已刪除");
      await refreshData();
    });
  });
}

$("#form-record").addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = {
    record_date: $("#record_date").value,
    cups: Number($("#cups").value),
    avg_price: Number($("#avg_price").value) || 0,
    revenue: $("#revenue").value === "" ? null : Number($("#revenue").value),
    cogs: Number($("#cogs").value) || 0,
    fixed_cost: Number($("#fixed_cost").value) || 0,
    notes: $("#notes").value || "",
  };
  try {
    await api("/api/records", { method: "POST", body: JSON.stringify(body) });
    toast("已儲存每日數據");
    await refreshData();
  } catch (err) {
    toast(err.message, true);
  }
});

$("#btn-fill-cogs").addEventListener("click", () => {
  const cups = Number($("#cups").value) || 0;
  const active = productsCache.filter((p) => p.is_active);
  // Budget plan：食物飲品成本約 30%；有產品目錄時用目錄平均成本
  let avgCost;
  if (active.length > 0) {
    avgCost = active.reduce((s, p) => s + Number(p.cost), 0) / active.length;
  } else {
    const price = Number($("#avg_price").value) || 35;
    avgCost = price * 0.3;
  }
  $("#cogs").value = (cups * avgCost).toFixed(0);
});

$("#btn-fill-from-catalog")?.addEventListener("click", () => {
  const active = productsCache.filter((p) => p.is_active);
  if (!active.length) {
    toast("尚無上架產品", true);
    return;
  }
  const avgPrice =
    active.reduce((s, p) => s + Number(p.price), 0) / active.length;
  $("#avg_price").value = avgPrice.toFixed(1);
  const cups = Number($("#cups").value) || 0;
  if (cups > 0) {
    $("#revenue").value = (cups * avgPrice).toFixed(0);
  }
  toast(`已填入目錄均價 $${avgPrice.toFixed(1)}`);
});

// default date = today
$("#record_date").valueAsDate = new Date();
if ($("#bp-date")) $("#bp-date").valueAsDate = new Date();

// ---------- History forecast ----------
$("#btn-history-forecast").addEventListener("click", async () => {
  const btn = $("#btn-history-forecast");
  btn.disabled = true;
  btn.innerHTML = '<span class="loading"></span>計算中…';
  try {
    const body = {
      months_ahead: Number($("#hf-months").value),
      avg_price_fallback: Number($("#hf-price").value),
      cogs_per_cup: Number($("#hf-cogs").value),
      monthly_fixed: Number($("#hf-fixed").value),
      days_per_month: Number($("#hf-days").value),
    };
    const res = await api("/api/forecast/from-history", {
      method: "POST",
      body: JSON.stringify(body),
    });

    const labels = res.forecasts.map((f) => `M+${f.month_offset}`);
    const rev = res.forecasts.map((f) => f.predicted_revenue);
    const profit = res.forecasts.map((f) => f.predicted_profit);

    makeLineChart(
      "#chart-hf",
      "hf",
      labels,
      [
        {
          label: "預測營收",
          data: rev,
          borderColor: "#4a9eff",
          tension: 0.25,
          pointRadius: 4,
        },
        {
          label: "預測淨利",
          data: profit,
          borderColor: "#3d9a6a",
          tension: 0.25,
          pointRadius: 4,
        },
      ]
    );

    const totalRev = rev.reduce((a, b) => a + b, 0);
    const totalProfit = profit.reduce((a, b) => a + b, 0);
    $("#hf-insights").innerHTML = `
      <div class="insight">基準日均杯數：<span class="num">${res.base_daily_cups}</span></div>
      <div class="insight">每日趨勢斜率：<span class="num">${res.daily_trend}</span> 杯/日</div>
      <div class="insight">使用平均單價：<strong>$${res.avg_price_used}</strong></div>
      <div class="insight">未來 ${res.months_ahead} 月總營收：<span class="num">${fmt(totalRev)}</span> HKD</div>
      <div class="insight">未來 ${res.months_ahead} 月總淨利：<span class="num">${fmt(totalProfit)}</span> HKD</div>
    `;

    const tbody = $("#hf-tbody");
    tbody.innerHTML = "";
    for (const f of res.forecasts) {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td>+${f.month_offset}</td>
        <td>${f.predicted_daily_cups}</td>
        <td>${fmt(f.predicted_revenue)}</td>
        <td style="color:${f.predicted_profit >= 0 ? "#3d9a6a" : "#d64545"}">${fmt(f.predicted_profit)}</td>
      `;
      tbody.appendChild(tr);
    }
    toast("歷史預測完成");
  } catch (err) {
    toast(err.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = "執行預測";
  }
});

// ---------- Base 36-month model ----------
function collectParams() {
  return {
    initial_investment: Number($("#p-invest").value),
    cogs_per_cup: Number($("#p-cogs").value),
    staff_salary: Number($("#p-staff").value),
    days_per_month: Number($("#p-days").value),
    fixed_y1: Number($("#p-fixed1").value),
    fixed_y2: Number($("#p-fixed2").value),
    fixed_y3: Number($("#p-fixed3").value),
    price_y1_early: Number($("#p-price1e").value),
    price_y1_late: Number($("#p-price1l").value),
    price_y2: Number($("#p-price2").value),
    price_y3: Number($("#p-price3").value),
    daily_cups_y1: [Number($("#p-c1min").value), Number($("#p-c1max").value)],
    daily_cups_y2: [Number($("#p-c2min").value), Number($("#p-c2max").value)],
    daily_cups_y3: [Number($("#p-c3min").value), Number($("#p-c3max").value)],
  };
}

$("#btn-base-forecast").addEventListener("click", async () => {
  const btn = $("#btn-base-forecast");
  btn.disabled = true;
  btn.innerHTML = '<span class="loading"></span>計算中…';
  try {
    const res = await api("/api/forecast/base", {
      method: "POST",
      body: JSON.stringify(collectParams()),
    });

    $("#base-stats").style.display = "grid";
    $("#b-be").textContent = res.break_even_month ? `第 ${res.break_even_month} 月` : "尚未回本";
    $("#b-y1").textContent = wan(res.year1_profit);
    $("#b-y2").textContent = wan(res.year2_profit);
    $("#b-y3").textContent = wan(res.year3_profit);
    $("#b-final").textContent = wan(res.final_cumulative);

    destroyChart("base");
    const ctx = $("#chart-base").getContext("2d");
    charts.base = new Chart(ctx, {
      type: "line",
      data: {
        labels: res.months.map((m) => `M${m}`),
        datasets: [
          {
            label: "每月營業額 (萬)",
            data: res.revenue.map((v) => v / 10000),
            borderColor: "#4a9eff",
            backgroundColor: "rgba(74,158,255,0.1)",
            yAxisID: "y",
            tension: 0.2,
            pointRadius: 2,
          },
          {
            label: "累計淨利 (萬)",
            data: res.cumulative_profit.map((v) => v / 10000),
            borderColor: "#d64545",
            borderWidth: 2.5,
            yAxisID: "y1",
            tension: 0.2,
            pointRadius: 0,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        plugins: {
          legend: { labels: { color: "#8b9cb3" } },
          annotation: undefined,
        },
        scales: {
          x: {
            ticks: { color: "#8b9cb3", maxTicksLimit: 18 },
            grid: { color: "rgba(45,58,79,0.4)" },
          },
          y: {
            type: "linear",
            position: "left",
            title: { display: true, text: "營業額 (萬)", color: "#4a9eff" },
            ticks: { color: "#4a9eff" },
            grid: { color: "rgba(45,58,79,0.4)" },
          },
          y1: {
            type: "linear",
            position: "right",
            title: { display: true, text: "累計淨利 (萬)", color: "#d64545" },
            ticks: { color: "#d64545" },
            grid: { drawOnChartArea: false },
          },
        },
      },
    });
    toast("36 月預估完成");
  } catch (err) {
    toast(err.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = "計算 36 月預估";
  }
});

// ---------- Monte Carlo ----------
$("#btn-mc").addEventListener("click", async () => {
  const btn = $("#btn-mc");
  btn.disabled = true;
  btn.innerHTML = '<span class="loading"></span>模擬中…';
  try {
    const params = {
      ...collectParams(),
      n_simulations: Number($("#mc-n").value),
      price_volatility: Number($("#mc-vol").value),
      discount_rate_annual: Number($("#mc-discount").value),
    };
    const res = await api("/api/forecast/monte-carlo", {
      method: "POST",
      body: JSON.stringify(params),
    });

    $("#mc-stats").style.display = "grid";
    $("#mc-mean").textContent = wan(res.final_profit_mean);
    $("#mc-med").textContent = wan(res.final_profit_median);
    $("#mc-be").textContent = res.break_even_mean != null ? fmt(res.break_even_mean, 1) : "—";
    $("#mc-roi").textContent = fmt(res.roi_mean, 1) + "%";
    $("#mc-pbe").textContent = fmt(res.prob_break_even_3y, 1) + "%";
    $("#mc-pprof").textContent = fmt(res.prob_profit_3y, 1) + "%";

    // histogram
    const edges = res.histogram_edges;
    const bins = res.histogram_bins;
    const labels = bins.map((_, i) => {
      const mid = ((edges[i] + edges[i + 1]) / 2).toFixed(0);
      return mid;
    });

    destroyChart("mc");
    const ctx = $("#chart-mc").getContext("2d");
    charts.mc = new Chart(ctx, {
      type: "bar",
      data: {
        labels,
        datasets: [
          {
            label: "次數",
            data: bins,
            backgroundColor: "rgba(196,165,116,0.65)",
            borderColor: "#c4a574",
            borderWidth: 1,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: {
          x: {
            title: { display: true, text: "3 年累計淨利 (萬)", color: "#8b9cb3" },
            ticks: { color: "#8b9cb3", maxTicksLimit: 12 },
            grid: { color: "rgba(45,58,79,0.3)" },
          },
          y: {
            ticks: { color: "#8b9cb3" },
            grid: { color: "rgba(45,58,79,0.4)" },
          },
        },
      },
    });

    $("#mc-insights").innerHTML = `
      <div class="insight">初始投資：<strong>HKD ${fmt(res.initial_investment)}</strong></div>
      <div class="insight">模擬次數：<span class="num">${fmt(res.n_simulations)}</span></div>
      <div class="insight">P10 淨利：<span class="num">${wan(res.final_profit_p10)}</span> 萬（悲觀）</div>
      <div class="insight">P90 淨利：<span class="num">${wan(res.final_profit_p90)}</span> 萬（樂觀）</div>
      <div class="insight">NPV 平均：<span class="num">HKD ${fmt(res.npv_mean)}</span></div>
      <div class="insight">IRR 平均：<span class="num">${fmt(res.irr_mean, 1)}%</span></div>
      <div class="insight">3 年內回本機率：<strong>${fmt(res.prob_break_even_3y, 1)}%</strong></div>
      <div class="insight">3 年獲利機率：<strong>${fmt(res.prob_profit_3y, 1)}%</strong></div>
    `;
    toast(`完成 ${res.n_simulations} 次模擬`);
  } catch (err) {
    toast(err.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = "執行模擬";
  }
});

// ---------- Receipts / POS ----------
const receiptCart = new Map(); // product_id -> { product, qty }
let selectedReceiptId = null;

function todayISO() {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function renderPosProductGrid() {
  const grid = $("#rc-product-grid");
  if (!grid) return;
  const active = productsCache.filter((p) => p.is_active);
  if (!active.length) {
    grid.innerHTML =
      '<p class="muted">尚無上架產品，請先到「產品管理」新增。</p>';
    return;
  }
  grid.innerHTML = "";
  for (const p of active) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "pos-product";
    btn.innerHTML = `
      <span class="pos-name">${escapeHtml(p.name)}</span>
      <span class="pos-price">$${fmt(p.price, 1)}</span>
      <span class="pos-cat">${escapeHtml(p.category || "")}</span>
    `;
    btn.addEventListener("click", () => addToCart(p));
    grid.appendChild(btn);
  }
}

function addToCart(product) {
  const existing = receiptCart.get(product.id);
  if (existing) {
    existing.qty += 1;
  } else {
    receiptCart.set(product.id, { product, qty: 1 });
  }
  renderCart();
}

function setCartQty(productId, qty) {
  const id = Number(productId);
  if (qty <= 0) {
    receiptCart.delete(id);
  } else {
    const item = receiptCart.get(id);
    if (item) item.qty = qty;
  }
  renderCart();
}

function cartTotals() {
  let subtotal = 0;
  let cups = 0;
  let cogs = 0;
  for (const { product, qty } of receiptCart.values()) {
    subtotal += product.price * qty;
    cups += qty;
    cogs += product.cost * qty;
  }
  const discount = Math.max(0, Number($("#rc-discount")?.value) || 0);
  const total = Math.max(0, subtotal - discount);
  return { subtotal, discount, total, cups, cogs };
}

function renderCart() {
  const tbody = $("#rc-cart-tbody");
  if (!tbody) return;
  if (receiptCart.size === 0) {
    tbody.innerHTML = '<tr><td colspan="5" class="muted">尚未選取產品</td></tr>';
  } else {
    tbody.innerHTML = "";
    for (const { product, qty } of receiptCart.values()) {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td><strong>${escapeHtml(product.name)}</strong></td>
        <td>$${fmt(product.price, 1)}</td>
        <td>
          <div class="qty-controls">
            <button type="button" class="qty-btn" data-dec="${product.id}">−</button>
            <input type="number" class="qty-input" min="1" step="1" value="${qty}" data-id="${product.id}" />
            <button type="button" class="qty-btn" data-inc="${product.id}">+</button>
          </div>
        </td>
        <td>$${fmt(product.price * qty, 1)}</td>
        <td><button type="button" class="btn btn-danger" data-rm="${product.id}">刪</button></td>
      `;
      tbody.appendChild(tr);
    }
    tbody.querySelectorAll("[data-dec]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const item = receiptCart.get(Number(btn.dataset.dec));
        if (item) setCartQty(btn.dataset.dec, item.qty - 1);
      });
    });
    tbody.querySelectorAll("[data-inc]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const item = receiptCart.get(Number(btn.dataset.inc));
        if (item) setCartQty(btn.dataset.inc, item.qty + 1);
      });
    });
    tbody.querySelectorAll(".qty-input").forEach((input) => {
      input.addEventListener("change", () => {
        setCartQty(input.dataset.id, Number(input.value) || 0);
      });
    });
    tbody.querySelectorAll("[data-rm]").forEach((btn) => {
      btn.addEventListener("click", () => setCartQty(btn.dataset.rm, 0));
    });
  }

  const t = cartTotals();
  $("#rc-subtotal").textContent = "$" + fmt(t.subtotal, 1);
  $("#rc-discount-show").textContent = "-$" + fmt(t.discount, 1);
  $("#rc-total").textContent = "$" + fmt(t.total, 1);
  $("#rc-meta").textContent = `${fmt(t.cups)} 杯 · COGS $${fmt(t.cogs, 1)}`;
}

function renderReceiptPaper(r) {
  const el = $("#receipt-preview");
  if (!el || !r) {
    if (el) {
      el.innerHTML =
        '<p class="muted" style="text-align:center;padding:2rem 0">開立或點選左側收據以預覽</p>';
    }
    return;
  }
  const voided = r.status === "void";
  const itemsHtml = (r.items || [])
    .map(
      (it) => `
      <div class="rp-line">
        <div class="rp-item">
          <span>${escapeHtml(it.product_name)} × ${it.quantity}</span>
          <span>$${fmt(it.line_total, 1)}</span>
        </div>
        <div class="rp-unit">@ $${fmt(it.unit_price, 1)}</div>
      </div>`
    )
    .join("");

  el.innerHTML = `
    <div class="rp-inner ${voided ? "is-void" : ""}">
      ${voided ? '<div class="rp-void-stamp">作廢 VOID</div>' : ""}
      <div class="rp-brand">☕ AI Coffee</div>
      <div class="rp-sub">店長營運中心 · 收據</div>
      <div class="rp-meta">
        <div><span>編號</span><strong>${escapeHtml(r.receipt_no)}</strong></div>
        <div><span>日期</span>${escapeHtml(r.receipt_date)}</div>
        <div><span>時間</span>${escapeHtml((r.created_at || "").replace("T", " "))}</div>
        <div><span>付款</span>${escapeHtml(r.payment_method)}</div>
        ${r.customer_name ? `<div><span>顧客</span>${escapeHtml(r.customer_name)}</div>` : ""}
      </div>
      <div class="rp-divider"></div>
      ${itemsHtml}
      <div class="rp-divider"></div>
      <div class="rp-sum"><span>小計</span><span>$${fmt(r.subtotal, 1)}</span></div>
      <div class="rp-sum"><span>折扣</span><span>-$${fmt(r.discount, 1)}</span></div>
      <div class="rp-sum total"><span>合計</span><span>$${fmt(r.total, 1)}</span></div>
      <div class="rp-sum muted-row"><span>杯數</span><span>${fmt(r.cups)}</span></div>
      ${r.notes ? `<div class="rp-notes">備註：${escapeHtml(r.notes)}</div>` : ""}
      <div class="rp-thanks">Thank you · 多謝惠顧</div>
    </div>
  `;
  selectedReceiptId = r.id;
  $("#btn-rc-print").disabled = false;
  $("#btn-rc-void").disabled = voided;
}

async function loadReceiptSummary(dateStr) {
  const d = dateStr || $("#rc-date")?.value || todayISO();
  const s = await api(`/api/receipts/summary?receipt_date=${encodeURIComponent(d)}`);
  $("#rs-count").textContent = fmt(s.paid_count);
  $("#rs-cups").textContent = fmt(s.cups);
  $("#rs-revenue").textContent = "$" + fmt(s.revenue);
  $("#rs-gp").textContent = "$" + fmt(s.gross_profit);
  $("#rs-void").textContent = fmt(s.void_count);
}

async function loadReceiptList() {
  const date = $("#rc-filter-date")?.value || "";
  const status = $("#rc-filter-status")?.value || "";
  let path = "/api/receipts?limit=50";
  if (date) {
    path += `&start=${encodeURIComponent(date)}&end=${encodeURIComponent(date)}`;
  }
  if (status) path += `&status=${encodeURIComponent(status)}`;
  const data = await api(path);
  const tbody = $("#rc-list-tbody");
  if (!tbody) return;
  tbody.innerHTML = "";
  if (!(data.receipts || []).length) {
    tbody.innerHTML = '<tr><td colspan="7" class="muted">尚無收據</td></tr>';
    return;
  }
  for (const r of data.receipts) {
    const tr = document.createElement("tr");
    tr.className = r.status === "void" ? "row-void" : "";
    tr.innerHTML = `
      <td><strong>${escapeHtml(r.receipt_no)}</strong></td>
      <td>${escapeHtml((r.created_at || "").replace("T", " ").slice(5, 16))}</td>
      <td>${escapeHtml(r.payment_method)}</td>
      <td>${fmt(r.cups)}</td>
      <td>$${fmt(r.total, 1)}</td>
      <td>${
        r.status === "paid"
          ? '<span class="tag tag-on">已付款</span>'
          : '<span class="tag tag-off">作廢</span>'
      }</td>
      <td><button type="button" class="btn btn-secondary btn-sm" data-view="${r.id}">查看</button></td>
    `;
    tbody.appendChild(tr);
  }
  tbody.querySelectorAll("[data-view]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const r = await api(`/api/receipts/${btn.dataset.view}`);
        renderReceiptPaper(r);
      } catch (err) {
        toast(err.message, true);
      }
    });
  });
}

$("#btn-rc-issue")?.addEventListener("click", async () => {
  if (receiptCart.size === 0) {
    toast("請先加入產品", true);
    return;
  }
  const items = [...receiptCart.values()].map(({ product, qty }) => ({
    product_id: product.id,
    quantity: qty,
  }));
  const body = {
    items,
    receipt_date: $("#rc-date").value || todayISO(),
    payment_method: $("#rc-pay").value,
    discount: Number($("#rc-discount").value) || 0,
    customer_name: $("#rc-customer").value || "",
    notes: $("#rc-notes").value || "",
  };
  const btn = $("#btn-rc-issue");
  btn.disabled = true;
  try {
    const res = await api("/api/receipts", {
      method: "POST",
      body: JSON.stringify(body),
    });
    const r = res.receipt;
    toast(`已開立 ${r.receipt_no} · $${fmt(r.total, 1)}`);
    receiptCart.clear();
    $("#rc-discount").value = "0";
    $("#rc-notes").value = "";
    $("#rc-customer").value = "";
    renderCart();
    renderReceiptPaper(r);
    await Promise.all([loadReceiptList(), loadReceiptSummary(), refreshData()]);
  } catch (err) {
    toast(err.message, true);
  } finally {
    btn.disabled = false;
  }
});

$("#btn-rc-clear")?.addEventListener("click", () => {
  receiptCart.clear();
  renderCart();
});

$("#rc-discount")?.addEventListener("input", renderCart);

$("#btn-rc-refresh")?.addEventListener("click", async () => {
  try {
    await Promise.all([
      loadReceiptList(),
      loadReceiptSummary($("#rc-filter-date").value || $("#rc-date").value),
    ]);
    toast("收據列表已更新");
  } catch (err) {
    toast(err.message, true);
  }
});

$("#btn-rc-print")?.addEventListener("click", () => {
  if (!selectedReceiptId) return;
  document.body.classList.add("printing-receipt");
  window.print();
  setTimeout(() => document.body.classList.remove("printing-receipt"), 300);
});

$("#btn-rc-void")?.addEventListener("click", async () => {
  if (!selectedReceiptId) return;
  if (!confirm("確定作廢此收據？作廢後會重算當日營業匯總。")) return;
  try {
    const res = await api(`/api/receipts/${selectedReceiptId}/void`, {
      method: "POST",
    });
    toast("收據已作廢");
    renderReceiptPaper(res.receipt);
    await Promise.all([loadReceiptList(), loadReceiptSummary(), refreshData()]);
  } catch (err) {
    toast(err.message, true);
  }
});

// ---------- AI Agent ----------
function agentPayload() {
  return {
    weather: $("#ai-weather")?.value || null,
    horizon_days: Number($("#ai-horizon")?.value) || 7,
    extra_notes: $("#ai-notes")?.value || "",
    festival: $("#ai-festival")?.value || null,
  };
}

async function loadAiStatus() {
  const el = $("#ai-status-badge");
  if (!el) return;
  try {
    const s = await api("/api/ai/status");
    if (s.configured) {
      el.textContent = `DeepSeek · ${s.model}`;
      el.className = "ai-status ok";
    } else {
      el.textContent = "離線規則模式（請設 API Key）";
      el.className = "ai-status warn";
    }
  } catch {
    el.textContent = "API 無法連線";
    el.className = "ai-status warn";
  }
}

async function loadInventoryPanel() {
  if (!$("#ai-inv-tbody")) return;
  const [inv, po, events, reviews, members, coupons, promos] = await Promise.all([
    api("/api/inventory"),
    api("/api/purchase-suggestions?status=pending"),
    api("/api/events"),
    api("/api/reviews"),
    api("/api/members"),
    api("/api/coupons"),
    api("/api/promo-copies"),
  ]);
  const items = inv.items || [];
  const near = inv.near_expiry || [];
  const rstats = reviews.stats || {};

  $("#ai-inv-count").textContent = fmt(items.length);
  $("#ai-near-count").textContent = fmt(near.length);
  if ($("#ai-rev-pending")) $("#ai-rev-pending").textContent = fmt(rstats.pending || 0);
  if ($("#ai-mem-count"))
    $("#ai-mem-count").textContent = fmt((members.members || []).length);
  if ($("#ai-coupon-count")) {
    const drafts = (coupons.coupons || []).filter((c) => c.status === "draft").length;
    $("#ai-coupon-count").textContent = fmt(drafts);
  }
  if ($("#ai-avg-rating"))
    $("#ai-avg-rating").textContent = rstats.avg_rating
      ? fmt(rstats.avg_rating, 1)
      : "—";

  const tbody = $("#ai-inv-tbody");
  tbody.innerHTML = "";
  for (const i of items) {
    const lowStock = Number(i.on_hand) <= Number(i.reorder_point);
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><strong>${escapeHtml(i.name)}</strong><div class="sub">${escapeHtml(i.category || "")}</div></td>
      <td style="color:${lowStock ? "#d64545" : "inherit"}">${fmt(i.on_hand, 1)} ${escapeHtml(i.unit)}</td>
      <td>${fmt(i.reorder_point, 1)}</td>
      <td>${i.nearest_expiry || "—"}</td>
      <td>${escapeHtml(i.storage || "")}</td>
    `;
    tbody.appendChild(tr);
  }

  const nbody = $("#ai-near-tbody");
  nbody.innerHTML = "";
  if (!near.length) {
    nbody.innerHTML = '<tr><td colspan="4" class="muted">5 日內無即期批</td></tr>';
  } else {
    for (const b of near) {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td>${escapeHtml(b.ingredient_name)}</td>
        <td>${fmt(b.quantity, 1)} ${escapeHtml(b.unit || "")}</td>
        <td style="color:#e8a54b">${escapeHtml(b.expiry_date || "")}</td>
        <td>${escapeHtml(b.notes || "")}</td>
      `;
      nbody.appendChild(tr);
    }
  }

  const ebody = $("#ai-events-tbody");
  ebody.innerHTML = "";
  for (const e of events.events || []) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${escapeHtml(e.event_date)}</td>
      <td>${escapeHtml(e.name)}</td>
      <td>${escapeHtml(e.impact)}</td>
    `;
    ebody.appendChild(tr);
  }

  const pbody = $("#ai-po-tbody");
  pbody.innerHTML = "";
  const list = po.suggestions || [];
  if (!list.length) {
    pbody.innerHTML =
      '<tr><td colspan="8" class="muted">尚無待處理採購建議 — 按「智能採購叫貨」生成</td></tr>';
  } else {
    for (const s of list) {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td class="prio-${escapeHtml(s.priority || "medium")}">${escapeHtml(s.priority || "")}</td>
        <td>${escapeHtml(s.ingredient_name)}</td>
        <td>${fmt(s.suggested_qty, 1)} ${escapeHtml(s.unit || "")}</td>
        <td>${escapeHtml(s.preferred_delivery_date || "—")}</td>
        <td>$${fmt(s.estimated_cost_hkd, 0)}</td>
        <td>${escapeHtml(s.reason || "")}</td>
        <td>${escapeHtml(s.status)}</td>
        <td class="row-actions">
          <button type="button" class="btn btn-secondary btn-sm" data-po="ordered" data-id="${s.id}">已下單</button>
          <button type="button" class="btn btn-danger" data-po="dismissed" data-id="${s.id}">忽略</button>
        </td>
      `;
      pbody.appendChild(tr);
    }
    pbody.querySelectorAll("[data-po]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await api(
            `/api/purchase-suggestions/${btn.dataset.id}/status?status=${btn.dataset.po}`,
            { method: "POST" }
          );
          toast("已更新採購狀態");
          await loadInventoryPanel();
        } catch (err) {
          toast(err.message, true);
        }
      });
    });
  }

  // 評價列表
  const rbody = $("#ai-reviews-tbody");
  if (rbody) {
    rbody.innerHTML = "";
    for (const r of reviews.reviews || []) {
      const tr = document.createElement("tr");
      const draft = r.reply_draft
        ? `<div class="reply-draft">${escapeHtml(r.reply_draft.slice(0, 120))}${
            r.reply_draft.length > 120 ? "…" : ""
          }</div>`
        : '<span class="muted">—</span>';
      tr.innerHTML = `
        <td>${escapeHtml(r.platform)}</td>
        <td>${escapeHtml(r.author)}</td>
        <td>${r.rating != null ? fmt(r.rating, 1) : "—"}</td>
        <td style="max-width:180px">${escapeHtml((r.content || "").slice(0, 80))}</td>
        <td>${escapeHtml(r.status)}</td>
        <td style="max-width:220px">${draft}</td>
        <td class="row-actions">
          ${
            r.reply_draft
              ? `<button type="button" class="btn btn-secondary btn-sm" data-rv-ok="${r.id}">標記已回覆</button>`
              : ""
          }
        </td>
      `;
      rbody.appendChild(tr);
    }
    rbody.querySelectorAll("[data-rv-ok]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const r = (reviews.reviews || []).find(
          (x) => String(x.id) === btn.dataset.rvOk
        );
        if (!r) return;
        try {
          await api(`/api/reviews/${r.id}/reply`, {
            method: "POST",
            body: JSON.stringify({
              reply_draft: r.reply_draft,
              status: "replied",
            }),
          });
          toast("已標記為已回覆");
          await loadInventoryPanel();
        } catch (e) {
          toast(e.message, true);
        }
      });
    });
  }

  // 會員
  const mbody = $("#ai-members-tbody");
  if (mbody) {
    mbody.innerHTML = "";
    for (const m of members.members || []) {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td><strong>${escapeHtml(m.name)}</strong></td>
        <td><span class="tag tag-on">${escapeHtml(m.segment)}</span></td>
        <td>$${fmt(m.total_spend)}</td>
        <td>${fmt(m.visit_count)}</td>
        <td>${escapeHtml(m.favorite_product || "—")}</td>
        <td>${escapeHtml(m.prefer_channel || "")}</td>
        <td>${escapeHtml(m.last_visit || "—")}</td>
      `;
      mbody.appendChild(tr);
    }
  }

  // 優惠券
  const cbody = $("#ai-coupons-tbody");
  if (cbody) {
    cbody.innerHTML = "";
    const clist = coupons.coupons || [];
    if (!clist.length) {
      cbody.innerHTML =
        '<tr><td colspan="8" class="muted">尚無優惠券 — 按「⑤ 精準行銷優惠券」生成</td></tr>';
    } else {
      for (const c of clist) {
        const disc =
          c.discount_type === "percent"
            ? `${c.discount_value}% off`
            : c.discount_type === "amount"
              ? `-$${c.discount_value}`
              : c.discount_type === "bogo"
                ? "第二杯半價"
                : "免費升級";
        const tr = document.createElement("tr");
        tr.innerHTML = `
          <td>${escapeHtml(c.member_name || "")}</td>
          <td>${escapeHtml(c.segment || "")}</td>
          <td title="${escapeHtml(c.message_body || "")}">${escapeHtml(c.title)}</td>
          <td>${escapeHtml(disc)}</td>
          <td>${escapeHtml(c.channel || "")}</td>
          <td>${escapeHtml(c.valid_until || "")}</td>
          <td>${escapeHtml(c.status)}</td>
          <td class="row-actions">
            ${
              c.status === "draft"
                ? `<button type="button" class="btn btn-secondary btn-sm" data-cp-sent="${c.id}">標記已發送</button>`
                : ""
            }
          </td>
        `;
        cbody.appendChild(tr);
      }
      cbody.querySelectorAll("[data-cp-sent]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await api(`/api/coupons/${btn.dataset.cpSent}/status?status=sent`, {
              method: "POST",
            });
            toast("已模擬發送優惠券");
            await loadInventoryPanel();
          } catch (e) {
            toast(e.message, true);
          }
        });
      });
    }
  }

  // 促銷文案
  const plist = $("#ai-promo-list");
  if (plist) {
    const copies = promos.copies || [];
    if (!copies.length) {
      plist.innerHTML =
        '<p class="muted">尚無文案 — 按「④ 社群評價回覆」可同時生成節慶貼文</p>';
    } else {
      plist.innerHTML = copies
        .slice(0, 6)
        .map(
          (p) => `
        <div class="ai-block">
          <h3>${escapeHtml(p.occasion)} · ${escapeHtml(p.platform)}</h3>
          <p><strong>${escapeHtml(p.title || "")}</strong></p>
          <p style="white-space:pre-wrap;font-size:0.88rem;margin:0.4rem 0">${escapeHtml(
            p.body || ""
          )}</p>
          <p class="hint">${escapeHtml(p.hashtags || "")} · CTA: ${escapeHtml(
            p.cta || ""
          )}</p>
        </div>`
        )
        .join("");
    }
  }
}

function renderAgentResult(kind, data) {
  $("#ai-result-kind").textContent = kind + (data.fallback ? " · 離線規則" : " · AI");
  const sum = $("#ai-result-summary");
  sum.innerHTML = "";
  if (data.summary) {
    sum.innerHTML = `<div class="insight"><strong>摘要：</strong>${escapeHtml(data.summary)}</div>`;
  }
  if (data._meta) {
    sum.innerHTML += `<div class="insight">模型：<span class="num">${escapeHtml(
      data._meta.model || ""
    )}</span> · ${escapeHtml(data._meta.generated_at || "")}</div>`;
  }

  const body = $("#ai-result-body");
  body.innerHTML = "";

  const blocks = [];

  if (data.daily_forecast?.length) {
    const rows = data.daily_forecast
      .slice(0, 7)
      .map(
        (d) =>
          `<li><strong>${escapeHtml(d.date)}</strong>：${fmt(d.expected_cups)} 杯 · $${fmt(
            d.expected_revenue_hkd
          )} · 尖峰 ${escapeHtml((d.peak_hours || []).join(", "))} · ${escapeHtml(
            d.event_impact || ""
          )}</li>`
      )
      .join("");
    blocks.push(`<div class="ai-block"><h3>📅 每日銷量預測</h3><ul>${rows}</ul></div>`);
  }

  if (data.ingredient_usage?.length) {
    const rows = data.ingredient_usage
      .map(
        (i) =>
          `<li>${escapeHtml(i.ingredient_name)}：共 ${fmt(i.total_needed, 2)} ${escapeHtml(
            i.unit
          )}（日均 ${fmt(i.daily_avg, 2)}）</li>`
      )
      .join("");
    blocks.push(`<div class="ai-block"><h3>🧪 食材用量預測</h3><ul>${rows}</ul></div>`);
  }

  if (data.prep_plan?.length) {
    const rows = data.prep_plan
      .map(
        (p) =>
          `<li><strong>${escapeHtml(p.shift)}</strong>（${escapeHtml(
            p.priority
          )}）：${escapeHtml((p.actions || []).join("；"))}</li>`
      )
      .join("");
    blocks.push(`<div class="ai-block"><h3>👨‍🍳 備料計畫</h3><ul>${rows}</ul></div>`);
  }

  if (data.near_expiry_actions?.length) {
    const rows = data.near_expiry_actions
      .map(
        (a) =>
          `<li><strong>${escapeHtml(a.ingredient_name)}</strong>（${escapeHtml(
            a.batch_expiry
          )}）→ ${escapeHtml(a.suggestion_type)}：${escapeHtml(a.promo_idea)}</li>`
      )
      .join("");
    blocks.push(
      `<div class="ai-block"><h3>⚡ 即期品銷售建議</h3><ul>${rows}</ul></div>`
    );
  }

  if (data.purchase_list?.length) {
    const rows = data.purchase_list
      .map(
        (p) =>
          `<li class="prio-${escapeHtml(p.priority || "medium")}"><strong>${escapeHtml(
            p.ingredient_name
          )}</strong> ${fmt(p.suggested_qty, 1)} ${escapeHtml(p.unit)} · ${escapeHtml(
            p.reason
          )} · 到貨 ${escapeHtml(p.preferred_delivery_date || "")}</li>`
      )
      .join("");
    blocks.push(
      `<div class="ai-block"><h3>🛒 採購清單（預估 $${fmt(
        data.total_estimated_cost_hkd || 0
      )}）</h3><ul>${rows}</ul></div>`
    );
  }

  if (data.auto_reminders?.length) {
    const rows = data.auto_reminders
      .map((r) => `<li><strong>${escapeHtml(r.when)}</strong>：${escapeHtml(r.message)}</li>`)
      .join("");
    blocks.push(`<div class="ai-block"><h3>⏰ 自動提醒</h3><ul>${rows}</ul></div>`);
  }

  if (data.delivery_plan?.length) {
    const rows = data.delivery_plan
      .map(
        (d) =>
          `<li><strong>${escapeHtml(d.ingredient_name)}</strong> ${fmt(
            d.quantity,
            1
          )} ${escapeHtml(d.unit)} @ ${escapeHtml(
            d.preferred_delivery_datetime
          )} — ${escapeHtml(d.reason)}</li>`
      )
      .join("");
    blocks.push(`<div class="ai-block"><h3>🚚 配送計畫</h3><ul>${rows}</ul></div>`);
  }

  if (data.schedule_by_day?.length) {
    const rows = data.schedule_by_day
      .map(
        (s) =>
          `<li><strong>${escapeHtml(s.date)}</strong> ${escapeHtml(
            (s.windows || []).join(", ")
          )}：${escapeHtml((s.items || []).join("、"))}</li>`
      )
      .join("");
    blocks.push(`<div class="ai-block"><h3>📆 到貨時段</h3><ul>${rows}</ul></div>`);
  }

  if (data.risks?.length) {
    blocks.push(
      `<div class="ai-block"><h3>⚠️ 風險</h3><ul>${data.risks
        .map((r) => `<li>${escapeHtml(r)}</li>`)
        .join("")}</ul></div>`
    );
  }
  if (data.opportunities?.length) {
    blocks.push(
      `<div class="ai-block"><h3>✨ 機會</h3><ul>${data.opportunities
        .map((r) => `<li>${escapeHtml(r)}</li>`)
        .join("")}</ul></div>`
    );
  }
  if (data.freshness_rules?.length) {
    blocks.push(
      `<div class="ai-block"><h3>❄️ 鮮度規則</h3><ul>${data.freshness_rules
        .map((r) => `<li>${escapeHtml(r)}</li>`)
        .join("")}</ul></div>`
    );
  }
  if (data.waste_reduction_tips?.length) {
    blocks.push(
      `<div class="ai-block"><h3>♻️ 減廢提示</h3><ul>${data.waste_reduction_tips
        .map((r) => `<li>${escapeHtml(r)}</li>`)
        .join("")}</ul></div>`
    );
  }

  if (data.review_replies?.length) {
    const rows = data.review_replies
      .map(
        (r) =>
          `<li><strong>[${escapeHtml(r.platform || "")}] ${escapeHtml(
            r.author || ""
          )}</strong> (${escapeHtml(r.sentiment || "")} / ${escapeHtml(
            r.priority || ""
          )})<br/><em style="opacity:.9">${escapeHtml(r.reply || "")}</em></li>`
      )
      .join("");
    blocks.push(
      `<div class="ai-block"><h3>💬 評價回覆草稿</h3><ul>${rows}</ul></div>`
    );
  }

  if (data.festival_promos?.length) {
    const rows = data.festival_promos
      .map(
        (p) =>
          `<li><strong>${escapeHtml(p.occasion)} · ${escapeHtml(
            p.platform
          )}</strong><br/>${escapeHtml(p.title || "")}<br/>${escapeHtml(
            (p.body || "").slice(0, 200)
          )}…<br/>CTA: ${escapeHtml(p.cta || "")}</li>`
      )
      .join("");
    blocks.push(
      `<div class="ai-block"><h3>📣 節慶促銷文案</h3><ul>${rows}</ul></div>`
    );
  }

  if (data.reputation_tips?.length) {
    blocks.push(
      `<div class="ai-block"><h3>🌟 口碑建議</h3><ul>${data.reputation_tips
        .map((r) => `<li>${escapeHtml(r)}</li>`)
        .join("")}</ul></div>`
    );
  }

  if (data.segments_insight?.length) {
    const rows = data.segments_insight
      .map(
        (s) =>
          `<li><strong>${escapeHtml(s.segment)}</strong>：${escapeHtml(
            s.strategy || s.offer_logic || ""
          )}</li>`
      )
      .join("");
    blocks.push(
      `<div class="ai-block"><h3>🎯 分群策略</h3><ul>${rows}</ul></div>`
    );
  }

  if (data.personalized_coupons?.length) {
    const rows = data.personalized_coupons
      .map(
        (c) =>
          `<li><strong>${escapeHtml(c.member_name)}</strong>（${escapeHtml(
            c.segment
          )}）→ ${escapeHtml(c.title)} · ${escapeHtml(
            c.channel
          )} · 至 ${escapeHtml(c.valid_until || "")}</li>`
      )
      .join("");
    blocks.push(
      `<div class="ai-block"><h3>🎟️ 個性化優惠券</h3><ul>${rows}</ul></div>`
    );
  }

  if (data.campaign_calendar?.length) {
    const rows = data.campaign_calendar
      .map(
        (c) =>
          `<li><strong>${escapeHtml(c.date)}</strong> ${escapeHtml(
            c.action
          )} → ${escapeHtml(c.target_segment || "")}</li>`
      )
      .join("");
    blocks.push(
      `<div class="ai-block"><h3>📅 行銷行事曆</h3><ul>${rows}</ul></div>`
    );
  }

  if (data.kpis?.length) {
    blocks.push(
      `<div class="ai-block"><h3>📊 建議 KPI</h3><ul>${data.kpis
        .map((r) => `<li>${escapeHtml(r)}</li>`)
        .join("")}</ul></div>`
    );
  }

  if (!blocks.length) {
    body.innerHTML = `<pre style="white-space:pre-wrap;font-size:0.8rem;color:#8b9cb3">${escapeHtml(
      JSON.stringify(data, null, 2).slice(0, 3000)
    )}</pre>`;
  } else {
    body.innerHTML = blocks.join("");
  }
}

async function runAgent(endpoint, label, btn) {
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<span class="loading"></span>Agent 運算中…';
  }
  try {
    const data = await api(endpoint, {
      method: "POST",
      body: JSON.stringify(agentPayload()),
    });
    renderAgentResult(label, data);
    toast(`${label} 完成` + (data.fallback ? "（離線規則）" : ""));
    await loadInventoryPanel();
  } catch (err) {
    toast(err.message, true);
  } finally {
    if (btn) {
      btn.disabled = false;
      const labels = {
        銷量預測: "① 精準銷量預測",
        智能採購: "② 智能採購叫貨",
        配送最佳化: "③ 配送最佳化",
        社群評價: "④ 社群評價回覆",
        精準行銷: "⑤ 精準行銷優惠券",
      };
      btn.textContent = labels[label] || label;
    }
  }
}

$("#btn-ai-forecast")?.addEventListener("click", () =>
  runAgent("/api/ai/forecast", "銷量預測", $("#btn-ai-forecast"))
);
$("#btn-ai-procurement")?.addEventListener("click", () =>
  runAgent("/api/ai/procurement", "智能採購", $("#btn-ai-procurement"))
);
$("#btn-ai-delivery")?.addEventListener("click", () =>
  runAgent("/api/ai/delivery", "配送最佳化", $("#btn-ai-delivery"))
);
$("#btn-ai-social")?.addEventListener("click", () =>
  runAgent("/api/ai/social", "社群評價", $("#btn-ai-social"))
);
$("#btn-ai-marketing")?.addEventListener("click", () =>
  runAgent("/api/ai/marketing", "精準行銷", $("#btn-ai-marketing"))
);
$("#btn-ai-refresh-inv")?.addEventListener("click", async () => {
  try {
    await Promise.all([loadInventoryPanel(), loadAiStatus()]);
    toast("資料已更新");
  } catch (e) {
    toast(e.message, true);
  }
});

$("#btn-rv-add")?.addEventListener("click", async () => {
  const content = $("#rv-content")?.value?.trim();
  if (!content) {
    toast("請填寫評價內容", true);
    return;
  }
  try {
    await api("/api/reviews", {
      method: "POST",
      body: JSON.stringify({
        platform: $("#rv-platform").value,
        author: $("#rv-author").value || "匿名",
        rating: Number($("#rv-rating").value) || null,
        content,
      }),
    });
    $("#rv-content").value = "";
    toast("已新增評價（模擬監控）");
    await loadInventoryPanel();
  } catch (e) {
    toast(e.message, true);
  }
});

$("#btn-ev-add")?.addEventListener("click", async () => {
  const name = $("#ev-name")?.value?.trim();
  const event_date = $("#ev-date")?.value;
  if (!name || !event_date) {
    toast("請填活動日期與名稱", true);
    return;
  }
  try {
    await api("/api/events", {
      method: "POST",
      body: JSON.stringify({
        event_date,
        name,
        impact: $("#ev-impact").value,
        notes: "",
      }),
    });
    $("#ev-name").value = "";
    toast("已新增活動");
    await loadInventoryPanel();
  } catch (e) {
    toast(e.message, true);
  }
});

// 切分頁時按需刷新
$$(".tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    if (btn.dataset.panel === "dashboard") {
      loadSummary().catch(() => {});
    }
    if (btn.dataset.panel === "receipts") {
      renderPosProductGrid();
      loadReceiptList().catch(() => {});
      loadReceiptSummary().catch(() => {});
    }
    if (btn.dataset.panel === "daily-report") {
      loadDailyReport($("#dr-date")?.value || todayISO()).catch((e) =>
        toast(e.message, true)
      );
    }
    if (btn.dataset.panel === "ai-agent") {
      loadAiStatus().catch(() => {});
      loadInventoryPanel().catch(() => {});
    }
  });
});

// ---------- Init ----------
async function refreshData() {
  await Promise.all([loadSummary(), loadRecords(), loadProducts()]);
  renderPosProductGrid();
  if ($("#rc-date") && !$("#rc-date").value) $("#rc-date").value = todayISO();
  if ($("#rc-filter-date") && !$("#rc-filter-date").value) {
    $("#rc-filter-date").value = todayISO();
  }
  if ($("#dr-date") && !$("#dr-date").value) $("#dr-date").value = todayISO();
  try {
    await Promise.all([
      loadReceiptSummary(),
      loadReceiptList(),
      loadDailyReport($("#dr-date")?.value || todayISO()),
      loadAiStatus(),
      loadInventoryPanel(),
    ]);
  } catch (_) {
    /* 表可能尚未建立時略過 */
  }
}

// init dates
if ($("#rc-date")) $("#rc-date").value = todayISO();
if ($("#rc-filter-date")) $("#rc-filter-date").value = todayISO();
if ($("#dr-date")) $("#dr-date").value = todayISO();

$("#btn-performance-summary-refresh")?.addEventListener("click", () =>
  loadPerformanceSummary(true)
);
loadPerformanceSummary();
refreshData().catch((e) => toast(e.message, true));
