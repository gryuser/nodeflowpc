const { createApp, ref, reactive, computed, nextTick, onMounted, onUnmounted } = Vue;

const PORT_NEON_PALETTE = ["#39ff14", "#00f5ff", "#ff00ff", "#ffe600", "#ff6b00"];
const PORT_LIGHT_PALETTE = ["#16a34a", "#2563eb", "#7c3aed", "#d97706", "#db2777"];
const PORT_DARK_PALETTE = ["#78a085", "#7a9bb8", "#9c8eb0", "#b59d72", "#b38484"];

const THEME_OPTIONS = [
  { id: "neon", icon: "⚡", labelKey: "theme_neon" },
  { id: "light", icon: "☀️", labelKey: "theme_light" },
  { id: "dark", icon: "🌑", labelKey: "theme_dark" },
  { id: "classic", icon: "▦", labelKey: "theme_classic" },
  { id: "system", icon: "🖥", labelKey: "theme_system" },
];

function colorForPort(portNum, resolvedTheme = "neon") {
  const n = Number(portNum) || 0;
  const pal =
    resolvedTheme === "light"
      ? PORT_LIGHT_PALETTE
      : resolvedTheme === "dark" || resolvedTheme === "classic"
      ? PORT_DARK_PALETTE
      : PORT_NEON_PALETTE;
  return pal[Math.abs(n) % pal.length];
}

/**
 * XSS-safe tokenizer for Xray & sing-box log lines.
 * Returns array of plain text segments { text, cls, style } rendered with Vue text interpolation.
 */
function tokenizeLogLine(rawLine, resolvedTheme = "neon") {
  const line = String(rawLine || "");
  if (!line) return [];

  const tokenRe =
    /(\d{4}\/\d{2}\/\d{2}\s+\d{2}:\d{2}:\d{2}(?:\.\d+)?|[+-]\d{4}\s+\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}|\[in-(\d+)\s*->\s*out-(\d+)\]|(?:inbound|outbound)\/[a-z0-9_-]+\[(?:in|out)-(\d+)\]|\[(?:NodeFlowPC|NodeFlow|PortRouter)\]|\[(Info|Warning|Error|Debug)\]\s*|\b(INFO|WARN|ERROR|FATAL|rejected|failed)\b|\b(accepted)\b|(?:tcp|udp):([a-zA-Z0-9.-]+):(\d{1,5})\b|\b((?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,}):(\d{1,5})\b|\b(127\.0\.0\.1:\d{1,5})\b)/g;

  const out = [];
  let lastIdx = 0;
  let m;

  while ((m = tokenRe.exec(line)) !== null) {
    if (m.index > lastIdx) {
      out.push({ text: line.slice(lastIdx, m.index), cls: "tok-muted", style: null });
    }

    const full = m[0];
    if (m[2] && m[3]) {
      const col = colorForPort(m[2], resolvedTheme);
      out.push({
        text: full,
        cls: "tok-route",
        style: resolvedTheme === "neon" ? { color: col, textShadow: `0 0 7px ${col}88` } : { color: col },
      });
    } else if (m[4]) {
      const col = colorForPort(m[4], resolvedTheme);
      out.push({
        text: full,
        cls: "tok-route",
        style: resolvedTheme === "neon" ? { color: col, textShadow: `0 0 6px ${col}66` } : { color: col },
      });
    } else if (full === "[NodeFlowPC]" || full === "[NodeFlow]" || full === "[PortRouter]") {
      out.push({ text: full, cls: "tok-info", style: null });
    } else if (m[5]) {
      const lvl = m[5].toLowerCase();
      const cls = lvl === "error" ? "tok-err" : lvl === "warning" ? "tok-warn" : "tok-info";
      out.push({ text: full, cls, style: null });
    } else if (m[6]) {
      const lvl = m[6].toUpperCase();
      const cls =
        lvl === "ERROR" || lvl === "FATAL" || lvl === "REJECTED" || lvl === "FAILED"
          ? "tok-err"
          : lvl === "WARN"
          ? "tok-warn"
          : "tok-info";
      out.push({ text: full, cls, style: null });
    } else if (m[7]) {
      out.push({ text: full, cls: "tok-ok", style: null });
    } else if (m[8] && m[9]) {
      const protoPrefix = full.slice(0, 4);
      out.push({ text: protoPrefix, cls: "tok-muted", style: null });
      out.push({ text: m[8], cls: "tok-host", style: null });
      out.push({ text: `:${m[9]}`, cls: "tok-port", style: null });
    } else if (m[10] && m[11]) {
      out.push({ text: m[10], cls: "tok-host", style: null });
      out.push({ text: `:${m[11]}`, cls: "tok-port", style: null });
    } else if (m[12]) {
      out.push({ text: full, cls: "tok-muted", style: null });
    } else {
      out.push({ text: full, cls: "tok-time", style: null });
    }

    lastIdx = tokenRe.lastIndex;
  }

  if (lastIdx < line.length) {
    out.push({ text: line.slice(lastIdx), cls: "tok-muted", style: null });
  }
  return out;
}

function getApiToken() {
  const meta = document.querySelector('meta[name="pr-token"]');
  return meta ? meta.getAttribute("content") || "" : "";
}

async function apiFetch(path, options = {}) {
  const headers = {
    "X-Api-Token": getApiToken(),
    ...(options.headers || {}),
  };
  if (options.body && typeof options.body !== "string") {
    headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(options.body);
  }
  const resp = await fetch(path, { ...options, headers });
  const data = await resp.json().catch(() => ({ ok: false, error: `HTTP ${resp.status}` }));
  if (!resp.ok || data.ok === false) {
    throw new Error(data.error || data.message || `HTTP ${resp.status}`);
  }
  return data;
}

createApp({
  setup() {
    const i18n = window.NodeFlowI18n || {
      SUPPORTED_LANGUAGES: [{ code: "ru", short: "RU", label: "Русский", rtl: false }],
      isRtl: () => false,
      t: (_l, k) => k,
    };

    const tab = ref("ports");
    const language = ref("ru");
    const themePref = ref("neon");
    const resolvedTheme = ref("neon");
    const supportedLanguages = i18n.SUPPORTED_LANGUAGES;
    const themeOptions = THEME_OPTIONS;

    const ports = ref([]);
    const profiles = ref([]);
    const subscriptions = ref([]);
    const nextFreePort = ref(10801);
    const engine = ref({
      running: false,
      engine_kind: "xray",
      engine_version: "Xray",
      pid: null,
      active_ports: [],
      last_error: null,
    });
    const appInfo = ref({
      name: "NodeFlowPC",
      subtitle: "Proxy Client",
      title: "NodeFlowPC — Proxy Client",
      version: "1.1.10-beta",
      platform: "Python + Vue 3",
      frozen: false,
      repo: "gryuser/nodeflowpc",
      lan_ip: null,
    });
    const updateInfo = ref(null);
    const settings = ref({
      autostart: false,
      theme: "neon",
      language: "ru",
      core_engine: "xray",
      utls_fingerprint: "ios",
      sync_enabled: true,
      sync_interval_min: 5,
      health_check_enabled: true,
      health_check_interval_min: 5,
      has_bot_token: false,
      tg_bot_token_masked: "",
      tg_chat_id: "",
      base_port: 10801,
      allow_lan: false,
      update_repo: "gryuser/nodeflowpc",
      auto_check_updates: true,
      ports_hint_dismissed: true,
    });
    const settingsForm = reactive({
      autostart: false,
      theme: "neon",
      language: "ru",
      core_engine: "xray",
      utls_fingerprint: "ios",
      sync_enabled: true,
      sync_interval_min: 5,
      health_check_enabled: true,
      health_check_interval_min: 5,
      tg_bot_token: "",
      tg_chat_id: "",
      base_port: 10801,
      allow_lan: false,
      update_repo: "gryuser/nodeflowpc",
      auto_check_updates: true,
    });
    let settingsInitialized = false;

    const busy = reactive({
      engine: false,
      sync: false,
      check: false,
      pingAll: false,
      addLinks: false,
      addSub: false,
      settings: false,
      tgTest: false,
      updateCheck: false,
      updateInstall: false,
      updateApply: false,
    });
    const checkingSlotIds = reactive({});
    const pingingProfileIds = reactive({});

    // Modals & Popovers
    const newSub = reactive({ name: "", url: "" });
    const subAddMode = ref("url");
    const inlineLinksText = ref("");
    const subUrlInputEl = ref(null);
    const addModal = reactive({ open: false, text: "" });
    const slotModal = reactive({
      open: false,
      id: "",
      port: 10801,
      label: "",
      profile_id: "",
      allow_lan: false,
      lan_auth_enabled: false,
      lan_user: "",
      lan_pass: "",
      show_lan_pass: false,
    });
    const assignModal = reactive({ open: false, profile: null });
    const renameModal = reactive({ open: false, kind: "profile", id: "", name: "" });
    const updateModal = reactive({ open: false });
    const qrModal = reactive({ open: false, title: "", link: "", svg: "" });
    let modalBackdropDown = false;

    function onModalBackdropDown(ev) {
      modalBackdropDown = ev.button === 0 && ev.target === ev.currentTarget;
    }

    function onModalBackdropUp(ev, modalObj) {
      const shouldClose = modalBackdropDown && ev.target === ev.currentTarget;
      modalBackdropDown = false;
      if (shouldClose && modalObj) {
        modalObj.open = false;
      }
    }

    const ctxMenu = reactive({ visible: false, kind: "slot", x: 0, y: 0, item: null });
    const ctxMenuEl = ref(null);
    const srvPicker = reactive({ visible: false, x: 0, y: 0, slot: null, query: "" });
    const srvPickerEl = ref(null);

    // Drag & Drop for both Ports & Profiles
    const slotDrag = reactive({ sourceId: "", overId: "", position: "before" });
    const drag = reactive({ sourceId: "", overId: "", position: "before" });
    let lastMouseDownInteractive = false;

    // Live Logs
    const logEntries = ref([]);
    let lastLogSeq = 0;
    const logPortFilter = ref("");
    const logTextFilter = ref("");
    const logAutoScroll = ref(true);
    const logPaused = ref(false);
    const dockCollapsed = ref(false);
    const dockHeight = ref(210);
    const dockLogEl = ref(null);
    const fullLogEl = ref(null);

    const toasts = ref([]);
    let toastSeq = 0;
    let systemColorMq = null;

    // ------------------------------------------------------------------
    // I18N & THEMES (5 LANGUAGES + 4 THEMES)
    // ------------------------------------------------------------------
    function t(key, vars = null) {
      return i18n.t(language.value, key, vars);
    }

    function applyLanguage(langCode) {
      const valid = supportedLanguages.some((l) => l.code === langCode) ? langCode : "ru";
      language.value = valid;
      settingsForm.language = valid;
      document.documentElement.lang = valid;
      document.documentElement.dir = i18n.isRtl(valid) ? "rtl" : "ltr";
    }

    function resolveThemeMode(pref) {
      if (pref === "light") return "light";
      if (pref === "dark") return "dark";
      if (pref === "classic") return "classic";
      if (pref === "system") {
        const prefersDark =
          typeof window.matchMedia === "function" &&
          window.matchMedia("(prefers-color-scheme: dark)").matches;
        return prefersDark ? "dark" : "light";
      }
      return "neon";
    }

    function applyTheme(pref) {
      const validPref = ["neon", "light", "dark", "classic", "system"].includes(pref) ? pref : "neon";
      themePref.value = validPref;
      settingsForm.theme = validPref;
      const actual = resolveThemeMode(validPref);
      const changed = resolvedTheme.value !== actual;
      resolvedTheme.value = actual;
      document.body.setAttribute("data-theme", actual);
      if (changed && logEntries.value.length > 0) {
        logEntries.value = logEntries.value.map((e) => ({
          ...e,
          tokens: tokenizeLogLine(e.text, actual),
        }));
      }
    }

    function onSystemThemeChange() {
      if (themePref.value === "system") {
        applyTheme("system");
      }
    }

    async function setLanguage(langCode) {
      applyLanguage(langCode);
      try {
        await apiFetch("/api/settings", { method: "POST", body: { language: language.value } });
        settings.value.language = language.value;
      } catch (err) {
        notify(err.message, "err");
      }
    }

    async function setTheme(pref) {
      applyTheme(pref);
      try {
        await apiFetch("/api/settings", { method: "POST", body: { theme: themePref.value } });
        settings.value.theme = themePref.value;
      } catch (err) {
        notify(err.message, "err");
      }
    }

    async function dismissPortsHint() {
      settings.value.ports_hint_dismissed = true;
      try {
        await apiFetch("/api/settings", { method: "POST", body: { ports_hint_dismissed: true } });
      } catch (err) {
        notify(err.message, "err");
      }
    }

    async function cycleTheme() {
      const order = ["neon", "light", "dark", "classic", "system"];
      const idx = order.indexOf(themePref.value);
      const next = order[(idx + 1) % order.length];
      await setTheme(next);
    }

    const themeIcon = computed(() => {
      const item = THEME_OPTIONS.find((x) => x.id === themePref.value);
      return item ? item.icon : "⚡";
    });

    const themeCycleTooltip = computed(() => {
      const item = THEME_OPTIONS.find((x) => x.id === themePref.value) || THEME_OPTIONS[0];
      return t("tooltip_theme_cycle", { current: t(item.labelKey) });
    });

    function notify(text, kind = "ok") {
      const id = ++toastSeq;
      toasts.value.push({ id, text, kind });
      setTimeout(() => {
        toasts.value = toasts.value.filter((item) => item.id !== id);
      }, 3200);
    }

    async function copyText(value, message = null) {
      const msg = message || t("toast_copied");
      try {
        await navigator.clipboard.writeText(value);
        notify(msg, "ok");
      } catch {
        const ta = document.createElement("textarea");
        ta.value = value;
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
        notify(msg, "ok");
      }
    }

    const hasOpenPopover = computed(
      () => (ctxMenu.visible && ctxMenu.item) || (srvPicker.visible && srvPicker.slot)
    );

    const enabledPortsCount = computed(
      () => ports.value.filter((s) => s.enabled && s.port && s.profile_id).length
    );

    const pingBtnDisabled = computed(() => {
      if (tab.value === "profiles") {
        return busy.pingAll || profiles.value.length === 0;
      }
      return busy.check || !engine.value.running;
    });

    async function checkPingSmart() {
      if (tab.value === "profiles") {
        await pingProfiles();
        return;
      }
      await checkSlots();
    }

    function openAddLinkSection() {
      closeAllPopovers();
      tab.value = "subs";
      nextTick(() => {
        if (subAddMode.value === "url" && subUrlInputEl.value) {
          subUrlInputEl.value.focus();
        }
      });
    }

    const engineDotClass = computed(() => {
      if (!engine.value.running) return "";
      if (engine.value.last_error) return "err";
      const anyDown = ports.value.some((s) => s.enabled && s.last_check && s.last_check.ok === false);
      return anyDown ? "err" : "ok";
    });

    const knownPorts = computed(() => {
      const set = new Set();
      for (const s of ports.value) {
        if (s.port) set.add(Number(s.port));
      }
      for (const pt of engine.value.active_ports || []) {
        set.add(Number(pt));
      }
      return Array.from(set).sort((a, b) => a - b);
    });

    const activePortBadges = computed(() => {
      if (!engine.value.running) return [];
      const activeSet = new Set((engine.value.active_ports || []).map(Number));
      return ports.value
        .filter((s) => s.enabled && s.port && s.profile_id && activeSet.has(Number(s.port)))
        .map((s) => {
          const cc = slotCountryCode(s);
          return {
            id: s.id,
            port: s.port,
            label: cc || stripEmoji(s.profile_name || s.label).slice(0, 10),
            color: colorForPort(s.port, resolvedTheme.value),
          };
        });
    });

    const filteredPickerProfiles = computed(() => {
      const q = (srvPicker.query || "").trim().toLowerCase();
      if (!q) return profiles.value;
      return profiles.value.filter((p) => {
        const txt = `${p.name} ${p.match_key || ""} ${p.protocol || ""} ${p.server || ""} ${p.source_name || ""}`.toLowerCase();
        return txt.includes(q);
      });
    });

    const filteredLogs = computed(() => {
      const pFilter = logPortFilter.value.trim();
      const qFilter = logTextFilter.value.trim().toLowerCase();
      if (!pFilter && !qFilter) return logEntries.value;
      return logEntries.value.filter((entry) => {
        const txt = entry.text;
        if (pFilter && !txt.includes(pFilter)) return false;
        if (qFilter && !txt.toLowerCase().includes(qFilter)) return false;
        return true;
      });
    });

    function applySnapshot(d, syncSettingsForm = false) {
      if (!d) return;
      ports.value = d.ports || [];
      profiles.value = d.profiles || [];
      subscriptions.value = d.subscriptions || [];
      engine.value = d.engine || engine.value;
      nextFreePort.value = d.next_free_port || 10801;
      settings.value = d.settings || settings.value;
      if (d.app_info) appInfo.value = d.app_info;
      if (d.update_info) updateInfo.value = d.update_info;

      // Keep open popover references fresh across 4s background polling
      if (srvPicker.visible && srvPicker.slot) {
        const freshSlot = ports.value.find((s) => s.id === srvPicker.slot.id);
        if (freshSlot) {
          srvPicker.slot = freshSlot;
        } else {
          srvPicker.visible = false;
          srvPicker.slot = null;
        }
      }
      if (ctxMenu.visible && ctxMenu.item) {
        const srcList = ctxMenu.kind === "slot" ? ports.value : profiles.value;
        const freshItem = srcList.find((x) => x.id === ctxMenu.item.id);
        if (freshItem) {
          ctxMenu.item = freshItem;
        } else {
          ctxMenu.visible = false;
          ctxMenu.item = null;
        }
      }

      if (!settingsInitialized || syncSettingsForm) {
        applyTheme(settings.value.theme || "neon");
        applyLanguage(settings.value.language || "ru");
        settingsForm.autostart = Boolean(settings.value.autostart);
        settingsForm.core_engine = settings.value.core_engine || "xray";
        settingsForm.utls_fingerprint = settings.value.utls_fingerprint || "ios";
        settingsForm.sync_enabled = Boolean(settings.value.sync_enabled);
        settingsForm.sync_interval_min = Number(settings.value.sync_interval_min || 5);
        settingsForm.health_check_enabled = Boolean(settings.value.health_check_enabled);
        settingsForm.health_check_interval_min = Number(settings.value.health_check_interval_min || 5);
        settingsForm.tg_chat_id = settings.value.tg_chat_id || "";
        settingsForm.base_port = Number(settings.value.base_port || 10801);
        settingsForm.allow_lan = Boolean(settings.value.allow_lan);
        settingsForm.tg_bot_token = "";
        settingsForm.update_repo = settings.value.update_repo || appInfo.value.repo || "gryuser/nodeflowpc";
        settingsForm.auto_check_updates = Boolean(settings.value.auto_check_updates);
        settingsInitialized = true;
      }
    }

    async function loadState(syncSettingsForm = false) {
      if (drag.sourceId || slotDrag.sourceId) return;
      try {
        const res = await apiFetch("/api/state");
        applySnapshot(res.data, syncSettingsForm);
      } catch (err) {
        console.error("loadState error:", err);
      }
    }

    // Live logs polling
    function scrollLogViews() {
      if (!logAutoScroll.value) return;
      nextTick(() => {
        if (dockLogEl.value) dockLogEl.value.scrollTop = dockLogEl.value.scrollHeight;
        if (fullLogEl.value) fullLogEl.value.scrollTop = fullLogEl.value.scrollHeight;
      });
    }

    async function pollLogs(forceReset = false) {
      if (logPaused.value && !forceReset) return;
      try {
        const after = forceReset ? 0 : lastLogSeq;
        const res = await apiFetch(`/api/logs?after=${after}`);
        if (res.engine_version) engine.value.engine_version = res.engine_version;
        if (typeof res.running === "boolean") engine.value.running = res.running;
        if (forceReset) {
          logEntries.value = (res.items || []).map((it) => ({
            seq: it.seq,
            text: it.text,
            tokens: tokenizeLogLine(it.text, resolvedTheme.value),
          }));
          lastLogSeq = Number(res.seq || 0);
          scrollLogViews();
          return;
        }
        if (res.total === 0 && logEntries.value.length > 0) {
          logEntries.value = [];
          lastLogSeq = Number(res.seq || 0);
          return;
        }
        const incoming = res.items || [];
        if (incoming.length > 0) {
          for (const it of incoming) {
            logEntries.value.push({
              seq: it.seq,
              text: it.text,
              tokens: tokenizeLogLine(it.text, resolvedTheme.value),
            });
          }
          if (logEntries.value.length > 500) {
            logEntries.value.splice(0, logEntries.value.length - 500);
          }
          lastLogSeq = Number(res.seq || lastLogSeq);
          scrollLogViews();
        }
      } catch {}
    }

    async function clearLogs() {
      try {
        const res = await apiFetch("/api/logs/clear", { method: "POST", body: {} });
        logEntries.value = [];
        lastLogSeq = Number(res.seq || lastLogSeq);
        notify(t("toast_logs_cleared"));
      } catch (err) {
        notify(err.message, "err");
      }
    }

    function copyVisibleLogs() {
      const txt = filteredLogs.value.map((e) => e.text).join("\n");
      copyText(txt || "", t("toast_logs_copied", { count: filteredLogs.value.length }));
    }

    // Resizable bottom dock height
    let resizeStartY = 0;
    let resizeStartH = 210;
    function startDockResize(ev) {
      ev.preventDefault();
      resizeStartY = ev.clientY;
      resizeStartH = dockHeight.value;
      window.addEventListener("mousemove", onDockResizeMove);
      window.addEventListener("mouseup", stopDockResize);
    }
    function onDockResizeMove(ev) {
      const delta = resizeStartY - ev.clientY;
      const maxH = Math.max(240, Math.floor(window.innerHeight * 0.62));
      dockHeight.value = Math.max(110, Math.min(maxH, resizeStartH + delta));
    }
    function stopDockResize() {
      window.removeEventListener("mousemove", onDockResizeMove);
      window.removeEventListener("mouseup", stopDockResize);
    }

    // Engine start/stop
    async function engineAction(action) {
      busy.engine = true;
      try {
        await apiFetch(`/api/engine/${action}`, { method: "POST", body: {} });
        await loadState();
        await pollLogs(false);
        notify(action === "stop" ? t("toast_core_stopped") : t("toast_core_started"));
      } catch (err) {
        notify(err.message, "err");
      } finally {
        busy.engine = false;
      }
    }

    // ------------------------------------------------------------------
    // PORTS (SOCKETS) ACTIONS
    // ------------------------------------------------------------------
    function generateLanPassword(length = 16) {
      const alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789";
      let out = "";
      if (window.crypto && typeof window.crypto.getRandomValues === "function") {
        const buf = new Uint32Array(length);
        window.crypto.getRandomValues(buf);
        for (let i = 0; i < length; i++) {
          out += alphabet[buf[i] % alphabet.length];
        }
      } else {
        for (let i = 0; i < length; i++) {
          out += alphabet[Math.floor(Math.random() * alphabet.length)];
        }
      }
      slotModal.lan_pass = out;
      if (!slotModal.lan_user.trim()) slotModal.lan_user = "nodeflow";
    }

    const firewallOpening = ref(false);

    async function openPortInFirewall() {
      const port = Number(slotModal.port || nextFreePort.value || 0);
      if (!port || port < 1 || port > 65535) {
        notify(t("toast_firewall_invalid_port"), "err");
        return;
      }
      firewallOpening.value = true;
      try {
        const res = await api("/api/port/firewall", { port });
        if (res.already_open && res.platform === "macos") {
          notify(t("toast_firewall_macos_off"));
        } else {
          notify(t("toast_firewall_opened", { port }));
        }
      } catch (e) {
        notify(e.message, "err");
      } finally {
        firewallOpening.value = false;
      }
    }

    function onLanAuthToggle() {
      if (slotModal.lan_auth_enabled) {
        if (!slotModal.lan_user.trim()) slotModal.lan_user = "nodeflow";
        if (!slotModal.lan_pass.trim()) generateLanPassword();
      }
    }

    function openSlotModal(slot) {
      closeAllPopovers();
      slotModal.show_lan_pass = false;
      if (slot) {
        slotModal.id = slot.id;
        slotModal.port = slot.port;
        slotModal.label = slot.label || "";
        slotModal.profile_id = slot.profile_id || "";
        slotModal.allow_lan = Boolean(slot.allow_lan);
        slotModal.lan_auth_enabled = Boolean(slot.lan_auth_enabled);
        slotModal.lan_user = slot.lan_user || "";
        slotModal.lan_pass = slot.lan_pass || "";
      } else {
        slotModal.id = "";
        slotModal.port = nextFreePort.value;
        slotModal.label = "";
        // Empty by default so user can create an unplugged socket immediately!
        slotModal.profile_id = "";
        slotModal.allow_lan = false;
        slotModal.lan_auth_enabled = false;
        slotModal.lan_user = "";
        slotModal.lan_pass = "";
      }
      slotModal.open = true;
    }

    async function submitSlotModal() {
      const isLanEffective = Boolean(slotModal.allow_lan || settings.value.allow_lan);
      if (isLanEffective && slotModal.lan_auth_enabled && (!slotModal.lan_user.trim() || !slotModal.lan_pass.trim())) {
        notify(t("toast_lan_auth_required"), "err");
        return;
      }
      try {
        if (slotModal.id) {
          const res = await apiFetch("/api/port/update", {
            method: "POST",
            body: {
              id: slotModal.id,
              port: Number(slotModal.port),
              label: slotModal.label,
              allow_lan: Boolean(slotModal.allow_lan),
              lan_auth_enabled: Boolean(slotModal.lan_auth_enabled),
              lan_user: (slotModal.lan_user || "").trim(),
              lan_pass: (slotModal.lan_pass || "").trim(),
            },
          });
          applySnapshot(res.data);
          notify(t("toast_port_updated", { port: slotModal.port }));
        } else {
          const hasProf = Boolean(slotModal.profile_id);
          const res = await apiFetch("/api/port/add", {
            method: "POST",
            body: {
              port: Number(slotModal.port),
              label: slotModal.label,
              profile_id: hasProf ? slotModal.profile_id : null,
              enabled: hasProf,
              allow_lan: Boolean(slotModal.allow_lan),
              lan_auth_enabled: Boolean(slotModal.lan_auth_enabled),
              lan_user: (slotModal.lan_user || "").trim(),
              lan_pass: (slotModal.lan_pass || "").trim(),
            },
          });
          applySnapshot(res.data);
          notify(t("toast_port_added", { port: slotModal.port }));
        }
        slotModal.open = false;
      } catch (err) {
        notify(err.message, "err");
      }
    }

    function isSlotLan(slot) {
      return Boolean((slot && slot.allow_lan) || settings.value.allow_lan);
    }

    function isSlotLanAuth(slot) {
      return Boolean(
        isSlotLan(slot) &&
          slot &&
          slot.lan_auth_enabled &&
          String(slot.lan_user || "").trim() &&
          String(slot.lan_pass || "").trim()
      );
    }

    function slotListenHost(slot) {
      return isSlotLan(slot) ? "0.0.0.0" : "127.0.0.1";
    }

    function slotCopyHost(slot) {
      if (isSlotLan(slot) && appInfo.value.lan_ip) {
        return `${appInfo.value.lan_ip}:${slot.port}`;
      }
      return `127.0.0.1:${slot.port}`;
    }

    function slotLanShareLink(slot) {
      if (!slot) return "";
      const host = appInfo.value.lan_ip || "127.0.0.1";
      const remark = encodeURIComponent(slot.label || `Port ${slot.port}`);
      if (isSlotLanAuth(slot)) {
        const u = encodeURIComponent(String(slot.lan_user).trim());
        const p = encodeURIComponent(String(slot.lan_pass).trim());
        return `socks5://${u}:${p}@${host}:${slot.port}#${remark}`;
      }
      return `socks5://${host}:${slot.port}#${remark}`;
    }

    function openLanQrModal(slot) {
      const link = slotLanShareLink(slot);
      if (!link) return;
      try {
        const svg = window.NodeFlowQR ? window.NodeFlowQR.toSvg(link, 4) : "";
        qrModal.title = `${slot.label || `Port ${slot.port}`} (:${slot.port})`;
        qrModal.link = link;
        qrModal.svg = svg;
        qrModal.open = true;
      } catch (e) {
        notify(e.message || "QR error", "err");
      }
    }

    function copyQrLink() {
      if (!qrModal.link) return;
      copyText(qrModal.link, t("toast_lan_link_copied"));
    }

    function copyLanShareLink(slot) {
      const link = slotLanShareLink(slot);
      if (!link) return;
      copyText(link, t("toast_lan_link_copied"));
    }

    function openServerPickerAtElement(btnEl, slot) {
      ctxMenu.visible = false;
      ctxMenu.item = null;
      const rect = btnEl.getBoundingClientRect();
      const ddW = 300;
      const ddH = Math.min(350, Math.max(150, (profiles.value.length + 1) * 40 + 54));
      let x = rect.left;
      let y = rect.bottom + 4;
      if (x + ddW > window.innerWidth - 8) x = Math.max(8, window.innerWidth - ddW - 8);
      if (y + ddH > window.innerHeight - 8) y = Math.max(8, rect.top - ddH - 4);
      srvPicker.x = x;
      srvPicker.y = y;
      srvPicker.slot = slot;
      srvPicker.query = "";
      srvPicker.visible = true;
      nextTick(() => {
        const el = srvPickerEl.value;
        if (!el) return;
        const r = el.getBoundingClientRect();
        if (r.right > window.innerWidth - 8) srvPicker.x = Math.max(8, window.innerWidth - r.width - 8);
        if (r.bottom > window.innerHeight - 8) srvPicker.y = Math.max(8, rect.top - r.height - 4);
      });
    }

    function openServerPicker(ev, slot) {
      openServerPickerAtElement(ev.currentTarget, slot);
    }

    async function toggleSlot(slot, ev = null) {
      if (!slot.enabled && !slot.profile_id) {
        if (ev && ev.target) ev.target.checked = false;
        notify(t("toast_pick_server_first"), "err");
        const btn = document.querySelector(`[data-slot-picker="${slot.id}"]`);
        if (btn) openServerPickerAtElement(btn, slot);
        return;
      }
      try {
        const nextEnabled = !slot.enabled;
        const res = await apiFetch("/api/port/update", {
          method: "POST",
          body: { id: slot.id, enabled: nextEnabled },
        });
        applySnapshot(res.data);
        notify(nextEnabled ? t("toast_port_on", { port: slot.port }) : t("toast_port_off", { port: slot.port }));
      } catch (err) {
        await loadState();
        notify(err.message, "err");
      }
    }

    async function deleteSlot(slot) {
      if (!confirm(t("confirm_delete_port", { port: slot.port, label: slot.label }))) return;
      try {
        const res = await apiFetch("/api/port/delete", {
          method: "POST",
          body: { id: slot.id },
        });
        applySnapshot(res.data);
        notify(t("toast_port_deleted", { port: slot.port }));
      } catch (err) {
        notify(err.message, "err");
      }
    }

    async function selectServerForSlot(slot, prof) {
      closeAllPopovers();
      if (!slot || !prof) return;
      try {
        const res = await apiFetch("/api/port/update", {
          method: "POST",
          body: { id: slot.id, profile_id: prof.id, enabled: true },
        });
        applySnapshot(res.data);
        notify(t("toast_port_switched", { port: slot.port, name: displayName(prof) }));
      } catch (err) {
        notify(err.message, "err");
      }
    }

    async function clearServerForSlot(slot) {
      closeAllPopovers();
      if (!slot) return;
      try {
        const res = await apiFetch("/api/port/update", {
          method: "POST",
          body: { id: slot.id, profile_id: null, enabled: false },
        });
        applySnapshot(res.data);
        notify(t("toast_port_cleared", { port: slot.port }));
      } catch (err) {
        notify(err.message, "err");
      }
    }

    async function checkSlots(slotId = null) {
      if (slotId) {
        checkingSlotIds[slotId] = true;
      } else {
        busy.check = true;
        ports.value.filter((s) => s.enabled && s.profile_id).forEach((s) => (checkingSlotIds[s.id] = true));
      }
      try {
        const res = await apiFetch("/api/port/check", {
          method: "POST",
          body: slotId ? { id: slotId } : {},
        });
        await loadState();
        const checked = res.checked || [];
        const okCount = checked.filter((c) => c.ok).length;
        notify(t("toast_check_done", { ok: okCount, total: checked.length }), okCount === checked.length ? "ok" : "err");
      } catch (err) {
        notify(err.message, "err");
      } finally {
        if (slotId) {
          checkingSlotIds[slotId] = false;
        } else {
          busy.check = false;
          Object.keys(checkingSlotIds).forEach((k) => (checkingSlotIds[k] = false));
        }
      }
    }

    // ------------------------------------------------------------------
    // PROFILES ACTIONS
    // ------------------------------------------------------------------
    function openAddModal() {
      addModal.text = "";
      addModal.open = true;
    }

    async function submitAddLinks() {
      busy.addLinks = true;
      try {
        const res = await apiFetch("/api/profile/add", {
          method: "POST",
          body: { links: addModal.text },
        });
        addModal.open = false;
        await loadState();
        notify(t("toast_links_added", { count: res.added }));
      } catch (err) {
        notify(err.message, "err");
      } finally {
        busy.addLinks = false;
      }
    }

    async function submitInlineLinks() {
      const raw = inlineLinksText.value.trim();
      if (!raw) return;
      busy.addLinks = true;
      try {
        const res = await apiFetch("/api/profile/add", {
          method: "POST",
          body: { links: raw },
        });
        inlineLinksText.value = "";
        await loadState();
        notify(t("toast_links_added", { count: res.added }));
      } catch (err) {
        notify(err.message, "err");
      } finally {
        busy.addLinks = false;
      }
    }

    function openAssignModal(prof) {
      closeAllPopovers();
      assignModal.profile = prof;
      assignModal.open = true;
    }

    async function assignProfileToExistingSlot(prof, slot) {
      assignModal.open = false;
      await selectServerForSlot(slot, prof);
    }

    async function createNewSlotForProfile(prof) {
      assignModal.open = false;
      try {
        const res = await apiFetch("/api/port/add", {
          method: "POST",
          body: {
            port: nextFreePort.value,
            label: displayName(prof),
            profile_id: prof.id,
            enabled: true,
          },
        });
        applySnapshot(res.data);
        notify(t("toast_slot_created", { port: res.slot.port, name: displayName(prof) }));
        tab.value = "ports";
      } catch (err) {
        notify(err.message, "err");
      }
    }

    function openRenameProfileModal(prof) {
      closeAllPopovers();
      renameModal.kind = "profile";
      renameModal.id = prof.id;
      renameModal.name = prof.name;
      renameModal.open = true;
    }

    function openRenameSubModal(sub) {
      closeAllPopovers();
      renameModal.kind = "subscription";
      renameModal.id = sub.id;
      renameModal.name = sub.name;
      renameModal.open = true;
    }

    async function submitRenameProfile() {
      try {
        if (renameModal.kind === "subscription") {
          await apiFetch("/api/subscription/rename", {
            method: "POST",
            body: { id: renameModal.id, name: renameModal.name },
          });
          renameModal.open = false;
          await loadState();
          notify(t("toast_sub_renamed"));
          return;
        }
        await apiFetch("/api/profile/update", {
          method: "POST",
          body: { id: renameModal.id, name: renameModal.name },
        });
        renameModal.open = false;
        await loadState();
        notify(t("toast_profile_renamed"));
      } catch (err) {
        notify(err.message, "err");
      }
    }

    async function deleteProfile(p) {
      if (!confirm(t("confirm_delete_profile", { name: displayName(p) }))) return;
      try {
        await apiFetch("/api/profile/update", {
          method: "POST",
          body: { id: p.id, action: "delete" },
        });
        await loadState();
        notify(t("toast_profile_deleted", { name: displayName(p) }));
      } catch (err) {
        notify(err.message, "err");
      }
    }

    async function pingProfiles(profileId = null) {
      if (profileId) {
        pingingProfileIds[profileId] = true;
      } else {
        busy.pingAll = true;
        profiles.value.forEach((p) => (pingingProfileIds[p.id] = true));
      }
      try {
        const res = await apiFetch("/api/profile/ping", {
          method: "POST",
          body: profileId ? { id: profileId } : {},
        });
        await loadState();
        const checked = res.checked || [];
        const okCount = checked.filter((c) => c.ok).length;
        notify(t("toast_ping_done", { ok: okCount, total: checked.length }), okCount === checked.length ? "ok" : "err");
      } catch (err) {
        notify(err.message, "err");
      } finally {
        if (profileId) {
          pingingProfileIds[profileId] = false;
        } else {
          busy.pingAll = false;
          Object.keys(pingingProfileIds).forEach((k) => (pingingProfileIds[k] = false));
        }
      }
    }

    // ------------------------------------------------------------------
    // SUBSCRIPTIONS & SETTINGS
    // ------------------------------------------------------------------
    async function addSubscription() {
      const rawUrl = (newSub.url || "").trim();
      if (!rawUrl) return;
      if (/^(vless|vmess|trojan|ss|socks|socks5|hy2|hysteria2|tuic):\/\//i.test(rawUrl)) {
        busy.addSub = true;
        try {
          const res = await apiFetch("/api/profile/add", {
            method: "POST",
            body: { links: rawUrl },
          });
          newSub.name = "";
          newSub.url = "";
          await loadState();
          notify(t("toast_links_added", { count: res.added }));
        } catch (err) {
          notify(err.message, "err");
        } finally {
          busy.addSub = false;
        }
        return;
      }
      busy.addSub = true;
      try {
        await apiFetch("/api/subscription/add", {
          method: "POST",
          body: { name: (newSub.name || "").trim(), url: rawUrl },
        });
        newSub.name = "";
        newSub.url = "";
        await loadState();
        notify(t("toast_sub_added"));
      } catch (err) {
        notify(err.message, "err");
      } finally {
        busy.addSub = false;
      }
    }

    async function syncSubs(subId = null) {
      busy.sync = true;
      try {
        const res = await apiFetch("/api/subscription/sync", {
          method: "POST",
          body: subId ? { id: subId } : {},
        });
        await loadState();
        const items = (res.sync && res.sync.results) || [];
        const failed = items.filter((i) => !i.ok);
        if (failed.length) {
          notify(t("toast_sub_sync_err", { err: failed[0].error }), "err");
        } else {
          notify(res.sync && res.sync.restarted ? t("toast_sub_updated_restarted") : t("toast_sub_updated"));
        }
      } catch (err) {
        notify(err.message, "err");
      } finally {
        busy.sync = false;
      }
    }

    async function deleteSub(s) {
      if (!confirm(t("confirm_delete_sub", { name: s.name }))) return;
      try {
        await apiFetch("/api/subscription/delete", {
          method: "POST",
          body: { id: s.id, remove_profiles: true },
        });
        await loadState();
        notify(t("toast_sub_deleted", { name: s.name }));
      } catch (err) {
        notify(err.message, "err");
      }
    }

    async function saveSettings() {
      busy.settings = true;
      try {
        const payload = { ...settingsForm, language: language.value, theme: themePref.value };
        if (!payload.tg_bot_token) delete payload.tg_bot_token;
        await apiFetch("/api/settings", { method: "POST", body: payload });
        applyTheme(themePref.value);
        applyLanguage(language.value);
        await loadState(true);
        notify(t("toast_settings_saved"));
      } catch (err) {
        notify(err.message, "err");
      } finally {
        busy.settings = false;
      }
    }

    async function testTelegram() {
      busy.tgTest = true;
      try {
        const payload = {
          action: "test_telegram",
          tg_chat_id: settingsForm.tg_chat_id,
        };
        if (settingsForm.tg_bot_token) payload.tg_bot_token = settingsForm.tg_bot_token;
        const res = await apiFetch("/api/settings", { method: "POST", body: payload });
        await loadState(true);
        notify(t("toast_tg_res", { msg: res.message || "OK" }));
      } catch (err) {
        notify(err.message, "err");
      } finally {
        busy.tgTest = false;
      }
    }

    // ------------------------------------------------------------------
    // UPDATES (GITHUB RELEASES)
    // ------------------------------------------------------------------
    function formatBytes(bytes) {
      const n = Number(bytes || 0);
      if (!n || n <= 0) return "";
      if (n >= 1024 * 1024) return `${(n / (1024 * 1024)).toFixed(1)} ${t("unit_mb")}`;
      if (n >= 1024) return `${Math.round(n / 1024)} ${t("unit_kb")}`;
      return `${n} ${t("unit_b")}`;
    }

    function openUpdateModal() {
      closeAllPopovers();
      updateModal.open = true;
    }

    async function checkUpdates(openModalAfter = false) {
      if (openModalAfter) {
        closeAllPopovers();
        updateModal.open = true;
      }
      busy.updateCheck = true;
      try {
        const res = await apiFetch("/api/update/check", {
          method: "POST",
          body: {},
        });
        updateInfo.value = res.update_info || null;
        if (updateInfo.value) {
          const st = updateInfo.value.status;
          if (st === "update_available") {
            notify(t("toast_upd_avail", { ver: updateInfo.value.latest_version }), "ok");
          } else if (st === "up_to_date") {
            notify(t("toast_upd_latest", { ver: appInfo.value.version }), "ok");
          } else if (st === "not_published") {
            notify(t("modal_upd_not_pub"), "ok");
          } else {
            notify(updateInfo.value.message || t("modal_upd_err"), "err");
          }
        }
      } catch (err) {
        notify(err.message, "err");
      } finally {
        busy.updateCheck = false;
      }
    }

    async function downloadUpdate() {
      if (!updateInfo.value || !updateInfo.value.download_url) return;
      busy.updateInstall = true;
      try {
        const res = await apiFetch("/api/update/download", {
          method: "POST",
          body: { download_url: updateInfo.value.download_url },
        });
        if (res.update_info) {
          updateInfo.value = res.update_info;
        } else if (updateInfo.value) {
          updateInfo.value = { ...updateInfo.value, staged: true };
        }
        notify(t("toast_upd_ready_restart", { ver: updateInfo.value?.latest_version || "" }), "ok");
      } catch (err) {
        notify(err.message, "err");
      } finally {
        busy.updateInstall = false;
      }
    }

    async function applyUpdate() {
      busy.updateApply = true;
      try {
        const res = await apiFetch("/api/update/apply", {
          method: "POST",
          body: {},
        });
        notify(res.message || t("btn_restarting_update"), "ok");
      } catch (err) {
        notify(err.message, "err");
        busy.updateApply = false;
      }
    }

    async function installUpdate() {
      return downloadUpdate();
    }

    // ------------------------------------------------------------------
    // POPOVER & CONTEXT MENU (3-LAYER BULLETPROOF DISMISS)
    // ------------------------------------------------------------------
    function positionMenu(ev, estW, estH) {
      const vw = window.innerWidth;
      const vh = window.innerHeight;
      ctxMenu.x = Math.max(8, Math.min(ev.clientX, vw - estW - 8));
      ctxMenu.y = Math.max(8, Math.min(ev.clientY, vh - estH - 8));
      nextTick(() => {
        const el = ctxMenuEl.value;
        if (!el) return;
        const r = el.getBoundingClientRect();
        if (r.right > window.innerWidth - 8) ctxMenu.x = Math.max(8, window.innerWidth - r.width - 8);
        if (r.bottom > window.innerHeight - 8) ctxMenu.y = Math.max(8, window.innerHeight - r.height - 8);
      });
    }

    function openSlotCtxMenu(ev, slot) {
      srvPicker.visible = false;
      srvPicker.slot = null;
      ctxMenu.kind = "slot";
      ctxMenu.item = slot;
      ctxMenu.visible = true;
      positionMenu(ev, 248, 320);
    }

    function openProfileCtxMenu(ev, prof) {
      srvPicker.visible = false;
      srvPicker.slot = null;
      ctxMenu.kind = "profile";
      ctxMenu.item = prof;
      ctxMenu.visible = true;
      positionMenu(ev, 240, 175);
    }

    function closeAllPopovers() {
      ctxMenu.visible = false;
      ctxMenu.item = null;
      srvPicker.visible = false;
      srvPicker.slot = null;
    }

    function onGlobalMouseDown(ev) {
      if (!hasOpenPopover.value) return;
      const target = ev.target;
      if (
        target &&
        typeof target.closest === "function" &&
        (target.closest(".ctx-menu") || target.closest(".srv-dropdown"))
      ) {
        return;
      }
      closeAllPopovers();
    }

    function onGlobalKeyDown(ev) {
      if (ev.key === "Escape") {
        if (hasOpenPopover.value) closeAllPopovers();
        if (slotModal.open) slotModal.open = false;
        if (assignModal.open) assignModal.open = false;
        if (renameModal.open) renameModal.open = false;
        if (addModal.open) addModal.open = false;
        if (updateModal.open) updateModal.open = false;
        if (qrModal.open) qrModal.open = false;
      }
    }

    function onWindowDismiss() {
      modalBackdropDown = false;
      if (hasOpenPopover.value) closeAllPopovers();
    }

    function onWindowScroll(ev) {
      if (!hasOpenPopover.value) return;
      const target = ev && ev.target;
      if (
        target &&
        typeof target.closest === "function" &&
        target.closest(".srv-dropdown, .ctx-menu, .log-stream, .log-dock, .modal")
      ) {
        return;
      }
      closeAllPopovers();
    }

    function ctxAction(kind) {
      const item = ctxMenu.item;
      closeAllPopovers();
      if (!item) return;
      if (kind === "slot_check") checkSlots(item.id);
      else if (kind === "slot_clear") clearServerForSlot(item);
      else if (kind === "copy_lan_link") {
        copyLanShareLink(item);
      } else if (kind === "show_lan_qr") {
        openLanQrModal(item);
      } else if (kind === "copy_lan" && appInfo.value.lan_ip) {
        const lanAddr = `${appInfo.value.lan_ip}:${item.port}`;
        copyText(lanAddr, t("toast_copied_val", { val: lanAddr }));
      } else if (kind === "copy_lan_http" && appInfo.value.lan_ip) {
        const lanAddr = `http://${appInfo.value.lan_ip}:${item.port}`;
        copyText(lanAddr, t("toast_copied_val", { val: lanAddr }));
      } else if (kind === "copy_lan_socks" && appInfo.value.lan_ip) {
        const lanAddr = `socks5://${appInfo.value.lan_ip}:${item.port}`;
        copyText(lanAddr, t("toast_copied_val", { val: lanAddr }));
      } else if (kind === "copy_host") copyText(`127.0.0.1:${item.port}`, t("toast_copied_val", { val: `127.0.0.1:${item.port}` }));
      else if (kind === "copy_http") copyText(`http://127.0.0.1:${item.port}`, t("toast_copied_val", { val: `http://127.0.0.1:${item.port}` }));
      else if (kind === "copy_socks") copyText(`socks5://127.0.0.1:${item.port}`, t("toast_copied_val", { val: `socks5://127.0.0.1:${item.port}` }));
      else if (kind === "slot_edit") openSlotModal(item);
      else if (kind === "slot_toggle") toggleSlot(item);
      else if (kind === "slot_delete") deleteSlot(item);
      else if (kind === "prof_assign") openAssignModal(item);
      else if (kind === "prof_ping") pingProfiles(item.id);
      else if (kind === "prof_rename") openRenameProfileModal(item);
      else if (kind === "prof_delete") deleteProfile(item);
    }

    // ------------------------------------------------------------------
    // FLAGS & NAMES HELPERS
    // ------------------------------------------------------------------
    function stripEmoji(text) {
      return window.PortRouterFlags
        ? window.PortRouterFlags.stripLeadingFlagEmoji(text)
        : String(text || "");
    }

    function countryCode(p) {
      return window.PortRouterFlags ? window.PortRouterFlags.detectCountryCode(p) : null;
    }

    function flagSvg(p) {
      if (!window.PortRouterFlags) return "";
      return window.PortRouterFlags.getFlagSvg(countryCode(p));
    }

    function displayName(p) {
      if (!p) return "";
      return stripEmoji(p.name);
    }

    function slotCountryCode(slot) {
      if (!slot || !slot.profile_id) return null;
      const pseudo = {
        name: slot.profile_name || slot.label || "",
        match_key: slot.profile_match_key || "",
        last_check: slot.last_check || null,
      };
      return countryCode(pseudo);
    }

    function slotFlagSvg(slot) {
      if (!window.PortRouterFlags) return "";
      return window.PortRouterFlags.getFlagSvg(slotCountryCode(slot));
    }

    function slotServerPing(slot) {
      if (!slot || !slot.profile_id) return null;
      if (slot.last_check && typeof slot.last_check.ping_ms === "number") return slot.last_check.ping_ms;
      if (typeof slot.profile_ping_ms === "number") return slot.profile_ping_ms;
      return null;
    }

    function subPaletteClass(sourceId, sourceType) {
      if (sourceType === "manual" || !sourceId) return "sub-c-manual";
      const idx = subscriptions.value.findIndex((s) => s.id === sourceId);
      if (idx >= 0) return `sub-c-${idx % 6}`;
      let h = 0;
      const str = String(sourceId);
      for (let i = 0; i < str.length; i++) h = (h * 31 + str.charCodeAt(i)) >>> 0;
      return `sub-c-${h % 6}`;
    }

    const _SUB_CODE_IGNORE = new Set([
      "com", "net", "org", "ru", "io", "me", "cc", "gg", "xyz", "top", "dev",
      "app", "pro", "world", "site", "info", "biz", "www", "api", "sub", "raw",
    ]);

    function _rawSubCode(name) {
      const clean = stripEmoji(name || "").trim();
      if (!clean) return "SB";
      const allWords = clean.split(/[\s._\-/|:]+/).filter(Boolean);
      const words = allWords.filter((w) => !_SUB_CODE_IGNORE.has(w.toLowerCase()));
      const pool = words.length ? words : allWords;
      const shortWord = pool.find((w) => /^[A-Za-zА-Яа-яЁё0-9]{2,3}$/.test(w));
      if (shortWord) return shortWord.toUpperCase();
      if (pool.length >= 2) {
        return (pool[0].slice(0, 1) + pool[1].slice(0, 1)).toUpperCase();
      }
      return pool[0].slice(0, 2).toUpperCase();
    }

    function subBadgeCode(name, sourceType, sourceId) {
      if (sourceType === "manual") return "URL";
      const base = _rawSubCode(name);
      if (sourceId && subscriptions.value.length > 1) {
        const same = subscriptions.value.filter((s) => _rawSubCode(s.name) === base);
        if (same.length > 1) {
          const pos = same.findIndex((s) => s.id === sourceId);
          if (pos >= 0) return `${base.slice(0, 1)}${pos + 1}`;
        }
      }
      return base;
    }

    // ------------------------------------------------------------------
    // DRAG & DROP (BOTH PORTS AND PROFILES)
    // ------------------------------------------------------------------
    function onRowMouseDown(ev) {
      const target = ev.target;
      lastMouseDownInteractive = Boolean(
        target &&
          typeof target.closest === "function" &&
          target.closest("button, input, label, a, .port-chip")
      );
    }

    function onSlotDragStart(ev, slot) {
      if (lastMouseDownInteractive) {
        ev.preventDefault();
        return;
      }
      closeAllPopovers();
      slotDrag.sourceId = slot.id;
      slotDrag.overId = "";
      slotDrag.position = "before";
      if (ev.dataTransfer) {
        ev.dataTransfer.effectAllowed = "move";
        try { ev.dataTransfer.setData("text/plain", slot.id); } catch {}
      }
    }

    function onSlotDragOver(ev, slot) {
      if (!slotDrag.sourceId || slotDrag.sourceId === slot.id) return;
      const rect = ev.currentTarget.getBoundingClientRect();
      slotDrag.overId = slot.id;
      slotDrag.position = ev.clientY < rect.top + rect.height / 2 ? "before" : "after";
      if (ev.dataTransfer) ev.dataTransfer.dropEffect = "move";
    }

    async function onSlotDrop(ev, targetSlot) {
      const srcId = slotDrag.sourceId;
      const pos = slotDrag.position;
      slotDrag.sourceId = "";
      slotDrag.overId = "";
      if (!srcId || srcId === targetSlot.id) return;

      const prevOrder = ports.value.slice();
      const srcIdx = prevOrder.findIndex((x) => x.id === srcId);
      if (srcIdx === -1) return;
      const nextList = prevOrder.slice();
      const [moved] = nextList.splice(srcIdx, 1);
      let dstIdx = nextList.findIndex((x) => x.id === targetSlot.id);
      if (dstIdx === -1) return;
      if (pos === "after") dstIdx += 1;
      nextList.splice(dstIdx, 0, moved);

      ports.value = nextList;
      try {
        const res = await apiFetch("/api/port/reorder", {
          method: "POST",
          body: { ids: nextList.map((x) => x.id) },
        });
        applySnapshot(res.data);
      } catch (err) {
        ports.value = prevOrder;
        notify(t("toast_order_ports_err", { err: err.message }), "err");
      }
    }

    function onSlotDragEnd() {
      slotDrag.sourceId = "";
      slotDrag.overId = "";
      lastMouseDownInteractive = false;
    }

    function onDragStart(ev, profile) {
      if (lastMouseDownInteractive) {
        ev.preventDefault();
        return;
      }
      closeAllPopovers();
      drag.sourceId = profile.id;
      drag.overId = "";
      drag.position = "before";
      if (ev.dataTransfer) {
        ev.dataTransfer.effectAllowed = "move";
        try { ev.dataTransfer.setData("text/plain", profile.id); } catch {}
      }
    }

    function onDragOver(ev, profile) {
      if (!drag.sourceId || drag.sourceId === profile.id) return;
      const rect = ev.currentTarget.getBoundingClientRect();
      drag.overId = profile.id;
      drag.position = ev.clientY < rect.top + rect.height / 2 ? "before" : "after";
      if (ev.dataTransfer) ev.dataTransfer.dropEffect = "move";
    }

    async function onDrop(ev, targetProfile) {
      const srcId = drag.sourceId;
      const pos = drag.position;
      drag.sourceId = "";
      drag.overId = "";
      if (!srcId || srcId === targetProfile.id) return;

      const prevOrder = profiles.value.slice();
      const srcIdx = prevOrder.findIndex((x) => x.id === srcId);
      if (srcIdx === -1) return;
      const nextList = prevOrder.slice();
      const [moved] = nextList.splice(srcIdx, 1);
      let dstIdx = nextList.findIndex((x) => x.id === targetProfile.id);
      if (dstIdx === -1) return;
      if (pos === "after") dstIdx += 1;
      nextList.splice(dstIdx, 0, moved);

      profiles.value = nextList;
      try {
        const res = await apiFetch("/api/profile/reorder", {
          method: "POST",
          body: { ids: nextList.map((x) => x.id) },
        });
        applySnapshot(res.data);
      } catch (err) {
        profiles.value = prevOrder;
        notify(t("toast_order_profiles_err", { err: err.message }), "err");
      }
    }

    function onDragEnd() {
      drag.sourceId = "";
      drag.overId = "";
      lastMouseDownInteractive = false;
    }

    // Ping helpers
    function displayPing(chk) {
      if (!chk) return null;
      if (typeof chk.ping_ms === "number") return chk.ping_ms;
      if (typeof chk.latency_ms === "number") return chk.latency_ms;
      return null;
    }

    function pingClass(ms) {
      if (typeof ms !== "number") return "";
      if (ms > 240) return "bad";
      if (ms >= 120) return "med";
      return "";
    }

    function pingTooltip(chk) {
      if (!chk) return "";
      const u = t("ms_unit");
      const tcpPart = typeof chk.ping_ms === "number" ? `${chk.ping_ms} ${u}` : "—";
      const httpVal = typeof chk.http_ms === "number" ? chk.http_ms : chk.latency_ms;
      const httpPart = typeof httpVal === "number" ? `${httpVal} ${u}` : "—";
      return t("tooltip_ping", { tcp: tcpPart, http: httpPart });
    }

    let stateTimer = null;
    let logTimer = null;
    onMounted(() => {
      if (typeof window.matchMedia === "function") {
        systemColorMq = window.matchMedia("(prefers-color-scheme: dark)");
        if (systemColorMq.addEventListener) {
          systemColorMq.addEventListener("change", onSystemThemeChange);
        }
      }
      loadState(true);
      pollLogs(true);
      stateTimer = setInterval(() => loadState(false), 4000);
      logTimer = setInterval(() => pollLogs(false), 1000);
      document.addEventListener("mousedown", onGlobalMouseDown, true);
      document.addEventListener("keydown", onGlobalKeyDown, true);
      window.addEventListener("blur", onWindowDismiss);
      window.addEventListener("resize", onWindowDismiss);
      window.addEventListener("scroll", onWindowScroll, true);
      window.__nfOpenUpdates = () => checkUpdates(true);
    });
    onUnmounted(() => {
      if (stateTimer) clearInterval(stateTimer);
      if (logTimer) clearInterval(logTimer);
      if (systemColorMq && systemColorMq.removeEventListener) {
        systemColorMq.removeEventListener("change", onSystemThemeChange);
      }
      stopDockResize();
      document.removeEventListener("mousedown", onGlobalMouseDown, true);
      document.removeEventListener("keydown", onGlobalKeyDown, true);
      window.removeEventListener("blur", onWindowDismiss);
      window.removeEventListener("resize", onWindowDismiss);
      window.removeEventListener("scroll", onWindowScroll, true);
      delete window.__nfOpenUpdates;
    });

    return {
      tab, language, supportedLanguages, themeOptions, themeIcon, themeCycleTooltip,
      ports, profiles, subscriptions, nextFreePort, engine, appInfo, updateInfo, settings, settingsForm,
      busy, checkingSlotIds, pingingProfileIds,
      newSub, subAddMode, inlineLinksText, subUrlInputEl,
      addModal, slotModal, assignModal, renameModal, updateModal, qrModal,
      onModalBackdropDown, onModalBackdropUp,
      ctxMenu, ctxMenuEl, srvPicker, srvPickerEl, hasOpenPopover,
      slotDrag, drag, toasts,
      logEntries, filteredLogs, logPortFilter, logTextFilter, logAutoScroll, logPaused,
      dockCollapsed, dockHeight, dockLogEl, fullLogEl, knownPorts, activePortBadges,
      enabledPortsCount, pingBtnDisabled, engineDotClass, filteredPickerProfiles,
      t, applyTheme, setTheme, cycleTheme, setLanguage, dismissPortsHint, loadState, engineAction,
      openSlotModal, submitSlotModal, toggleSlot, deleteSlot,
      generateLanPassword, onLanAuthToggle, firewallOpening, openPortInFirewall, isSlotLan, isSlotLanAuth, slotListenHost, slotCopyHost, slotLanShareLink, copyLanShareLink, openLanQrModal, copyQrLink,
      openServerPicker, selectServerForSlot, clearServerForSlot, checkSlots, checkPingSmart, openAddLinkSection,
      openAddModal, submitAddLinks, submitInlineLinks, openAssignModal, assignProfileToExistingSlot, createNewSlotForProfile,
      openRenameProfileModal, openRenameSubModal, submitRenameProfile, deleteProfile, pingProfiles,
      addSubscription, syncSubs, deleteSub, saveSettings, testTelegram,
      openUpdateModal, checkUpdates, downloadUpdate, applyUpdate, installUpdate, formatBytes,
      clearLogs, copyVisibleLogs, startDockResize,
      openSlotCtxMenu, openProfileCtxMenu, closeAllPopovers, ctxAction, copyText,
      stripEmoji, countryCode, flagSvg, displayName, slotCountryCode, slotFlagSvg, slotServerPing,
      subPaletteClass, subBadgeCode,
      onRowMouseDown, onSlotDragStart, onSlotDragOver, onSlotDrop, onSlotDragEnd,
      onDragStart, onDragOver, onDrop, onDragEnd,
      displayPing, pingClass, pingTooltip,
    };
  },
}).mount("#app");
