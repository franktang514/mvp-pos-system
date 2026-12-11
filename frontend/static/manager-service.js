/* AI Coffee — 店長端現場服務 / 無障礙支援 */

(function () {
  const API_BASE = (window.API_BASE || "http://127.0.0.1:8000").replace(/\/$/, "");
  const $ = (sel) => document.querySelector(sel);

  let knownOrderIds = new Set();
  let selectedSessionId = null;
  let voiceHandle = null;
  let pollTimer = null;
  let lastMsgCounts = {};

  function toast(msg, isError = false) {
    const el = $("#toast");
    if (!el) return;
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

  function statusLabel(status) {
    return window.A11y ? A11y.statusLabel(status) : status;
  }

  async function loadServiceData(announceNew = true) {
    if (!$("#svc-orders")) return;
    try {
      const [ordersRes, sessionsRes] = await Promise.all([
        api("/api/customer/orders?active_only=true&limit=40"),
        api("/api/support/sessions?status=open&limit=40"),
      ]);
      const orders = ordersRes.orders || [];
      const stats = ordersRes.stats || {};
      const sessions = sessionsRes.sessions || [];

      $("#svc-active").textContent = fmt(
        (stats.paid || 0) + (stats.preparing || 0) + (stats.ready || 0) + (stats.pending_payment || 0)
      );
      $("#svc-preparing").textContent = fmt(stats.preparing);
      $("#svc-ready").textContent = fmt(stats.ready);
      $("#svc-today").textContent = fmt(stats.today_count);
      $("#svc-revenue").textContent = "$" + fmt(stats.today_revenue);
      $("#svc-support").textContent = fmt(stats.open_support);

      renderOrders(orders, announceNew);
      renderSessionList(sessions);

      if (selectedSessionId) {
        await loadSessionDetail(selectedSessionId, true);
      }
    } catch (err) {
      console.warn("service poll", err);
    }
  }

  function renderOrders(orders, announceNew) {
    const box = $("#svc-orders");
    if (!orders.length) {
      box.innerHTML = '<p class="muted">目前沒有進行中的顧客訂單</p>';
      return;
    }

    const auto = $("#svc-auto-announce")?.checked !== false;
    for (const o of orders) {
      if (announceNew && !knownOrderIds.has(o.id) && !o.announced) {
        if (auto && window.A11y) {
          A11y.speak(A11y.formatOrderSpeech(o));
        }
        // 標記已播報，避免重覆
        api(`/api/customer/orders/${o.id}/announce`, { method: "POST" }).catch(() => {});
        toast(`新訂單 ${o.order_no}`);
      }
      knownOrderIds.add(o.id);
    }

    box.innerHTML = orders
      .map((o) => {
        const items = (o.items || [])
          .map((i) => `${escapeHtml(i.product_name)} × ${i.quantity}`)
          .join("、");
        const a11y = o.accessibility_needs
          ? `<div class="a11y-flag">♿ ${escapeHtml(o.accessibility_needs)}</div>`
          : "";
        const notes = o.notes
          ? `<div class="sub">備註：${escapeHtml(o.notes)}</div>`
          : "";
        return `
        <article class="svc-order-card status-${escapeHtml(o.status)}" data-id="${o.id}">
          <div class="svc-order-head">
            <div>
              <strong>${escapeHtml(o.order_no)}</strong>
              <span class="tag">${escapeHtml(statusLabel(o.status))}</span>
            </div>
            <div class="svc-order-meta">$${fmt(o.total)} · ${escapeHtml(o.payment_method || "—")}</div>
          </div>
          <div class="svc-order-customer">${escapeHtml(o.customer_name || "顧客")}</div>
          <div class="svc-order-items">${items}</div>
          ${notes}${a11y}
          <div class="svc-order-actions">
            <button type="button" class="btn btn-secondary btn-sm" data-speak="${o.id}">🔊 再播報</button>
            ${actionButtons(o)}
          </div>
        </article>`;
      })
      .join("");

    box.querySelectorAll("[data-speak]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const o = orders.find((x) => String(x.id) === btn.dataset.speak);
        if (o && window.A11y) A11y.speak(A11y.formatOrderSpeech(o));
      });
    });
    box.querySelectorAll("[data-status]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const id = Number(btn.dataset.order);
        const status = btn.dataset.status;
        try {
          await api(`/api/customer/orders/${id}/status`, {
            method: "PATCH",
            body: JSON.stringify({ status }),
          });
          toast(`已更新為 ${statusLabel(status)}`);
          if (window.A11y) A11y.speak(`訂單已更新為 ${statusLabel(status)}`);
          await loadServiceData(false);
        } catch (err) {
          toast(err.message, true);
        }
      });
    });
  }

  function actionButtons(o) {
    const id = o.id;
    const s = o.status;
    const btns = [];
    if (s === "paid" || s === "pending_payment") {
      if (s === "pending_payment") {
        /* 一般顧客端會直接付款；仍保留推進 */
      }
      btns.push(
        `<button type="button" class="btn btn-primary btn-sm" data-order="${id}" data-status="preparing">開始製作</button>`
      );
    }
    if (s === "preparing") {
      btns.push(
        `<button type="button" class="btn btn-primary btn-sm" data-order="${id}" data-status="ready">可取餐</button>`
      );
    }
    if (s === "ready") {
      btns.push(
        `<button type="button" class="btn btn-primary btn-sm" data-order="${id}" data-status="completed">完成取餐</button>`
      );
    }
    if (["paid", "preparing", "ready", "pending_payment"].includes(s)) {
      btns.push(
        `<button type="button" class="btn btn-danger" data-order="${id}" data-status="cancelled">取消</button>`
      );
    }
    return btns.join("");
  }

  function renderSessionList(sessions) {
    const list = $("#svc-session-list");
    if (!list) return;
    if (!sessions.length) {
      list.innerHTML = '<p class="muted" style="padding:0.75rem">暫無開放支援</p>';
      return;
    }
    list.innerHTML = sessions
      .map((s) => {
        const last = s.last_message
          ? escapeHtml((s.last_message.content || "").slice(0, 48))
          : "尚無訊息";
        const active = selectedSessionId === s.id ? "active" : "";
        return `
        <button type="button" class="svc-session-item ${active}" data-sid="${s.id}">
          <div class="svc-session-top">
            <strong>${escapeHtml(s.customer_name || "顧客")}</strong>
            <span class="sub">${escapeHtml(s.preferred_mode || "text")}</span>
          </div>
          <div class="sub">${escapeHtml(s.subject || "")}</div>
          <div class="svc-session-preview">${last}</div>
        </button>`;
      })
      .join("");

    list.querySelectorAll("[data-sid]").forEach((btn) => {
      btn.addEventListener("click", () => {
        selectedSessionId = Number(btn.dataset.sid);
        loadSessionDetail(selectedSessionId, false);
        list.querySelectorAll(".svc-session-item").forEach((el) => el.classList.remove("active"));
        btn.classList.add("active");
        setComposeEnabled(true);
      });
    });
  }

  function setComposeEnabled(on) {
    ["#svc-reply", "#btn-svc-voice", "#btn-svc-send", "#btn-svc-close"].forEach((sel) => {
      const el = $(sel);
      if (el) el.disabled = !on;
    });
  }

  async function loadSessionDetail(sessionId, detectNew) {
    try {
      const session = await api(`/api/support/sessions/${sessionId}`);
      renderManagerChat(session);
      const msgs = session.messages || [];
      const prev = lastMsgCounts[sessionId] || 0;
      if (detectNew && msgs.length > prev) {
        const last = msgs[msgs.length - 1];
        if (last.sender === "customer" && window.A11y) {
          A11y.speak(
            `顧客${last.mode === "voice" ? "語音" : ""}訊息：${last.content}`
          );
          toast("顧客新訊息");
        }
      }
      lastMsgCounts[sessionId] = msgs.length;
      setComposeEnabled(session.status === "open");
    } catch (err) {
      $("#svc-chat-status").textContent = err.message;
    }
  }

  function renderManagerChat(session) {
    const box = $("#svc-chat");
    const msgs = session.messages || [];
    if (!msgs.length) {
      box.innerHTML = '<p class="muted">尚無訊息</p>';
      return;
    }
    box.innerHTML = msgs
      .map((m) => {
        const who =
          m.sender === "customer"
            ? "顧客"
            : m.sender === "manager"
              ? "我（店長）"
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

  async function sendManagerReply(text, mode = "text") {
    if (!selectedSessionId) {
      toast("請先選擇對話", true);
      return;
    }
    const content = (text || "").trim();
    if (!content) {
      toast("請輸入或說出回覆", true);
      return;
    }
    try {
      const res = await api(`/api/support/sessions/${selectedSessionId}/messages`, {
        method: "POST",
        body: JSON.stringify({ sender: "manager", content, mode }),
      });
      renderManagerChat(res.session);
      $("#svc-reply").value = "";
      $("#svc-chat-status").textContent = "已回覆顧客";
      if (window.A11y && mode === "voice") A11y.speak("回覆已送出");
    } catch (err) {
      toast(err.message, true);
    }
  }

  $("#btn-svc-send")?.addEventListener("click", () => {
    sendManagerReply($("#svc-reply").value, "text");
  });

  $("#svc-reply")?.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendManagerReply($("#svc-reply").value, "text");
    }
  });

  $("#btn-svc-close")?.addEventListener("click", async () => {
    if (!selectedSessionId) return;
    if (!confirm("確定結束此支援對話？")) return;
    try {
      await api(`/api/support/sessions/${selectedSessionId}/close`, { method: "POST" });
      toast("已結束對話");
      selectedSessionId = null;
      setComposeEnabled(false);
      $("#svc-chat").innerHTML = '<p class="muted">選擇左側對話</p>';
      await loadServiceData(false);
    } catch (err) {
      toast(err.message, true);
    }
  });

  $("#btn-svc-voice")?.addEventListener("click", () => {
    if (!window.A11y || !A11y.canListen()) {
      toast("此瀏覽器不支援語音辨識，請改用打字", true);
      return;
    }
    const btn = $("#btn-svc-voice");
    if (A11y.isRecognizing()) {
      voiceHandle && voiceHandle.stop();
      btn.textContent = "🎤 語音回覆";
      return;
    }
    btn.textContent = "⏹ 停止";
    $("#svc-chat-status").textContent = "正在聆聽…";
    voiceHandle = A11y.startListening({
      lang: "zh-HK",
      onResult: (text) => {
        $("#svc-reply").value = text;
      },
      onError: (err) => {
        btn.textContent = "🎤 語音回覆";
        $("#svc-chat-status").textContent = "語音錯誤：" + err;
      },
      onEnd: (finalText) => {
        btn.textContent = "🎤 語音回覆";
        if (finalText) {
          $("#svc-reply").value = finalText;
          sendManagerReply(finalText, "voice");
        } else {
          $("#svc-chat-status").textContent = "未偵測到語音";
        }
      },
    });
  });

  $("#btn-svc-refresh")?.addEventListener("click", async () => {
    await loadServiceData(false);
    toast("已重新整理");
  });

  function syncTtsBtn() {
    const btn = $("#btn-mgr-tts");
    if (!btn || !window.A11y) return;
    const on = A11y.isTtsEnabled();
    btn.setAttribute("aria-pressed", on ? "true" : "false");
    btn.textContent = on ? "🔊 語音播報：開" : "🔇 語音播報：關";
  }

  $("#btn-mgr-tts")?.addEventListener("click", () => {
    if (!window.A11y) return;
    A11y.setTtsEnabled(!A11y.isTtsEnabled());
    syncTtsBtn();
    toast(A11y.isTtsEnabled() ? "語音播報已開啟" : "語音播報已關閉");
  });

  // 首次載入：先記錄現有訂單 id，避免一開頁就狂播舊單
  async function init() {
    if (!$("#panel-service")) return;
    syncTtsBtn();
    try {
      const res = await api("/api/customer/orders?active_only=true&limit=40");
      for (const o of res.orders || []) knownOrderIds.add(o.id);
    } catch (_) {
      /* backend 可能尚未啟動 */
    }
    await loadServiceData(false);
    pollTimer = setInterval(() => loadServiceData(true), 3000);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
