// YouTube only: adds a "Check claims" button under each comment (videos and
// Shorts) and renders results inline. Other sites use the right-click menu.
(() => {
  const DONE = "data-cs2";
  const { el, render } = globalThis.CS2;

  function addButtons() {
    document.querySelectorAll("#content-text").forEach((textEl) => {
      const host = textEl.closest("#expander") || textEl.parentElement;
      if (!host || host.hasAttribute(DONE)) return;
      host.setAttribute(DONE, "1");

      const btn = el("button", "cs2-btn", "Check claims");
      const box = el("div", "cs2-box");
      btn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        run(textEl.innerText.trim(), btn, box);
      });
      host.after(btn, box);
    });
  }

  function run(comment, btn, box) {
    if (!comment) return;
    btn.disabled = true;
    btn.textContent = "Checking... (up to 30s)";
    box.replaceChildren(el("div", "cs2-muted", "Extracting claims, searching the web, reading sources..."));
    chrome.runtime.sendMessage({ type: "check", comment }, (res) => {
      btn.disabled = false;
      btn.textContent = "Check again";
      if (chrome.runtime.lastError || !res) {
        box.replaceChildren(el("div", "cs2-error", "Extension error. Reload the page and try again."));
      } else if (!res.ok) {
        box.replaceChildren(el("div", "cs2-error", res.error));
      } else {
        render(res.data, box);
      }
    });
  }

  addButtons();
  new MutationObserver(addButtons).observe(document.body, { childList: true, subtree: true });
})();
