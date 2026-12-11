/**
 * AI Coffee 無障礙工具（WCAG 導向）
 * - 讀屏友善：與瀏覽器 SpeechSynthesis / 系統 VoiceOver・TalkBack 並存
 * - 高對比與字體縮放（對比度目標 ≥ 4.5:1）
 * - 鍵盤／焦點管理（Tab、Enter、Escape）
 * - 語音辨識（選用）
 */
(function (global) {
  const SpeechRecognition =
    global.SpeechRecognition || global.webkitSpeechRecognition || null;

  const FONT_SCALES = [100, 125, 150];
  const STORAGE = {
    tts: "ai_coffee_tts",
    font: "ai_coffee_font_scale",
    contrast: "ai_coffee_high_contrast",
  };

  /** Safari / iOS WebKit — continuous STT is unreliable; prefer one-shot segments. */
  function isSafariBrowser() {
    const ua = global.navigator && global.navigator.userAgent ? global.navigator.userAgent : "";
    const isIOS = /iPad|iPhone|iPod/.test(ua) || (global.navigator.platform === "MacIntel" && global.navigator.maxTouchPoints > 1);
    const isSafariUA = /Safari/i.test(ua) && !/Chrome|Chromium|CriOS|Edg|Firefox|FxiOS|OPR/i.test(ua);
    return isSafariUA || (isIOS && /WebKit/i.test(ua) && !/CriOS|FxiOS|Edg/i.test(ua));
  }

  function isSecureSpeechContext() {
    if (!global.isSecureContext && global.location) {
      const h = global.location.hostname;
      return h === "localhost" || h === "127.0.0.1" || h === "[::1]";
    }
    return !!global.isSecureContext;
  }

  let ttsEnabled = true;
  let fontScale = 100;
  let highContrast = false;
  let recognition = null;
  let recognizing = false;
  let focusTrapCleanup = null;

  /**
   * Chrome's speechSynthesis.speaking/pending is unreliable (often false while
   * audio is still playing, or true after cancel). Track TTS ourselves so STT
   * never opens the mic over AI speech.
   *
   * Critical: ttsHoldUntil is a WALL-CLOCK gate based on estimated utterance
   * duration. Even if Chrome fires onend early, the mic stays locked.
   */
  let ttsGeneration = 0;
  let ttsBusy = false;
  let lastTtsEndedAt = 0;
  let lastTtsStartedAt = 0;
  /** Earliest time we believe speakers are quiet (Date.now() based). */
  let ttsHoldUntil = 0;
  /** Recent TTS strings for STT echo rejection (normalized). */
  const recentTtsNorm = [];
  const RECENT_TTS_MAX = 8;
  const TTS_ECHO_WINDOW_MS = 20000;

  function isChromeBrowser() {
    const ua = global.navigator && global.navigator.userAgent ? global.navigator.userAgent : "";
    return /Chrome|Chromium|CriOS|Edg/i.test(ua) && !/OPR/i.test(ua);
  }

  function sleep(ms) {
    return new Promise((r) => setTimeout(r, Math.max(0, ms || 0)));
  }

  /**
   * Expected spoken duration (guide only — real end is utterance onend).
   * Used to detect Chrome's false early onend, not to pad silence after AI finishes.
   */
  function estimateSpeakMs(text, rate = 1) {
    const msg = String(text || "");
    const r = Math.max(0.45, Math.min(2, Number(rate) || 1));
    let units = 0;
    for (let i = 0; i < msg.length; i++) {
      const ch = msg[i];
      if (/[\u4e00-\u9fff\u3400-\u4dbf]/.test(ch)) units += 1;
      else if (/\s/.test(ch)) units += 0.1;
      else if (/[，。！？、,.!?;：:]/.test(ch)) units += 0.35;
      else units += 0.28;
    }
    // ~220ms/char — typical; onend still wins when speech is shorter/longer
    const body = (units * 220) / r;
    return Math.min(120000, Math.max(1200, Math.ceil(400 + body)));
  }

  function normalizeForEcho(s) {
    return String(s || "")
      .toLowerCase()
      .replace(/[^\u4e00-\u9fff\u3400-\u4dbfa-z0-9]/gi, "");
  }

  function rememberTtsText(msg) {
    const n = normalizeForEcho(msg);
    if (!n || n.length < 2) return;
    recentTtsNorm.unshift({ text: n, at: Date.now() });
    while (recentTtsNorm.length > RECENT_TTS_MAX) recentTtsNorm.pop();
  }

  /**
   * Instruction fingerprints from our own prompts — if STT contains these,
   * it almost certainly heard the AI, not the customer ordering.
   * Keep short product examples (e.g. 兩杯美式) OUT of this list so real orders pass.
   */
  const TTS_ECHO_FINGERPRINTS = [
    "我會先說完",
    "再請你說話",
    "請說出您要",
    "請說出您需要",
    "請說出你要",
    "先說完再請",
    "我會先說",
    "說完再請你",
    "要的餐點",
    "您要的餐",
    "提示音",
    "聽到提示",
    "尚未收音",
    "準備聆聽",
    "先說完",
    "再說你說話",
    "再請你說",
  ].map(normalizeForEcho);

  /**
   * True if STT transcript looks like it mostly captured our own TTS
   * (Chrome often finalizes echo after the echo-guard window ends).
   */
  function isLikelyTtsEcho(transcript) {
    const n = normalizeForEcho(transcript);
    if (!n || n.length < 3) return false;

    // Distinctive prompt wording → definite echo
    for (const fp of TTS_ECHO_FINGERPRINTS) {
      if (fp && fp.length >= 3 && n.includes(fp)) return true;
    }

    const now = Date.now();
    for (const item of recentTtsNorm) {
      if (now - item.at > TTS_ECHO_WINDOW_MS) continue;
      const t = item.text;
      if (!t || t.length < 6) continue;

      // Contiguous 4-gram of transcript found in recent TTS (garbled slice)
      if (n.length >= 6) {
        let gramHits = 0;
        let gramTotal = 0;
        for (let i = 0; i + 4 <= n.length; i += 2) {
          gramTotal += 1;
          if (t.includes(n.slice(i, i + 4))) gramHits += 1;
        }
        if (gramTotal > 0 && gramHits / gramTotal >= 0.45 && n.length >= 6) {
          return true;
        }
      }

      // STT swallowed most of the prompt (long near-match)
      if (n.length >= 10 && t.includes(n) && n.length >= Math.floor(t.length * 0.3)) {
        return true;
      }
      if (n.length >= 10 && n.includes(t) && t.length >= 10) {
        return true;
      }

      // High bigram overlap for longer strings (avoid rejecting 「兩杯美式」)
      if (n.length >= 8 && t.length >= 8) {
        let hits = 0;
        let total = 0;
        for (let i = 0; i + 2 <= n.length; i += 1) {
          total += 1;
          if (t.includes(n.slice(i, i + 2))) hits += 1;
        }
        if (total > 0 && hits / total >= 0.62) return true;
      }
    }
    return false;
  }

  // ---------- 偏好存取 ----------
  function safeGet(key) {
    try {
      return localStorage.getItem(key);
    } catch (_) {
      return null;
    }
  }

  function safeSet(key, val) {
    try {
      localStorage.setItem(key, val);
    } catch (_) {
      /* ignore */
    }
  }

  // ---------- TTS ----------
  function setTtsEnabled(on) {
    ttsEnabled = !!on;
    if (!ttsEnabled) {
      stopSpeak();
    }
    safeSet(STORAGE.tts, ttsEnabled ? "1" : "0");
    syncToolbar();
  }

  function loadTtsPref() {
    const v = safeGet(STORAGE.tts);
    if (v === "0") ttsEnabled = false;
    if (v === "1") ttsEnabled = true;
    return ttsEnabled;
  }

  function engineSpeechActive() {
    if (!global.speechSynthesis) return false;
    try {
      return !!(global.speechSynthesis.speaking || global.speechSynthesis.pending);
    } catch (_) {
      return false;
    }
  }

  function isSpeechPlaying() {
    // Wall-clock hold: brief reverb after real end
    if (Date.now() < ttsHoldUntil) return true;
    if (ttsBusy) return true;
    // Short cooldown only (was 500ms — felt like dead air)
    if (lastTtsEndedAt && Date.now() - lastTtsEndedAt < 180) return true;
    return engineSpeechActive();
  }

  /**
   * Wait until TTS is idle continuously for stableMs.
   * Honors ttsHoldUntil so Chrome cannot open the mic early.
   */
  function waitUntilSpeechIdle({ stableMs = 600, maxMs = 120000, isCancelled } = {}) {
    return new Promise((resolve) => {
      const started = Date.now();
      let idleSince = null;
      const tick = () => {
        if (isCancelled && isCancelled()) {
          resolve();
          return;
        }
        if (Date.now() - started >= maxMs) {
          // Force-clear stale busy if something went wrong
          if (ttsBusy && Date.now() - lastTtsStartedAt > maxMs) {
            ttsBusy = false;
            ttsHoldUntil = 0;
            lastTtsEndedAt = Date.now();
          }
          resolve();
          return;
        }
        if (isSpeechPlaying()) {
          idleSince = null;
          setTimeout(tick, 50);
          return;
        }
        if (idleSince == null) idleSince = Date.now();
        if (Date.now() - idleSince >= stableMs) {
          resolve();
          return;
        }
        setTimeout(tick, 50);
      };
      tick();
    });
  }

  function markTtsEnded(gen) {
    // Only the latest utterance may clear busy
    if (gen !== ttsGeneration) return;
    ttsBusy = false;
    lastTtsEndedAt = Date.now();
    // Keep hold at least until now (may already be later via estimate)
    if (ttsHoldUntil < lastTtsEndedAt) ttsHoldUntil = lastTtsEndedAt;
  }

  /**
   * Speak text. Resolves when the utterance ends (onend), plus a short reverb tail.
   * minMs only guards against Chrome's false early onend — it does NOT pad silence
   * after the AI has already finished speaking.
   */
  function speak(text, opts = {}) {
    const msg = String(text || "").trim();
    if (!ttsEnabled || !msg || !global.speechSynthesis) {
      return Promise.resolve();
    }

    const gen = ++ttsGeneration;
    ttsBusy = true;
    lastTtsStartedAt = Date.now();
    rememberTtsText(msg);

    const chrome = isChromeBrowser();
    const rate = opts.rate != null ? opts.rate : 1.08;
    const cancelGapMs = chrome ? 80 : 40;
    const tailMs = opts.tailMs != null ? opts.tailMs : chrome ? 350 : 250;
    const reverbMs = opts.reverbMs != null ? opts.reverbMs : chrome ? 400 : 280;
    const minMs = opts.minMs != null ? opts.minMs : estimateSpeakMs(msg, rate);
    ttsHoldUntil = Date.now() + cancelGapMs + minMs;

    if (opts.interrupt !== false) {
      try {
        global.speechSynthesis.cancel();
      } catch (_) {
        /* ignore */
      }
    }

    return new Promise((resolve) => {
      let settled = false;
      let utteranceEnded = false;
      let sawSpeaking = false;
      const speakStartedAt = Date.now();
      const hardMaxMs = Math.min(120000, Math.max(minMs + 20000, 15000));
      const earlyOnendMs = Math.min(900, Math.max(400, Math.floor(minMs * 0.28)));

      const speakingWatch = setInterval(() => {
        if (settled || gen !== ttsGeneration) {
          clearInterval(speakingWatch);
          return;
        }
        if (engineSpeechActive()) sawSpeaking = true;
      }, 80);

      const finish = async (fromEvent) => {
        if (settled) return;
        if (gen !== ttsGeneration) {
          clearInterval(speakingWatch);
          settled = true;
          resolve();
          return;
        }
        if (fromEvent) utteranceEnded = true;

        const elapsed = Date.now() - (lastTtsStartedAt || speakStartedAt);

        // False early onend: keep waiting for real speech
        if (utteranceEnded && elapsed < earlyOnendMs && !sawSpeaking) {
          utteranceEnded = false;
          setTimeout(() => {
            void finish(false);
          }, 120);
          return;
        }

        if (!utteranceEnded) {
          if (engineSpeechActive()) {
            sawSpeaking = true;
            setTimeout(() => {
              void finish(false);
            }, 120);
            return;
          }
          if (sawSpeaking && elapsed >= Math.min(minMs, earlyOnendMs + 400)) {
            utteranceEnded = true;
          } else if (elapsed < hardMaxMs - 300) {
            setTimeout(() => {
              void finish(false);
            }, 120);
            return;
          } else {
            utteranceEnded = true;
          }
        }

        if (engineSpeechActive()) {
          sawSpeaking = true;
          setTimeout(() => {
            void finish(false);
          }, 100);
          return;
        }

        // Brief reverb only — do not pad to full minMs after real end
        ttsHoldUntil = Date.now() + reverbMs;
        const remainHold = ttsHoldUntil - Date.now();
        if (remainHold > 20) {
          await sleep(remainHold);
          if (settled || gen !== ttsGeneration) {
            if (!settled) {
              settled = true;
              resolve();
            }
            return;
          }
        }
        if (engineSpeechActive()) {
          setTimeout(() => {
            void finish(false);
          }, 100);
          return;
        }

        clearInterval(speakingWatch);
        settled = true;
        markTtsEnded(gen);
        if (gen === ttsGeneration) {
          await sleep(tailMs);
          ttsHoldUntil = Math.max(ttsHoldUntil, Date.now() + 120);
        }
        resolve();
      };

      const startUtterance = () => {
        if (gen !== ttsGeneration) {
          clearInterval(speakingWatch);
          settled = true;
          resolve();
          return;
        }
        lastTtsStartedAt = Date.now();
        ttsHoldUntil = Math.max(ttsHoldUntil, Date.now() + minMs);

        const u = new SpeechSynthesisUtterance(msg);
        u.lang = opts.lang || "zh-HK";
        u.rate = rate;
        u.pitch = opts.pitch || 1;
        try {
          const voices = global.speechSynthesis.getVoices() || [];
          const preferred =
            voices.find((v) => /zh-HK|yue/i.test(v.lang)) ||
            voices.find((v) => /zh-TW|zh-CN|zh/i.test(v.lang));
          if (preferred) u.voice = preferred;
        } catch (_) {
          /* ignore */
        }

        u.onstart = () => {
          sawSpeaking = true;
          lastTtsStartedAt = Date.now();
        };
        u.onend = () => {
          utteranceEnded = true;
          ttsHoldUntil = Date.now() + reverbMs;
          void finish(true);
        };
        u.onerror = (ev) => {
          const err = ev && ev.error;
          if (err === "interrupted" || err === "canceled") {
            if (gen !== ttsGeneration) {
              clearInterval(speakingWatch);
              settled = true;
              resolve();
              return;
            }
          }
          utteranceEnded = true;
          void finish(true);
        };

        try {
          if (chrome && global.speechSynthesis.paused) {
            try {
              global.speechSynthesis.resume();
            } catch (_) {
              /* ignore */
            }
          }
          global.speechSynthesis.speak(u);
          if (chrome) {
            const keepAlive = setInterval(() => {
              if (settled || gen !== ttsGeneration) {
                clearInterval(keepAlive);
                return;
              }
              try {
                if (global.speechSynthesis.speaking) {
                  sawSpeaking = true;
                  global.speechSynthesis.pause();
                  global.speechSynthesis.resume();
                }
              } catch (_) {
                /* ignore */
              }
            }, 12000);
            const clearKeep = () => clearInterval(keepAlive);
            u.addEventListener("end", clearKeep);
            u.addEventListener("error", clearKeep);
          }
        } catch (_) {
          utteranceEnded = true;
          void finish(true);
        }
      };

      setTimeout(startUtterance, opts.interrupt !== false ? cancelGapMs : 20);

      setTimeout(() => {
        if (settled || gen !== ttsGeneration) return;
        ttsBusy = false;
        ttsHoldUntil = Date.now();
        lastTtsEndedAt = Date.now();
        utteranceEnded = true;
        sawSpeaking = true;
        void finish(true);
      }, hardMaxMs);
    });
  }

  function stopSpeak() {
    ttsGeneration += 1;
    ttsBusy = false;
    ttsHoldUntil = Date.now();
    lastTtsEndedAt = Date.now();
    if (global.speechSynthesis) {
      try {
        global.speechSynthesis.cancel();
      } catch (_) {
        /* ignore */
      }
    }
  }

  // ---------- 字體縮放（rem 根字級，相容瀏覽器／系統縮放） ----------
  function applyFontScale(pct, { announce = true } = {}) {
    const n = FONT_SCALES.includes(Number(pct)) ? Number(pct) : 100;
    fontScale = n;
    const root = document.documentElement;
    root.style.fontSize = `${(n / 100) * 16}px`;
    root.setAttribute("data-font-scale", String(n));
    safeSet(STORAGE.font, String(n));
    syncToolbar();
    if (announce) announceLive(`字體大小 ${n}%`);
  }

  function cycleFontScale(dir = 1) {
    const idx = FONT_SCALES.indexOf(fontScale);
    const next = FONT_SCALES[Math.max(0, Math.min(FONT_SCALES.length - 1, idx + dir))];
    applyFontScale(next, { announce: true });
    return next;
  }

  function loadFontScale() {
    const v = Number(safeGet(STORAGE.font));
    applyFontScale(FONT_SCALES.includes(v) ? v : 100, { announce: false });
    return fontScale;
  }

  // ---------- 高對比（WCAG 對比度 ≥ 4.5:1） ----------
  function setHighContrast(on, { announce = true } = {}) {
    highContrast = !!on;
    document.documentElement.classList.toggle("a11y-high-contrast", highContrast);
    safeSet(STORAGE.contrast, highContrast ? "1" : "0");
    syncToolbar();
    if (announce) {
      announceLive(highContrast ? "高對比模式已開啟" : "高對比模式已關閉");
    }
  }

  function loadHighContrast() {
    setHighContrast(safeGet(STORAGE.contrast) === "1", { announce: false });
    return highContrast;
  }

  // ---------- 即時公告（讀屏 / ARIA live） ----------
  function ensureLiveRegion() {
    let el = document.getElementById("a11y-live-region");
    if (!el) {
      el = document.createElement("div");
      el.id = "a11y-live-region";
      el.className = "sr-only";
      el.setAttribute("role", "status");
      el.setAttribute("aria-live", "polite");
      el.setAttribute("aria-atomic", "true");
      document.body.appendChild(el);
    }
    return el;
  }

  function announceLive(msg) {
    const el = ensureLiveRegion();
    el.textContent = "";
    // 強制讀屏重新讀取
    requestAnimationFrame(() => {
      el.textContent = String(msg || "");
    });
  }

  // ---------- 錄音提示音（Web Audio，無需外部檔） ----------
  let audioCtx = null;
  let lastEndCueAt = 0;

  function getAudioCtx() {
    const Ctx = global.AudioContext || global.webkitAudioContext;
    if (!Ctx) return null;
    if (!audioCtx) audioCtx = new Ctx();
    if (audioCtx.state === "suspended") {
      try {
        audioCtx.resume();
      } catch (_) {
        /* ignore */
      }
    }
    return audioCtx;
  }

  function tone(ctx, freq, start, duration, gain = 0.12) {
    const osc = ctx.createOscillator();
    const g = ctx.createGain();
    osc.type = "sine";
    osc.frequency.value = freq;
    g.gain.setValueAtTime(0.0001, start);
    g.gain.exponentialRampToValueAtTime(gain, start + 0.02);
    g.gain.exponentialRampToValueAtTime(0.0001, start + duration);
    osc.connect(g);
    g.connect(ctx.destination);
    osc.start(start);
    osc.stop(start + duration + 0.02);
  }

  /**
   * 錄音開始／結束音效。回傳 Promise，在音效播完後才 resolve。
   * 務必在 await 之後才 recognition.start()，避免「提示音還沒響就開麥」。
   * kind: "start" | "end" | "speechend"
   */
  function playListeningCue(kind = "start") {
    return new Promise((resolve) => {
      let ms = 320;
      try {
        const ctx = getAudioCtx();
        if (!ctx) {
          setTimeout(resolve, 80);
          return;
        }
        const now = ctx.currentTime;
        if (kind === "start") {
          // 升調雙音：表示「現在開始聽你說話」
          tone(ctx, 880, now, 0.12, 0.16);
          tone(ctx, 1175, now + 0.12, 0.14, 0.14);
          ms = 420;
        } else if (kind === "speechend") {
          tone(ctx, 740, now, 0.1, 0.13);
          ms = 220;
        } else {
          const t = Date.now();
          if (t - lastEndCueAt < 350) {
            setTimeout(resolve, 50);
            return;
          }
          lastEndCueAt = t;
          tone(ctx, 990, now, 0.1, 0.14);
          tone(ctx, 660, now + 0.12, 0.14, 0.13);
          ms = 380;
        }
      } catch (_) {
        /* 無音訊裝置時略過 */
      }
      setTimeout(resolve, ms);
    });
  }

  /**
   * 嚴格管線（解決 Chrome 錄到 AI 自己的話）：
   *   1) 完整播完 AI 講稿（期間絕不開麥）
   *   2) 播放「開始錄音」提示音並等它結束
   *   3) 才建立 SpeechRecognition 並 start()
   *
   * 回傳 { stop() }，與 startListening 相同用法。
   */
  function speakThenListen(prompt, listenOpts = {}) {
    let stopped = false;
    let inner = null;
    const handle = {
      stop() {
        stopped = true;
        try {
          stopSpeak();
        } catch (_) {
          /* ignore */
        }
        if (inner && typeof inner.stop === "function") {
          try {
            inner.stop();
          } catch (_) {
            /* ignore */
          }
        }
      },
    };

    void (async () => {
      const chrome = isChromeBrowser();
      const msg = String(prompt || "").trim();

      try {
        // 0) 停掉任何進行中的播報／辨識
        try {
          stopSpeak();
        } catch (_) {
          /* ignore */
        }
        if (recognizing && recognition) {
          try {
            recognition.abort();
          } catch (_) {
            try {
              recognition.stop();
            } catch (_e) {
              /* ignore */
            }
          }
          recognizing = false;
          recognition = null;
        }
        await sleep(40);
        if (stopped) return;

        // 1) AI 說完就往下（speak 內部已含短 reverb，不再疊加長等待）
        if (msg && ttsEnabled && global.speechSynthesis) {
          if (typeof listenOpts.onSpeakStart === "function") {
            try {
              listenOpts.onSpeakStart();
            } catch (_) {
              /* ignore */
            }
          }
          await speak(msg, {
            interrupt: true,
            rate: 1.1,
            tailMs: chrome ? 280 : 200,
            reverbMs: chrome ? 350 : 250,
          });
          if (stopped) return;
          // 極短靜音確認，避免雙重 waitUntilSpeechIdle 拖很久
          await sleep(chrome ? 200 : 120);
        }
        if (stopped) return;

        // 2) 提示音（麥克風仍關閉）
        if (typeof listenOpts.onBeforeCue === "function") {
          try {
            listenOpts.onBeforeCue();
          } catch (_) {
            /* ignore */
          }
        }
        await playListeningCue("start");
        await sleep(120);
        if (stopped) return;

        // 3) 現在才開麥
        if (typeof listenOpts.onMicOpen === "function") {
          try {
            listenOpts.onMicOpen();
          } catch (_) {
            /* ignore */
          }
        }

        const {
          onSpeakStart: _a,
          onBeforeCue: _b,
          onMicOpen: _c,
          ...rest
        } = listenOpts;

        inner = startListening({
          ...rest,
          // speakThenListen 已等過 TTS + 提示音，不再重複長等
          waitForTts: false,
          cues: false,
          postTtsDelayMs: 0,
          echoGuardMs: rest.echoGuardMs != null ? rest.echoGuardMs : chrome ? 280 : 180,
        });
      } catch (err) {
        if (typeof listenOpts.onError === "function") {
          try {
            listenOpts.onError(err && err.message ? err.message : err);
          } catch (_) {
            /* ignore */
          }
        }
      }
    })();

    return handle;
  }

  // ---------- 語音辨識 ----------
  function canListen() {
    return !!SpeechRecognition && isSecureSpeechContext();
  }

  /**
   * Start STT. Important options for not recording AI TTS:
   * - waitForTts: wait until speechSynthesis is fully idle first (default true)
   * - postTtsDelayMs: extra silence after TTS before mic (default 1200)
   * - echoGuardMs: discard STT results for this long after mic opens (default 1800)
   * - silenceTimeoutMs: after last accepted speech, auto-stop & send (default 2000; 0 = off)
   * - cues: play start beep only AFTER echo guard (default true)
   *
   * Safari notes:
   * - continuous=true is flaky → forced off on Safari/iOS
   * - often only delivers final results; interim may be empty
   * - after one utterance onend fires; we wait silenceMs then send (no flaky restart storm)
   */
  function startListening({
    onResult,
    onError,
    onEnd,
    onSpeechEnd,
    /** Called once when the mic is truly open and accepting speech (after TTS + prime). */
    onReady,
    lang = "zh-HK",
    continuous = true,
    cues = true,
    waitForTts = true,
    postTtsDelayMs = 1200,
    echoGuardMs = 1800,
    silenceTimeoutMs = 2000,
  } = {}) {
    if (!SpeechRecognition) {
      onError && onError(new Error("此瀏覽器不支援語音辨識，請改用打字或 Chrome。"));
      return { stop() {} };
    }
    if (!isSecureSpeechContext()) {
      onError && onError(new Error("語音辨識需要 HTTPS 或 localhost。"));
      return { stop() {} };
    }
    if (recognizing && recognition) {
      try {
        recognition.stop();
      } catch (_) {
        /* ignore */
      }
    }

    const safari = isSafariBrowser();
    const chrome = isChromeBrowser();
    // Safari: continuous mode frequently fails to deliver / end correctly
    const useContinuous = safari ? false : !!continuous;
    // After hard TTS hold, Chrome still needs a short discard window for room reverb.
    // Safari: keep short so we don't eat the user's first words.
    let effectiveEchoGuard = echoGuardMs;
    if (safari) effectiveEchoGuard = Math.min(echoGuardMs, 700);
    else if (chrome) effectiveEchoGuard = Math.max(echoGuardMs, 1200);
    // Post-TTS gap before recognition.start() (keep short — long gaps felt like freezes)
    const effectivePostTts = Math.max(0, Number(postTtsDelayMs) || 0);
    // Prime session adds ~1s and feels like dead air; skip by default
    const usePrimeSession = false;
    // Safari STT language support is narrower — try friendly fallbacks on error
    const langFallbacks = safari
      ? Array.from(new Set([lang, "zh-TW", "zh-CN", "en-US", "zh-HK"]))
      : [lang];
    let langIndex = 0;

    let stopped = false;
    let finished = false;
    let rec = null;
    let endedCued = false;
    let speechEnded = false;
    let finalText = "";
    let interimText = "";
    /** Text committed for the current recognition instance (Safari-safe rebuild). */
    let instanceFinal = "";
    let hasSpoken = false;
    let lastHeardAt = 0;
    let lastDisplay = "";
    let echoUntil = 0;
    let echoGuardApplied = false;
    /**
     * Chrome keeps AI audio in event.results even after the echo window.
     * Skip all result indices observed while guarded / TTS was playing.
     */
    let discardResultCount = 0;
    let startCuePlayed = false;
    let startCueTimer = null;
    let silenceTimer = null;
    let silenceWatchdog = null;
    let restartTimer = null;
    let emptyRestarts = 0;
    /** Mic must not open until this timestamp (set after TTS fully idle). */
    let micUnlockAt = 0;
    let readyFired = false;
    const listenStartedAt = Date.now();
    const maxListenMs = 90_000;
    const silenceMs = Math.max(0, Number(silenceTimeoutMs) || 0);

    const fireReady = () => {
      if (readyFired || finished || stopped) return;
      readyFired = true;
      try {
        onReady && onReady();
      } catch (_) {
        /* ignore */
      }
    };

    const clearSilenceTimer = () => {
      if (silenceTimer) {
        clearTimeout(silenceTimer);
        silenceTimer = null;
      }
    };

    const clearSilenceWatchdog = () => {
      if (silenceWatchdog) {
        clearInterval(silenceWatchdog);
        silenceWatchdog = null;
      }
    };

    const clearRestartTimer = () => {
      if (restartTimer) {
        clearTimeout(restartTimer);
        restartTimer = null;
      }
    };

    const getPayload = () => {
      // Prefer committed finals + current instance + interim
      const parts = [finalText, instanceFinal, interimText].filter(Boolean);
      return parts.join("").replace(/\s+/g, " ").trim();
    };

    const promoteInterim = () => {
      const inst = (instanceFinal || "").trim();
      const inter = (interimText || "").trim();
      if (inst) {
        finalText = (finalText + (finalText && !/\s$/.test(finalText) ? " " : "") + inst).trim();
        instanceFinal = "";
      }
      if (inter) {
        finalText = (finalText + (finalText && !/\s$/.test(finalText) ? " " : "") + inter).trim();
        interimText = "";
      }
    };

    const finishListening = (reason) => {
      if (finished) return;
      finished = true;
      stopped = true;
      clearSilenceTimer();
      clearSilenceWatchdog();
      clearRestartTimer();
      if (startCueTimer) {
        clearTimeout(startCueTimer);
        startCueTimer = null;
      }
      recognizing = false;
      promoteInterim();
      let payload = getPayload();
      // Never send pure TTS echo to the app as "user speech"
      if (payload && isLikelyTtsEcho(payload)) {
        payload = "";
      }
      try {
        // Detach handlers before stop so Safari doesn't double-fire empty onend
        if (rec) {
          rec.onresult = null;
          rec.onend = null;
          rec.onerror = null;
          rec.onspeechend = null;
          rec.onnomatch = null;
          try {
            rec.stop();
          } catch (_) {
            try {
              rec.abort();
            } catch (_e) {
              /* ignore */
            }
          }
        }
      } catch (_) {
        /* ignore */
      }
      recognition = null;
      rec = null;
      if (cues && !endedCued) {
        endedCued = true;
        setTimeout(() => playListeningCue("end"), 60);
      }
      announceLive(
        payload
          ? reason === "silence"
            ? "已停頓兩秒，正在送出"
            : "錄音已結束"
          : "錄音已結束，未偵測到語音"
      );
      // Defer onEnd one tick so UI can leave "listening" state first (Safari race)
      setTimeout(() => {
        try {
          onEnd && onEnd(payload);
        } catch (err) {
          console.error("[A11y] onEnd error", err);
        }
      }, 0);
    };

    /**
     * Arm / re-arm 2s silence auto-send.
     * Only resets when transcript *changes* (Chrome often re-emits the same interim).
     */
    const armSilenceTimer = (force = false) => {
      if (silenceMs <= 0) return;
      if (!hasSpoken) return;
      if (Date.now() < echoUntil) return;
      if (stopped || finished) return;

      clearSilenceTimer();
      const elapsed = Date.now() - lastHeardAt;
      const wait = force ? silenceMs : Math.max(200, silenceMs - elapsed);

      silenceTimer = setTimeout(() => {
        silenceTimer = null;
        if (finished || stopped) return;
        if (!hasSpoken) return;
        // Confirm still idle for full silenceMs since last real change
        if (Date.now() - lastHeardAt < silenceMs - 50) {
          armSilenceTimer(false);
          return;
        }
        promoteInterim();
        if (!getPayload()) return;
        speechEnded = true;
        try {
          onSpeechEnd && onSpeechEnd();
        } catch (_) {
          /* ignore */
        }
        finishListening("silence");
      }, wait);
    };

    // Backup: poll every 250ms so a lost setTimeout cannot block auto-send
    const startSilenceWatchdog = () => {
      if (silenceMs <= 0 || silenceWatchdog) return;
      silenceWatchdog = setInterval(() => {
        if (finished || stopped) {
          clearSilenceWatchdog();
          return;
        }
        if (!hasSpoken) return;
        if (Date.now() < echoUntil) return;
        if (Date.now() - lastHeardAt >= silenceMs) {
          promoteInterim();
          if (getPayload()) {
            speechEnded = true;
            try {
              onSpeechEnd && onSpeechEnd();
            } catch (_) {
              /* ignore */
            }
            finishListening("silence");
          }
        }
      }, 250);
    };

    const noteSpeech = (display) => {
      const text = String(display || "").trim();
      if (!text) return;
      // Only treat as new speech when text changed (ignore Chrome duplicate interim)
      const changed = text !== lastDisplay;
      lastDisplay = text;
      hasSpoken = true;
      if (changed) {
        lastHeardAt = Date.now();
        armSilenceTimer(true);
      } else {
        // Same text re-emitted — keep original lastHeardAt, ensure timer exists
        armSilenceTimer(false);
      }
      startSilenceWatchdog();
    };

    const handle = {
      stop() {
        if (!finished) finishListening("manual");
      },
    };

    const beginRecognition = () => {
      if (stopped || finished) return;
      // Final hard gate — never open mic while TTS still audible
      if (isSpeechPlaying() || Date.now() < micUnlockAt) {
        const wasPlaying = isSpeechPlaying();
        const waitMore = Math.max(0, micUnlockAt - Date.now());
        waitUntilSpeechIdle({
          stableMs: chrome ? 800 : 600,
          maxMs: 60000,
          isCancelled: () => stopped || finished,
        }).then(() => {
          if (stopped || finished) return;
          // Full post-TTS delay only if AI was still talking; else just honor unlock time
          const delay = wasPlaying
            ? Math.max(waitMore, effectivePostTts)
            : waitMore + 40;
          setTimeout(beginRecognition, delay);
        });
        return;
      }

      // Commit previous instance before opening a new one
      if (instanceFinal || interimText) {
        promoteInterim();
      }
      instanceFinal = "";
      interimText = "";
      // Fresh SpeechRecognition instance → result indices restart at 0
      discardResultCount = 0;

      recognition = new SpeechRecognition();
      rec = recognition;
      const langTag = langFallbacks[langIndex] || lang;
      recognition.lang = langTag;
      // Safari: interimResults helps some versions surface text earlier
      recognition.interimResults = true;
      recognition.continuous = useContinuous;
      // maxAlternatives not always supported; ignore failures
      try {
        recognition.maxAlternatives = 1;
      } catch (_) {
        /* ignore */
      }
      recognizing = true;
      // Echo guard only on the very first open (not on segment restarts)
      if (!echoGuardApplied) {
        // Extend guard if TTS just ended (speaker reverb into the mic)
        const sinceTts = lastTtsEndedAt ? Date.now() - lastTtsEndedAt : 99999;
        const extra = sinceTts < 2500 ? Math.max(0, 2500 - sinceTts) : 0;
        echoUntil = Date.now() + Math.max(0, effectiveEchoGuard) + extra;
        echoGuardApplied = true;
      }

      recognition.onresult = (event) => {
        const len = event.results ? event.results.length : 0;

        // Drop results while TTS is playing or still in echo-guard window.
        // Advance discardResultCount so Chrome delayed finals of AI audio stay ignored.
        if (isSpeechPlaying() || Date.now() < echoUntil || Date.now() < micUnlockAt) {
          if (len > discardResultCount) discardResultCount = len;
          instanceFinal = "";
          interimText = "";
          return;
        }

        // Safari-safe: rebuild THIS instance from first non-discarded index
        let rebuiltFinal = "";
        let rebuiltInterim = "";
        const startIdx = Math.min(discardResultCount, len);
        for (let i = startIdx; i < len; i++) {
          const result = event.results[i];
          if (!result || !result[0]) continue;
          const t = result[0].transcript || "";
          if (!t) continue;
          if (result.isFinal) rebuiltFinal += t;
          else rebuiltInterim += t;
        }
        // Fallback: some WebKit builds only fill resultIndex slice and isFinal is always false
        if (
          !rebuiltFinal &&
          !rebuiltInterim &&
          typeof event.resultIndex === "number" &&
          event.resultIndex >= startIdx
        ) {
          for (let i = event.resultIndex; i < len; i++) {
            const result = event.results[i];
            const t = result && result[0] && result[0].transcript;
            if (t) rebuiltInterim += t;
          }
        }

        // Chrome: delayed finals often contain only TTS echo after guard expires
        const candidate = (rebuiltFinal + rebuiltInterim).trim();
        if (candidate && isLikelyTtsEcho(candidate)) {
          // Treat echo slice as discarded so it cannot reappear
          if (len > discardResultCount) discardResultCount = len;
          instanceFinal = "";
          interimText = "";
          return;
        }
        // If only the interim looks like echo, drop interim but keep clean finals
        if (rebuiltInterim && isLikelyTtsEcho(rebuiltInterim) && !rebuiltFinal) {
          return;
        }
        if (rebuiltFinal && isLikelyTtsEcho(rebuiltFinal)) {
          rebuiltFinal = "";
        }

        instanceFinal = rebuiltFinal;
        interimText = rebuiltInterim;
        // Safari sometimes never marks isFinal — treat any non-empty as spoken
        const display = getPayload();
        if (display) {
          // Whole payload still echo? reject
          if (isLikelyTtsEcho(display) && !hasSpoken) {
            if (len > discardResultCount) discardResultCount = len;
            instanceFinal = "";
            interimText = "";
            return;
          }
          noteSpeech(display);
          if (onResult) onResult(display, !!rebuiltFinal && !rebuiltInterim);
        }
      };

      recognition.onspeechend = () => {
        if (Date.now() < echoUntil) return;
        if (!hasSpoken) return;
        speechEnded = true;
        if (cues) playListeningCue("speechend");
        try {
          onSpeechEnd && onSpeechEnd();
        } catch (_) {
          /* ignore */
        }
        announceLive("已偵測說完，兩秒無新語音將自動送出");
        if (!lastHeardAt) lastHeardAt = Date.now();
        armSilenceTimer(false);
        startSilenceWatchdog();
      };

      // Safari fires this when nothing matched
      recognition.onnomatch = () => {
        if (hasSpoken && getPayload()) {
          armSilenceTimer(false);
          startSilenceWatchdog();
        }
      };

      recognition.onerror = (e) => {
        const code = e && e.error;
        if (code === "aborted") return;
        if (code === "no-speech") {
          if (hasSpoken) {
            armSilenceTimer(false);
            startSilenceWatchdog();
          }
          return;
        }
        // Language not supported → try next Safari-friendly tag
        if (
          (code === "language-not-supported" || code === "service-not-allowed") &&
          langIndex < langFallbacks.length - 1 &&
          !hasSpoken
        ) {
          langIndex += 1;
          recognizing = false;
          clearRestartTimer();
          restartTimer = setTimeout(() => {
            restartTimer = null;
            if (!finished) beginRecognition();
          }, 80);
          return;
        }
        recognizing = false;
        if (finished || stopped) return;
        // Always deliver text if we already heard something
        if (hasSpoken && getPayload()) {
          finishListening("error-with-text");
          return;
        }
        if (cues && !endedCued) {
          endedCued = true;
          setTimeout(() => playListeningCue("end"), 80);
        }
        finished = true;
        clearSilenceTimer();
        clearSilenceWatchdog();
        const msg =
          code === "not-allowed"
            ? "麥克風權限被拒。請到 Safari → 設定為此網站允許麥克風。"
            : code === "service-not-allowed"
              ? "Safari 語音服務不可用。請確認系統「聽寫」已開啟，或改用 Chrome。"
              : code || (e && e.message) || "語音辨識錯誤";
        onError && onError(msg);
      };

      recognition.onend = () => {
        recognizing = false;
        if (finished) return;

        // Commit instance text before decide
        promoteInterim();

        if (silenceMs > 0) {
          if (Date.now() - listenStartedAt > maxListenMs) {
            finishListening(hasSpoken ? "timeout" : "end");
            return;
          }

          if (hasSpoken) {
            const idleFor = Date.now() - (lastHeardAt || Date.now());
            if (idleFor >= silenceMs) {
              finishListening("silence");
              return;
            }
            // Have text: run silence timer. On Safari, avoid aggressive restarts
            // (restart often drops the buffered utterance).
            armSilenceTimer(false);
            startSilenceWatchdog();
            if (safari) {
              // Wait for silence auto-send only — do not open a new session yet
              // (one-shot Safari already ended the utterance)
              return;
            }
            clearRestartTimer();
            restartTimer = setTimeout(() => {
              restartTimer = null;
              if (finished) return;
              // If silence already elapsed while waiting, send
              if (Date.now() - lastHeardAt >= silenceMs) {
                finishListening("silence");
                return;
              }
              try {
                beginRecognition();
              } catch (_) {
                if (hasSpoken && getPayload()) finishListening("end");
              }
            }, 120);
            return;
          }

          // No speech yet — restart (Safari needs a fresh one-shot)
          emptyRestarts += 1;
          if (emptyRestarts > (safari ? 8 : 15)) {
            finishListening("end");
            return;
          }
          clearRestartTimer();
          restartTimer = setTimeout(() => {
            restartTimer = null;
            if (finished) return;
            try {
              beginRecognition();
            } catch (_) {
              finishListening("end");
            }
          }, safari ? 350 : 200);
          return;
        }

        // No silence auto-send: end immediately with whatever we have
        finishListening(hasSpoken ? "end" : "end");
      };

      try {
        recognition.start();
        // Real session (post-prime): notify UI that recording has actually begun
        fireReady();
        announceLive("開始聆聽，請現在說話");
        // 提示音應在 kickoff 裡、開麥前播放（cues + cueBeforeMic）。
        // 此處不再延後嗶聲，避免「已開麥卻還沒嗶」。
      } catch (err) {
        recognizing = false;
        if (hasSpoken && getPayload()) {
          finishListening("start-error");
          return;
        }
        clearRestartTimer();
        restartTimer = setTimeout(() => {
          restartTimer = null;
          if (!finished) beginRecognition();
        }, 300);
      }
    };

    /**
     * Chrome-only: open STT briefly and discard everything, then close.
     * Ensures the real session's event.results never contains AI audio
     * that was still in the room right after TTS.
     */
    const runPrimeSession = (ms) =>
      new Promise((resolve) => {
        if (!SpeechRecognition || stopped || finished) {
          resolve();
          return;
        }
        let done = false;
        let primeRec = null;
        const finishPrime = () => {
          if (done) return;
          done = true;
          try {
            if (primeRec) {
              primeRec.onresult = null;
              primeRec.onend = null;
              primeRec.onerror = null;
              try {
                primeRec.abort();
              } catch (_) {
                try {
                  primeRec.stop();
                } catch (_e) {
                  /* ignore */
                }
              }
            }
          } catch (_) {
            /* ignore */
          }
          // Don't leave global recognizing stuck on prime
          if (recognition === primeRec) {
            recognition = null;
            recognizing = false;
          }
          resolve();
        };
        try {
          primeRec = new SpeechRecognition();
          primeRec.lang = langFallbacks[0] || lang;
          primeRec.continuous = true;
          primeRec.interimResults = true;
          primeRec.onresult = () => {
            /* discard all prime audio */
          };
          primeRec.onerror = () => finishPrime();
          primeRec.onend = () => finishPrime();
          primeRec.start();
          setTimeout(() => {
            try {
              primeRec.stop();
            } catch (_) {
              try {
                primeRec.abort();
              } catch (_e) {
                /* ignore */
              }
            }
            setTimeout(finishPrime, 200);
          }, Math.max(400, ms || 1000));
        } catch (_) {
          finishPrime();
        }
      });

    const kickoff = async () => {
      // waitForTts: only if AI might still be talking (speakThenListen sets false)
      const shouldWait =
        (waitForTts && (isSpeechPlaying() || Date.now() < ttsHoldUntil)) ||
        (!waitForTts && isSpeechPlaying());
      if (shouldWait || (waitForTts && ttsBusy)) {
        await waitUntilSpeechIdle({
          stableMs: chrome ? 350 : 250,
          maxMs: 120000,
          isCancelled: () => stopped,
        });
        if (stopped) return;
        while (!stopped && Date.now() < ttsHoldUntil) {
          await sleep(40);
        }
        if (stopped) return;
        if (effectivePostTts > 0) await sleep(effectivePostTts);
      }
      if (stopped) return;

      // 開麥前提示音（speakThenListen 已播過則 cues=false）
      if (cues && !startCuePlayed) {
        startCuePlayed = true;
        await playListeningCue("start");
        if (stopped) return;
        await sleep(100);
      }

      if (usePrimeSession) {
        await runPrimeSession(chrome ? 500 : 300);
        if (stopped) return;
      }
      if (stopped) return;

      micUnlockAt = Date.now();
      if (!echoGuardApplied) {
        effectiveEchoGuard = Math.min(effectiveEchoGuard, cues ? 350 : effectiveEchoGuard);
      }
      beginRecognition();
    };

    void kickoff();
    return handle;
  }

  function isRecognizing() {
    return recognizing;
  }

  // ---------- 焦點陷阱（對話框） ----------
  function getFocusable(root) {
    if (!root) return [];
    const sel =
      'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
    return [...root.querySelectorAll(sel)].filter(
      (el) => !el.hasAttribute("hidden") && el.offsetParent !== null
    );
  }

  /**
   * 將焦點限制在 container 內（Tab 循環），Esc 可呼叫 onEscape
   * 回傳 release() 解除
   */
  function trapFocus(container, { onEscape } = {}) {
    if (!container) return () => {};
    if (focusTrapCleanup) focusTrapCleanup();

    const previouslyFocused = document.activeElement;
    const focusables = getFocusable(container);
    if (focusables.length) focusables[0].focus();

    function onKeydown(e) {
      if (e.key === "Escape" && onEscape) {
        e.preventDefault();
        onEscape();
        return;
      }
      if (e.key !== "Tab") return;
      const list = getFocusable(container);
      if (!list.length) {
        e.preventDefault();
        return;
      }
      const first = list[0];
      const last = list[list.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    }

    document.addEventListener("keydown", onKeydown);
    focusTrapCleanup = () => {
      document.removeEventListener("keydown", onKeydown);
      if (previouslyFocused && previouslyFocused.focus) {
        try {
          previouslyFocused.focus();
        } catch (_) {
          /* ignore */
        }
      }
      focusTrapCleanup = null;
    };
    return focusTrapCleanup;
  }

  function releaseFocusTrap() {
    if (focusTrapCleanup) focusTrapCleanup();
  }

  // ---------- 訂單語音 ----------
  function formatOrderSpeech(order) {
    if (!order) return "";
    const name = order.customer_name || "顧客";
    const items = (order.items || [])
      .map((i) => `${i.product_name} ${i.quantity} 杯`)
      .join("，");
    const total = Number(order.total || 0).toFixed(0);
    const pay = order.payment_method || "未指定";
    const a11y = order.accessibility_needs
      ? `無障礙需求：${order.accessibility_needs}。`
      : "";
    const notes = order.notes ? `備註：${order.notes}。` : "";
    return `新訂單 ${order.order_no}。顧客 ${name}。品項：${items || "無"}。合計 ${total} 元。付款方式 ${pay}。${a11y}${notes}`;
  }

  function statusLabel(status) {
    const map = {
      pending_payment: "待付款",
      paid: "已付款",
      preparing: "製作中",
      ready: "可取餐",
      completed: "已完成",
      cancelled: "已取消",
    };
    return map[status] || status;
  }

  // ---------- 工具列 UI 同步 ----------
  function syncToolbar() {
    const fontLabel = document.getElementById("a11y-font-label");
    if (fontLabel) fontLabel.textContent = `${fontScale}%`;

    const contrastBtn = document.getElementById("btn-a11y-contrast");
    if (contrastBtn) {
      contrastBtn.setAttribute("aria-pressed", highContrast ? "true" : "false");
      contrastBtn.textContent = highContrast ? "高對比：開" : "高對比：關";
    }

    const fontDec = document.getElementById("btn-a11y-font-dec");
    const fontInc = document.getElementById("btn-a11y-font-inc");
    if (fontDec) fontDec.disabled = fontScale <= FONT_SCALES[0];
    if (fontInc) fontInc.disabled = fontScale >= FONT_SCALES[FONT_SCALES.length - 1];
  }

  function bindToolbar() {
    document.getElementById("btn-a11y-font-dec")?.addEventListener("click", () => {
      cycleFontScale(-1);
    });
    document.getElementById("btn-a11y-font-inc")?.addEventListener("click", () => {
      cycleFontScale(1);
    });
    document.getElementById("btn-a11y-contrast")?.addEventListener("click", () => {
      setHighContrast(!highContrast);
    });
    document.getElementById("btn-a11y-help")?.addEventListener("click", () => {
      const panel = document.getElementById("a11y-help-panel");
      if (!panel) return;
      const open = panel.hasAttribute("hidden");
      if (open) {
        panel.removeAttribute("hidden");
        panel.focus?.();
        announceLive("已開啟無障礙說明");
      } else {
        panel.setAttribute("hidden", "");
        announceLive("已關閉無障礙說明");
      }
      document.getElementById("btn-a11y-help")?.setAttribute("aria-expanded", open ? "true" : "false");
    });
  }

  /**
   * 初始化全域無障礙偏好（各頁可呼叫）
   */
  function init() {
    loadTtsPref();
    loadFontScale();
    loadHighContrast();
    ensureLiveRegion();
    bindToolbar();
    syncToolbar();
  }

  // 預載語音列表
  if (global.speechSynthesis) {
    global.speechSynthesis.getVoices();
    global.speechSynthesis.onvoiceschanged = () => {
      global.speechSynthesis.getVoices();
    };
  }

  // DOM ready 時自動套用偏好
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }

  global.A11y = {
    speak,
    stopSpeak,
    isSpeechPlaying,
    waitUntilSpeechIdle,
    estimateSpeakMs,
    setTtsEnabled,
    isTtsEnabled: () => ttsEnabled,
    loadTtsPref,
    canListen,
    startListening,
    speakThenListen,
    isRecognizing,
    playListeningCue,
    formatOrderSpeech,
    statusLabel,
    // 字體 / 對比
    applyFontScale,
    cycleFontScale,
    getFontScale: () => fontScale,
    setHighContrast,
    isHighContrast: () => highContrast,
    // 讀屏 live region
    announce: announceLive,
    // 焦點
    trapFocus,
    releaseFocusTrap,
    getFocusable,
    init,
  };
})(window);
