from andaazai.theme import BASE_CSS, FAVICON, THEME_JS, topbar

# Added to a served recipe.html at request time (the file on disk is left untouched).
HOME_NAV = (
    "<style>.home-nav{background:var(--bg,#f6f4ef);border-bottom:1px solid var(--line,#e2ddd3)}"
    ".home-nav div{max-width:1100px;margin:0 auto;padding:.45rem 1.25rem}"
    ".home-nav a{color:var(--accent,#b84a0a);text-decoration:none;font:700 .95rem system-ui,sans-serif}"
    ".home-nav a:hover,.home-nav a:focus-visible{text-decoration:underline}"
    "@media print{.home-nav{display:none}}</style>"
    '<nav class="home-nav" aria-label="AndaazAI"><div><a href="/">\u2190 All recipes</a></div></nav>'
)

HOME_CSS = """
.wrap{max-width:960px;margin:0 auto;padding:0 1.25rem 3.5rem}
.hero{text-align:center;padding:3rem 0 1.6rem}
.hero h1{font-size:clamp(2rem,5.5vw,3rem);line-height:1.12;letter-spacing:-.025em;margin:0 0 .8rem}
.hero h1 span{color:var(--accent)}
.hero p{color:var(--muted);max-width:36rem;margin:0 auto;font-size:1.12rem}
.panel{padding:1.5rem;max-width:660px;margin:0 auto}
.seg{display:grid;grid-template-columns:1fr 1fr;background:var(--surface-2);border-radius:12px;
padding:4px;gap:4px;margin-bottom:1.2rem}
.seg label{position:relative;text-align:center;border-radius:9px;padding:.6rem;cursor:pointer;
font-weight:700;color:var(--muted)}
.seg input{position:absolute;opacity:0;inset:0;cursor:pointer}
.seg label:has(input:checked){background:var(--surface);color:var(--fg);box-shadow:var(--shadow)}
.seg label:has(input:focus-visible){outline:3px solid var(--accent);outline-offset:2px}
.field{margin:1rem 0 0}.field>label{display:block;font-weight:700;margin-bottom:.35rem}
input[type=text],input[type=url],input[type=search]{width:100%;font:inherit;padding:.8rem 1rem;
color:var(--fg);border:1px solid var(--line);border-radius:var(--radius-sm);background:var(--bg);
min-height:48px}
input[type=text]:focus,input[type=url]:focus,input[type=search]:focus{border-color:var(--accent);
outline:3px solid var(--accent-soft)}
.field.bad input,.field.bad .drop{border-color:var(--bad)}
.field-err{color:var(--bad);font-size:.9rem;font-weight:600;margin:.35rem 0 0;min-height:0}
.drop{display:block;position:relative;border:2px dashed var(--line);border-radius:var(--radius);
padding:1.8rem 1rem;text-align:center;color:var(--muted);cursor:pointer;background:var(--bg)}
.drop.over,.drop:focus-within{border-color:var(--accent);background:var(--accent-soft)}
.drop input{position:absolute;inset:0;opacity:0;cursor:pointer;width:100%;height:100%}
.drop b{display:block;color:var(--fg)}.drop .picked{color:var(--ok)}
.picked-row{display:flex;align-items:center;justify-content:space-between;gap:.6rem;margin-top:.5rem}
.hintline{font-size:.88rem;color:var(--muted);margin:.35rem 0 0}.opt{font-weight:400;color:var(--muted)}
.demo{max-width:660px;margin:0 auto 1rem}
button.go{width:100%;margin-top:1.3rem;font-size:1.05rem;min-height:52px}
.eta{text-align:center;font-size:.88rem;color:var(--muted);margin:.6rem 0 0}
#progress{margin-top:1.4rem}
ol.steps{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(4,1fr);gap:.5rem}
ol.steps li{text-align:center;font-size:.85rem;color:var(--muted)}
ol.steps li i{display:flex;width:2.1rem;height:2.1rem;margin:0 auto .3rem;border-radius:50%;
align-items:center;justify-content:center;font-style:normal;font-weight:800;background:var(--bg);
border:2px solid var(--line)}
ol.steps li.active{color:var(--fg);font-weight:700}
ol.steps li.active i{border-color:var(--accent);color:var(--accent);animation:pulse 1.4s infinite}
ol.steps li.done i{background:var(--ok);border-color:var(--ok);color:var(--surface)}
ol.steps li.err i{background:var(--bad-soft);border-color:var(--bad);color:var(--bad)}
@keyframes pulse{50%{box-shadow:0 0 0 6px var(--accent-soft)}}
.bar{height:12px;border-radius:999px;background:var(--surface-2);overflow:hidden;margin-top:1rem}
.fill{height:100%;width:0;background:var(--accent);border-radius:999px;transition:width .35s ease}
.bar.err .fill{background:var(--bad)}.bar.ok .fill{background:var(--ok)}
.barmeta{display:flex;justify-content:space-between;font-size:.85rem;color:var(--muted);margin-top:.35rem;
font-variant-numeric:tabular-nums}
#status{margin:.8rem 0 0;text-align:center;min-height:1.5em;color:var(--muted)}
#status.err{color:var(--bad);font-weight:700}
.failbox{margin-top:.8rem;text-align:center}
.failbox .hintline{color:var(--fg);font-size:.95rem;margin:0 0 .6rem}
.failbtns{display:flex;flex-wrap:wrap;gap:.5rem;justify-content:center}
h2.sec{font-size:1.4rem;letter-spacing:-.01em;margin:3.2rem 0 1.1rem;text-align:center}
.how{display:grid;grid-template-columns:repeat(4,1fr);gap:1rem}
.how div{padding:1.1rem}
.how .n{display:inline-flex;width:2rem;height:2rem;border-radius:50%;align-items:center;
justify-content:center;background:var(--accent);color:var(--accent-fg);font-weight:800}
.how h3{margin:.6rem 0 .3rem;font-size:1.05rem}.how p{margin:0;color:var(--muted);font-size:.93rem}
.how em{display:block;margin-top:.5rem;font-size:.83rem;color:var(--accent);font-style:normal}
.listhead{display:flex;flex-wrap:wrap;gap:1rem;align-items:center;justify-content:space-between;
margin:3.2rem 0 1.1rem}.listhead h2{margin:0;font-size:1.4rem}
.listhead input{max-width:260px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:1rem}
a.rcard{display:block;text-decoration:none;color:inherit;overflow:hidden;transition:transform .15s}
a.rcard:hover,a.rcard:focus-visible{border-color:var(--accent);transform:translateY(-2px)}
a.rcard .thumb{aspect-ratio:16/9;background:var(--accent-soft);display:flex;align-items:center;
justify-content:center;font-size:2.2rem;overflow:hidden}
a.rcard .thumb img{width:100%;height:100%;object-fit:cover}
a.rcard .body{padding:.8rem 1rem 1rem}a.rcard h3{margin:0 0 .25rem;font-size:1.05rem}
a.rcard small{color:var(--muted);display:block}
.tag{display:inline-block;background:var(--bad-soft);color:var(--bad);border-radius:999px;
padding:0 .6rem;font-size:.74rem;font-weight:800;margin-top:.4rem}
.tag.warn{background:var(--warn-soft);color:var(--warn);margin-left:.3rem}
.empty{text-align:center;color:var(--muted);grid-column:1/-1}
@media(max-width:760px){.how{grid-template-columns:1fr 1fr}ol.steps{gap:.2rem}ol.steps li{font-size:.74rem}}
@media(max-width:480px){.how{grid-template-columns:1fr}.panel{padding:1.1rem}}
"""

HOME_HTML = (
    """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark"><title>AndaazAI</title>
"""
    + FAVICON
    + "<style>"
    + BASE_CSS
    + HOME_CSS
    + "</style><script>"
    + THEME_JS
    + "</script></head><body>"
    + topbar(home="/")
    + """<div class="wrap">
<header class="hero"><h1>Turn informal Hinglish cooking videos into <span>beginner-proof recipes</span></h1>
<p>Paste a YouTube link or upload a video. AndaazAI listens first, then looks only where the cook was vague.</p></header>

<div class="banner bad demo" id="demo" hidden>Demo mode: results are canned and no real processing happens.</div>
<form class="panel card" id="f" novalidate>
<div class="seg" role="radiogroup" aria-label="Video source">
<label><input type="radio" name="src" value="url" checked> YouTube URL</label>
<label><input type="radio" name="src" value="file"> Upload video</label></div>
<div class="field" id="urlBox"><label for="url">YouTube link</label>
<input type="url" id="url" placeholder="https://www.youtube.com/watch?v=..." autocomplete="off">
<p class="field-err" id="urlErr" role="alert"></p></div>
<div class="field" id="fileBox" hidden><label for="file">Video file</label>
<label class="drop" id="drop"><input type="file" id="file" accept="video/*,.mp4,.mov,.mkv,.webm,.m4v">
<b id="dropTitle">Drag a video here, or click to choose</b>
<span id="dropHint">mp4, mov, mkv or webm</span></label>
<div class="picked-row" id="pickedRow" hidden><span id="pickedName"></span>
<button type="button" class="btn btn-ghost" id="removeFile">Remove</button></div>
<p class="field-err" id="fileErr" role="alert"></p></div>
<div class="field"><label for="dish">Dish name <span class="opt">(optional)</span></label>
<input type="text" id="dish" maxlength="100" placeholder="Gajar ka Halwa" autocomplete="off">
<p class="hintline">Leave it blank and AndaazAI works out the dish from the video.</p></div>
<button class="btn btn-primary go" id="go" type="submit">Generate recipe</button>
<p class="eta" id="eta">Usually a few minutes, depending on the video length.</p>
<div id="progress" hidden><ol class="steps" id="steps">
<li><i>1</i><span id="s0">Getting video</span></li><li><i>2</i>Transcribing</li>
<li><i>3</i>Inspecting moments</li><li><i>4</i>Building recipe</li></ol>
<div class="bar" id="bar" role="progressbar" aria-label="Processing progress" aria-valuemin="0"
aria-valuemax="100" aria-valuenow="0"><div class="fill" id="fill"></div></div>
<div class="barmeta"><span id="pct">0%</span><span id="elapsed"></span></div></div>
<div id="status" role="status" aria-live="polite"></div>
<div class="failbox" id="failbox" hidden><p class="hintline" id="failHint"></p>
<div class="failbtns"><button type="button" class="btn btn-primary" id="retry" hidden>Try again</button>
<button type="button" class="btn btn-secondary" id="toUpload" hidden>Upload the video file instead</button>
<button type="button" class="btn btn-ghost" id="copyInfo">Copy error details</button></div></div>
</form>

<h2 class="sec">How AndaazAI works</h2>
<div class="how">
<div class="card"><span class="n">1</span><h3>Audio first</h3><p>Hindi and English speech is transcribed with word-level timestamps.</p></div>
<div class="card"><span class="n">2</span><h3>Flag vague cues</h3><p>Moments where words alone cannot reproduce the dish get marked.</p>
<em>"thoda sa", "andaaz se", "rang badal jaye"</em></div>
<div class="card"><span class="n">3</span><h3>Look only there</h3><p>Five frames around each cue are read for the utensil, the amount and the look.</p>
<em>Honest about steam and bad angles</em></div>
<div class="card"><span class="n">4</span><h3>Beginner-proof recipe</h3><p>Clear steps with Before and Ready pictures, plus how this cook differs.</p>
<em>Before &rarr; Ready, Dadi's Twists</em></div>
</div>

<div class="listhead"><h2>Recent recipes</h2>
<input type="search" id="q" placeholder="Search recipes" aria-label="Search recipes" hidden></div>
<div class="grid" id="list"><p class="empty">Loading...</p></div>
"""
)
HOME_HTML += """</div><script>
(function(){
var $=function(i){return document.getElementById(i)},cfg={},busy=false;
var MB=1048576,STAGES=['video','transcribing','inspecting','building'];
function mode(){return document.querySelector('input[name=src]:checked').value}
function setStatus(t,err){var s=$('status');s.textContent=t;s.className=err?'err':''}
function fieldErr(id,msg){$(id).textContent=msg||'';var f=$(id).closest('.field');if(f)f.classList.toggle('bad',!!msg)}
function clearErrs(){fieldErr('urlErr','');fieldErr('fileErr','');$('failbox').hidden=true;$('failHint').textContent='';lastErr=null}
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
var lastErr=null,lastJob=null,pollFails=0;
function showErr(info,idx){
  lastErr=info;setStatus(info.message||'Something went wrong.',true);
  $('failHint').textContent=info.hint||'';
  var swap=mode()==='url'&&/^(youtube_|download_|live_|unsupported_link)/.test(info.code||'');
  $('retry').hidden=!(info.retryable&&lastJob);$('toUpload').hidden=!swap;
  $('copyInfo').hidden=!(info.code||info.ref);$('copyInfo').textContent='Copy error details';
  $('failbox').hidden=false;stepper(idx||0,true);barStop('err');busy=false;$('go').disabled=false}
function fail(msg,idx){showErr({message:msg,hint:'',code:'',retryable:false},idx)}
$('copyInfo').addEventListener('click',function(){if(!lastErr)return;
  var t='AndaazAI error '+(lastErr.code||'unknown')+(lastErr.ref?' ref '+lastErr.ref:'')+': '+(lastErr.message||'');
  var done=function(){$('copyInfo').textContent='Copied'};
  try{navigator.clipboard.writeText(t).then(done,function(){window.prompt('Copy this:',t)})}catch(x){window.prompt('Copy this:',t)}});
$('retry').addEventListener('click',function(){if(!lastJob||busy)return;
  clearErrs();setStatus('');busy=true;$('go').disabled=true;barStart();stepper(1);barStage(1);setStatus('Trying again...');
  var xhr=new XMLHttpRequest();xhr.open('POST','/api/jobs/'+encodeURIComponent(lastJob)+'/retry');
  xhr.setRequestHeader('Content-Type','application/json');
  xhr.onload=function(){started(xhr,false)};xhr.onerror=function(){fail('Could not reach the server.',0)};xhr.send('{}')});
function pick(file){
  if(!file)return;
  if(cfg.max_upload_mb&&file.size>cfg.max_upload_mb*MB){
    unpick();fieldErr('fileErr','That file is over '+cfg.max_upload_mb+' MB.');return}
  fieldErr('fileErr','');$('pickedName').textContent=file.name+' \\u00B7 '+size(file.size);
  $('pickedRow').hidden=false;$('dropTitle').textContent='Video ready';$('dropTitle').className='picked';
  $('dropHint').textContent='Click to choose a different file';}
function unpick(){$('file').value='';$('pickedRow').hidden=true;
  $('dropTitle').textContent='Drag a video here, or click to choose';$('dropTitle').className='';
  $('dropHint').textContent='mp4, mov, mkv or webm'+(cfg.max_upload_mb?', up to '+cfg.max_upload_mb+' MB':'')}
$('removeFile').addEventListener('click',unpick);
$('toUpload').addEventListener('click',function(){document.querySelector('input[name=src][value=file]').click();
  clearErrs();setStatus('');$('progress').hidden=true;$('file').focus()});
document.querySelectorAll('input[name=src]').forEach(function(r){r.addEventListener('change',function(){
  $('urlBox').hidden=mode()!=='url';$('fileBox').hidden=mode()!=='file';});});
$('file').addEventListener('change',function(){pick($('file').files[0])});
['dragenter','dragover'].forEach(function(n){$('drop').addEventListener(n,function(e){
  e.preventDefault();$('drop').classList.add('over')})});
['dragleave','drop'].forEach(function(n){$('drop').addEventListener(n,function(e){
  e.preventDefault();$('drop').classList.remove('over')})});
$('drop').addEventListener('drop',function(e){var f=e.dataTransfer.files[0];
  if(f){try{$('file').files=e.dataTransfer.files}catch(x){}pick(f)}});

var allItems=[];
function loadList(){fetch('/api/recipes').then(function(r){return r.json()}).then(function(items){
  allItems=items;$('q').hidden=items.length<4;drawList(items)})
  .catch(function(){$('list').textContent='Could not load recipes.'});}
$('q').addEventListener('input',function(){var t=$('q').value.trim().toLowerCase();
  drawList(allItems.filter(function(it){return it.dish.toLowerCase().indexOf(t)!==-1}))});
function drawList(items){
  var g=$('list');g.textContent='';
  if(!items.length){var p=document.createElement('p');p.className='empty';
    p.textContent=allItems.length?'No recipe matches your search.':'No recipes yet. Your first one will show up here.';g.appendChild(p);return}
  items.forEach(function(it){
    var a=document.createElement('a');a.className='rcard card';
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
  }

fetch('/api/config').then(function(r){return r.json()}).then(function(c){cfg=c;
  $('demo').hidden=!c.dry_run;
  $('dropHint').textContent='mp4, mov, mkv or webm, up to '+c.max_upload_mb+' MB';
  $('eta').textContent='Videos up to '+c.max_video_minutes+' minutes. Usually a few minutes of processing.';});

function poll(id,isUrl){lastJob=id;fetch('/api/jobs/'+encodeURIComponent(id)).then(function(r){
  if(r.status===404)throw {gone:true};return r.json()}).then(function(j){
  pollFails=0;
  if(j.status==='done'){setStatus('Done. Opening your recipe...');done();
    location.href='/w/'+encodeURIComponent(id)+'/recipe.html';return}
  if(j.status==='error'){var e=(j.error&&typeof j.error==='object')?j.error:{message:String(j.error||'The job failed.')};
    showErr(e,Math.max(0,STAGES.indexOf(j.stage||'video')));return}
  var idx=0,msg='Queued...';
  if(j.status==='downloading'){msg='Downloading the video...'}
  else if(j.status==='running'){idx=Math.max(1,STAGES.indexOf(j.stage||'transcribing'));
    msg=['','Transcribing the audio...','Finding vague moments and inspecting them...','Writing your recipe...'][idx]}
  stepper(idx);barStage(idx,j.fraction);setStatus(msg);setTimeout(function(){poll(id,isUrl)},1500);
  }).catch(function(e){
    if(e&&e.gone){showErr({message:'We lost track of this video. The server may have restarted.',
      hint:'Check Recent recipes below, or start it again.',code:'job_lost',retryable:false},0);return}
    pollFails++;
    if(pollFails>=40){showErr({message:'Lost connection to the server.',hint:'Check your connection, then reload this page.',
      code:'connection_lost',retryable:false},0);return}
    if(pollFails>=3)setStatus('Connection problem. Still trying...');
    setTimeout(function(){poll(id,isUrl)},3000)});}
function started(xhr,isUrl){var r={};try{r=JSON.parse(xhr.responseText)}catch(e){}
  if(xhr.status===202&&r.job_id){bar.upload=null;pollFails=0;stepper(isUrl?0:1);barStage(isUrl?0:1);setStatus('Started.');poll(r.job_id,isUrl)}
  else{showErr({message:r.error||('Request failed ('+xhr.status+')'),hint:r.hint||'',code:r.code||'',ref:r.ref||'',
    retryable:false},0)}}
$('f').addEventListener('submit',function(ev){ev.preventDefault();if(busy)return;
  var dish=$('dish').value.trim(),isUrl=mode()==='url';
  var xhr=new XMLHttpRequest(),f=$('file').files[0];
  clearErrs();setStatus('');lastJob=null;
  if(isUrl&&!$('url').value.trim()){fieldErr('urlErr','Paste a YouTube link first.');$('url').focus();return}
  if(!isUrl&&!f){fieldErr('fileErr','Choose a video file first.');return}
  if(!isUrl&&cfg.max_upload_mb&&f.size>cfg.max_upload_mb*MB){fieldErr('fileErr','That file is over '+cfg.max_upload_mb+' MB.');return}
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

LOGIN_CSS = """
body{min-height:100vh;display:flex;flex-direction:column}
.center{flex:1;display:grid;place-items:center;padding:1.5rem}
form.card{width:min(100%,380px);padding:1.8rem}
h1{margin:0 0 .3rem;font-size:1.5rem;letter-spacing:-.01em}
form p{margin:0 0 1.2rem;color:var(--muted)}
input{width:100%;padding:.8rem 1rem;border-radius:var(--radius-sm);border:1px solid var(--line);
background:var(--bg);color:var(--fg);font:inherit;min-height:48px}
input:focus{border-color:var(--accent);outline:3px solid var(--accent-soft)}
button.btn{margin-top:1rem;width:100%}
#err{color:var(--bad);font-weight:600;font-size:.92rem;min-height:1.3rem;margin-top:.7rem}
"""

LOGIN_HTML = (
    """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark"><title>AndaazAI \u2013 access</title>
"""
    + FAVICON
    + "<style>"
    + BASE_CSS
    + LOGIN_CSS
    + "</style><script>"
    + THEME_JS
    + "</script></head><body>"
    + topbar(home="/")
    + """<div class="center"><form class="card" id="f"><h1>Welcome</h1>
<p>Enter the access token to continue.</p>
<input id="t" type="password" placeholder="Access token" autocomplete="current-password" autofocus
aria-label="Access token">
<button class="btn btn-primary" type="submit">Continue</button><div id="err" role="alert"></div></form></div>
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
)
