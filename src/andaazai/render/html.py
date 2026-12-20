"""Turn a ViewModel into one static HTML page. No JS framework, no CDN, no network needed.

Every string that came from a recipe (i.e. from an LLM) goes through `html.escape`, and the page's
JavaScript only reads `data-*` attributes, so a hostile quote cannot inject markup or script.
"""

import base64
import mimetypes
import os
from html import escape as _esc
from pathlib import Path
from urllib.parse import quote

from andaazai.render.view_model import ImageSource, MomentView, ViewModel, fmt_range
from andaazai.schemas import ClipTimestamp

CSS = """
:root{--bg:#fbf8f3;--fg:#241c15;--muted:#6b5d4f;--card:#fff;--line:#e6ddd0;--accent:#c2570c;
--high:#1b7a3d;--high-bg:#dff3e5;--medium:#8a5a00;--medium-bg:#fbefcf;--low:#a32020;--low-bg:#fbdede}
@media(prefers-color-scheme:dark){:root{--bg:#171310;--fg:#f1e9df;--muted:#b3a595;--card:#221c17;
--line:#3a3028;--accent:#f08a3c;--high:#7fd69c;--high-bg:#1c3a27;--medium:#f0c36a;--medium-bg:#3d3015;
--low:#ff9a9a;--low-bg:#431e1e}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.5 system-ui,-apple-system,"Segoe UI",
Roboto,sans-serif}
.wrap{max-width:1100px;margin:0 auto;padding:1.25rem}
.layout{display:grid;gap:1.5rem;grid-template-columns:minmax(0,1fr)}
.layout.with-video{grid-template-columns:minmax(0,1fr) 340px}
aside.player{position:sticky;top:1rem;align-self:start;grid-column:2;grid-row:1}
.layout.with-video main{grid-column:1;grid-row:1}
video{width:100%;border-radius:10px;background:#000}
.hint{font-size:.8rem;color:var(--muted);margin:.4rem 0 0}
h1{margin:.2rem 0 .6rem;font-size:2rem}
h2{margin:2rem 0 .75rem;font-size:1.25rem;border-bottom:2px solid var(--line);padding-bottom:.3rem}
.badges{display:flex;flex-wrap:wrap;gap:.5rem}
.badge{background:var(--card);border:1px solid var(--line);border-radius:999px;padding:.2rem .8rem;
font-size:.9rem}
.badge b{color:var(--accent)}
.banner.warn{background:var(--medium-bg);color:var(--medium)}
.banner{background:var(--low-bg);color:var(--low);border-radius:8px;padding:.6rem .9rem;margin:.8rem 0;
font-weight:600}
.twists{background:var(--medium-bg);color:var(--fg);border-left:5px solid var(--accent);
border-radius:8px;padding:.8rem 1.1rem;margin:1.2rem 0}
.twists h2{margin:0 0 .4rem;border:0;font-size:1.1rem}.twists ul{margin:0;padding-left:1.2rem}
.scroll{overflow-x:auto}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);
border-radius:10px}
th,td{text-align:left;padding:.55rem .7rem;border-bottom:1px solid var(--line);vertical-align:top}
th{font-size:.8rem;text-transform:uppercase;letter-spacing:.04em;color:var(--muted)}
tr.done td{opacity:.5;text-decoration:line-through}
.cue{font-style:italic;color:var(--muted)}
.pill{display:inline-block;border-radius:999px;padding:.05rem .65rem;font-size:.8rem;font-weight:700}
.pill.high{background:var(--high-bg);color:var(--high)}
.pill.medium{background:var(--medium-bg);color:var(--medium)}
.pill.low{background:var(--low-bg);color:var(--low)}
button.clip{font:inherit;font-size:.85rem;border:1px solid var(--line);background:var(--card);
color:var(--accent);border-radius:6px;padding:.1rem .5rem;cursor:pointer}
button.clip[disabled]{color:var(--muted);cursor:default}
.step{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:1rem 1.2rem;
margin:0 0 1rem;break-inside:avoid}
.step h3{margin:0 0 .3rem;font-size:1.05rem}
.step .num{background:var(--accent);color:#fff;border-radius:50%;display:inline-block;width:1.7rem;
height:1.7rem;text-align:center;line-height:1.7rem;margin-right:.5rem;font-size:.95rem}
.quote{color:var(--muted);font-style:italic;margin:.3rem 0}
.frames{display:grid;grid-template-columns:1fr 1fr;gap:.8rem;margin:.8rem 0 .4rem}
figure{margin:0}
figcaption{font-size:.8rem;font-weight:700;text-transform:uppercase;color:var(--muted);
margin-bottom:.25rem}
.frames img,.strip img{width:100%;height:auto;border-radius:8px;border:1px solid var(--line);
cursor:zoom-in;display:block}
.missing{border:1px dashed var(--line);border-radius:8px;padding:1.2rem;color:var(--muted);
font-size:.85rem;text-align:center}
.look{background:var(--medium-bg);border-radius:8px;padding:.5rem .8rem;font-size:.95rem}
details.drawer{background:var(--card);border:1px solid var(--line);border-radius:12px;
padding:.6rem 1.1rem;margin-top:2rem}
details.drawer summary{cursor:pointer;font-weight:700;font-size:1.1rem}
.flow{display:flex;flex-wrap:wrap;gap:.4rem;align-items:center;color:var(--muted);font-size:.9rem;
margin:.6rem 0}
.flow span{background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:.1rem .5rem}
.moment{border-top:1px solid var(--line);padding:.8rem 0}
.moment dl{margin:.4rem 0;display:grid;grid-template-columns:max-content 1fr;gap:.15rem .8rem}
.moment dt{color:var(--muted);font-size:.85rem}.moment dd{margin:0}
#lightbox{position:fixed;inset:0;background:rgba(0,0,0,.88);display:none;align-items:center;
justify-content:center;z-index:50;cursor:zoom-out;padding:1rem}
#lightbox.open{display:flex}#lightbox img{max-width:100%;max-height:100%;border-radius:6px}
@media(max-width:900px){.layout.with-video{grid-template-columns:minmax(0,1fr)}
.layout.with-video main,aside.player{grid-column:1;grid-row:auto}
aside.player{position:sticky;top:0;z-index:5;background:var(--bg);padding:.4rem 0}
aside.player video{max-height:35vh}.frames{grid-template-columns:1fr}}
@media print{body{background:#fff;color:#000}.wrap{max-width:none;padding:0}
aside.player,#lightbox,.hint,button.clip,.cb{display:none!important}
.layout.with-video{grid-template-columns:1fr}.step,.moment{break-inside:avoid}
details.drawer:not([open]){display:none}
.frames img,.strip img{cursor:default}tr.done td{opacity:1;text-decoration:none}}
"""

JS = """
(function(){
var v=document.getElementById('player'),stopAt=null;
if(v){
  document.querySelectorAll('button.clip[data-start]').forEach(function(b){
    b.addEventListener('click',function(){
      v.currentTime=parseFloat(b.dataset.start);stopAt=parseFloat(b.dataset.end);
      v.play();v.scrollIntoView({block:'nearest',behavior:'smooth'});
    });
  });
  v.addEventListener('timeupdate',function(){
    if(stopAt!==null&&v.currentTime>=stopAt){v.pause();stopAt=null;}
  });
}
document.querySelectorAll('input.cb').forEach(function(c){
  c.addEventListener('change',function(){c.closest('tr').classList.toggle('done',c.checked);});
});
var lb=document.getElementById('lightbox'),lbImg=lb.querySelector('img');
document.querySelectorAll('img.zoom').forEach(function(img){
  img.addEventListener('click',function(){lbImg.src=img.src;lb.classList.add('open');});
});
lb.addEventListener('click',function(){lb.classList.remove('open');});
document.addEventListener('keydown',function(e){if(e.key==='Escape')lb.classList.remove('open');});
})();
"""


def e(text: object) -> str:
    return _esc(str(text), quote=True)


def _img_src(source: ImageSource, base_dir: Path, embed: bool) -> str | None:
    """Local file first (relative path, or a data URI when embedding), else the http(s) URL."""
    if source.local is not None and source.local.exists():
        if embed:
            mime = mimetypes.guess_type(source.local.name)[0] or "image/jpeg"
            data = base64.b64encode(source.local.read_bytes()).decode("ascii")
            return f"data:{mime};base64,{data}"
        rel = os.path.relpath(source.local.resolve(), base_dir.resolve())
        return quote(Path(rel).as_posix())
    return source.url


def _image(source: ImageSource, alt: str, base_dir: Path, embed: bool) -> str:
    src = _img_src(source, base_dir, embed)
    if src is None:
        return '<div class="missing">Frame not available</div>'
    return f'<img class="zoom" loading="lazy" src="{e(src)}" alt="{e(alt)}">'


def _pill(confidence: str) -> str:
    return f'<span class="pill {e(confidence)}">{e(confidence)}</span>'


def _clip_button(label: str, start: float, end: float, enabled: bool) -> str:
    if not enabled:
        return f'<span class="cue">{e(label)}</span>'
    return (
        f'<button type="button" class="clip" data-start="{start:.2f}" data-end="{end:.2f}" '
        f'title="Play this part of the video">\u25b6 {e(label)}</button>'
    )


def _clip(clip: ClipTimestamp, enabled: bool) -> str:
    return _clip_button(
        fmt_range(clip.start_sec, clip.end_sec), clip.start_sec, clip.end_sec, enabled
    )


def _header(vm: ViewModel) -> str:
    badges = [
        ("Ingredients", vm.ingredient_count),
        ("Steps", vm.step_count),
        ("Visual checkpoints", vm.checkpoint_count),
        ("Low-confidence flags", vm.low_confidence_count),
    ]
    items = "".join(f'<span class="badge"><b>{n}</b> {e(label)}</span>' for label, n in badges)
    banner = (
        '<div class="banner">DRY RUN: canned output, not a real recipe.</div>'
        if vm.is_dry_run
        else ""
    )
    notes = "".join(f'<div class="banner warn">{e(w)}</div>' for w in vm.recipe.warnings)
    return (
        f'<header><h1>{e(vm.recipe.dish_name)}</h1><div class="badges">{items}</div>'
        f"{banner}{notes}</header>"
    )


def _twists(vm: ViewModel) -> str:
    if not vm.recipe.dadis_twists:
        return ""
    items = "".join(f"<li>{e(t)}</li>" for t in vm.recipe.dadis_twists)
    return f'<section class="twists"><h2>Dadi\'s Twists</h2><ul>{items}</ul></section>'


def _ingredients(vm: ViewModel, has_video: bool) -> str:
    if not vm.recipe.ingredients:
        return ""
    rows = []
    for i, ing in enumerate(vm.recipe.ingredients):
        rows.append(
            "<tr>"
            f'<td><input class="cb" type="checkbox" id="ing{i}" aria-label="Got {e(ing.item)}"></td>'
            f'<td><label for="ing{i}"><b>{e(ing.item)}</b></label></td>'
            f'<td class="cue">\u201c{e(ing.spoken_cue)}\u201d</td>'
            f"<td>{e(ing.visual_anchor)} \u2192 <b>{e(ing.estimated_quantity)}</b></td>"
            f"<td>{_pill(ing.confidence)}</td>"
            f"<td>{_clip(ing.clip_timestamp, has_video)}</td>"
            "</tr>"
        )
    head = "<th></th><th>Ingredient</th><th>Cook said</th><th>Utensil \u2192 quantity</th>"
    head += "<th>Confidence</th><th>Clip</th>"
    return (
        '<section><h2>Ingredients</h2><div class="scroll"><table>'
        f"<thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table></div></section>"
    )


def _steps(vm: ViewModel, has_video: bool, base_dir: Path, embed: bool) -> str:
    cards = []
    for step in vm.recipe.steps:
        frames = ""
        cp = step.visual_checkpoint
        if cp is not None and step.step_number in vm.step_images:
            before, ready = vm.step_images[step.step_number]
            n = step.step_number
            frames = (
                '<div class="frames">'
                f"<figure><figcaption>Before</figcaption>"
                f"{_image(before, f'Step {n} before', base_dir, embed)}</figure>"
                f"<figure><figcaption>Ready</figcaption>"
                f"{_image(ready, f'Step {n} ready', base_dir, embed)}</figure></div>"
                f'<div class="look"><b>What to look for:</b> {e(cp.what_to_look_for)}</div>'
            )
        cards.append(
            '<article class="step">'
            f'<h3><span class="num">{step.step_number}</span>{e(step.instruction)}</h3>'
            f'<p class="quote">\u201c{e(step.spoken_quote)}\u201d</p>'
            f"<p>{_pill(step.confidence)} {_clip(step.clip_timestamp, has_video)}</p>"
            f"{frames}</article>"
        )
    if not cards:
        return ""
    return f"<section><h2>Steps</h2>{''.join(cards)}</section>"


def _moment(m: MomentView, has_video: bool, base_dir: Path, embed: bool) -> str:
    t = m.moment.timestamp_sec
    insp = m.inspection
    rows = [
        ("Spoken", f"\u201c{e(m.moment.spoken_quote)}\u201d"),
        ("Why flagged", e(m.moment.reason.replace("_", " "))),
        ("Question", e(m.moment.notes or "What is being added or done here?")),
    ]
    if insp is not None:
        rows += [
            ("Utensil anchor", e(insp.visual_anchor)),
            ("Estimated quantity", e(insp.estimated_quantity or "n/a")),
            ("Observation", e(insp.visual_observation)),
            ("Confidence", _pill(insp.confidence)),
        ]
    body = "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in rows)
    when = _clip_button(
        f"{t:.1f}s (frames {fmt_range(m.window_start, m.window_end)})",
        m.window_start,
        m.window_end,
        has_video,
    )
    strip = (
        f'<div class="strip">{_image(m.filmstrip, f"Filmstrip at {t:.1f}s", base_dir, embed)}</div>'
        if m.filmstrip.local is not None
        else '<div class="missing">Filmstrip image not found in this folder.</div>'
    )
    return (
        f'<div class="moment"><p><b>Moment {m.index + 1}</b> {when}</p>{strip}<dl>{body}</dl></div>'
    )


def _drawer(vm: ViewModel, has_video: bool, base_dir: Path, embed: bool) -> str:
    if not vm.moments:
        return ""
    flow = " \u2192 ".join(
        f"<span>{e(s)}</span>"
        for s in (
            "Audio transcribed",
            "Vague moments flagged",
            "5 frames across [t-3s, t+5s]",
            "Stitched filmstrip",
            "Vision reads the strip",
            "Recipe synthesized",
        )
    )
    moments = "".join(_moment(m, has_video, base_dir, embed) for m in vm.moments)
    note = (
        ""
        if vm.has_inspection_data
        else '<p class="hint">No inspections.json found, so only flagged moments are shown.</p>'
    )
    return (
        '<details class="drawer"><summary>How AndaazAI saw it</summary>'
        f'<div class="flow">{flow}</div>{note}{moments}</details>'
    )


FAVICON = (
    '<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,'
    "%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E"
    "%3Crect width='64' height='64' rx='14' fill='%23c2570c'/%3E"
    "%3Cpath d='M16 32h32a16 16 0 0 1-32 0Z' fill='%23fff'/%3E"
    "%3Cpath d='M12 32h40' stroke='%23fff' stroke-width='4' stroke-linecap='round'/%3E"
    "%3Cpath d='M25 24c0-4 3-5 3-9M33 24c0-4 3-5 3-9M41 24c0-4 3-5 3-9' "
    "fill='none' stroke='%23fde6c4' stroke-width='3' stroke-linecap='round'/%3E%3C/svg%3E\">"
)


def render_html(vm: ViewModel, *, base_dir: Path, embed: bool = False) -> str:
    """Render the full page. `base_dir` is the folder the HTML will be saved in (for relpaths)."""
    has_video = vm.video is not None
    video_html = ""
    if has_video:
        assert vm.video is not None
        rel = quote(Path(os.path.relpath(vm.video.resolve(), base_dir.resolve())).as_posix())
        video_html = (
            '<aside class="player">'
            f'<video id="player" controls preload="metadata" src="{e(rel)}"></video>'
            '<p class="hint">Click any \u25b6 timestamp to jump there. If the video will not '
            "play from a file:// page, run <code>python -m http.server</code> in this folder "
            "and open it from there.</p></aside>"
        )
    main = (
        f"<main>{_header(vm)}{_twists(vm)}{_ingredients(vm, has_video)}"
        f"{_steps(vm, has_video, base_dir, embed)}{_drawer(vm, has_video, base_dir, embed)}</main>"
    )
    layout_cls = "layout with-video" if has_video else "layout"
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{e(vm.recipe.dish_name)} \u2013 AndaazAI</title>{FAVICON}<style>{CSS}</style></head><body>"
        f'<div class="wrap"><div class="{layout_cls}">{video_html}{main}</div></div>'
        f'<div id="lightbox" role="dialog" aria-label="Zoomed image"><img alt=""></div>'
        f"<script>{JS}</script></body></html>"
    )
