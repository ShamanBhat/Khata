import colorsys
import json
import re

from nicegui import app, ui

from .router import state

FONT = "https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap"

# name -> (background, accent). The first four are light, the rest dark.
PRESETS = {
    "Daylight": ("#f1f3fb", "#5b3df5"),
    "Sand": ("#faf4ec", "#e8590c"),
    "Ocean": ("#e9f4f8", "#0891b2"),
    "Rose": ("#fbf1f4", "#e11d48"),
    "Midnight": ("#0e1224", "#7c8cff"),
    "Forest": ("#0b1a15", "#34d399"),
    "Graphite": ("#131313", "#f5a524"),
    "Plum": ("#170f1e", "#c084fc"),
}
DEFAULT = "Daylight"
# Hue offsets in degrees of the two partner colours from the accent.
HARMONIES = {"Split complementary": (150, 210), "Analogous": (32, -32), "Triadic": (120, 240), "Complementary": (180, 200)}
DEFAULT_HARMONY = "Split complementary"
DENSITIES = {
    "Comfortable": {"pad": "24px", "row": "10px 14px", "gap": "1.5rem", "radius": "22px"},
    "Compact": {"pad": "16px", "row": "6px 12px", "gap": "1rem", "radius": "16px"},
}

# Voucher type -> hue in degrees, chosen for meaning rather than derived from the accent.
VOUCHER_HUES = {"Payment": 350, "Receipt": 152, "Contra": 215, "Journal": 265, "Sales": 175, "Purchase": 38,
                "Stock Journal": 200, "Manufacturing": 290, "Delivery Note": 20, "Sales Order": 130, "Purchase Order": 55}


def chip(vtype):
    """CSS classes for a voucher type's coloured chip."""
    return f"k-chip k-{vtype.replace(' ', '')}"


# ---------------------------------------------------------------- colour maths

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def is_hex(value):
    return isinstance(value, str) and bool(_HEX.match(value))


def _rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _hex(rgb):
    return "#" + "".join(f"{round(max(0, min(1, c)) * 255):02x}" for c in rgb)


def _hsl(h, s, l):
    return _hex(colorsys.hls_to_rgb((h % 360) / 360, max(0, min(1, l)), max(0, min(1, s))))


def _to_hsl(color):
    h, l, s = colorsys.rgb_to_hls(*_rgb(color))
    return h * 360, s, l


def _mix(a, b, t):
    return _hex(tuple(x + (y - x) * t for x, y in zip(_rgb(a), _rgb(b))))


def _rgba(color, alpha):
    r, g, b = (round(c * 255) for c in _rgb(color))
    return f"rgba({r},{g},{b},{alpha})"


def _lum(color):
    def lin(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in _rgb(color))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a, b):
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def is_dark(bg):
    return _lum(bg) < 0.2


def palette(bg, accent, harmony=DEFAULT_HARMONY):
    """Derive every UI colour from a background and an accent using hue-wheel and lightness maths."""
    dark = is_dark(bg)
    bh, bs, _ = _to_hsl(bg)
    ah, as_, al = _to_hsl(accent)
    as_ = max(as_, 0.45)

    # Keep the accent legible against the background.
    for _ in range(30):
        if _contrast(_hsl(ah, as_, al), bg) >= 3:
            break
        al = min(al + 0.03, 0.95) if dark else max(al - 0.03, 0.05)
    accent = _hsl(ah, as_, al)
    on_accent = "#ffffff" if _lum(accent) < 0.4 else "#14141f"

    # Partner colours share the accent's saturation and lightness at the harmony's hue offsets.
    sat = min(as_, 0.85)
    off2, off3 = HARMONIES.get(harmony, HARMONIES[DEFAULT_HARMONY])
    accent2 = _hsl(ah + off2, sat, al)
    accent3 = _hsl(ah + off3, sat, al)
    deep = _hsl(ah - 22, as_, al * 0.86 if on_accent == "#ffffff" else al)

    surface = _mix(bg, "#ffffff", 0.06 if dark else 0.8)
    side = _mix(bg, "#000000", 0.28) if dark else _mix(bg, "#ffffff", 0.55)
    text = _hsl(bh, min(bs, 0.3), 0.94) if dark else _hsl(bh, min(bs, 0.5), 0.13)
    muted = _mix(text, bg, 0.42 if dark else 0.38)
    border = _mix(text, surface, 0.13)

    def tone(hue):
        return _mix(surface, _hsl(hue, 0.72, 0.5), 0.17), _hsl(hue, 0.68, 0.72 if dark else 0.3)

    pos_h, neg_h, warn_h = 152, 350, 38
    p = {
        "dark": dark, "bg": bg, "accent": accent, "accent2": accent2, "accent3": accent3, "deep": deep,
        "on-accent": on_accent, "surface": surface, "surface2": _mix(surface, accent, 0.07), "side": side,
        "text": text, "muted": muted, "border": border,
        "accent-soft": _rgba(accent, 0.16 if dark else 0.11),
        "glow": _rgba(accent, 0.18 if dark else 0.14), "glow2": _rgba(accent2, 0.13 if dark else 0.10),
        "pos": _hsl(pos_h, 0.62, 0.5 if dark else 0.36), "neg": _hsl(neg_h, 0.75, 0.62 if dark else 0.5),
        "shadow": "0 20px 44px -26px rgba(0,0,0,.85)" if dark else f"0 16px 40px -24px {_rgba(accent, 0.5)}",
    }
    for key, hue in (("pos", pos_h), ("neg", neg_h), ("warn", warn_h), ("acc", ah)):
        p[f"{key}-bg"], p[f"{key}-fg"] = tone(hue)
    for vtype, hue in VOUCHER_HUES.items():
        slug = vtype.replace(" ", "")
        p[f"{slug}-bg"], p[f"{slug}-fg"] = tone(hue)
    return p


def counterpart(bg, accent):
    """A background of the opposite lightness, tinted with the accent's hue."""
    h, _, _ = _to_hsl(accent)
    return _hsl(h, 0.45, 0.965) if is_dark(bg) else _hsl(h, 0.35, 0.075)


def series_colors(p, n):
    """`n` chart colours: the accent and its partners, then steps round the hue wheel by the golden angle."""
    h, s, l = _to_hsl(p["accent"])
    base = [p["accent"], p["accent2"], p["accent3"]]
    return (base + [_hsl(h + i * 137.5, min(s, 0.8), l) for i in range(1, n)])[:n]


# ---------------------------------------------------------------- stored choice

def stored():
    t = dict(app.storage.general.get("theme") or {})
    if not (is_hex(t.get("bg")) and is_hex(t.get("accent"))):
        bg, accent = PRESETS[DEFAULT]
        t = {"name": DEFAULT, "bg": bg, "accent": accent}
    if t.get("harmony") not in HARMONIES:
        t["harmony"] = DEFAULT_HARMONY
    if t.get("density") not in DENSITIES:
        t["density"] = "Comfortable"
    return t


def current():
    t = stored()
    return palette(t["bg"], t["accent"], t["harmony"])


def set_theme(**changes):
    """Save theme changes (name, bg, accent, harmony, density) and apply them to the open page."""
    t = {**stored(), **changes}
    app.storage.general["theme"] = t
    p = palette(t["bg"], t["accent"], t["harmony"])
    ui.run_javascript(f"document.getElementById('k-vars').textContent={json.dumps(_vars_css(p, t['density']))}")
    state()["dark"].value = p["dark"]
    return p


def toggle_mode():
    """Switch between light and dark with the same accent. Switching back restores the theme you came from."""
    t = stored()
    back = t.get("other") or {}
    if back.get("accent") == t["accent"] and is_hex(back.get("bg")) and is_dark(back["bg"]) != is_dark(t["bg"]):
        new = {"name": back.get("name", "Custom"), "bg": back["bg"]}
    else:
        new = {"name": "Custom", "bg": counterpart(t["bg"], t["accent"])}
    set_theme(**new, other={"name": t["name"], "bg": t["bg"], "accent": t["accent"]})


def _vars_css(p, density="Comfortable"):
    items = ";".join(f"--k-{k}:{v}" for k, v in p.items() if k != "dark")
    items += ";" + ";".join(f"--k-{k}:{v}" for k, v in DENSITIES[density].items())
    items += f";--q-primary:{p['accent']};--q-secondary:{p['accent2']};--q-accent:{p['accent3']}"
    items += f";--q-positive:{p['pos']};--q-negative:{p['neg']}"
    return "body{" + items + "}"


def apply():
    t = stored()
    p = palette(t["bg"], t["accent"], t["harmony"])
    ui.add_head_html(f'<link href="{FONT}" rel="stylesheet"><style>{_static_css()}</style>'
                     f'<style id="k-vars">{_vars_css(p, t["density"])}</style>')
    state()["dark"] = ui.dark_mode(p["dark"])


# ---------------------------------------------------------------- stylesheet

def _static_css():
    chips = "".join(f".k-{t}{{background:var(--k-{t}-bg);color:var(--k-{t}-fg)}}" for t in (v.replace(" ", "") for v in VOUCHER_HUES))
    stagger = "".join(f".k-page>:nth-child({i}){{animation-delay:{i * 0.05:.2f}s}}" for i in range(1, 9))
    stagger += "".join(f".k-row:nth-child({i}){{animation-delay:{i * 0.025:.3f}s}}" for i in range(1, 16))
    stagger += "".join(f".k-side .k-nav:nth-of-type({i}){{animation-delay:{i * 0.04:.2f}s}}" for i in range(1, 17))
    return CSS + chips + stagger


CSS = """
:root{--k-ease:cubic-bezier(.4,0,.2,1);--k-spring:cubic-bezier(.34,1.56,.64,1)}
body,body.body--dark{font-family:'Plus Jakarta Sans',sans-serif;color:var(--k-text);
 background:radial-gradient(1000px 560px at 100% -8%,var(--k-glow),transparent 62%),
 radial-gradient(760px 480px at -8% 108%,var(--k-glow2),transparent 62%),var(--k-bg);background-attachment:fixed}
::selection{background:var(--k-accent);color:var(--k-on-accent)}
*{scrollbar-width:thin;scrollbar-color:var(--k-border) transparent}
.num{font-variant-numeric:tabular-nums}
.k-muted{color:var(--k-muted)}
.k-label{color:var(--k-muted);font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.07em}
.q-layout,.q-page{background:transparent}

@keyframes k-rise{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:none}}
@keyframes k-slide{from{opacity:0;transform:translateX(-12px)}to{opacity:1;transform:none}}
@keyframes k-pop{0%{transform:scale(.6);opacity:0}70%{transform:scale(1.06)}100%{transform:scale(1);opacity:1}}
@keyframes k-spin{to{transform:rotate(360deg)}}
@keyframes k-pulse{0%,100%{box-shadow:0 0 0 0 var(--k-accent-soft)}50%{box-shadow:0 0 0 8px transparent}}

/* layout */
.k-page{gap:var(--k-gap)}
.k-page>*{animation:k-rise .5s var(--k-ease) backwards}
.k-title{background:linear-gradient(90deg,var(--k-text) 30%,var(--k-accent));-webkit-background-clip:text;background-clip:text;
 color:transparent;letter-spacing:-.025em;line-height:1.1}
.k-top{background:transparent;color:var(--k-text);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);
 border-bottom:1px solid transparent;transition:border-color .3s var(--k-ease),background-color .3s var(--k-ease)}
.k-top:hover{border-bottom-color:var(--k-border)}
.k-crumb{color:var(--k-muted);font-weight:600;font-size:13px}
.k-search{min-width:240px;border:1px solid var(--k-border);border-radius:14px;padding:7px 12px;background:var(--k-surface);
 color:var(--k-muted);cursor:pointer;transition:border-color .25s var(--k-ease),box-shadow .25s var(--k-ease)}
.k-search:hover{border-color:var(--k-accent);box-shadow:0 0 0 4px var(--k-accent-soft)}
.k-kbd{border:1px solid var(--k-border);border-bottom-width:2px;border-radius:6px;padding:0 6px;font-size:11px;font-weight:700}

/* sidebar */
.k-side{background:var(--k-side);border-right:1px solid var(--k-border);color:var(--k-text);backdrop-filter:blur(16px)}
.k-logo{width:42px;height:42px;border-radius:14px;display:flex;align-items:center;justify-content:center;
 color:var(--k-on-accent);background:linear-gradient(135deg,var(--k-accent),var(--k-accent2));
 box-shadow:0 10px 24px -10px var(--k-accent);transition:transform .4s var(--k-spring)}
.k-logo:hover{transform:rotate(-8deg) scale(1.08)}
.k-nav-section{color:var(--k-muted);font-size:10.5px;font-weight:800;text-transform:uppercase;letter-spacing:.12em;
 padding:14px 14px 6px;opacity:.8}
.q-btn.k-nav{border-radius:12px;font-weight:600;padding:6px 12px;min-height:38px;
 transition:transform .25s var(--k-ease),background-color .25s var(--k-ease),color .25s var(--k-ease),box-shadow .25s var(--k-ease);
 animation:k-slide .5s var(--k-ease) backwards}
.q-btn.k-nav:hover{background:var(--k-accent-soft);transform:translateX(4px)}
.q-btn.k-nav .q-icon{transition:transform .25s var(--k-spring)}
.q-btn.k-nav:hover .q-icon{transform:scale(1.15)}

/* cards */
body .q-card.k-card{background:var(--k-surface);color:var(--k-text);border:1px solid var(--k-border);border-radius:var(--k-radius);
 box-shadow:var(--k-shadow);padding:var(--k-pad);transition:border-color .3s var(--k-ease),box-shadow .3s var(--k-ease),transform .3s var(--k-ease)}
body .q-card.k-card:hover{border-color:var(--k-accent-soft)}
body .q-card.k-stat{cursor:default}
body .q-card.k-stat:hover{transform:translateY(-4px);border-color:var(--k-accent)}
body .q-card.k-stat.k-link{cursor:pointer}
.k-stat .k-icon{transition:transform .35s var(--k-spring)}
.k-stat:hover .k-icon{transform:scale(1.12) rotate(-6deg)}
body .q-card.k-hero{border-radius:calc(var(--k-radius) + 6px);padding:30px 34px;color:var(--k-on-accent);min-width:300px;
 position:relative;overflow:hidden;border:0;
 background:radial-gradient(circle at 88% 6%,var(--k-accent2) 0,transparent 52%),linear-gradient(135deg,var(--k-accent),var(--k-deep));
 box-shadow:0 26px 50px -26px var(--k-accent);transition:transform .35s var(--k-ease)}
body .q-card.k-hero:hover{transform:translateY(-3px)}
.k-hero::after{content:"";position:absolute;inset:-60%;pointer-events:none;
 background:conic-gradient(from 0deg,transparent 0,rgba(255,255,255,.14) 12%,transparent 30%);animation:k-spin 16s linear infinite}
.k-hero>*{position:relative;z-index:1}
.k-dialog{max-height:90vh;overflow:auto}

/* icons, chips and tones */
.k-icon{width:44px;height:44px;border-radius:14px;display:flex;align-items:center;justify-content:center;flex:none}
.k-icon.k-small{width:34px;height:34px;border-radius:11px}
.k-tone-pos{background:var(--k-pos-bg);color:var(--k-pos-fg)}
.k-tone-neg{background:var(--k-neg-bg);color:var(--k-neg-fg)}
.k-tone-warn{background:var(--k-warn-bg);color:var(--k-warn-fg)}
.k-tone-acc{background:var(--k-acc-bg);color:var(--k-acc-fg)}
.k-chip{border-radius:999px;padding:3px 12px;font-size:12px;font-weight:700;white-space:nowrap;animation:k-pop .4s var(--k-ease) backwards}
.k-chip.k-still{animation:none}
.k-pill{background:var(--k-surface);border:1px solid var(--k-border);color:var(--k-muted)}
.k-nest{margin-left:46px;padding:4px 0 6px 16px;border-left:2px solid var(--k-border);width:calc(100% - 46px)}

/* lists */
.k-row{border-radius:14px;padding:var(--k-row);animation:k-rise .45s var(--k-ease) backwards;
 transition:background-color .2s var(--k-ease),transform .2s var(--k-ease)}
.k-row:hover{background:var(--k-accent-soft);transform:translateX(4px)}
.k-row.k-link{cursor:pointer}
.k-colhead{padding:0 14px;color:var(--k-muted);font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.06em}
.k-avatar{width:36px;height:36px;border-radius:12px;display:flex;align-items:center;justify-content:center;font-weight:800;flex:none}

/* empty states, quick actions and alerts */
.k-empty{padding:28px 12px;text-align:center;color:var(--k-muted)}
.k-empty .k-icon{width:56px;height:56px;border-radius:18px;margin-bottom:6px}
.k-action{border:1px solid var(--k-border);border-radius:18px;padding:14px 16px;background:var(--k-surface);cursor:pointer;
 transition:transform .3s var(--k-spring),border-color .25s var(--k-ease),box-shadow .25s var(--k-ease)}
.k-action:hover{transform:translateY(-4px);border-color:var(--k-accent);box-shadow:var(--k-shadow)}
.k-action:hover .k-icon{animation:k-pulse 1.2s var(--k-ease)}
.k-alert{border-radius:14px;padding:var(--k-row);cursor:pointer;transition:background-color .2s var(--k-ease),transform .2s var(--k-ease)}
.k-alert:hover{background:var(--k-accent-soft);transform:translateX(4px)}
.k-alert .k-go,.k-row .k-go{opacity:.35}
.k-alert:hover .k-go,.k-row:hover .k-go{opacity:1}

/* sticky action bar */
.k-bar{position:sticky;bottom:12px;z-index:5;border-radius:18px;padding:10px 14px;background:var(--k-surface);
 border:1px solid var(--k-border);box-shadow:var(--k-shadow);backdrop-filter:blur(12px)}

/* tables */
.k-table thead th{font-weight:700;color:var(--k-muted);background:var(--k-surface2)}
.k-table thead th:first-child{border-top-left-radius:12px;border-bottom-left-radius:12px}
.k-table thead th:last-child{border-top-right-radius:12px;border-bottom-right-radius:12px}
.k-table td,.k-table th{border-color:var(--k-border)}
.k-table tbody tr:hover td{background:var(--k-accent-soft)}

/* statements */
.k-stmt{padding:7px 14px;border-radius:12px;transition:background-color .2s var(--k-ease),transform .2s var(--k-ease)}
.k-stmt:hover{background:var(--k-accent-soft)}
.k-stmt-head{color:var(--k-muted);font-size:12px;font-weight:700;text-transform:uppercase;letter-spacing:.05em;padding-top:16px}
.k-stmt-head:hover{background:transparent}
.k-stmt-group{font-weight:700}
.k-stmt-sub{font-weight:700;border-top:1px solid var(--k-border);border-radius:0 0 12px 12px}
.k-stmt-total{font-weight:800;font-size:1.05rem;background:var(--k-surface2);margin-top:10px}
.k-stmt-cols{color:var(--k-muted);font-size:12px;font-weight:700;background:var(--k-surface2);margin-bottom:4px}
.k-stmt-cols:hover{background:var(--k-surface2)}
.k-stmt.k-drill{cursor:pointer}
.k-stmt.k-drill:hover{transform:translateX(4px)}
.k-go{opacity:0;color:var(--k-accent);transition:opacity .2s var(--k-ease),transform .2s var(--k-ease)}
.k-drill:hover .k-go{opacity:1;transform:translateX(2px)}

/* buttons */
.q-btn{transition:transform .2s var(--k-ease),box-shadow .25s var(--k-ease),background-color .25s var(--k-ease),filter .2s}
.q-btn:not(.k-nav):hover{transform:translateY(-2px)}
.q-btn:not(.k-nav):active{transform:translateY(0) scale(.96)}
.q-btn.bg-primary:hover{box-shadow:0 14px 26px -12px var(--k-accent);filter:brightness(1.06)}
.q-btn--round:hover{transform:scale(1.12)}
.q-btn--flat:hover{background:var(--k-accent-soft)}

/* inputs, toggles, menus, tabs */
.q-field--outlined .q-field__control{border-radius:14px;transition:box-shadow .25s var(--k-ease)}
.q-field--outlined .q-field__control:before{border-color:var(--k-border);transition:border-color .25s var(--k-ease)}
.q-field--outlined:hover .q-field__control:before{border-color:var(--k-accent)}
.q-field--focused .q-field__control{box-shadow:0 0 0 4px var(--k-accent-soft)}
.q-field__native,.q-field__input,.q-field__marginal,.q-select__dropdown-icon{color:var(--k-text)}
.q-field__label{color:var(--k-muted)}
.q-btn-toggle{border:1px solid var(--k-border);border-radius:14px;overflow:hidden}
body .q-menu{background:var(--k-surface);color:var(--k-text);border:1px solid var(--k-border);border-radius:16px;box-shadow:var(--k-shadow)}
body .q-menu .q-item{transition:background-color .2s var(--k-ease)}
body .q-menu .q-item--active{color:var(--k-accent)}
.q-tab-panels,.q-tab-panel{background:transparent;color:inherit}
.q-tab-panel{padding:16px 0 0}
.q-tabs{color:var(--k-muted)}
.q-tab{border-radius:12px;transition:background-color .25s var(--k-ease),color .25s var(--k-ease)}
.q-tab:hover{background:var(--k-accent-soft)}
.q-tab--active{color:var(--k-accent)}
.q-separator{background:var(--k-border)}
.q-expansion-item{border:1px solid var(--k-border);border-radius:16px;overflow:hidden}
.q-notification{border-radius:14px;animation:k-pop .35s var(--k-ease)}
.q-dialog__backdrop{backdrop-filter:blur(6px)}
.q-linear-progress{border-radius:999px}

/* appearance picker */
.k-swatch{width:118px;border-radius:16px;padding:12px;cursor:pointer;border:2px solid transparent;
 transition:transform .3s var(--k-spring),box-shadow .25s var(--k-ease),border-color .25s var(--k-ease)}
.k-swatch:hover{transform:translateY(-3px) scale(1.03);box-shadow:0 14px 26px -16px rgba(0,0,0,.5)}
.k-swatch.k-on{border-color:var(--k-accent)}
.k-dot{width:22px;height:22px;border-radius:50%;box-shadow:0 0 0 2px rgba(255,255,255,.25);transition:transform .25s var(--k-spring)}
.k-dot:hover{transform:scale(1.25)}
.k-preview{border:1px solid var(--k-border);border-radius:18px;padding:16px;background:var(--k-bg)}

@layer overrides{
 .q-btn.k-nav{color:var(--k-muted)!important}
 .q-btn.k-nav:hover{color:var(--k-text)!important}
 .q-btn.k-nav.k-active{background:linear-gradient(135deg,var(--k-accent),var(--k-deep))!important;color:var(--k-on-accent)!important;
  box-shadow:0 12px 26px -12px var(--k-accent)}
 .q-btn.bg-primary{background:linear-gradient(135deg,var(--k-accent),var(--k-deep))!important;color:var(--k-on-accent)!important}
 .k-table.q-table__container,.k-table .q-table{background:transparent!important;color:var(--k-text)!important}
}

@media (prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;transition:none!important}}
"""
