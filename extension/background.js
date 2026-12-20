// Two entry points share one server call:
// 1. YouTube inline button  -> runtime message {type: "check"}
// 2. Right-click on selected text (any site) -> side panel
// Requests go through this service worker: host_permissions let it call the
// local server without CORS. The selection arrives via the context menu event,
// so no page access permission is needed on other sites.
const SERVER = "http://127.0.0.1:8765";
const MAX_CHARS = 5000;
// The server stops at 30s and returns whatever it found. This is a backstop in
// case the server itself hangs.
const CLIENT_TIMEOUT_MS = 45000;

// Chrome stops an idle service worker after ~30s, even while a fetch is
// pending, and the result is lost. Any extension API call resets that timer.
function keepAlive() {
  const t = setInterval(() => chrome.runtime.getPlatformInfo(() => {}), 20000);
  return () => clearInterval(t);
}

async function checkText(comment) {
  const stop = keepAlive();
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), CLIENT_TIMEOUT_MS);
  try {
    const r = await fetch(`${SERVER}/check`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ comment, use_citations: true }),
      signal: ctrl.signal,
    });
    const body = await r.json().catch(() => ({}));
    if (!r.ok) return { ok: false, error: body.detail || `Server error ${r.status}` };
    return { ok: true, data: body };
  } catch (e) {
    if (e.name === "AbortError") {
      return { ok: false, error: "Couldn't find evidence in time (no answer after 45 seconds)." };
    }
    return {
      ok: false,
      error: "Local server is not running. Start it with: python -m claimcheck.server",
    };
  } finally {
    clearTimeout(timer);
    stop();
  }
}

// --- 1. YouTube inline button ---
chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg.type !== "check") return;
  checkText(msg.comment).then(sendResponse);
  return true; // async response
});

// --- 2. Right-click menu + side panel ---
chrome.runtime.onInstalled.addListener(() => {
  chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }); // toolbar icon opens the panel
  chrome.contextMenus.create({
    id: "cs2-check",
    title: "Check claims in \"%s\"",
    contexts: ["selection"],
  });
});

chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (info.menuItemId !== "cs2-check" || !info.selectionText) return;
  // sidePanel.open must run synchronously inside the user gesture, before any await.
  chrome.sidePanel.open({ windowId: tab.windowId });

  let text = info.selectionText.trim();
  const truncated = text.length > MAX_CHARS;
  if (truncated) text = text.slice(0, MAX_CHARS);
  const id = crypto.randomUUID();
  const source = tab.url ? new URL(tab.url).hostname : "";

  // The panel may still be loading, so state lives in session storage and the
  // panel renders whatever is there (and re-renders on changes).
  chrome.storage.session.set({
    current: { id, status: "checking", text, truncated, source, startedAt: Date.now() },
  });
  checkText(text).then(async (res) => {
    const { current } = await chrome.storage.session.get("current");
    if (!current || current.id !== id) return; // a newer check replaced this one
    await chrome.storage.session.set({
      current: { ...current, status: res.ok ? "done" : "error", data: res.data, error: res.error },
    });
  });
});
