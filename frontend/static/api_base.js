/**
 * Configurable API base for static frontend (P3).
 *
 * Resolution order:
 *  1. ?api=http://host:port  (also persisted to localStorage)
 *  2. localStorage key `ai_coffee_api_base`
 *  3. window.API_BASE if already set by page
 *  4. default: http://127.0.0.1:8000 for local split dev, else same origin (Vercel)
 *
 * Include BEFORE app/customer/staff scripts:
 *   <script src="/static/api_base.js"></script>
 */
(function () {
  var STORAGE_KEY = "ai_coffee_api_base";
  // Local dev (./fe on :3000 + ./be on :8000) talks to the separate backend;
  // deployed builds serve the API from the same origin (Vercel Function).
  var LOCAL_HOSTS = { "127.0.0.1": 1, localhost: 1 };
  var isLocalSplitDev =
    LOCAL_HOSTS[window.location.hostname] && window.location.port !== "8000";
  var DEFAULT_BASE = isLocalSplitDev ? "http://127.0.0.1:8000" : window.location.origin;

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
