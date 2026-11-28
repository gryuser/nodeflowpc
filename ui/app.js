const { createApp, ref, reactive, computed, nextTick, onMounted, onUnmounted } = Vue;

const PORT_NEON_PALETTE = ["#39ff14", "#00f5ff", "#ff00ff", "#ffe600", "#ff6b00"];

function colorForPort(portNum) {
  const n = Number(portNum) || 0;
  return PORT_NEON_PALETTE[Math.abs(n) % PORT_NEON_PALETTE.length];
}

/**
 * XSS-safe acid-neon tokenizer for Xray & sing-box log lines.
 * Returns array of plain text segments { text, cls, style } rendered with Vue text interpolation.
 */
function tokenizeLogLine(rawLine) {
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
      const col = colorForPort(m[2]);
      out.push({
        text: full,
        cls: "tok-route",
        style: { color: col, textShadow: `0 0 7px ${col}88` },
      });
    } else if (m[4]) {
      const col = colorForPort(m[4]);
      out.push({
        text: full,
        cls: "tok-route",
        style: { color: col, textShadow: `0 0 6px ${col}66` },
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
    // 1st tab "ports" is active by default!
    const tab = ref("ports");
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
      version: "1.0.0",
      platform: "Python + Vue 3 · Windows 10/11 x64",
      frozen: false,
      repo: "gryuser/nodeflowpc",
    });
    const updateInfo = ref(null);
    const settings = ref({
      autostart: false,
      theme: "neon",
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
      update_repo: "gryuser/nodeflowpc",
      auto_check_updates: false,
    });
    const settingsForm = reactive({
      autostart: false,
      theme: "neon",
      core_engine: "xray",
      utls_fingerprint: "ios",
      sync_enabled: true,
      sync_interval_min: 5,
      health_check_enabled: true,
      health_check_interval_min: 5,
      tg_bot_token: "",
      tg_chat_id: "",
      base_port: 10801,
      update_repo: "gryuser/nodeflowpc",
      auto_check_updates: false,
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
    });
    const checkingSlotIds = reactive({});
    const pingingProfileIds = reactive({});

    // Modals & Popovers
    const newSub = reactive({ name: "", url: "" });
    const addModal = reactive({ open: false, text: "" });
    const slotModal = reactive({ open: false, id: "", port: 10801, label: "", profile_id: "" });
    const assignModal = reactive({ open: false, profile: null });
    const renameModal = reactive({ open: false, id: "", name: "" });
    const updateModal = reactive({ open: false });

    const ctxMenu = reactive({ visible: false, kind: "slot", x: 0, y: 0, item: null });
    const ctxMenuEl = ref(null);
    const srvPicker = reactive({ visible: false, x: 0, y: 0, slot: null, query: "" });
    const srvPickerEl = ref(null);

    // Drag & Drop for both Ports & Profiles
    const slotDrag = reactive({ sourceId: "", overId: "", position: "before" });
    const drag = reactive({ sourceId: "", overId: "", position: "before" });
    let lastMouseDownInteractive = false;

    // Live Logs (polled independently every 1000ms)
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

    function applyTheme(themeName) {
      document.body.setAttribute("data-theme", themeName === "dark" ? "dark" : "neon");
    }

    function notify(text, kind = "ok") {
      const id = ++toastSeq;
      toasts.value.push({ id, text, kind });
      setTimeout(() => {
        toasts.value = toasts.value.filter((t) => t.id !== id);
      }, 3200);
    }

    async function copyText(value, message = "Скопировано!") {
      try {
        await navigator.clipboard.writeText(value);
        notify(message, "ok");
      } catch {
        const ta = document.createElement("textarea");
        ta.value = value;
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
        notify(message, "ok");
      }
    }

    const hasOpenPopover = computed(
      () => (ctxMenu.visible && ctxMenu.item) || (srvPicker.visible && srvPicker.slot)
    );

    const enabledPortsCount = computed(
      () => ports.value.filter((s) => s.enabled && s.port && s.profile_id).length
    );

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
        .filter((s) => s.enabled && s.port && activeSet.has(Number(s.port)))
        .map((s) => {
          const cc = slotCountryCode(s);
          return {
            id: s.id,
            port: s.port,
            label: cc || stripEmoji(s.profile_name || s.label).slice(0, 10),
            color: colorForPort(s.port),
          };
        });
    });

    const filteredPickerProfiles = computed(() => {
      const q = (srvPicker.query || "").trim().toLowerCase();
      if (!q) return profiles.value;
      return profiles.value.filter((p) => {
        const txt = `${p.name} ${p.match_key || ""} ${p.protocol || ""} ${p.server || ""}`.toLowerCase();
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
      applyTheme(settings.value.theme || "neon");

      if (!settingsInitialized || syncSettingsForm) {
        settingsForm.autostart = Boolean(settings.value.autostart);
        settingsForm.theme = settings.value.theme || "neon";
        settingsForm.core_engine = settings.value.core_engine || "xray";
        settingsForm.utls_fingerprint = settings.value.utls_fingerprint || "ios";
        settingsForm.sync_enabled = Boolean(settings.value.sync_enabled);
        settingsForm.sync_interval_min = Number(settings.value.sync_interval_min || 5);
        settingsForm.health_check_enabled = Boolean(settings.value.health_check_enabled);
        settingsForm.health_check_interval_min = Number(settings.value.health_check_interval_min || 5);
        settingsForm.tg_chat_id = settings.value.tg_chat_id || "";
        settingsForm.base_port = Number(settings.value.base_port || 10801);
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
            tokens: tokenizeLogLine(it.text),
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
              tokens: tokenizeLogLine(it.text),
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
        notify("Логи очищены");
      } catch (err) {
        notify(err.message, "err");
      }
    }

    function copyVisibleLogs() {
      const txt = filteredLogs.value.map((e) => e.text).join("\n");
      copyText(txt || "", `Скопировано строк: ${filteredLogs.value.length}`);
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
        notify(action === "stop" ? "Ядро остановлено" : "Ядро запущено и конфиг применён");
      } catch (err) {
        notify(err.message, "err");
      } finally {
        busy.engine = false;
      }
    }

    // ------------------------------------------------------------------
    // PORTS (SOCKETS) ACTIONS
    // ------------------------------------------------------------------
    function openSlotModal(slot) {
      closeAllPopovers();
      if (slot) {
        slotModal.id = slot.id;
        slotModal.port = slot.port;
        slotModal.label = slot.label || "";
        slotModal.profile_id = slot.profile_id || "";
      } else {
        slotModal.id = "";
        slotModal.port = nextFreePort.value;
        slotModal.label = "";
        slotModal.profile_id = profiles.value.length ? profiles.value[0].id : "";
      }
      slotModal.open = true;
    }

    async function submitSlotModal() {
      try {
        if (slotModal.id) {
          const res = await apiFetch("/api/port/update", {
            method: "POST",
            body: {
              id: slotModal.id,
              port: Number(slotModal.port),
              label: slotModal.label,
            },
          });
          applySnapshot(res.data);
          notify(`Порт ${slotModal.port} обновлён`);
        } else {
          const res = await apiFetch("/api/port/add", {
            method: "POST",
            body: {
              port: Number(slotModal.port),
              label: slotModal.label,
              profile_id: slotModal.profile_id || null,
              enabled: Boolean(slotModal.profile_id),
            },
          });
          applySnapshot(res.data);
          notify(`Порт ${slotModal.port} добавлен ⚡`);
        }
        slotModal.open = false;
      } catch (err) {
        notify(err.message, "err");
      }
    }

    async function toggleSlot(slot) {
      try {
        const nextEnabled = !slot.enabled;
        const res = await apiFetch("/api/port/update", {
          method: "POST",
          body: { id: slot.id, enabled: nextEnabled },
        });
        applySnapshot(res.data);
        notify(nextEnabled ? `Порт ${slot.port} включён` : `Порт ${slot.port} выключен`);
      } catch (err) {
        await loadState();
        notify(err.message, "err");
      }
    }

    async function deleteSlot(slot) {
      if (!confirm(`Удалить розетку 127.0.0.1:${slot.port} (${slot.label})?`)) return;
      try {
        const res = await apiFetch("/api/port/delete", {
          method: "POST",
          body: { id: slot.id },
        });
        applySnapshot(res.data);
        notify(`Порт ${slot.port} удалён`);
      } catch (err) {
        notify(err.message, "err");
      }
    }

    function openServerPicker(ev, slot) {
      ctxMenu.visible = false;
      ctxMenu.item = null;
      const btn = ev.currentTarget;
      const rect = btn.getBoundingClientRect();
      const ddW = 295;
      const ddH = Math.min(330, Math.max(120, profiles.value.length * 40 + 48));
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

    async function selectServerForSlot(slot, prof) {
      closeAllPopovers();
      if (!slot || !prof) return;
      try {
        const res = await apiFetch("/api/port/update", {
          method: "POST",
          body: { id: slot.id, profile_id: prof.id },
        });
        applySnapshot(res.data);
        notify(`Порт ${slot.port} переключён на ${displayName(prof)} ⚡`);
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
        notify(`Проверка завершена: ${okCount}/${checked.length} онлайн`, okCount === checked.length ? "ok" : "err");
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
        notify(`Добавлено серверов в каталог: ${res.added}`);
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
        notify(`Создан порт ${res.slot.port} → ${displayName(prof)} ⚡`);
        tab.value = "ports";
      } catch (err) {
        notify(err.message, "err");
      }
    }

    function openRenameProfileModal(prof) {
      closeAllPopovers();
      renameModal.id = prof.id;
      renameModal.name = prof.name;
      renameModal.open = true;
    }

    async function submitRenameProfile() {
      try {
        await apiFetch("/api/profile/update", {
          method: "POST",
          body: { id: renameModal.id, name: renameModal.name },
        });
        renameModal.open = false;
        await loadState();
        notify("Профиль переименован");
      } catch (err) {
        notify(err.message, "err");
      }
    }

    async function deleteProfile(p) {
      if (!confirm(`Удалить профиль «${displayName(p)}» из каталога?`)) return;
      try {
        await apiFetch("/api/profile/update", {
          method: "POST",
          body: { id: p.id, action: "delete" },
        });
        await loadState();
        notify(`Профиль «${displayName(p)}» удалён`);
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
        notify(`TCP-пинг завершён: ${okCount}/${checked.length} отвечают`, okCount === checked.length ? "ok" : "err");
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
      busy.addSub = true;
      try {
        await apiFetch("/api/subscription/add", {
          method: "POST",
          body: { name: newSub.name || "Подписка", url: newSub.url },
        });
        newSub.name = "";
        newSub.url = "";
        await loadState();
        notify("Подписка добавлена и синхронизирована");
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
          notify(`Ошибка синхронизации: ${failed[0].error}`, "err");
        } else {
          const suffix = res.sync && res.sync.restarted ? " (ядро перезапущено)" : "";
          notify(`Подписки обновлены${suffix}`);
        }
      } catch (err) {
        notify(err.message, "err");
      } finally {
        busy.sync = false;
      }
    }

    async function deleteSub(s) {
      if (!confirm(`Удалить подписку «${s.name}» и связанные профили?`)) return;
      try {
        await apiFetch("/api/subscription/delete", {
          method: "POST",
          body: { id: s.id, remove_profiles: true },
        });
        await loadState();
        notify(`Подписка «${s.name}» удалена`);
      } catch (err) {
        notify(err.message, "err");
      }
    }

    async function saveSettings() {
      busy.settings = true;
      try {
        const payload = { ...settingsForm };
        if (!payload.tg_bot_token) delete payload.tg_bot_token;
        await apiFetch("/api/settings", { method: "POST", body: payload });
        applyTheme(settingsForm.theme);
        await loadState(true);
        notify("Настройки сохранены");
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
        notify(`Telegram: ${res.message || "Успешно"}`);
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
      if (n >= 1024 * 1024) return `${(n / (1024 * 1024)).toFixed(1)} МБ`;
      if (n >= 1024) return `${Math.round(n / 1024)} КБ`;
      return `${n} Б`;
    }

    function openUpdateModal() {
      closeAllPopovers();
      updateModal.open = true;
    }

    async function checkUpdates(openModalAfter = false) {
      if (openModalAfter) updateModal.open = true;
      busy.updateCheck = true;
      try {
        const repoVal = (settingsForm.update_repo || appInfo.value.repo || "").trim();
        const res = await apiFetch("/api/update/check", {
          method: "POST",
          body: repoVal ? { repo: repoVal } : {},
        });
        updateInfo.value = res.update_info || null;
        if (updateInfo.value) {
          const st = updateInfo.value.status;
          if (st === "update_available") {
            notify(`Доступно обновление v${updateInfo.value.latest_version}!`, "ok");
          } else if (st === "up_to_date") {
            notify(`Установлена актуальная версия v${appInfo.value.version}`, "ok");
          } else if (st === "not_published") {
            notify(updateInfo.value.message || "Репозиторий обновлений ещё не опубликован", "ok");
          } else {
            notify(updateInfo.value.message || "Не удалось проверить обновления", "err");
          }
        }
      } catch (err) {
        notify(err.message, "err");
      } finally {
        busy.updateCheck = false;
      }
    }

    async function installUpdate() {
      if (!updateInfo.value || !updateInfo.value.download_url) return;
      busy.updateInstall = true;
      try {
        const res = await apiFetch("/api/update/install", {
          method: "POST",
          body: { download_url: updateInfo.value.download_url },
        });
        notify(res.message || "Обновление загружено! Перезапуск...", "ok");
      } catch (err) {
        notify(err.message, "err");
      } finally {
        busy.updateInstall = false;
      }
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
      positionMenu(ev, 248, 295);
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
      const t = ev.target;
      if (
        t &&
        typeof t.closest === "function" &&
        (t.closest(".ctx-menu") || t.closest(".srv-dropdown"))
      ) {
        return;
      }
      closeAllPopovers();
    }

    function onGlobalKeyDown(ev) {
      if (ev.key === "Escape") {
        if (hasOpenPopover.value) closeAllPopovers();
        if (updateModal.open) updateModal.open = false;
      }
    }

    function onWindowDismiss() {
      if (hasOpenPopover.value) closeAllPopovers();
    }

    function ctxAction(kind) {
      const item = ctxMenu.item;
      closeAllPopovers();
      if (!item) return;
      if (kind === "slot_check") checkSlots(item.id);
      else if (kind === "copy_host") copyText(`127.0.0.1:${item.port}`, `Скопировано 127.0.0.1:${item.port}`);
      else if (kind === "copy_http") copyText(`http://127.0.0.1:${item.port}`, `Скопировано http://127.0.0.1:${item.port}`);
      else if (kind === "copy_socks") copyText(`socks5://127.0.0.1:${item.port}`, `Скопировано socks5://127.0.0.1:${item.port}`);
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
      if (!slot) return null;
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
      if (!slot) return null;
      if (slot.last_check && typeof slot.last_check.ping_ms === "number") return slot.last_check.ping_ms;
      if (typeof slot.profile_ping_ms === "number") return slot.profile_ping_ms;
      return null;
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
        notify(`Не удалось сохранить порядок портов: ${err.message}`, "err");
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
        notify(`Не удалось сохранить порядок профилей: ${err.message}`, "err");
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
      const tcpPart = typeof chk.ping_ms === "number" ? `${chk.ping_ms} мс` : "—";
      const httpVal = typeof chk.http_ms === "number" ? chk.http_ms : chk.latency_ms;
      const httpPart = typeof httpVal === "number" ? `${httpVal} мс` : "—";
      return `TCP пинг до сервера: ${tcpPart} • Полный HTTPS-чек через прокси: ${httpPart}`;
    }

    let stateTimer = null;
    let logTimer = null;
    onMounted(() => {
      loadState(true);
      pollLogs(true);
      stateTimer = setInterval(() => loadState(false), 4000);
      logTimer = setInterval(() => pollLogs(false), 1000);
      document.addEventListener("mousedown", onGlobalMouseDown, true);
      document.addEventListener("keydown", onGlobalKeyDown, true);
      window.addEventListener("blur", onWindowDismiss);
      window.addEventListener("resize", onWindowDismiss);
      window.addEventListener("scroll", onWindowDismiss, true);
    });
    onUnmounted(() => {
      if (stateTimer) clearInterval(stateTimer);
      if (logTimer) clearInterval(logTimer);
      stopDockResize();
      document.removeEventListener("mousedown", onGlobalMouseDown, true);
      document.removeEventListener("keydown", onGlobalKeyDown, true);
      window.removeEventListener("blur", onWindowDismiss);
      window.removeEventListener("resize", onWindowDismiss);
      window.removeEventListener("scroll", onWindowDismiss, true);
    });

    return {
      tab, ports, profiles, subscriptions, nextFreePort, engine, appInfo, updateInfo, settings, settingsForm,
      busy, checkingSlotIds, pingingProfileIds,
      newSub, addModal, slotModal, assignModal, renameModal, updateModal,
      ctxMenu, ctxMenuEl, srvPicker, srvPickerEl, hasOpenPopover,
      slotDrag, drag, toasts,
      logEntries, filteredLogs, logPortFilter, logTextFilter, logAutoScroll, logPaused,
      dockCollapsed, dockHeight, dockLogEl, fullLogEl, knownPorts, activePortBadges,
      enabledPortsCount, engineDotClass, filteredPickerProfiles,
      applyTheme, loadState, engineAction,
      openSlotModal, submitSlotModal, toggleSlot, deleteSlot,
      openServerPicker, selectServerForSlot, checkSlots,
      openAddModal, submitAddLinks, openAssignModal, assignProfileToExistingSlot, createNewSlotForProfile,
      openRenameProfileModal, submitRenameProfile, deleteProfile, pingProfiles,
      addSubscription, syncSubs, deleteSub, saveSettings, testTelegram,
      openUpdateModal, checkUpdates, installUpdate, formatBytes,
      clearLogs, copyVisibleLogs, startDockResize,
      openSlotCtxMenu, openProfileCtxMenu, closeAllPopovers, ctxAction, copyText,
      stripEmoji, countryCode, flagSvg, displayName, slotCountryCode, slotFlagSvg, slotServerPing,
      onRowMouseDown, onSlotDragStart, onSlotDragOver, onSlotDrop, onSlotDragEnd,
      onDragStart, onDragOver, onDrop, onDragEnd,
      displayPing, pingClass, pingTooltip,
    };
  },
}).mount("#app");
