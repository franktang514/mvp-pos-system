/* AI Coffee — 防衝突屏障：WhatsApp AI 客訴台 */

(function () {
  const API_BASE = (window.API_BASE || "http://127.0.0.1:8000").replace(/\/$/, "");
  const $ = (sel) => document.querySelector(sel);

  let selectedId = null;
  let pollTimer = null;

  function toast(msg, isError = false) {
    const el = $("#toast");
    if (!el) return;
    el.textContent = msg;
    el.classList.toggle("error", isError);
    el.classList.add("show");
    setTimeout(() => el.classList.remove("show"), 2800);
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmt(n) {
    if (n == null || Number.isNaN(n)) return "—";
    return Number(n).toLocaleString("zh-HK");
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

  function statusText(s) {
    const map = {
      open: "待 AI",
      ai_replied: "AI 已回",
      escalated: "升級店長",
      manager_replied: "店長已回",
      closed: "已結案",
    };
    return map[s] || s;
  }

  function setCompose(on) {
    ["#wa-manager-reply", "#btn-wa-ai", "#btn-wa-send", "#btn-wa-close"].forEach(
      (sel) => {
        const el = $(sel);
        if (el) el.disabled = !on;
      }
    );
  }

  function renderList(complaints) {
    const list = $("#wa-list");
    if (!list) return;
    if (!complaints.length) {
      list.innerHTML =
        '<p class="muted" style="padding:0.75rem">尚無 WhatsApp 客訴（屏障待命中）</p>';
      return;
    }
    list.innerHTML = complaints
      .map((c) => {
        const active = selectedId === c.id ? "active" : "";
        const sev = escapeHtml(c.severity || "medium");
        const preview = escapeHtml((c.message || "").slice(0, 42));
        return `
        <button type="button" class="wa-item ${active}" data-wid="${c.id}">
          <div class="svc-session-top">
            <strong>${escapeHtml(c.customer_name || "顧客")}</strong>
            <span class="wa-sev ${sev}">${sev}</span>
          </div>
          <div class="sub">${escapeHtml(c.ticket_no || "")} · ${escapeHtml(statusText(c.status))}</div>
          <div class="svc-session-preview">${preview}</div>
        </button>`;
      })
      .join("");

    list.querySelectorAll("[data-wid]").forEach((btn) => {
      btn.addEventListener("click", () => {
        selectedId = Number(btn.dataset.wid);
        loadDetail(selectedId);
        list.querySelectorAll(".wa-item").forEach((el) => el.classList.remove("active"));
        btn.classList.add("active");
        setCompose(true);
      });
    });
  }

  function renderChat(complaint) {
    const box = $("#wa-chat");
    if (!box) return;
    const msgs = complaint.messages || [];
    if (!msgs.length) {
      box.innerHTML = '<p class="muted" style="text-align:center;margin:auto">尚無訊息</p>';
      return;
    }
    const who = {
      customer: "顧客",
      ai: "WhatsApp AI",
      manager: "店長",
      system: "系統",
    };
    box.innerHTML = msgs
      .map((m) => {
        const role = escapeHtml(m.sender || "system");
        return `
        <div class="wa-bubble ${role}">
          <span class="wa-who">${escapeHtml(who[m.sender] || m.sender)}</span>
          ${escapeHtml(m.content || "")}
        </div>`;
      })
      .join("");
    box.scrollTop = box.scrollHeight;

    const st = $("#wa-status");
    if (st) {
      const bits = [
        statusText(complaint.status),
        complaint.ai_handled ? "AI 已處理" : "",
        complaint.needs_manager ? "需店長" : "員工無需介入",
      ].filter(Boolean);
      st.textContent = bits.join(" · ");
    }
  }

  async function loadDetail(id) {
    try {
      const c = await api(`/api/whatsapp/complaints/${id}`);
      renderChat(c);
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function loadBarrier() {
    if (!$("#wa-list")) return;
    try {
      const data = await api("/api/whatsapp/complaints?limit=40");
      const stats = data.stats || {};
      if ($("#wa-today")) $("#wa-today").textContent = fmt(stats.today_count);
      if ($("#wa-ai")) $("#wa-ai").textContent = fmt(stats.ai_handled);
      if ($("#wa-esc")) $("#wa-esc").textContent = fmt(stats.escalated);
      if ($("#wa-open"))
        $("#wa-open").textContent = fmt(
          (stats.open || 0) + (stats.escalated || 0)
        );
      renderList(data.complaints || []);
      if (selectedId) await loadDetail(selectedId);
    } catch (err) {
      console.warn("wa barrier", err);
    }
  }

  async function simulateComplaint() {
    const message = ($("#wa-sim-msg")?.value || "").trim();
    if (!message) {
      toast("請輸入客訴內容", true);
      return;
    }
    try {
      const body = {
        customer_name: ($("#wa-sim-name")?.value || "顧客").trim() || "顧客",
        customer_phone: ($("#wa-sim-phone")?.value || "").trim(),
        message,
        auto_ai: true,
      };
      const res = await api("/api/whatsapp/complaints", {
        method: "POST",
        body: JSON.stringify(body),
      });
      const result = $("#wa-sim-result");
      if (result) {
        result.hidden = false;
        const ai = res.ai || {};
        result.innerHTML = `
          <h3>🛡️ 屏障已啟動</h3>
          <p>${escapeHtml(res.barrier || "AI 已回覆")}</p>
          <p><strong>AI 回覆：</strong>${escapeHtml(ai.reply || res.complaint?.ai_reply || "")}</p>
          <p class="hint">嚴重度：${escapeHtml(ai.severity || "")}
            ${ai.needs_manager ? " · 已升級店長" : " · 員工無需面對衝突"}</p>
        `;
      }
      toast("AI 已回覆客訴");
      selectedId = res.complaint?.id || selectedId;
      await loadBarrier();
    } catch (err) {
      toast(err.message, true);
    }
  }

  function jumpToBarrierPanel() {
    const tab = document.querySelector('.tab[data-panel="barrier"]');
    if (tab) tab.click();
    loadBarrier();
  }

  document.addEventListener("DOMContentLoaded", () => {
    if (!$("#panel-barrier")) return;

    $("#btn-wa-refresh")?.addEventListener("click", () => loadBarrier());
    $("#btn-wa-simulate")?.addEventListener("click", () => simulateComplaint());

    $("#btn-wa-ai")?.addEventListener("click", async () => {
      if (!selectedId) return;
      try {
        await api(`/api/whatsapp/complaints/${selectedId}/ai-reply`, {
          method: "POST",
        });
        toast("已重新產生 AI 回覆");
        await loadBarrier();
      } catch (err) {
        toast(err.message, true);
      }
    });

    $("#btn-wa-send")?.addEventListener("click", async () => {
      if (!selectedId) return;
      const content = ($("#wa-manager-reply")?.value || "").trim();
      if (!content) {
        toast("請輸入回覆", true);
        return;
      }
      try {
        await api(`/api/whatsapp/complaints/${selectedId}/messages`, {
          method: "POST",
          body: JSON.stringify({ sender: "manager", content }),
        });
        $("#wa-manager-reply").value = "";
        toast("店長回覆已送出");
        await loadBarrier();
      } catch (err) {
        toast(err.message, true);
      }
    });

    $("#btn-wa-close")?.addEventListener("click", async () => {
      if (!selectedId) return;
      try {
        await api(`/api/whatsapp/complaints/${selectedId}/close`, {
          method: "POST",
          body: JSON.stringify({ manager_note: "店長結案" }),
        });
        toast("客訴已結案");
        selectedId = null;
        setCompose(false);
        await loadBarrier();
      } catch (err) {
        toast(err.message, true);
      }
    });

    document.querySelectorAll("[data-panel-jump='barrier']").forEach((btn) => {
      btn.addEventListener("click", jumpToBarrierPanel);
    });

    // 切到屏障分頁時載入
    document.querySelectorAll(".tab[data-panel]").forEach((tab) => {
      tab.addEventListener("click", () => {
        if (tab.dataset.panel === "barrier") loadBarrier();
      });
    });

    loadBarrier();
    pollTimer = setInterval(() => {
      const panel = $("#panel-barrier");
      if (panel && panel.classList.contains("active")) loadBarrier();
    }, 8000);
  });
})();
