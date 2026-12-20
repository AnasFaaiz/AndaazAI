"""Shared look and feel for every page AndaazAI produces (home, login, recipe).

One set of design tokens (colors, type, spacing) and a few shared components (buttons, chips,
notes, top bar), so the pages cannot drift apart. No external fonts or files: pages must work
offline and from a plain `file://` URL.

Contrast: every text/background pair below is at least WCAG AA (4.5:1) for normal text.
"""

LIGHT = {
    "bg": "#f6f4ef",
    "surface": "#ffffff",
    "surface-2": "#efece5",
    "fg": "#1e1a16",
    "muted": "#5c534a",
    "line": "#e2ddd3",
    "accent": "#b84a0a",
    "accent-hover": "#9a3d06",
    "accent-fg": "#ffffff",
    "accent-soft": "#fbeadc",
    "ok": "#16693a",
    "ok-soft": "#ddf1e4",
    "warn": "#774900",
    "warn-soft": "#faefd0",
    "bad": "#a02020",
    "bad-soft": "#fbe1e1",
    "shadow": "0 1px 2px rgba(30,26,22,.06),0 8px 24px rgba(30,26,22,.06)",
}

DARK = {
    "bg": "#12100d",
    "surface": "#1c1814",
    "surface-2": "#26211b",
    "fg": "#f2ece3",
    "muted": "#b8ac9d",
    "line": "#352e26",
    "accent": "#f08a3c",
    "accent-hover": "#f79d58",
    "accent-fg": "#1a0f05",
    "accent-soft": "#33241a",
    "ok": "#7fd69c",
    "ok-soft": "#173424",
    "warn": "#f0c36a",
    "warn-soft": "#352b12",
    "bad": "#ff9d9d",
    "bad-soft": "#3d1b1b",
    "shadow": "0 1px 2px rgba(0,0,0,.4),0 8px 24px rgba(0,0,0,.35)",
}


def _vars(tokens: dict[str, str]) -> str:
    return ";".join(f"--{k}:{v}" for k, v in tokens.items())


BASE_CSS = (
    ":root{"
    + _vars(LIGHT)
    + ";--radius:14px;--radius-sm:10px}"
    + "@media(prefers-color-scheme:dark){:root:not([data-theme=light]){"
    + _vars(DARK)
    + "}}:root[data-theme=dark]{"
    + _vars(DARK)
    + "}"
    + """
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--fg);font:17px/1.6 system-ui,-apple-system,
"Segoe UI",Roboto,"Helvetica Neue",sans-serif}
a{color:var(--accent)}
:focus-visible{outline:3px solid var(--accent);outline-offset:2px;border-radius:6px}
[hidden]{display:none!important}
.topbar{background:var(--surface);border-bottom:1px solid var(--line)}
.topbar-in{max-width:1100px;margin:0 auto;padding:.6rem 1.25rem;display:flex;align-items:center;
justify-content:space-between;gap:1rem}
.brand{display:inline-flex;align-items:center;gap:.5rem;font-weight:800;letter-spacing:-.01em;
color:var(--fg);text-decoration:none;font-size:1.1rem}
.brand i{display:inline-block;width:1.5rem;height:1.5rem;border-radius:7px;background:var(--accent)}
.topbar a.back{font-weight:600;text-decoration:none;color:var(--accent);margin-right:auto;
margin-left:1rem}
.topbar a.back:hover{text-decoration:underline}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:.4rem;font:inherit;
font-weight:700;border-radius:var(--radius-sm);padding:.7rem 1.2rem;border:1px solid transparent;
cursor:pointer;text-decoration:none;line-height:1.2;min-height:46px}
.btn-primary{background:var(--accent);color:var(--accent-fg)}
.btn-primary:hover{background:var(--accent-hover)}
.btn-secondary{background:var(--surface);color:var(--fg);border-color:var(--line)}
.btn-secondary:hover{border-color:var(--accent);color:var(--accent)}
.btn-ghost{background:transparent;color:var(--muted);padding:.5rem .8rem;min-height:40px}
.btn-ghost:hover{color:var(--fg);background:var(--surface-2)}
.btn[disabled]{opacity:.5;cursor:default}
.theme-btn{font:inherit;border:1px solid var(--line);background:var(--surface);color:var(--fg);
border-radius:999px;min-width:40px;height:40px;cursor:pointer;font-size:1.05rem}
.theme-btn:hover{border-color:var(--accent)}
.chip{display:inline-flex;align-items:center;gap:.3rem;border-radius:999px;padding:.1rem .7rem;
font-size:.82rem;font-weight:700;white-space:nowrap}
.chip.high{background:var(--ok-soft);color:var(--ok)}
.chip.medium{background:var(--warn-soft);color:var(--warn)}
.chip.low{background:var(--bad-soft);color:var(--bad)}
.note,.banner{display:flex;gap:.6rem;align-items:flex-start;border-radius:var(--radius-sm);
padding:.7rem .95rem;margin:.9rem 0;background:var(--warn-soft);color:var(--warn);font-size:.95rem}
.note.bad,.banner.bad{background:var(--bad-soft);color:var(--bad)}
.note::before,.banner::before{content:"i";flex:none;width:1.3rem;height:1.3rem;border-radius:50%;border:2px solid
currentColor;font:700 .8rem/1 system-ui;display:inline-flex;align-items:center;justify-content:center;
margin-top:.15rem}
.card{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);
box-shadow:var(--shadow)}
@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
"""
)

# Runs from <head> so the saved theme is applied before first paint.
THEME_JS = """
var KEY='andaazai-theme',root=document.documentElement;
try{var saved=localStorage.getItem(KEY);if(saved==='light'||saved==='dark')root.dataset.theme=saved;}catch(x){}
function isDark(){var t=root.dataset.theme;
  return t?t==='dark':window.matchMedia('(prefers-color-scheme: dark)').matches;}
function paintToggle(){document.querySelectorAll('[data-theme-toggle]').forEach(function(b){
  b.textContent=isDark()?'\\u2600':'\\u263E';
  b.setAttribute('aria-label',isDark()?'Switch to light theme':'Switch to dark theme');});}
document.addEventListener('DOMContentLoaded',function(){
  document.querySelectorAll('[data-theme-toggle]').forEach(function(b){
    b.addEventListener('click',function(){var next=isDark()?'light':'dark';root.dataset.theme=next;
      try{localStorage.setItem(KEY,next);}catch(x){}paintToggle();});});
  paintToggle();});
"""

FAVICON = (
    '<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,'
    "%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E"
    "%3Crect width='64' height='64' rx='14' fill='%23b84a0a'/%3E"
    "%3Cpath d='M16 32h32a16 16 0 0 1-32 0Z' fill='%23fff'/%3E"
    "%3Cpath d='M12 32h40' stroke='%23fff' stroke-width='4' stroke-linecap='round'/%3E"
    "%3Cpath d='M25 24c0-4 3-5 3-9M33 24c0-4 3-5 3-9M41 24c0-4 3-5 3-9' "
    "fill='none' stroke='%23fde6c4' stroke-width='3' stroke-linecap='round'/%3E%3C/svg%3E\">"
)

TOPBAR = (
    '<div class="topbar"><div class="topbar-in">'
    '<a class="brand" href="{home}"><i aria-hidden="true"></i>AndaazAI</a>'
    '{extra}<button type="button" class="theme-btn" data-theme-toggle aria-label="Switch theme">'
    "\u263e</button></div></div>"
)


def topbar(*, home: str = "#", extra: str = "") -> str:
    return TOPBAR.format(home=home, extra=extra)
