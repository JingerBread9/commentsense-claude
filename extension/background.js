// Two entry points share one server call:
// 1. YouTube inline button  -> runtime message {type: "check"}
// 2. Right-click on selected text (any site) -> side panel
// Requests go through this service worker: host_permissions let it call the
// local server without CORS. The selection arrives via the context menu event,
// so no page access permission is needed on other sites.
const SERVER = "http://127.0.0.1:8765";
const MAX_CHARS = 5000;

async function checkText(comment) {
  try {
    const r = await fetch(`${SERVER}/check`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ comment, use_citations: true }),
    });
    const body = await r.json().catch(() => ({}));
    if (!r.ok) return { ok: false, error: body.detail || `Server error ${r.status}` };
    return { ok: true, data: body };
  } catch {
    return {
      ok: false,
      error: "Local server is not running. Start it with: python -m claimcheck.server",
    };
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
