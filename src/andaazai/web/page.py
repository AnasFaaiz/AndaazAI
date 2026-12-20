"""Pages for `andaazai serve`. Plain HTML + vanilla JS, no external requests (no CDN, no fonts)."""

# Added to a served recipe.html at request time (the file on disk is left untouched).
HOME_NAV = (
    "<style>.home-nav{padding:.6rem 1.25rem;background:var(--card,#fff);"
    "border-bottom:1px solid var(--line,#e6ddd0);font:600 .95rem system-ui,sans-serif}"
    ".home-nav a{color:var(--accent,#c2570c);text-decoration:none}"
    ".home-nav a:hover,.home-nav a:focus-visible{text-decoration:underline}"
    "@media print{.home-nav{display:none}}</style>"
    '<nav class="home-nav" aria-label="AndaazAI"><a href="/">\u2190 All recipes</a></nav>'
)

HOME_HTML = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>AndaazAI</title>
<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' rx='14' fill='%23c2570c'/%3E%3Cpath d='M16 32h32a16 16 0 0 1-32 0Z' fill='%23fff'/%3E%3Cpath d='M12 32h40' stroke='%23fff' stroke-width='4' stroke-linecap='round'/%3E%3Cpath d='M25 24c0-4 3-5 3-9M33 24c0-4 3-5 3-9M41 24c0-4 3-5 3-9' fill='none' stroke='%23fde6c4' stroke-width='3' stroke-linecap='round'/%3E%3C/svg%3E">
<style>
:root{--bg:#fbf8f3;--fg:#241c15;--muted:#6b5d4f;--card:#fff;--line:#e6ddd0;--accent:#c2570c;
--accent-fg:#fff;--soft:#fdeee0;--ok:#1b7a3d;--low:#a32020;--low-bg:#fbdede}
@media(prefers-color-scheme:dark){:root{--bg:#171310;--fg:#f1e9df;--muted:#b3a595;--card:#221c17;
--line:#3a3028;--accent:#f08a3c;--accent-fg:#1a1208;--soft:#33261a;--ok:#7fd69c;--low:#ff9a9a;
--low-bg:#431e1e}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.55 system-ui,-apple-system,"Segoe UI",
Roboto,sans-serif}
a{color:var(--accent)}
:focus-visible{outline:3px solid var(--accent);outline-offset:2px}
.wrap{max-width:960px;margin:0 auto;padding:0 1.25rem 3rem}
.hero{text-align:center;padding:2.8rem 0 1.4rem}
.hero h1{font-size:clamp(1.9rem,5vw,2.8rem);line-height:1.15;margin:0 0 .6rem}
.hero h1 span{color:var(--accent)}
.hero p{color:var(--muted);max-width:34rem;margin:0 auto;font-size:1.1rem}
.panel{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:1.4rem;
max-width:680px;margin:0 auto;box-shadow:0 6px 24px rgba(36,28,21,.07)}
.seg{display:grid;grid-template-columns:1fr 1fr;background:var(--bg);border:1px solid var(--line);
border-radius:10px;padding:4px;gap:4px;margin-bottom:1rem}
.seg label{position:relative;text-align:center;border-radius:7px;padding:.5rem;cursor:pointer;
font-weight:600;color:var(--muted)}
.seg input{position:absolute;opacity:0;inset:0;cursor:pointer}
.seg label:has(input:checked){background:var(--accent);color:var(--accent-fg)}
.seg label:has(input:focus-visible){outline:3px solid var(--accent);outline-offset:2px}
.field{margin:.9rem 0 0}.field>label{display:block;font-weight:600;margin-bottom:.3rem}
input[type=text],input[type=url]{width:100%;font:inherit;padding:.75rem .9rem;color:var(--fg);
border:1px solid var(--line);border-radius:10px;background:var(--bg)}
.drop{display:block;position:relative;border:2px dashed var(--line);border-radius:12px;
padding:1.6rem 1rem;text-align:center;color:var(--muted);cursor:pointer;background:var(--bg)}
.drop.over,.drop:focus-within{border-color:var(--accent);background:var(--soft)}
.drop input{position:absolute;inset:0;opacity:0;cursor:pointer;width:100%;height:100%}
.drop b{display:block;color:var(--fg)}.drop .picked{color:var(--ok);font-weight:600}
.check{display:flex;gap:.5rem;align-items:center;margin-top:1rem}.check label{margin:0}
.note{font-size:.85rem;color:var(--muted);margin:.25rem 0 0}.opt{font-weight:400;color:var(--muted)}
.demo{max-width:680px;margin:0 auto 1rem;background:var(--low-bg);color:var(--low);border-radius:10px;
padding:.5rem .9rem;text-align:center;font-weight:600}
button.go{width:100%;margin-top:1.1rem;font:inherit;font-weight:700;font-size:1.05rem;border:0;
border-radius:10px;padding:.85rem;background:var(--accent);color:var(--accent-fg);cursor:pointer}
button.go:disabled{opacity:.55;cursor:default}
#progress{margin-top:1.2rem}
ol.steps{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(4,1fr);gap:.5rem}
ol.steps li{text-align:center;font-size:.85rem;color:var(--muted);position:relative}
ol.steps li i{display:flex;width:2rem;height:2rem;margin:0 auto .3rem;border-radius:50%;
align-items:center;justify-content:center;font-style:normal;font-weight:700;background:var(--bg);
border:2px solid var(--line)}
ol.steps li.active{color:var(--fg);font-weight:600}
ol.steps li.active i{border-color:var(--accent);color:var(--accent);animation:pulse 1.4s infinite}
ol.steps li.done i{background:var(--ok);border-color:var(--ok);color:var(--accent-fg)}
ol.steps li.err i{background:var(--low-bg);border-color:var(--low);color:var(--low)}
@keyframes pulse{50%{box-shadow:0 0 0 6px var(--soft)}}
@media(prefers-reduced-motion:reduce){ol.steps li.active i{animation:none}}
.bar{height:12px;border-radius:999px;background:var(--bg);border:1px solid var(--line);overflow:hidden;margin-top:1rem}
.fill{height:100%;width:0;background:var(--accent);border-radius:999px;transition:width .35s ease}
.bar.err .fill{background:var(--low)}.bar.ok .fill{background:var(--ok)}
.barmeta{display:flex;justify-content:space-between;font-size:.85rem;color:var(--muted);margin-top:.35rem;
font-variant-numeric:tabular-nums}
#status{margin:.8rem 0 0;text-align:center;min-height:1.5em}#status.err{color:var(--low);font-weight:600}
[hidden]{display:none!important}
h2{font-size:1.4rem;margin:2.8rem 0 1rem;text-align:center}
.how{display:grid;grid-template-columns:repeat(4,1fr);gap:1rem}
.how div{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:1rem}
.how .n{display:inline-flex;width:1.9rem;height:1.9rem;border-radius:50%;align-items:center;
justify-content:center;background:var(--accent);color:var(--accent-fg);font-weight:700}
.how h3{margin:.5rem 0 .3rem;font-size:1.02rem}.how p{margin:0;color:var(--muted);font-size:.92rem}
.how em{display:block;margin-top:.5rem;font-size:.82rem;color:var(--accent);font-style:normal}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:1rem}
a.rcard{display:block;text-decoration:none;color:inherit;background:var(--card);
border:1px solid var(--line);border-radius:14px;overflow:hidden}
a.rcard:hover,a.rcard:focus-visible{border-color:var(--accent);transform:translateY(-2px)}
a.rcard .thumb{aspect-ratio:16/9;background:var(--soft);display:flex;align-items:center;
justify-content:center;font-size:2rem;overflow:hidden}
a.rcard .thumb img{width:100%;height:100%;object-fit:cover}
a.rcard .body{padding:.7rem .9rem}a.rcard h3{margin:0 0 .2rem;font-size:1rem}
a.rcard small{color:var(--muted);display:block}
.tag{display:inline-block;background:var(--low-bg);color:var(--low);border-radius:999px;
padding:0 .55rem;font-size:.72rem;font-weight:700;margin-top:.3rem}
.tag.warn{background:var(--soft);color:var(--accent);margin-left:.3rem}
.empty{text-align:center;color:var(--muted)}
@media(max-width:760px){.how{grid-template-columns:1fr 1fr}ol.steps{gap:.2rem}
ol.steps li{font-size:.72rem}}
@media(max-width:480px){.how{grid-template-columns:1fr}.panel{padding:1rem}}
</style></head><body><div class="wrap">
<header class="hero"><h1>Turn informal Hinglish cooking videos into <span>beginner-proof recipes</span></h1>
<p>Paste a YouTube link or upload a video. AndaazAI listens first, then looks only where the cook was vague.</p></header>

<div class="demo" id="demo" hidden>Demo mode: results are canned and no real processing happens.</div>
<form class="panel" id="f" novalidate>
<div class="seg" role="radiogroup" aria-label="Video source">
<label><input type="radio" name="src" value="url" checked> YouTube URL</label>
<label><input type="radio" name="src" value="file"> Upload video</label></div>
<div class="field" id="urlBox"><label for="url">YouTube link</label>
<input type="url" id="url" placeholder="https://www.youtube.com/watch?v=..." autocomplete="off"></div>
<div class="field" id="fileBox" hidden><label for="file">Video file</label>
<label class="drop" id="drop"><input type="file" id="file" accept="video/*,.mp4,.mov,.mkv,.webm,.m4v">
<b id="dropTitle">Drag a video here, or click to choose</b>
<span id="dropHint">mp4, mov, mkv or webm</span></label></div>
<div class="field"><label for="dish">Dish name <span class="opt">(optional)</span></label>
<input type="text" id="dish" maxlength="100" placeholder="Gajar ka Halwa" autocomplete="off">
<p class="note">Leave it blank and AndaazAI works out the dish from the video.</p></div>
<button class="go" id="go" type="submit">Generate recipe</button>
<div id="progress" hidden><ol class="steps" id="steps">
<li><i>1</i><span id="s0">Getting video</span></li><li><i>2</i>Transcribing</li>
<li><i>3</i>Inspecting moments</li><li><i>4</i>Building recipe</li></ol>
<div class="bar" id="bar" role="progressbar" aria-label="Processing progress" aria-valuemin="0"
aria-valuemax="100" aria-valuenow="0"><div class="fill" id="fill"></div></div>
<div class="barmeta"><span id="pct">0%</span><span id="elapsed"></span></div></div>
<div id="status" role="status" aria-live="polite"></div>
</form>

<h2>How AndaazAI works</h2>
<div class="how">
<div><span class="n">1</span><h3>Audio first</h3><p>Hindi and English speech is transcribed with word-level timestamps.</p></div>
<div><span class="n">2</span><h3>Flag vague cues</h3><p>Moments where words alone cannot reproduce the dish get marked.</p>
<em>"thoda sa", "andaaz se", "rang badal jaye"</em></div>
<div><span class="n">3</span><h3>Look only there</h3><p>Five frames around each cue are read for the utensil, the amount and the look.</p>
<em>Honest about steam and bad angles</em></div>
<div><span class="n">4</span><h3>Beginner-proof recipe</h3><p>Clear steps with Before and Ready pictures, plus how this cook differs.</p>
<em>Before &rarr; Ready, Dadi's Twists</em></div>
</div>

<h2>Recent recipes</h2>
<div class="grid" id="list"><p class="empty">Loading...</p></div>
</div><script>
(function(){
var $=function(i){return document.getElementById(i)},cfg={},busy=false;
var MB=1048576,STAGES=['video','transcribing','inspecting','building'];
function mode(){return document.querySelector('input[name=src]:checked').value}
function setStatus(t,err){var s=$('status');s.textContent=t;s.className=err?'err':''}
function size(n){return n>=MB?(n/MB).toFixed(1)+' MB':Math.max(1,Math.round(n/1024))+' KB'}
var RANGE=[[0,15],[15,50],[50,85],[85,98]],TAU=[20,45,40,15],bar={idx:0,frac:null,upload:null,t0:0,shown:0,run:null,begin:0,fixed:null};
function barTarget(){
  if(bar.fixed!==null)return bar.fixed;
  var r=RANGE[bar.idx],lo=r[0],hi=r[1];
  if(bar.idx===0&&bar.upload!==null)return lo+(hi-lo)*bar.upload;
  if(bar.idx===2&&bar.frac!==null)return lo+(hi-lo)*bar.frac;
  var secs=(Date.now()-bar.t0)/1000;
  return lo+(hi-lo)*0.95*(1-Math.exp(-secs/TAU[bar.idx]));}
function barPaint(){
  bar.shown=Math.max(bar.shown,bar.shown+(barTarget()-bar.shown)*0.2);
  var p=Math.min(100,bar.shown);
  $('fill').style.width=p.toFixed(1)+'%';$('pct').textContent=Math.floor(p)+'%';
  $('bar').setAttribute('aria-valuenow',String(Math.floor(p)));
  var s=Math.floor((Date.now()-bar.begin)/1000);
  $('elapsed').textContent='Elapsed '+Math.floor(s/60)+':'+('0'+(s%60)).slice(-2);}
function barStart(){
  bar={idx:0,frac:null,upload:null,t0:Date.now(),shown:0,run:null,begin:Date.now(),fixed:null};
  $('bar').className='bar';barPaint();
  bar.run=setInterval(barPaint,250);}
function barStage(idx,frac){
  if(idx!==bar.idx){bar.idx=idx;bar.t0=Date.now();bar.frac=null}
  bar.frac=(frac===undefined?null:frac);}
function barStop(kind){
  if(bar.run){clearInterval(bar.run);bar.run=null}
  if(kind==='ok'){bar.fixed=100;bar.shown=100;$('bar').className='bar ok'}
  else if(kind==='err'){$('bar').className='bar err'}
  barPaint();}
function stepper(idx,failed){
  $('progress').hidden=false;
  Array.prototype.forEach.call($('steps').children,function(li,i){
    li.className=failed&&i===idx?'err':(i<idx?'done':(i===idx?'active':''));
    li.firstChild.textContent=(i<idx)?'\\u2713':(failed&&i===idx?'!':String(i+1));});}
function done(){stepper(4);barStop('ok');}
function fail(msg,idx){setStatus(msg,true);stepper(idx||0,true);barStop('err');busy=false;$('go').disabled=false}
function pick(file){
  if(!file)return;
  if(cfg.max_upload_mb&&file.size>cfg.max_upload_mb*MB){
    $('file').value='';$('dropTitle').textContent='Drag a video here, or click to choose';
    $('dropTitle').className='';$('dropHint').textContent='That file is over '+cfg.max_upload_mb+' MB.';return}
  $('dropTitle').textContent=file.name;$('dropTitle').className='picked';
  $('dropHint').textContent=size(file.size);}
document.querySelectorAll('input[name=src]').forEach(function(r){r.addEventListener('change',function(){
  $('urlBox').hidden=mode()!=='url';$('fileBox').hidden=mode()!=='file';});});
$('file').addEventListener('change',function(){pick($('file').files[0])});
['dragenter','dragover'].forEach(function(n){$('drop').addEventListener(n,function(e){
  e.preventDefault();$('drop').classList.add('over')})});
['dragleave','drop'].forEach(function(n){$('drop').addEventListener(n,function(e){
  e.preventDefault();$('drop').classList.remove('over')})});
$('drop').addEventListener('drop',function(e){var f=e.dataTransfer.files[0];
  if(f){try{$('file').files=e.dataTransfer.files}catch(x){}pick(f)}});

function loadList(){fetch('/api/recipes').then(function(r){return r.json()}).then(function(items){
  var g=$('list');g.textContent='';
  if(!items.length){var p=document.createElement('p');p.className='empty';
    p.textContent='No recipes yet. Your first one will show up here.';g.appendChild(p);return}
  items.forEach(function(it){
    var a=document.createElement('a');a.className='rcard';
    a.href='/w/'+encodeURIComponent(it.job_id)+'/recipe.html';
    var th=document.createElement('div');th.className='thumb';
    if(it.thumb){var im=document.createElement('img');im.loading='lazy';im.alt='';
      im.src='/w/'+encodeURIComponent(it.job_id)+'/'+encodeURIComponent(it.thumb);th.appendChild(im)}
    else{th.textContent='\\uD83C\\uDF72'}
    var b=document.createElement('div');b.className='body';
    var h=document.createElement('h3');h.textContent=it.dish;
    var s=document.createElement('small');
    s.textContent=it.steps+' steps \\u00B7 '+it.ingredients+' ingredients';
    var d=document.createElement('small');d.textContent=new Date(it.mtime*1000).toLocaleString();
    b.appendChild(h);b.appendChild(s);b.appendChild(d);
    if(it.dry_run){var t=document.createElement('span');t.className='tag';t.textContent='Dry run';b.appendChild(t)}
    if(it.warnings){var w=document.createElement('span');w.className='tag warn';w.textContent='Low speech';b.appendChild(w)}
    a.appendChild(th);a.appendChild(b);g.appendChild(a);});
  }).catch(function(){$('list').textContent='Could not load recipes.'});}

fetch('/api/config').then(function(r){return r.json()}).then(function(c){cfg=c;
  $('demo').hidden=!c.dry_run;
  $('dropHint').textContent='mp4, mov, mkv or webm, up to '+c.max_upload_mb+' MB';});

function poll(id,isUrl){fetch('/api/jobs/'+encodeURIComponent(id)).then(function(r){return r.json()}).then(function(j){
  if(j.status==='done'){setStatus('Done. Opening your recipe...');done();
    location.href='/w/'+encodeURIComponent(id)+'/recipe.html';return}
  if(j.status==='error'){fail('Failed: '+j.error,Math.max(0,STAGES.indexOf(j.stage||'video')));return}
  var idx=0,msg='Queued...';
  if(j.status==='downloading'){msg='Downloading the video...'}
  else if(j.status==='running'){idx=Math.max(1,STAGES.indexOf(j.stage||'transcribing'));
    msg=['','Transcribing the audio...','Finding vague moments and inspecting them...','Writing your recipe...'][idx]}
  stepper(idx);barStage(idx,j.fraction);setStatus(msg);setTimeout(function(){poll(id,isUrl)},1500);
  }).catch(function(){setTimeout(function(){poll(id,isUrl)},3000)});}
function started(xhr,isUrl){var r={};try{r=JSON.parse(xhr.responseText)}catch(e){}
  if(xhr.status===202&&r.job_id){bar.upload=null;stepper(isUrl?0:1);barStage(isUrl?0:1);setStatus('Started.');poll(r.job_id,isUrl)}
  else{fail(r.error||('Request failed ('+xhr.status+')'),0)}}
$('f').addEventListener('submit',function(ev){ev.preventDefault();if(busy)return;
  var dish=$('dish').value.trim(),isUrl=mode()==='url';
  var xhr=new XMLHttpRequest(),f=$('file').files[0];
  if(isUrl&&!$('url').value.trim()){setStatus('Paste a YouTube link.',true);$('url').focus();return}
  if(!isUrl&&!f){setStatus('Choose a video file first.',true);return}
  if(!isUrl&&cfg.max_upload_mb&&f.size>cfg.max_upload_mb*MB){setStatus('That file is over '+cfg.max_upload_mb+' MB.',true);return}
  busy=true;$('go').disabled=true;$('s0').textContent=isUrl?'Downloading':'Uploading';
  if(isUrl){stepper(0);barStart();setStatus('Checking the link...');
    xhr.open('POST','/api/process-url');xhr.setRequestHeader('Content-Type','application/json');
    xhr.onload=function(){started(xhr,true)};xhr.onerror=function(){fail('Could not reach the server.',0)};
    xhr.send(JSON.stringify({url:$('url').value.trim(),dish:dish}));return}
  stepper(0);barStart();bar.upload=0;setStatus('Uploading '+f.name+'...');
  xhr.open('POST','/api/process?dish='+encodeURIComponent(dish)+'&filename='+encodeURIComponent(f.name));
  xhr.setRequestHeader('Content-Type','application/octet-stream');
  xhr.upload.onprogress=function(e){if(e.lengthComputable)bar.upload=e.loaded/e.total};
  xhr.onload=function(){started(xhr,false)};xhr.onerror=function(){fail('Upload failed.',0)};
  xhr.send(f);});
loadList();
})();
</script></body></html>
"""

LOGIN_HTML = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AndaazAI \u2013 access</title>
<style>
body{margin:0;min-height:100vh;display:grid;place-items:center;background:#16120e;color:#f3ebe0;
font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
form{width:min(92vw,360px);background:#211b15;border:1px solid #3a3027;border-radius:16px;padding:28px}
h1{margin:0 0 6px;font-size:22px}p{margin:0 0 18px;color:#b9ab9a;font-size:14px}
input{width:100%;box-sizing:border-box;padding:12px;border-radius:10px;border:1px solid #3a3027;
background:#16120e;color:inherit;font-size:16px}
button{margin-top:12px;width:100%;padding:12px;border:0;border-radius:10px;background:#f08c3c;
color:#2a1503;font-weight:700;font-size:16px;cursor:pointer}
#err{color:#f5a3a3;font-size:14px;min-height:20px;margin-top:10px}
</style></head><body>
<form id="f"><h1>AndaazAI</h1><p>Enter the access token to continue.</p>
<input id="t" type="password" placeholder="Access token" autocomplete="current-password" autofocus>
<button type="submit">Continue</button><div id="err" role="alert"></div></form>
<script>
document.getElementById("f").addEventListener("submit",function(e){
e.preventDefault();var err=document.getElementById("err");err.textContent="";
fetch("/api/login",{method:"POST",headers:{"Content-Type":"application/json"},
body:JSON.stringify({token:document.getElementById("t").value})})
.then(function(r){if(r.ok){location.reload();}else{return r.json().then(function(j){
err.textContent=j.error||"Could not sign in.";});}})
.catch(function(){err.textContent="Network error. Try again.";});});
</script></body></html>
"""
