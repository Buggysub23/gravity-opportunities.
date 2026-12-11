{
  const TYPES = [["all", "All"], ["conference", "Conferences"], ["workshop", "Workshops"], ["school", "Schools"], ["internship", "Internships"], ["phd", "PhD positions"]];
  const TYPE_LABEL = { conference: "Conference", workshop: "Workshop", school: "School", internship: "Internship / student", phd: "PhD position" };
  const TOPICS = {
    gw: "Gravitational waves", tests: "Tests of GR", waveform: "Waveform systematics", early: "Early-Universe cosmology",
    modgrav: "Modified gravity", bh: "Black holes", dark: "Dark energy & dark matter", collapse: "Gravitational collapse", general: "Gravitational physics"
  };
  const KEY = "gco-filters-v1";
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const safeUrl = (u) => (typeof u === "string" && u.startsWith("https://") ? u : "");

  // Dates: "YYYY-MM-DD" parsed as a local date, never as UTC.
  const parse = (s) => { if (!s) return null; const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s); return m ? new Date(+m[1], +m[2] - 1, +m[3]) : null; };
  const now = new Date(); const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const days = (d) => Math.round((d - today) / 86400000);
  const fmt = (d, withYear = true) => d.toLocaleDateString(undefined, withYear ? { day: "numeric", month: "short", year: "numeric" } : { day: "numeric", month: "short" });
  const range = (a, b) => {
    const s = parse(a), e = parse(b);
    if (!s) return "";
    if (!e || +e === +s) return fmt(s);
    return s.getFullYear() === e.getFullYear() ? `${fmt(s, false)} to ${fmt(e)}` : `${fmt(s)} to ${fmt(e)}`;
  };

  let all = [];
  const state = Object.assign({ q: "", type: "all", topic: "", region: "", within: "", sort: "deadline", nodl: true }, (() => { try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch { return {}; } })());
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify(state)); } catch { } };

  // Picture: a chirp, frequency and amplitude rising toward merger, then a short ringdown.
  const drawChirp = () => {
    const pts = [], W = 520, mid = 80, tm = 430;
    for (let x = 0; x <= W; x += 1) {
      let y;
      if (x <= tm) { const tau = (tm + 8 - x) / tm; const phase = 2 * Math.PI * 7.2 * (1 - Math.pow(tau, 0.62)) / 0.62; y = mid - (6 + 52 * Math.pow(1 - tau + 0.02, 2.2)) * Math.sin(phase); }
      else { const t = x - tm; y = mid - 58 * Math.exp(-t / 22) * Math.sin(0.42 * t + 1.2); }
      pts.push(`${x},${y.toFixed(1)}`);
    }
    $("wave").setAttribute("d", "M" + pts.join(" L"));
  };

  const visible = (it) => {
    const dl = parse(it.deadline), st = parse(it.start), en = parse(it.end);
    if (dl && dl < today) return false;
    if (en && en < today) return false;
    if (st && st < today && it.type !== "phd") return false;
    return true;
  };

  const matches = (it) => {
    if (state.type !== "all" && it.type !== state.type) return false;
    if (state.topic && !(it.topics || []).includes(state.topic)) return false;
    if (state.region && it.region !== state.region) return false;
    const dl = parse(it.deadline);
    if (!dl && !state.nodl) return false;
    if (state.within) { if (!dl || days(dl) > +state.within) return false; }
    if (state.q) {
      const hay = [it.title, it.host, it.location, it.country, it.region, it.eligibility, TYPE_LABEL[it.type], ...(it.topics || []).map((t) => TOPICS[t])].join(" ").toLowerCase();
      if (!state.q.toLowerCase().split(/\s+/).filter(Boolean).every((w) => hay.includes(w))) return false;
    }
    return true;
  };

  const sorters = {
    deadline: (a, b) => (a.deadline || "9999").localeCompare(b.deadline || "9999") || (a.start || "9999").localeCompare(b.start || "9999"),
    start: (a, b) => (a.start || "9999").localeCompare(b.start || "9999") || (a.deadline || "9999").localeCompare(b.deadline || "9999"),
    new: (a, b) => (b.first_seen || "").localeCompare(a.first_seen || "") || (a.deadline || "9999").localeCompare(b.deadline || "9999"),
  };

  const card = (it) => {
    const dl = parse(it.deadline);
    let dlHtml;
    if (dl) {
      const n = days(dl);
      const cls = n <= 7 ? "hot" : n <= 30 ? "warm" : "";
      const left = n === 0 ? "closes today" : n === 1 ? "1 day left" : `${n} days left`;
      dlHtml = `<div class="dl ${cls}"><div class="d">${esc(fmt(dl))}</div><div class="l">${esc(left)}</div></div>`;
    } else {
      dlHtml = `<div class="dl none"><div class="d">No fixed deadline</div><div class="l">see the page</div></div>`;
    }
    const url = safeUrl(it.url), src = safeUrl(it.source);
    const isNew = it.first_seen && days(parse(it.first_seen)) >= -3 && it.origin === "auto";
    const place = [it.location, it.country].filter(Boolean).filter((v, i, a) => a.indexOf(v) === i).join(", ");
    const facts = [it.host && it.host !== it.location ? it.host : "", place, range(it.start, it.end)].filter(Boolean);
    const title = url ? `<a href="${esc(url)}" target="_blank" rel="noopener">${esc(it.title)}</a>` : esc(it.title);
    return `<li class="item">${dlHtml}<div>
      <div class="head"><h3>${title}</h3><span class="tag">${esc(TYPE_LABEL[it.type] || it.type)}</span>${isNew ? '<span class="tag new">New</span>' : ""}</div>
      ${facts.length ? `<p class="facts">${facts.map((f) => `<span>${esc(f)}</span>`).join("")}</p>` : ""}
      ${it.deadline_note ? `<p class="dn">${esc(it.deadline_note)}</p>` : ""}
      ${it.eligibility ? `<p class="note">${esc(it.eligibility)}</p>` : ""}
      <div class="topics">${(it.topics || []).map((t) => `<span>${esc(TOPICS[t] || t)}</span>`).join("")}</div>
      ${src && src !== url ? `<div class="src">Found via <a href="${esc(src)}" target="_blank" rel="noopener">${esc(it.source_name || "the announcement")}</a></div>` : ""}
    </div></li>`;
  };

  const render = () => {
    const shown = all.filter(matches).sort(sorters[state.sort] || sorters.deadline);
    $("list").innerHTML = shown.map(card).join("");
    $("empty").hidden = shown.length > 0;
    $("count").textContent = `${shown.length} of ${all.length} shown`;
    const counts = {}; all.forEach((it) => { counts[it.type] = (counts[it.type] || 0) + 1; });
    $("types").innerHTML = TYPES.map(([k, l]) => `<button type="button" data-type="${k}" aria-pressed="${state.type === k}">${esc(l)}<b>${k === "all" ? all.length : counts[k] || 0}</b></button>`).join("");
  };

  const fillSelects = () => {
    const tset = new Set(all.flatMap((it) => it.topics || []));
    $("topic").innerHTML = `<option value="">All topics</option>` + Object.keys(TOPICS).filter((k) => tset.has(k)).map((k) => `<option value="${k}">${esc(TOPICS[k])}</option>`).join("");
    const regions = [...new Set(all.map((it) => it.region).filter(Boolean))].sort();
    $("region").innerHTML = `<option value="">Everywhere</option>` + regions.map((r) => `<option value="${esc(r)}">${esc(r)}</option>`).join("");
    for (const k of ["topic", "region", "within", "sort"]) { $(k).value = state[k]; if ($(k).value !== state[k]) state[k] = $(k).value; }
    $("q").value = state.q; $("nodl").checked = state.nodl;
  };

  const bind = () => {
    let t;
    $("q").addEventListener("input", (e) => { clearTimeout(t); t = setTimeout(() => { state.q = e.target.value.trim(); save(); render(); }, 120); });
    for (const k of ["topic", "region", "within", "sort"]) $(k).addEventListener("change", (e) => { state[k] = e.target.value; save(); render(); });
    $("nodl").addEventListener("change", (e) => { state.nodl = e.target.checked; save(); render(); });
    $("types").addEventListener("click", (e) => { const b = e.target.closest("button[data-type]"); if (!b) return; state.type = b.dataset.type; save(); render(); });
    $("reset").addEventListener("click", () => { Object.assign(state, { q: "", type: "all", topic: "", region: "", within: "", sort: "deadline", nodl: true }); save(); fillSelects(); render(); });
  };

  const showSources = (doc) => {
    $("sources").innerHTML = (doc.sources || []).map((s) => {
      const u = safeUrl(s.url);
      const name = u ? `<a href="${esc(u)}" target="_blank" rel="noopener">${esc(s.name)}</a>` : esc(s.name);
      const st = s.ok === true ? `${s.found} found on the last run` : s.ok === false ? `<span class="bad">could not be read on the last run</span>${s.kept_from_before ? `, kept ${s.kept_from_before} from before` : ""}` : esc(s.note || "not run yet");
      return `<li>${name}: ${st}</li>`;
    }).join("") + `<li>Hand-checked list: data/manual.json</li>`;
  };

  drawChirp();
  bind();
  fetch("data/listings.json", { cache: "no-cache" })
    .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then((doc) => {
      all = (doc.items || []).filter(visible);
      const upd = doc.updated ? new Date(doc.updated) : null;
      $("meta").textContent = `${all.length} open listings · last updated ${upd ? upd.toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" }) : "unknown"}`;
      fillSelects(); render(); showSources(doc);
    })
    .catch(() => { $("meta").textContent = "Could not load the listings file. If you opened this file directly from your computer, open it through the website address instead."; });
}
