// Sonnenhaus card: the 3D house with live values, drawn by the same code as the page of Sonnenhaus. That code and the
// house come from there (through Home Assistant, see card.py); this file only puts them into a dashboard.
const TEXT = {
  en: { waiting: "Loading the house …", lost: "No connection to Sonnenhaus", none: "There is no 3D house. It needs Sonnenhaus 0.10 or newer with a house file.", failed: "The house couldn't be loaded.", height: "Height in pixels (empty: automatic)", headline: "Show the headline", pictures: "Always use ready-made pictures (for slow tablets)" },
  de: { waiting: "Das Haus wird geladen …", lost: "Keine Verbindung zu Sonnenhaus", none: "Es gibt kein 3D-Haus. Dafür braucht es Sonnenhaus 0.10 oder neuer mit einer Hausdatei.", failed: "Das Haus konnte nicht geladen werden.", height: "Höhe in Pixeln (leer: automatisch)", headline: "Überschrift anzeigen", pictures: "Immer fertige Bilder nehmen (für langsame Tablets)" },
};
const langOf = (hass) => ((hass?.locale?.language || hass?.language || "en").startsWith("de") ? "de" : "en");

const CSS = `
:host{display:block;height:100%}
*{box-sizing:border-box}
ha-card{position:relative;overflow:hidden;height:var(--sh-height,480px);min-height:260px;container-type:size}
.stage{width:100%;height:100%;min-height:0;font:400 16px/1.5 "Hanken Grotesk Sonnenhaus",var(--ha-font-family-body,system-ui),sans-serif;font-variant-numeric:tabular-nums;-webkit-user-select:none;user-select:none}
.stage h1,.stage p{margin:0}
.stage button{font:inherit;color:inherit;cursor:pointer}
.stage .tag{color:#f3f7fd}
.say{position:absolute;inset:18px 20px auto;pointer-events:none;transition:opacity .25s}
.near .say{opacity:0}
.say h1{font-size:clamp(20px,6.4cqw,34px)}
.compass{position:absolute;right:12px;bottom:12px;width:38px;height:38px;border-radius:50%;border:0;display:grid;place-items:center;background:rgb(13 20 32/.72);color:#f3f7fd}
.compass .icon{width:19px;height:19px;fill:currentColor;stroke:none}
.plain .say{display:none}
.flat{display:flex;flex-direction:column;justify-content:center;gap:16px;padding:18px 20px}
.flat canvas,.flat .compass{display:none}
.flat .say,.flat .tags{position:static}
.flat .tags{display:grid;grid-template-columns:repeat(auto-fit,minmax(138px,1fr));gap:10px}
.flat .tag{position:static;transform:none!important}
.note{position:absolute;z-index:2;left:50%;bottom:16px;transform:translateX(-50%);max-width:calc(100% - 120px);margin:0;padding:8px 14px;border-radius:12px;background:rgb(13 20 32/.82);color:#f3f7fd;font-size:14px;line-height:1.4;text-align:center}
.note:empty{display:none}
@container (max-height:420px){.say{inset:12px 16px auto}.say h1{font-size:19px}.say p{font-size:12.5px;margin-top:1px}.stage .tag{gap:6px;padding:4px 8px 4px 6px;border-radius:9px}.stage .tag b{font-size:14px}.stage .tag b i{font-size:11px}.stage .tag small{font-size:10.5px}.stage .tag .icon{width:16px;height:16px}.compass{width:30px;height:30px}}
@container (min-width:760px) and (min-height:421px){.say{inset:26px 28px auto}.say p{font-size:17px}.stage .tag b{font-size:20px}}
`;

// The modules import each other by relative names. Loaded with the sign-in of Home Assistant, they get addresses that only
// exist in this browser tab.
const pictures = new Map();
function picture(hass, entry) {
  if (!pictures.has(entry)) pictures.set(entry, fetchPicture(hass, entry).catch((e) => { pictures.delete(entry); throw e; }));
  return pictures.get(entry);
}
async function fetchPicture(hass, entry) {
  const r = await hass.fetchWithAuth(`/api/sonnenhaus/house/${entry}`);
  if (!r.ok) throw Object.assign(new Error(`status ${r.status}`), { none: r.status === 404 });
  const p = await r.json(), at = new Map();
  const address = (name) => {
    if (!at.has(name)) {
      const code = p.modules[name].replace(/\b(from|import)(\s*)"(\.{1,2}\/[^"]+)"/g, (_, word, gap, to) => `${word}${gap}"${address(new URL(to, "http://x/" + name).pathname.slice(1))}"`);
      at.set(name, URL.createObjectURL(new Blob([code], { type: "text/javascript" })));
    }
    return at.get(name);
  };
  const [stage, words, house] = await Promise.all(["js/stage.js", "js/i18n.js", "js/house.js"].map((n) => import(address(n))));
  try { document.fonts.add(await new FontFace("Hanken Grotesk Sonnenhaus", Uint8Array.from(atob(p.font), (c) => c.charCodeAt(0)), { weight: "100 900" }).load()); } catch { /* then with another font */ }
  return { ...p, createStage: stage.createStage, useLang: words.useLang, house: house.default };
}

// Ready-made pictures, for devices that can't draw the house. An image can't sign in to Home Assistant, so they are fetched
// first, each once.
const files = new Map();
function still(card, entry, name) {
  const key = `${entry}/${name}`;
  if (!files.has(key)) {
    files.set(key, (async () => {
      const r = await card.hass.fetchWithAuth(`/api/sonnenhaus/stills/${key}`);
      if (!r.ok) throw new Error(`${name}: status ${r.status}`);
      return URL.createObjectURL(await r.blob());
    })().catch((e) => { files.delete(key); throw e; }));
  }
  return files.get(key);
}

class SonnenhausCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._card = document.createElement("ha-card");
    this._note = document.createElement("p");
    this._note.className = "note";
    this._style = document.createElement("style");
    this._style.textContent = CSS;
    this._card.append(this._note);
    this.shadowRoot.append(this._style, this._card);
  }

  static getStubConfig() { return {}; }
  static getConfigForm() {
    const text = TEXT[langOf(document.querySelector("home-assistant")?.hass)];
    return {
      schema: [{ name: "headline", default: true, selector: { boolean: {} } }, { name: "pictures", default: false, selector: { boolean: {} } }, { name: "height", selector: { number: { min: 260, max: 1600, mode: "box", unit_of_measurement: "px" } } }],
      computeLabel: (x) => text[x.name],
    };
  }

  setConfig(config) {
    if (config.height != null && !(config.height >= 100 && config.height <= 4000)) throw new Error("height: 100 to 4000");
    const other = this._config && (this._config.entry_id !== config.entry_id || !!this._config.pictures !== !!config.pictures);
    this._config = config;
    this._arrange();
    if (other) { this._leave(); this._drop(); this._begin(); }
  }
  set hass(hass) {
    const lang = langOf(hass), changed = this._hass && langOf(this._hass) !== lang;
    this._hass = hass;
    if (changed && this._pic) { this._pic.useLang(lang); this._draw(); }
    this._begin();
  }
  get hass() { return this._hass; }
  // "panel": the only card of a view; "grid": in a section, which gives it its height
  set layout(layout) { this._layout = layout; this._arrange(); }
  get layout() { return this._layout; }
  getCardSize() { return Math.ceil((this._config?.height || 480) / 50); }
  getGridOptions() { return { columns: "full", rows: this._config?.height ? "auto" : 9, min_rows: 5, min_columns: 6 }; }

  _arrange() {
    const h = this._config?.height, panel = this._layout === "panel";
    this._card.style.setProperty("--sh-height", h ? h + "px" : panel ? "calc(100dvh - var(--header-height, 56px) - env(safe-area-inset-top) - env(safe-area-inset-bottom))" : this._layout === "grid" ? "100%" : "480px");
    this._card.style.borderRadius = panel ? "0" : "";
    this._view?.el.classList.toggle("plain", this._config?.headline === false);
    this._view?.measure();
  }

  connectedCallback() { this._here = true; clearTimeout(this._bye); this._begin(); }
  // The 3D view costs memory, and a browser only allows a few. Whoever comes right back finds it as it was.
  disconnectedCallback() { this._here = false; this._leave(); this._bye = setTimeout(() => this._drop(), 15000); }

  _begin() {
    if (!this._here || !this._hass || !this._config || this._live) return;
    if (!this._view) this._say(this._text.waiting);
    const msg = { type: "sonnenhaus/live", ...(this._config.entry_id && { entry_id: this._config.entry_id }) };
    const live = this._live = this._hass.connection.subscribeMessage((m) => { if (this._live !== live) return; this._now = m; this._show(); }, msg);
    live.catch(() => { if (this._live === live) this._live = null; this._say(this._text.lost); });
    this._clock = setInterval(() => this._draw(), 60000); // the sun moves on, too
  }
  _leave() { clearInterval(this._clock); this._live?.then((stop) => stop(), () => {}); this._live = null; }
  _drop() { this._view?.stop(); this._view?.el.remove(); this._view = null; }

  get _text() { return TEXT[langOf(this._hass)]; }
  _say(text) { this._note.textContent = text; }

  async _show() {
    const m = this._now;
    if (this._view) return this._draw();
    if (!m.entry_id) return this._say(this._text.lost);
    if (this._loading) return;
    this._loading = true;
    try {
      const pic = this._pic = await picture(this._hass, m.entry_id);
      if (!this._here || this._view) return;
      pic.useLang(langOf(this._hass));
      const view = this._view = pic.createStage({
        pictures: () => (name) => still(this, m.entry_id, name),
        model: () => pic.house, place: () => ({ lat: this._hass.config.latitude, lon: this._hass.config.longitude }),
        room: () => ({ top: 24, bottom: 46, left: 0, right: 0 }), still: matchMedia("(prefers-reduced-motion:reduce)").matches,
        onPick: (k) => { const entityId = this._now?.entities?.[k]; if (entityId) this.dispatchEvent(new CustomEvent("hass-more-info", { detail: { entityId }, bubbles: true, composed: true })); },
        onMove: (near) => view?.el.classList.toggle("near", near),
      });
      this._style.textContent = pic.css + CSS;
      this._card.prepend(view.el);
      view.tags.classList.add("wait");
      this._arrange();
      try { view.learn(pic.best); } catch { /* no clouds */ }
      view.start({ easy: !!this._config.pictures, onFail: () => { view.el.classList.add("flat"); view.tags.classList.remove("wait"); } });
      this._draw();
    } catch (e) {
      console.error("sonnenhaus-card", e);
      this._say(e.none ? this._text.none : this._text.failed);
      setTimeout(() => { if (this._here && !this._view && this._now) this._show(); }, 30000);
    } finally { this._loading = false; }
  }

  _draw() {
    const m = this._now, view = this._view;
    if (!view || !m) return;
    if (!m.ok || !m.now) { this._say(this._text.lost); view.draw({ ms: Date.now(), pv: null, house: null, grid: null, battery: null, soc: null, inverters: [{ online: false }] }); return; }
    this._say("");
    const inverters = [];
    for (const s of m.strings) {
      let i = inverters.find((x) => x.name === s.inverter);
      if (!i) inverters.push(i = { name: s.inverter, online: false, reading: { pv: 0, mppt: [] } });
      i.reading.mppt[s.nr - 1] = { w: s.w };
      if (s.w != null) { i.online = true; i.reading.pv += s.w; }
    }
    view.draw({ ms: Date.now(), ...m.now, consumers: m.consumers || [], strings: this._pic.strings, inverters: inverters.length ? inverters : [{ online: m.online, reading: { mppt: [] } }] });
  }
}

if (!customElements.get("sonnenhaus-card")) {
  customElements.define("sonnenhaus-card", SonnenhausCard);
  (window.customCards ||= []).push({ type: "sonnenhaus-card", name: "Sonnenhaus", description: "The 3D house with live solar, battery and grid values", documentationURL: "https://github.com/yniverz/hacs_sonnenhaus" });
}
