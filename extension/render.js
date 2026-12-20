// Shared result renderer, used by the YouTube inline card and the side panel.
// Source text comes from arbitrary web pages, so everything goes in via
// textContent, never innerHTML.
(() => {
  const LABEL = {
    SUPPORTED: "Supported",
    REFUTED: "Refuted",
    NOT_ENOUGH_INFO: "Not enough info",
    TIMEOUT: "Not found in time",
    ERROR: "Error",
  };

  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  };

  const hostname = (url) => {
    try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return url; }
  };

  function render(data, box) {
    box.replaceChildren();
    if (!data.claims.length) {
      box.append(el("div", "cs2-muted", "No check-worthy factual claims in this text."));
    }
    if (data.timed_out) {
      const n = data.timed_out;
      box.append(el("div", "cs2-warn",
        `Couldn't find evidence for ${n} of ${data.claims.length} claim${data.claims.length > 1 ? "s" : ""} ` +
        `within ${data.deadline_s} seconds.`));
    }
    for (const c of data.claims) {
      const card = el("div", "cs2-card");
      const head = el("div", "cs2-head");
      head.append(el("span", `cs2-badge cs2-${c.verdict}`, LABEL[c.verdict] || c.verdict));
      head.append(el("span", "cs2-claim", c.claim));
      card.append(head);
      if (c.explanation) card.append(el("div", "cs2-expl", c.explanation));

      const seen = new Set();
      for (const e of c.evidence) {
        const key = e.url + "|" + e.cited_text;
        if (seen.has(key)) continue;
        seen.add(key);
        const q = el("div", "cs2-quote");
        q.append(el("div", "cs2-cited", `"${e.cited_text.trim()}"`));
        if (e.url) {
          const a = el("a", "cs2-link", hostname(e.url));
          a.href = e.url;
          a.target = "_blank";
          a.rel = "noopener noreferrer";
          q.append(a);
        }
        card.append(q);
      }
      if (!c.evidence.length && ["SUPPORTED", "REFUTED"].includes(c.verdict)) {
        card.append(el("div", "cs2-muted", "No citation returned for this verdict."));
      }
      box.append(card);
    }
    const u = data.usage || {};
    box.append(
      el("div", "cs2-foot",
        `${data.model} · ${u.web_search_requests || 0} searches · ` +
        `${u.input_tokens || 0}/${u.output_tokens || 0} tokens · ${data.seconds}s`)
    );
  }

  globalThis.CS2 = { el, render, hostname };
})();
