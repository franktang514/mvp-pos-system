/* AI Coffee — 員工平板：紅綠燈排單（認知減負） */

(function () {
  const API_BASE = (window.API_BASE || "http://127.0.0.1:8000").replace(/\/$/, "");
  const $ = (sel) => document.querySelector(sel);

  let pollTimer = null;
  let busy = false;

  function toast(msg, isError = false) {
    const el = $("#toast");
    if (!el) return;
    el.textContent = msg;
    el.classList.toggle("error", isError);
    el.classList.add("show");
    setTimeout(() => el.classList.remove("show"), 2600);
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

  function lightClass(light) {
    if (light === "red") return "light-red";
    if (light === "yellow") return "light-yellow";
    return "light-green";
  }

  function renderFocus(task) {
    const box = $("#staff-focus");
    if (!task) {
      box.className = "staff-focus empty";
      box.innerHTML =
        '<p class="staff-empty-msg">目前沒有要做的咖啡<br />休息一下 ☕</p>';
      return;
    }

    const light = task.light || "green";
    box.className = `staff-focus ${lightClass(light)}`;
    const btnLabel =
      task.machine_button && task.machine_button > 0
        ? String(task.machine_button)
        : "?";

    box.innerHTML = `
      <div class="staff-focus-badge">${escapeHtml(task.light_emoji || "")} ${escapeHtml(task.light_label || "")}</div>
      <div class="staff-machine-num" aria-label="機器按鍵 ${escapeHtml(btnLabel)}">${escapeHtml(btnLabel)}</div>
      <p class="staff-machine-hint">${escapeHtml(task.machine_hint || "請按鍵")}</p>
      <h3 class="staff-product">${escapeHtml(task.product_name || "")}</h3>
      <p class="staff-meta">
        ${escapeHtml(task.order_no || "")}
        · 第 ${task.cup_index || 1}/${task.total_cups || 1} 杯
        · 等 ${task.wait_min ?? "—"} 分
      </p>
      ${
        task.accessibility_needs
          ? `<p class="staff-a11y">♿ ${escapeHtml(task.accessibility_needs)}</p>`
          : ""
      }
      <button type="button" class="btn staff-done-btn" data-order="${task.order_id}" data-task="${escapeHtml(task.task_id || "")}">
        做完了 ✓
      </button>
    `;

    box.querySelector(".staff-done-btn")?.addEventListener("click", onDone);
  }

  function renderQueue(tasks, focusId) {
    const box = $("#staff-queue");
    const rest = (tasks || []).filter((t) => t.task_id !== focusId);
    if (!rest.length) {
      box.innerHTML = '<p class="muted">沒有下一杯</p>';
      return;
    }
    box.innerHTML = rest
      .map((t) => {
        const btn =
          t.machine_button && t.machine_button > 0 ? t.machine_button : "?";
        return `
        <article class="staff-card ${lightClass(t.light)}" data-order="${t.order_id}">
          <div class="staff-card-light">${escapeHtml(t.light_emoji || "")} ${escapeHtml(t.light_label || "")}</div>
          <div class="staff-card-btn">${escapeHtml(String(btn))}</div>
          <div class="staff-card-body">
            <strong>${escapeHtml(t.product_name || "")}</strong>
            <span>${escapeHtml(t.order_no || "")} · ${t.cup_index}/${t.total_cups} 杯</span>
          </div>
        </article>`;
      })
      .join("");
  }

  function updateCounts(counts) {
    const c = counts || {};
    const set = (id, label, n) => {
      const el = $(id);
      if (el) el.textContent = `${label} ${n ?? 0}`;
    };
    set("#cnt-red", "紅", c.red);
    set("#cnt-yellow", "黃", c.yellow);
    set("#cnt-green", "綠", c.green);
  }

  async function loadQueue() {
    try {
      const data = await api("/api/staff/queue?limit=20");
      const tasks = data.tasks || [];
      const focus = data.focus || tasks[0] || null;
      renderFocus(focus);
      renderQueue(tasks, focus?.task_id);
      updateCounts(data.counts);
      const updated = $("#staff-updated");
      if (updated) {
        updated.textContent = data.generated_at
          ? `更新：${data.generated_at}`
          : "";
      }
    } catch (err) {
      console.warn("staff queue", err);
      toast(err.message || "無法載入佇列", true);
    }
  }

  async function onDone(ev) {
    if (busy) return;
    const btn = ev.currentTarget;
    const orderId = Number(btn.dataset.order);
    if (!orderId) return;
    busy = true;
    btn.disabled = true;
    try {
      const res = await api(`/api/staff/orders/${orderId}/complete-cup`, {
        method: "POST",
      });
      const order = res.order || {};
      if (order.all_cups_done) {
        toast(`完成 ${order.order_no || ""} · 可取餐`);
        if (window.A11y) A11y.speak("完成，可以取餐");
      } else {
        toast("這杯好了 · 看下一杯");
        if (window.A11y) A11y.speak("這杯好了，看下一杯");
      }
      if (res.queue) {
        const tasks = res.queue.tasks || [];
        const focus = res.queue.focus || tasks[0] || null;
        renderFocus(focus);
        renderQueue(tasks, focus?.task_id);
        updateCounts(res.queue.counts);
      } else {
        await loadQueue();
      }
    } catch (err) {
      toast(err.message, true);
      btn.disabled = false;
    } finally {
      busy = false;
    }
  }

  function startPoll() {
    if (pollTimer) clearInterval(pollTimer);
    pollTimer = setInterval(loadQueue, 4000);
  }

  document.addEventListener("DOMContentLoaded", () => {
    $("#btn-staff-refresh")?.addEventListener("click", () => loadQueue());
    loadQueue();
    startPoll();
  });
})();
