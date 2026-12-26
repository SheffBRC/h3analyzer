/* i18n runtime: language choice, t() for interface texts, tr*() for game terms, renderers for coded events/errors/warnings.
   Server data is language-neutral (canonical English game names, {code, args} for sentences); everything is rendered here. */
(function () {
  const LANGS = ["ru", "en", "uk"];
  const LOCALE = {ru: "ru-RU", en: "en-US", uk: "uk-UA"};
  const UI = window.I18N_UI, TERMS = window.I18N_TERMS;
  const esc = s => String(s).replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));

  function detect() {
    let saved = null;
    try { saved = localStorage.getItem("h3a_lang"); } catch (e) {}
    if (LANGS.includes(saved)) return saved;
    const m = new URLSearchParams(location.search).get("lang");
    if (LANGS.includes(m)) return m;
    for (const l of (navigator.languages || [navigator.language || "en"])) {
      const c = String(l).toLowerCase().slice(0, 2);
      if (c === "uk") return "uk";
      if (c === "ru" || c === "be") return "ru";   // be: Belarusian readers are more likely to read Russian than English
      if (c === "en") return "en";
    }
    return "en";
  }
  const H3I = window.H3I = {LANGS, LOCALE, lang: detect(), esc};

  const lookup = key => (UI[H3I.lang] && UI[H3I.lang][key]) ?? UI.en[key] ?? key;
  /** Interface text. Keys ending in _h are HTML: their parameters are escaped here. */
  H3I.t = (key, p) => {
    const html = key.endsWith("_h");
    return String(lookup(key)).replace(/\{(\w+)\}/g, (m, k) => p && k in p ? (html ? esc(p[k]) : p[k]) : m);
  };
  H3I.fmt = n => Number(n).toLocaleString(LOCALE[H3I.lang]);
  H3I.date = (iso, opt) => new Date(iso).toLocaleString(LOCALE[H3I.lang], opt);
  H3I.time = () => new Date().toLocaleTimeString(LOCALE[H3I.lang]);

  // ---- game terms: canonical English name -> translation (English is the identity) ----
  const dict = kind => (H3I.lang !== "en" && TERMS[H3I.lang] && TERMS[H3I.lang][kind]) || null;
  const term = (kind, name) => { const d = dict(kind); return d && d[name] !== undefined ? d[name] : name; };
  H3I.term = term;
  H3I.creature = n => term("creature", n);
  H3I.spell = n => term("spell", n);
  H3I.skill = n => term("skill", n);
  H3I.mastery = n => term("mastery", n);
  H3I.slot = n => term("slot", n);
  H3I.town = n => term("town", n);
  H3I.cls = n => term("class", n);
  H3I.color = n => term("color", n);
  H3I.terrain = n => term("terrain", n);
  H3I.res = k => { k = String(k).toLowerCase(); return H3I.lang === "en" ? k.charAt(0).toUpperCase() + k.slice(1) : term("resource", k); };
  H3I.artifact = n => {
    const m = /^Spell Scroll: (.+)$/.exec(n);
    return m ? term("artifact", "Spell Scroll") + ": " + H3I.spell(m[1]) : term("artifact", n);
  };
  H3I.building = b => {
    let m;
    if ((m = /^(Level (\d+)) dwelling( \(upgraded\))?$/.exec(b))) return H3I.t("bld_level_dwelling", {n: m[2]}) + (m[3] ? " " + H3I.t("bld_upgraded") : "");
    if ((m = /^(.+) dwelling$/.exec(b))) return H3I.creature(m[1]);
    if ((m = /^other building \(#(\d+)\)$/.exec(b))) return H3I.t("bld_other", {n: m[1]});
    return term("building", b);
  };
  /** Hover label of a map object: ``kind`` is the catalogue kind, ``label`` its canonical English label. */
  H3I.object = (kind, label) => {
    let m;
    if (kind === "artifact") return H3I.artifact(label);
    if ((m = /^Guard: (.+)$/.exec(label))) return H3I.t("obj_guard", {name: H3I.creature(m[1])});
    if ((m = /^class:(\d+)$/.exec(label))) return H3I.t("obj_class", {n: m[1]});
    if ((m = /^def:(.+)$/.exec(label))) return H3I.t("obj_def", {name: m[1]});
    if (label === "Creature dwelling") return H3I.t("obj_dwelling");
    if (kind === "resource" && /^(Wood|Mercury|Ore|Sulfur|Crystal|Gems|Gold)$/.test(label)) return H3I.res(label);
    if (label === "Spell Scroll") return term("artifact", label);
    return term("object", label);
  };
  H3I.region = name => H3I.lang === "en" ? `"${name}"` : `«${name}»`;
  H3I.heroName = (name, id) => name || H3I.t("unnamed_hero", {id});

  // ---- coded errors, warnings, chronicle events ----
  H3I.error = d => {
    if (d && typeof d === "object") {
      const key = "err." + d.code;
      return UI[H3I.lang][key] || UI.en[key] ? H3I.t(key, d.args || {}) : (d.message || d.code || "");
    }
    return d ? String(d) : "";
  };
  H3I.warning = w => {
    if (typeof w === "string") return UI.en["wr." + w] ? H3I.t("wr." + w) : w;   // heroes_not_found comes from the parser as a bare code
    const key = "wr." + w.code;
    return UI.en[key] ? H3I.t(key, w.args || {}) : H3I.t("wr.unknown", {code: w.code});
  };
  const list = (items, more) => items.map(([k, v], i) => v > 1 ? `${k} ×${v}` : k).join(", ") + (more ? H3I.t("ev.more", {n: more}) : "");
  H3I.event = e => {
    if (!e.code) return e.text || "";   // matches saved by older versions carry ready-made Russian text
    const a = e.args || {}, c = H3I.color, T = H3I.t, f = H3I.fmt;
    const who = a.player ? c(a.player) : T("ev.someone");
    const where = a.region ? T("ev.in_region", {region: H3I.region(a.region)}) : "";
    switch (e.code) {
      case "town_became_neutral": case "town_neutral_taken": case "town_captured":
        return T("ev." + e.code, {player: c(a.player), town: a.town, type: H3I.town(a.type), from: a.from ? c(a.from) : ""});
      case "mines_taken":
        return T("ev.mines_taken", {player: c(a.player), mines: (a.mines || []).map(([k, n]) => `${H3I.res(k).toLowerCase()} ×${n}`).join(", ")});
      case "hero_hired": return T("ev.hero_hired", {player: c(a.player), hero: H3I.heroName(a.hero, a.id), cls: H3I.cls(a.cls)});
      case "hero_level": return T("ev.hero_level", {player: c(a.player), hero: H3I.heroName(a.hero, a.id), level: a.level});
      case "hero_lost": return T("ev.hero_lost", {player: c(a.player), hero: H3I.heroName(a.hero, a.id), level: a.level});
      case "artifacts_gained":
        return T("ev.artifacts_gained", {player: c(a.player), items: (a.items || []).map(H3I.artifact).join(", ") + (a.more ? T("ev.more", {n: a.more}) : "")});
      case "eliminated": return T(a.no_heroes ? "ev.eliminated_nh" : "ev.eliminated", {player: c(a.player)});
      case "army_drop": return T("ev.army_drop", {player: c(a.player), pct: a.pct, before: f(a.before), after: f(a.after)});
      case "treasury_drop": return T("ev.treasury_drop", {player: c(a.player), before: f(a.before), after: f(a.after)});
      case "artifact_pickup": return T("ev.artifact_pickup", {who, artifact: H3I.artifact(a.artifact), where});
      case "guards_defeated": case "loot_collected": {
        const items = (a.items || []).map(([k, n]) => [e.code === "guards_defeated" ? H3I.creature(k) : H3I.object("resource", k), n]);
        return T("ev." + e.code, {who, where, items: list(items, a.more)});
      }
      case "region_half": return a.leader
        ? T("ev.region_half_leader", {region: H3I.region(a.region), half: a.half, total: a.total, leader: c(a.leader)})
        : T("ev.region_half", {region: H3I.region(a.region), half: a.half, total: a.total});
      case "region_cleared": return a.leader
        ? T("ev.region_cleared_leader", {region: H3I.region(a.region), total: a.total, leader: c(a.leader)})
        : T("ev.region_cleared", {region: H3I.region(a.region), total: a.total});
      default: return T("ev.unknown", {code: e.code});
    }
  };

  // ---- static page texts ----
  H3I.apply = () => {
    document.documentElement.lang = H3I.lang;
    document.title = H3I.t("page_title");
    document.querySelectorAll("[data-i18n]").forEach(el => { el.textContent = H3I.t(el.dataset.i18n); });
    document.querySelectorAll("[data-i18n-h]").forEach(el => { el.innerHTML = H3I.t(el.dataset.i18nH); });
    document.querySelectorAll("[data-i18n-ph]").forEach(el => { el.placeholder = H3I.t(el.dataset.i18nPh); });
    document.querySelectorAll("[data-i18n-title]").forEach(el => { el.title = H3I.t(el.dataset.i18nTitle); });
    document.querySelectorAll("#langs button").forEach(b => b.classList.toggle("on", b.dataset.lang === H3I.lang));
    document.querySelectorAll("a[href^='/privacy']").forEach(a => { a.href = "/privacy?lang=" + H3I.lang; });
  };
  H3I.set = lang => {
    if (!LANGS.includes(lang) || lang === H3I.lang) return;
    H3I.lang = lang;
    try { localStorage.setItem("h3a_lang", lang); } catch (e) {}
    H3I.apply();
    if (H3I.onChange) H3I.onChange();
  };
})();
