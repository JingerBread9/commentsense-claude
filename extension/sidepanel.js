const $ = (id) => document.getElementById(id);
let timer = null;

function show(current) {
  clearInterval(timer);
  if (!current) return;
  $("empty").hidden = true;
  $("selection").hidden = false;
  $("source").textContent = current.source ? `Selected on ${current.source}` : "Selected text";
  $("text").textContent = current.text + (current.truncated ? " [truncated]" : "");
  $("result").replaceChildren();

  if (current.status === "checking" && Date.now() - current.startedAt > 60000) {
    $("status").textContent = "";
    $("result").append(CS2.el("div", "cs2-error", "This check was interrupted. Select the text and try again."));
  } else if (current.status === "checking") {
    const tick = () => {
      const s = Math.round((Date.now() - current.startedAt) / 1000);
      if (s > 60) return show(current); // switch to the "interrupted" message
      $("status").textContent = `Extracting claims, searching the web, reading sources... ${s}s (max 30s)`;
    };
    tick();
    timer = setInterval(tick, 1000);
  } else if (current.status === "error") {
    $("status").textContent = "";
    $("result").append(CS2.el("div", "cs2-error", current.error));
  } else {
    $("status").textContent = "";
    CS2.render(current.data, $("result"));
  }
}

chrome.storage.session.get("current").then(({ current }) => show(current));
chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "session" && changes.current) show(changes.current.newValue);
});
