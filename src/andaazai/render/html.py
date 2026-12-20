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
from andaazai.theme import BASE_CSS, FAVICON, THEME_JS, topbar

CSS = """
.wrap{max-width:1100px;margin:0 auto;padding:1.25rem 1.25rem 6rem}
.layout{display:grid;gap:1.75rem;grid-template-columns:minmax(0,1fr)}
.layout.with-video{grid-template-columns:minmax(0,1fr) 340px}
aside.player{position:sticky;top:1rem;align-self:start;grid-column:2;grid-row:1}
.layout.with-video main{grid-column:1;grid-row:1}
video{width:100%;border-radius:var(--radius-sm);background:#000}
.hint{font-size:.82rem;color:var(--muted);margin:.4rem 0 0}
main{max-width:46rem}
.layout:not(.with-video) main{margin:0 auto}
header.top{padding:1rem 0 .4rem}
.eyebrow{margin:0;font-size:.8rem;font-weight:800;letter-spacing:.08em;text-transform:uppercase;
color:var(--accent)}
h1{margin:.2rem 0 .4rem;font-size:clamp(1.9rem,5vw,2.6rem);line-height:1.15;letter-spacing:-.02em}
.meta{margin:0;color:var(--muted)}
.actions{display:flex;flex-wrap:wrap;gap:.6rem;margin:1.1rem 0 .2rem}
h2{margin:2.4rem 0 .9rem;font-size:1.35rem;letter-spacing:-.01em}
h2 small{font-weight:500;color:var(--muted);font-size:.9rem;margin-left:.4rem}
.twists{background:var(--accent-soft);border-radius:var(--radius);padding:1rem 1.2rem;margin:1.6rem 0 0}
.twists h2{margin:0 0 .2rem;font-size:1.1rem}
.twists p.sub{margin:0 0 .5rem;color:var(--muted);font-size:.9rem}
.twists ul{margin:0;padding-left:1.2rem}.twists li{margin:.25rem 0}
ul.ings{list-style:none;margin:0;padding:0;display:grid;gap:.6rem}
li.ing{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius-sm);
padding:.75rem 1rem}
li.ing .row{display:flex;gap:.75rem;align-items:center}
input.cb{width:1.4rem;height:1.4rem;accent-color:var(--accent);flex:none;cursor:pointer}
li.ing label{display:flex;flex-wrap:wrap;align-items:baseline;gap:.2rem .6rem;cursor:pointer;flex:1}
.qty{font-weight:800;color:var(--accent);font-size:1.05rem}
.nm{font-weight:600;font-size:1.05rem}
li.ing .sub{margin:.25rem 0 0 2.15rem;color:var(--muted);font-size:.92rem}
li.ing.done .nm,li.ing.done .qty{opacity:.5;text-decoration:line-through}
details.said{margin:.35rem 0 0 2.15rem;font-size:.92rem}
details.said summary{cursor:pointer;color:var(--muted);font-weight:600}
details.said summary:hover{color:var(--accent)}
.quote{color:var(--muted);font-style:italic;margin:.3rem 0}
button.clip{font:inherit;font-size:.88rem;font-weight:600;border:1px solid var(--line);
background:var(--surface);color:var(--accent);border-radius:999px;padding:.25rem .8rem;cursor:pointer}
button.clip:hover{border-color:var(--accent)}
button.clip[disabled]{color:var(--muted);cursor:default}
span.cue{font-style:italic;color:var(--muted);font-size:.9rem}
.step{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);
padding:1.1rem 1.25rem;margin:0 0 1rem;box-shadow:var(--shadow);break-inside:avoid}
.step h3{margin:0 0 .5rem;font-size:1.15rem;line-height:1.4;display:flex;gap:.75rem;
align-items:flex-start}
.step .num{flex:none;background:var(--accent);color:var(--accent-fg);border-radius:50%;width:2rem;
height:2rem;display:inline-flex;align-items:center;justify-content:center;font-size:1rem}
.step .tools{display:flex;flex-wrap:wrap;gap:.5rem;align-items:center;margin:.5rem 0 0}
.look{background:var(--warn-soft);color:var(--fg);border-radius:var(--radius-sm);
padding:.65rem .9rem;margin:.8rem 0 0;border-left:4px solid var(--accent)}
.look b{display:block;font-size:.78rem;letter-spacing:.06em;text-transform:uppercase;
color:var(--accent);margin-bottom:.1rem}
.frames{display:grid;grid-template-columns:1fr 1fr;gap:.8rem;margin:.9rem 0 0}
figure{margin:0}
figcaption{font-size:.78rem;font-weight:800;letter-spacing:.06em;text-transform:uppercase;
color:var(--muted);margin-bottom:.25rem}
.frames img,.strip img{width:100%;height:auto;border-radius:var(--radius-sm);
border:1px solid var(--line);cursor:zoom-in;display:block}
.missing{border:1px dashed var(--line);border-radius:var(--radius-sm);padding:1.2rem;
color:var(--muted);font-size:.85rem;text-align:center}
details.drawer{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);
padding:.7rem 1.1rem;margin-top:2.4rem}
details.drawer summary{cursor:pointer;font-weight:700}
details.drawer summary span{color:var(--muted);font-weight:500}
.flow{display:flex;flex-wrap:wrap;gap:.4rem;align-items:center;color:var(--muted);
font-size:.9rem;margin:.6rem 0}
.flow span{background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:.1rem .5rem}
.moment{border-top:1px solid var(--line);padding:.8rem 0}
.moment dl{margin:.4rem 0;display:grid;grid-template-columns:max-content 1fr;gap:.15rem .8rem}
.moment dt{color:var(--muted);font-size:.85rem}.moment dd{margin:0}
#lightbox{position:fixed;inset:0;background:rgba(0,0,0,.88);display:none;align-items:center;
justify-content:center;z-index:50;cursor:zoom-out;padding:1rem}
#lightbox.open{display:flex}#lightbox img{max-width:100%;max-height:100%;border-radius:6px}
.cookbar{position:fixed;left:0;right:0;bottom:0;z-index:20;background:var(--surface);
border-top:1px solid var(--line);box-shadow:0 -6px 24px rgba(0,0,0,.12)}
.cookbar .prog{height:5px;background:var(--surface-2)}
.cookbar .prog i{display:block;height:100%;width:0;background:var(--accent);transition:width .25s}
.cookbar .in{max-width:46rem;margin:0 auto;padding:.7rem 1rem;display:grid;
grid-template-columns:auto 1fr auto auto;gap:.6rem;align-items:center}
.cookbar .count{text-align:center;font-weight:700;font-variant-numeric:tabular-nums}
body.cooking main>*:not(.steps-sec):not(header.top){display:none}
body.cooking header.top .actions,body.cooking header.top .meta,body.cooking header.top .note{display:none}
body.cooking .steps-sec>h2{display:none}
body.cooking .step:not(.current){display:none}
body.cooking .step{padding:1.4rem 1.5rem}
body.cooking .step h3{font-size:clamp(1.3rem,4.5vw,1.7rem)}
body.cooking .step .num{width:2.4rem;height:2.4rem;font-size:1.15rem}
body.cooking .look{font-size:1.1rem}
@media(max-width:900px){.layout.with-video{grid-template-columns:minmax(0,1fr)}
.layout.with-video main,aside.player{grid-column:1;grid-row:auto}
aside.player{position:sticky;top:0;z-index:5;background:var(--bg);padding:.4rem 0}
aside.player video{max-height:32vh}}
@media(max-width:600px){.frames{grid-template-columns:1fr}.actions .btn{flex:1}
.cookbar .in{grid-template-columns:auto 1fr;grid-template-areas:"count count" "exit nav"}
.cookbar .btn{min-height:50px}}
@media print{body{background:#fff;color:#000;font-size:12pt}.wrap{max-width:none;padding:0}
.topbar,aside.player,#lightbox,.hint,button.clip,.cb,.cookbar,.actions,.theme-btn{display:none!important}
.layout.with-video{grid-template-columns:1fr}main{max-width:none}
.step,.moment,li.ing{break-inside:avoid;box-shadow:none}
details.drawer:not([open]){display:none}details.said{display:none}
.frames img,.strip img{cursor:default}li.ing.done .nm,li.ing.done .qty{opacity:1;text-decoration:none}}
"""

JS = """
document.addEventListener('DOMContentLoaded',function(){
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
  c.addEventListener('change',function(){c.closest('li').classList.toggle('done',c.checked);});
});
var lb=document.getElementById('lightbox'),lbImg=lb.querySelector('img');
document.querySelectorAll('img.zoom').forEach(function(img){
  img.addEventListener('click',function(){lbImg.src=img.src;lb.classList.add('open');});
});
lb.addEventListener('click',function(){lb.classList.remove('open');});

var steps=[].slice.call(document.querySelectorAll('article.step')),cur=0,wake=null;
var bar=document.getElementById('cookbar'),start=document.getElementById('startCook');
function show(i){
  cur=Math.max(0,Math.min(steps.length-1,i));
  steps.forEach(function(s,k){s.classList.toggle('current',k===cur);});
  document.getElementById('cookCount').textContent='Step '+(cur+1)+' of '+steps.length;
  document.getElementById('cookProg').style.width=((cur+1)/steps.length*100)+'%';
  document.getElementById('cookBack').disabled=cur===0;
  document.getElementById('cookNext').textContent=cur===steps.length-1?'Finish':'Next \u2192';
  window.scrollTo(0,0);
}
function keepAwake(){
  try{if(navigator.wakeLock){navigator.wakeLock.request('screen').then(function(l){wake=l;})
    .catch(function(){});}}catch(x){}
}
function enter(){
  document.body.classList.add('cooking');bar.hidden=false;show(0);keepAwake();
}
function leave(){
  document.body.classList.remove('cooking');bar.hidden=true;
  steps.forEach(function(s){s.classList.remove('current');});
  if(wake){try{wake.release();}catch(x){}wake=null;}
  window.scrollTo(0,0);
}
if(start&&bar&&steps.length){
  start.addEventListener('click',enter);
  document.getElementById('cookExit').addEventListener('click',leave);
  document.getElementById('cookBack').addEventListener('click',function(){show(cur-1);});
  document.getElementById('cookNext').addEventListener('click',function(){
    if(cur>=steps.length-1){leave();}else{show(cur+1);}});
  document.addEventListener('visibilitychange',function(){
    if(document.visibilityState==='visible'&&!bar.hidden)keepAwake();});
}
document.addEventListener('keydown',function(ev){
  if(ev.key==='Escape'){if(lb.classList.contains('open')){lb.classList.remove('open');}
    else if(bar&&!bar.hidden){leave();}return;}
  if(bar&&!bar.hidden&&!lb.classList.contains('open')){
    if(ev.key==='ArrowRight'){ev.preventDefault();document.getElementById('cookNext').click();}
    if(ev.key==='ArrowLeft'){ev.preventDefault();show(cur-1);}}
});
});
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


CONFIDENCE_WORDS = {
    "high": "Clear",
    "medium": "Approximate",
    "low": "Check this yourself",
}


def _chip(confidence: str) -> str:
    """Plain-words confidence, e.g. 'Check this yourself' instead of 'low'."""
    label = CONFIDENCE_WORDS.get(confidence, confidence)
    return f'<span class="chip {e(confidence)}">{e(label)}</span>'


def _chip_if_unsure(confidence: str) -> str:
    return "" if confidence == "high" else _chip(confidence)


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


# Quantities longer than this read as sentences, so they go in the detail line, not the headline.
LONG_QTY = 26


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _header(vm: ViewModel) -> str:
    meta = [_plural(vm.ingredient_count, "ingredient"), _plural(vm.step_count, "step")]
    if vm.low_confidence_count:
        meta.append(f"{vm.low_confidence_count} to double-check")
    banner = (
        '<div class="banner bad">DRY RUN: canned output, not a real recipe.</div>'
        if vm.is_dry_run
        else ""
    )
    notes = "".join(f'<div class="banner warn">{e(w)}</div>' for w in vm.recipe.warnings)
    actions = ""
    if vm.recipe.steps:
        actions = (
            '<div class="actions">'
            '<button type="button" class="btn btn-primary" id="startCook">Start cooking</button>'
            '<a class="btn btn-secondary" href="#ingredients">Ingredients</a></div>'
        )
    meta_text = " \u00b7 ".join(meta)
    return (
        '<header class="top"><p class="eyebrow">Recipe</p>'
        f'<h1>{e(vm.recipe.dish_name)}</h1><p class="meta">{e(meta_text)}</p>'
        f"{banner}{notes}{actions}</header>"
    )


def _twists(vm: ViewModel) -> str:
    if not vm.recipe.dadis_twists:
        return ""
    items = "".join(f"<li>{e(t)}</li>" for t in vm.recipe.dadis_twists)
    return (
        '<section class="twists"><h2>Dadi\'s Twists</h2>'
        '<p class="sub">How this cook does it a little differently.</p>'
        f"<ul>{items}</ul></section>"
    )


def _ingredients(vm: ViewModel, has_video: bool) -> str:
    if not vm.recipe.ingredients:
        return ""
    rows = []
    for i, ing in enumerate(vm.recipe.ingredients):
        qty = ing.estimated_quantity.strip()
        short = len(qty) <= LONG_QTY
        lead = f'<span class="qty">{e(qty)}</span>' if short else ""
        extra = "" if short else f"<br>Amount: {e(qty)}"
        rows.append(
            '<li class="ing"><div class="row">'
            f'<input class="cb" type="checkbox" id="ing{i}" aria-label="Got {e(ing.item)}">'
            f'<label for="ing{i}">{lead}<span class="nm">{e(ing.item)}</span></label>'
            f"{_chip_if_unsure(ing.confidence)}</div>"
            f'<p class="sub">Measured with: {e(ing.visual_anchor)}{extra}</p>'
            '<details class="said"><summary>What the cook said</summary>'
            f'<p class="quote">\u201c{e(ing.spoken_cue)}\u201d</p>'
            f"<p>{_clip(ing.clip_timestamp, has_video)}</p></details></li>"
        )
    return (
        '<section class="ingredients-sec" id="ingredients">'
        f"<h2>Ingredients<small>Tick them off as you gather</small></h2>"
        f'<ul class="ings">{"".join(rows)}</ul></section>'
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
                f'<div class="look"><b>What to look for</b>{e(cp.what_to_look_for)}</div>'
                '<div class="frames">'
                f"<figure><figcaption>Before</figcaption>"
                f"{_image(before, f'Step {n} before', base_dir, embed)}</figure>"
                f"<figure><figcaption>Ready</figcaption>"
                f"{_image(ready, f'Step {n} ready', base_dir, embed)}</figure></div>"
            )
        watch = (
            _clip_button(
                "Watch this part",
                step.clip_timestamp.start_sec,
                step.clip_timestamp.end_sec,
                has_video,
            )
            if has_video
            else ""
        )
        tools = f"{_chip_if_unsure(step.confidence)}{watch}"
        cards.append(
            '<article class="step">'
            f'<h3><span class="num">{step.step_number}</span><span>{e(step.instruction)}</span></h3>'
            f"{frames}"
            f'<div class="tools">{tools}</div>'
            '<details class="said" style="margin-left:0"><summary>What the cook said</summary>'
            f'<p class="quote">\u201c{e(step.spoken_quote)}\u201d</p>'
            f"<p>{_clip(step.clip_timestamp, has_video)}</p></details></article>"
        )
    if not cards:
        return ""
    return f'<section class="steps-sec" id="steps"><h2>Steps</h2>{"".join(cards)}</section>'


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
            ("Confidence", _chip(insp.confidence)),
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
        '<details class="drawer"><summary>Advanced \u00b7 <span>How AndaazAI saw it</span></summary>'
        f'<div class="flow">{flow}</div>{note}{moments}</details>'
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
            '<p class="hint">Tap any \u25b6 button to jump to that part. If the video will not '
            "play from a file:// page, run <code>python -m http.server</code> in this folder "
            "and open it from there.</p></aside>"
        )
    main = (
        f"<main>{_header(vm)}{_ingredients(vm, has_video)}{_twists(vm)}"
        f"{_steps(vm, has_video, base_dir, embed)}{_drawer(vm, has_video, base_dir, embed)}</main>"
    )
    layout_cls = "layout with-video" if has_video else "layout"
    cookbar = (
        '<div class="cookbar" id="cookbar" hidden><div class="prog"><i id="cookProg"></i></div>'
        '<div class="in"><button type="button" class="btn btn-ghost" id="cookExit">\u2715 Exit</button>'
        '<span class="count" id="cookCount" aria-live="polite"></span>'
        '<button type="button" class="btn btn-secondary" id="cookBack">\u2190 Back</button>'
        '<button type="button" class="btn btn-primary" id="cookNext">Next \u2192</button>'
        "</div></div>"
        if vm.recipe.steps
        else ""
    )
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="color-scheme" content="light dark">'
        f"<title>{e(vm.recipe.dish_name)} \u2013 AndaazAI</title>{FAVICON}"
        f"<style>{BASE_CSS}{CSS}</style><script>{THEME_JS}{JS}</script></head><body>"
        f"{topbar()}"
        f'<div class="wrap"><div class="{layout_cls}">{video_html}{main}</div></div>'
        f"{cookbar}"
        '<div id="lightbox" role="dialog" aria-label="Zoomed image"><img alt=""></div>'
        "</body></html>"
    )
