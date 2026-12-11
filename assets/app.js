{
  // Everything that comes from the data file is shown with textContent (never as HTML),
  // and only https:// links are ever turned into clickable links.
  const TYPES = [["all", "All"], ["conference", "Conferences"], ["workshop", "Workshops"], ["school", "Schools"], ["internship", "Internships"], ["phd", "PhD positions"]];
  const TYPE_LABEL = { conference: "Conference", workshop: "Workshop", school: "School", internship: "Internship / student", phd: "PhD position" };
  const EVENT_TYPES = new Set(["conference", "workshop", "school", "internship"]);
  const TOPICS = {
    gw: "Gravitational waves", tests: "Tests of GR", waveform: "Waveform systematics", early: "Early-Universe cosmology",
    modgrav: "Modified gravity", bh: "Black holes", dark: "Dark energy & dark matter", collapse: "Gravitational collapse",
    nr: "Numerical relativity", pta: "Pulsar timing arrays", mma: "Multi-messenger astronomy", ns: "Neutron stars & compact binaries",
    general: "Gravitational physics"
  };
  const FORMAT_LABEL = { "in person": "In person", online: "Online", hybrid: "Hybrid" };
  const MASTERS_LABEL = { yes: "yes", no: "no", open: "open registration, no limits stated" };
  const INTL_LABEL = { yes: "yes", no: "no", limited: "limited", open: "open registration, no limits stated" };
  const FILTER_KEY = "gco-filters-v2", SEEN_KEY = "gco-seen-v1", BASE_KEY = "gco-baseline-v1", THEME_KEY = "gco-theme-v1";
  const DEFAULTS = { q: "", type: "all", topic: "", region: "", format: "", within: "", sort: "deadline", nodl: true, masters: false, onlynew: false, view: "all", funded: false };

  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = String(text); return n; };
  const safeUrl = (u) => (typeof u === "string" && /^https:\/\/[^\s"'<>]+$/.test(u) ? u : "");
  const link = (href, text) => { const a = el("a", null, text); a.href = href; a.target = "_blank"; a.rel = "noopener noreferrer"; return a; };
  const store = {
    get(k, s = localStorage) { try { return JSON.parse(s.getItem(k)); } catch { return null; } },
    set(k, v, s = localStorage) { try { s.setItem(k, JSON.stringify(v)); } catch { } },
  };

  // Dates: "YYYY-MM-DD" is parsed as a local date, never as UTC.
  const parse = (s) => { const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s || ""); return m ? new Date(+m[1], +m[2] - 1, +m[3]) : null; };
  const now = new Date(); const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const days = (d) => Math.round((d - today) / 86400000);
  const fmt = (d, y = true) => d.toLocaleDateString(undefined, y ? { day: "numeric", month: "short", year: "numeric" } : { day: "numeric", month: "short" });
  const range = (a, b) => {
    const s = parse(a), e = parse(b);
    if (!s) return "";
    if (!e || +e === +s) return fmt(s);
    return s.getFullYear() === e.getFullYear() ? `${fmt(s, false)} to ${fmt(e)}` : `${fmt(s)} to ${fmt(e)}`;
  };

  let all = [], fresh = new Set();
  const state = Object.assign({}, DEFAULTS, store.get(FILTER_KEY) || {});
  const save = () => store.set(FILTER_KEY, state);

  // Picture: a chirp, frequency and amplitude rising toward merger, then a short ringdown.
  const drawChirp = () => {
    const pts = [], W = 520, mid = 80, tm = 430;
    for (let x = 0; x <= W; x += 1) {
      let y;
      if (x <= tm) { const tau = (tm + 8 - x) / tm; const ph = 2 * Math.PI * 7.2 * (1 - Math.pow(tau, 0.62)) / 0.62; y = mid - (6 + 52 * Math.pow(1 - tau + 0.02, 2.2)) * Math.sin(ph); }
      else { const t = x - tm; y = mid - 58 * Math.exp(-t / 22) * Math.sin(0.42 * t + 1.2); }
      pts.push(`${x},${y.toFixed(1)}`);
    }
    $("wave").setAttribute("d", "M" + pts.join(" L"));
  };

  // "New since your last visit": ids seen on earlier visits live in this browser only.
  const markNew = () => {
    const ids = all.map((it) => it.id);
    let baseline = store.get(BASE_KEY, sessionStorage);
    if (!baseline) {
      baseline = store.get(SEEN_KEY); // null on the very first visit: nothing is marked new then
      store.set(BASE_KEY, baseline || ids, sessionStorage);
    }
    fresh = baseline ? new Set(ids.filter((id) => !baseline.includes(id))) : new Set();
    const seen = new Set([...(store.get(SEEN_KEY) || []), ...ids]);
    store.set(SEEN_KEY, [...seen].filter((id) => ids.includes(id)));
  };

  // Calendar file for a deadline, with a reminder a week before.
  const icsDate = (d) => `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, "0")}${String(d.getDate()).padStart(2, "0")}`;
  const icsText = (s) => String(s || "").replace(/\\/g, "\\\\").replace(/;/g, "\\;").replace(/,/g, "\\,").replace(/\r?\n/g, "\\n");
  const fold = (line) => { const out = []; let s = line; while (s.length > 74) { out.push(s.slice(0, 74)); s = " " + s.slice(74); } out.push(s); return out.join("\r\n"); };
  const downloadIcs = (it) => {
    const d = parse(it.deadline); if (!d) return;
    const next = new Date(d); next.setDate(d.getDate() + 1);
    const stamp = new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d+Z$/, "Z");
    const url = safeUrl(it.url);
    const lines = [
      "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//gravity-opportunities//EN", "CALSCALE:GREGORIAN", "BEGIN:VEVENT",
      `UID:${icsDate(d)}-${Math.abs([...String(it.id)].reduce((h, c) => (h * 31 + c.charCodeAt(0)) | 0, 7))}@gravity-opportunities`,
      `DTSTAMP:${stamp}`, `DTSTART;VALUE=DATE:${icsDate(d)}`, `DTEND;VALUE=DATE:${icsDate(next)}`,
      `SUMMARY:${icsText("Deadline: " + it.title)}`,
      `DESCRIPTION:${icsText([it.deadline_note, url].filter(Boolean).join("\n"))}`,
      ...(url ? [`URL:${url}`] : []),
      "BEGIN:VALARM", "ACTION:DISPLAY", `DESCRIPTION:${icsText("Deadline in one week: " + it.title)}`, "TRIGGER:-P7D", "END:VALARM",
      "END:VEVENT", "END:VCALENDAR",
    ].map(fold).join("\r\n") + "\r\n";
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([lines], { type: "text/calendar;charset=utf-8" }));
    a.download = (it.title || "deadline").replace(/[^\w\- ]+/g, "").trim().slice(0, 60).replace(/\s+/g, "-") + ".ics";
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  };

  const visible = (it) => {
    const dl = parse(it.deadline), st = parse(it.start), en = parse(it.end);
    if (dl && dl < today) return false;
    if (en && en < today) return false;
    if (st && st < today && it.type !== "phd") return false;
    return true;
  };

  // "For master's students": schools, internships and PhD positions unless they say master's students can't apply,
  // plus conferences and workshops that mention student eligibility, student rates or student grants.
  const forMasters = (it) => ["phd", "internship", "school"].includes(it.type)
    ? it.masters !== "no"
    : it.students === true || it.masters === "yes";
  const inView = (it) => (state.view !== "masters" || forMasters(it)) && (!state.funded || it.funded === true);

  const matches = (it) => {
    if (!inView(it)) return false;
    if (state.type !== "all" && it.type !== state.type) return false;
    if (state.topic && !(it.topics || []).includes(state.topic)) return false;
    if (state.region && it.region !== state.region) return false;
    if (state.format && it.format !== state.format) return false;
    if (state.masters && !(it.masters === "yes" || it.masters === "open")) return false;
    if (state.onlynew && !fresh.has(it.id)) return false;
    const dl = parse(it.deadline);
    if (!dl && !state.nodl) return false;
    if (state.within && (!dl || days(dl) > +state.within)) return false;
    if (state.q) {
      const hay = [it.title, it.host, it.location, it.country, it.region, it.eligibility, it.fee, it.funding, FORMAT_LABEL[it.format], TYPE_LABEL[it.type], ...(it.topics || []).map((t) => TOPICS[t])].join(" ").toLowerCase();
      if (!state.q.toLowerCase().split(/\s+/).filter(Boolean).every((w) => hay.includes(w))) return false;
    }
    return true;
  };

  const sorters = {
    deadline: (a, b) => (a.deadline || "9999").localeCompare(b.deadline || "9999") || (a.start || "9999").localeCompare(b.start || "9999"),
    start: (a, b) => (a.start || "9999").localeCompare(b.start || "9999") || (a.deadline || "9999").localeCompare(b.deadline || "9999"),
    new: (a, b) => (fresh.has(b.id) - fresh.has(a.id)) || (b.first_seen || "").localeCompare(a.first_seen || "") || (a.deadline || "9999").localeCompare(b.deadline || "9999"),
  };

  const fact = (dl, label, value) => {
    dl.append(el("dt", null, label));
    dl.append(el("dd", value ? null : "ns", value || "not stated"));
  };

  const card = (it) => {
    const li = el("li", "item");
    const d = parse(it.deadline);
    const box = el("div", "dl");
    if (d) {
      const n = days(d);
      if (n <= 7) box.classList.add("hot"); else if (n <= 30) box.classList.add("warm");
      box.append(el("div", "d", fmt(d)), el("div", "l", n === 0 ? "closes today" : n === 1 ? "1 day left" : `${n} days left`));
      const b = el("button", "cal", "Add to calendar"); b.type = "button";
      b.setAttribute("aria-label", `Add the deadline for ${it.title} to your calendar`);
      b.addEventListener("click", () => downloadIcs(it));
      box.append(b);
    } else {
      box.classList.add("none");
      box.append(el("div", "d", "No fixed deadline"), el("div", "l", "see the page"));
    }

    const body = el("div");
    const head = el("div", "head");
    const h = el("h3"); const url = safeUrl(it.url);
    h.append(url ? link(url, it.title) : document.createTextNode(it.title || ""));
    head.append(h, el("span", "tag", TYPE_LABEL[it.type] || it.type));
    if (fresh.has(it.id)) head.append(el("span", "tag new", "New"));
    body.append(head);

    const place = [it.location, it.country].filter(Boolean).filter((v, i, a) => a.indexOf(v) === i).join(", ");
    const facts = [it.host && it.host !== it.location ? it.host : "", place, range(it.start, it.end)].filter(Boolean);
    if (facts.length) { const p = el("p", "facts"); facts.forEach((f) => p.append(el("span", null, f))); body.append(p); }
    if (it.deadline_note) body.append(el("p", "dn", it.deadline_note));

    const grid = el("dl", "grid");
    if (EVENT_TYPES.has(it.type)) fact(grid, "Format", [FORMAT_LABEL[it.format], it.format_note].filter(Boolean).join(". "));
    fact(grid, "Fee", it.fee);
    fact(grid, "Funding", it.funding);
    fact(grid, "Master's students", MASTERS_LABEL[it.masters]);
    fact(grid, "International applicants", INTL_LABEL[it.international]);
    if (it.who_note) fact(grid, "Who can apply", it.who_note);
    body.append(grid);

    if (it.eligibility) body.append(el("p", "note", it.eligibility));
    const tp = el("div", "topics"); (it.topics || []).forEach((t) => tp.append(el("span", null, TOPICS[t] || t))); body.append(tp);
    const src = safeUrl(it.source);
    if (src && src !== url) { const s = el("div", "src", "Found via "); s.append(link(src, it.source_name || "the announcement")); body.append(s); }

    li.append(box, body);
    return li;
  };

  const render = () => {
    const shown = all.filter(matches).sort(sorters[state.sort] || sorters.deadline);
    $("list").replaceChildren(...shown.map(card));
    $("empty").hidden = shown.length > 0;
    $("count").textContent = `${shown.length} of ${all.length} shown${fresh.size ? ` · ${fresh.size} new since your last visit` : ""}`;
    $("view").querySelectorAll("button[data-view]").forEach((b) => b.setAttribute("aria-pressed", String(state.view === b.dataset.view)));
    const soon = all.filter((it) => { if (!inView(it)) return false; const d = parse(it.deadline); return d && days(d) <= 14; }).sort(sorters.deadline);
    $("soon").hidden = soon.length === 0;
    $("soonlist").replaceChildren(...soon.map((it) => {
      const li = el("li"); const d = parse(it.deadline); const n = days(d); const u = safeUrl(it.url);
      li.append(el("span", "sd", fmt(d, false)), u ? link(u, it.title) : el("span", null, it.title),
        el("span", n <= 7 ? "sl hot" : "sl", n === 0 ? "today" : n === 1 ? "1 day" : `${n} days`));
      return li;
    }));
    const tcount = {}; all.forEach((it) => (it.topics || []).forEach((t) => { tcount[t] = (tcount[t] || 0) + 1; }));
    $("topics").replaceChildren(...[["", "All topics"], ...Object.keys(TOPICS).filter((k) => tcount[k]).map((k) => [k, TOPICS[k]])].map(([k, l]) => {
      const b = el("button", null, l); b.type = "button"; b.dataset.topic = k; b.setAttribute("aria-pressed", String(state.topic === k));
      b.append(el("b", null, k ? tcount[k] : all.length)); return b;
    }));
    const counts = {}; all.forEach((it) => { counts[it.type] = (counts[it.type] || 0) + 1; });
    $("types").replaceChildren(...TYPES.map(([k, l]) => {
      const b = el("button", null, l); b.type = "button"; b.dataset.type = k; b.setAttribute("aria-pressed", String(state.type === k));
      b.append(el("b", null, k === "all" ? all.length : counts[k] || 0)); return b;
    }));
  };

  const options = (sel, first, pairs) => sel.replaceChildren(new Option(first, ""), ...pairs.map(([v, l]) => new Option(l, v)));
  const fillSelects = () => {
    if (state.topic && !all.some((it) => (it.topics || []).includes(state.topic))) state.topic = "";
    options($("region"), "Everywhere", [...new Set(all.map((it) => it.region).filter(Boolean))].sort().map((r) => [r, r]));
    for (const k of ["region", "format", "within", "sort"]) { $(k).value = state[k]; if ($(k).value !== state[k]) state[k] = $(k).value; }
    $("q").value = state.q;
    for (const k of ["nodl", "masters", "onlynew", "funded"]) $(k).checked = !!state[k];
  };

  const bind = () => {
    let t;
    $("q").addEventListener("input", (e) => { clearTimeout(t); t = setTimeout(() => { state.q = e.target.value.trim(); save(); render(); }, 120); });
    for (const k of ["region", "format", "within", "sort"]) $(k).addEventListener("change", (e) => { state[k] = e.target.value; save(); render(); });
    for (const k of ["nodl", "masters", "onlynew", "funded"]) $(k).addEventListener("change", (e) => { state[k] = e.target.checked; save(); render(); });
    $("view").addEventListener("click", (e) => { const b = e.target.closest("button[data-view]"); if (!b) return; state.view = b.dataset.view; save(); render(); });
    $("types").addEventListener("click", (e) => { const b = e.target.closest("button[data-type]"); if (!b) return; state.type = b.dataset.type; save(); render(); });
    $("topics").addEventListener("click", (e) => { const b = e.target.closest("button[data-topic]"); if (!b) return; state.topic = b.dataset.topic; save(); render(); });
    $("reset").addEventListener("click", () => { Object.assign(state, DEFAULTS); save(); fillSelects(); render(); });
  };

  const showSources = (doc) => {
    const items = (doc.sources || []).map((s) => {
      const li = el("li"); const u = safeUrl(s.url);
      li.append(u ? link(u, s.name) : document.createTextNode(s.name || ""), document.createTextNode(": "));
      if (s.ok === true) li.append(document.createTextNode(`${s.found} found on the last run`));
      else if (s.ok === false) { li.append(el("span", "bad", "could not be read on the last run")); if (s.kept_from_before) li.append(document.createTextNode(`, kept ${s.kept_from_before} from before`)); }
      else li.append(document.createTextNode(s.note || "not run yet"));
      return li;
    });
    $("sources").replaceChildren(...items, el("li", null, "Hand-checked list: data/manual.json"));
  };

  const applyTheme = (t) => {
    if (t === "light" || t === "dark") document.documentElement.setAttribute("data-theme", t);
    else { document.documentElement.removeAttribute("data-theme"); t = "auto"; }
    document.querySelectorAll(".theme button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.theme === t)));
    store.set(THEME_KEY, t);
  };
  applyTheme(store.get(THEME_KEY) || "auto");
  document.querySelector(".theme").addEventListener("click", (e) => { const b = e.target.closest("button[data-theme]"); if (b) applyTheme(b.dataset.theme); });

  drawChirp();
  bind();
  fetch("data/listings.json", { cache: "no-cache" })
    .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then((doc) => {
      all = (doc.items || []).filter((it) => it && typeof it === "object" && visible(it));
      markNew();
      const upd = doc.updated ? new Date(doc.updated) : null;
      $("meta").textContent = `${all.length} open listings · last updated ${upd && !isNaN(upd) ? upd.toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" }) : "unknown"}`;
      fillSelects(); render(); showSources(doc);
    })
    .catch(() => { $("meta").textContent = "Could not load the listings file. If you opened this file directly from your computer, open it through the website address instead."; });
}
