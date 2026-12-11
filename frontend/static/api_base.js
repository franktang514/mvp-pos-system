/**
 * Configurable API base for static frontend (P3).
 *
 * Resolution order:
 *  1. ?api=http://host:port  (also persisted to localStorage)
 *  2. localStorage key `ai_coffee_api_base`
 *  3. window.API_BASE if already set by page
 *  4. default http://127.0.0.1:8000
 *
 * Include BEFORE app/customer/staff scripts:
 *   <script src="/static/api_base.js"></script>
 */
(function () {
  var STORAGE_KEY = "ai_coffee_api_base";
  var DEFAULT_BASE = "http://127.0.0.1:8000";

  function normalize(url) {
    if (!url) return "";
    return String(url).trim().replace(/\/$/, "");
  }

  function fromQuery() {
    try {
      var q = new URLSearchParams(window.location.search);
      return normalize(q.get("api") || q.get("api_base") || "");
    } catch (e) {
      return "";
    }
  }

  function fromStorage() {
    try {
      return normalize(localStorage.getItem(STORAGE_KEY) || "");
    } catch (e) {
      return "";
    }
  }

  var chosen =
    fromQuery() ||
    fromStorage() ||
    normalize(window.API_BASE) ||
    DEFAULT_BASE;

  var q = fromQuery();
  if (q) {
    try {
      localStorage.setItem(STORAGE_KEY, q);
    } catch (e) {
      /* ignore quota / private mode */
    }
  }

  window.API_BASE = chosen;
  window.AI_COFFEE_SET_API_BASE = function (url) {
    var n = normalize(url) || DEFAULT_BASE;
    window.API_BASE = n;
    try {
      localStorage.setItem(STORAGE_KEY, n);
    } catch (e) {}
    return n;
  };
})();
