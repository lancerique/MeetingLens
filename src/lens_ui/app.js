'use strict';
const $=s=>document.querySelector(s), main=$('#main'), modal=$('#modal'), file=$('#file'), search=$('#search');
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const icon=n=>'<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round">'+(glyphs[n]||'')+'</svg>';
document.querySelectorAll('[data-icon]').forEach(b=>b.innerHTML=icon(b.dataset.icon));
const action=(a,label,i='',cls='secondary',attrs='')=>'<button class="'+cls+'" data-act="'+a+'" '+attrs+'>'+(i?icon(i):'')+esc(label)+'</button>';
const names={teams:'Teams summary',minutes:'Minutes of meeting',custom:'AI response'}, providers={local:'Local',claude:'Claude',openai:'OpenAI'};
let meetings=[], meeting, active, cfg, picked, poll, version=0, toaster, busy=false, drafting=false;
let noteForm={kind:'teams',provider:'local',prompt:''};
const time=s=>[Math.floor(s/3600),Math.floor(s/60)%60,Math.floor(s%60)].slice(s>=3600?0:1).map(x=>String(x).padStart(2,'0')).join(':');
const when=t=>new Date(t*1000).toLocaleDateString('en-GB',{day:'numeric',month:'short',year:'numeric'});
const niceSize=n=>n<1048576?(n/1024).toFixed(1)+' KB':(n/1048576).toFixed(1)+' MB';
function toast(t){clearTimeout(toaster);$('#toast').textContent=t;toaster=setTimeout(()=>$('#toast').textContent='',3700)}
async function api(path,body){
  const r=await fetch('/api/'+path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-Lens':'1'},body:JSON.stringify(body)});
  const out=await r.json().catch(()=>null);
  if(!r.ok||out===null)throw Error(typeof out?.detail==='string'?out.detail:r.status===403?'Please refresh the page to reconnect.':'Could not complete the request. Check the local app is running.');
  return out;
}
function err(e){
  if(modal.open){let target=$('#failure');if(target)target.innerHTML='<div class="error" role="alert">'+esc(e.message)+'</div>';else toast(e.message)}
  else toast(e.message);
}
function go(path){search.value=''; if(location.hash==='#'+path)route();else location.hash=path}
function head(title,sub,right=''){return '<div class="bar heading"><div><h1>'+esc(title)+'</h1>'+(sub?'<p>'+esc(sub)+'</p>':'')+'</div>'+right+'</div>'}
function art(type){
  const bars=Array.from({length:75},(_,i)=>'<i style="height:'+Math.round(5+Math.pow((Math.sin(i*14.4)+1)/2,1.4)*(16+36*Math.sin(Math.PI*i/75)**2))+'px"></i>').join('');
  return '<div class="art" aria-hidden="true"><div class="waves">'+bars+'</div><div class="tile">'+icon(type)+'</div></div>';
}
function list(rows){
  if(!rows.length)return '<div class="card empty"><span class="ico">'+icon('notebook-text')+'</span><h2>No matches</h2><p>Try a different search.</p></div>';
  return '<div class="card">'+rows.map(m=>{
    const ready=m.status==='ready', failed=m.status==='failed', video=['mp4','mov','webm'].includes(m.ext);
    return '<a class="meeting" href="#meeting/'+m.id+(m.noteView?'/latest':'')+'"><span class="ico '+(m.noteView?'teal':video?'violet':'')+'">'+icon(m.noteView?'notebook-text':video?'video':'audio-lines')+'</span>'+
      '<div class="grow"><strong>'+esc(m.title)+'</strong><small>'+(m.example?'<span class="example">Example</span>':when(m.time))+
      (m.duration?' · '+time(m.duration):'')+(m.legacy?' · Previous transcript':'')+'</small></div>'+
      (m.noteCount?'<span class="noteCount">'+m.noteCount+(m.noteCount===1?' note':' notes')+'</span>':'')+
      '<span class="pill '+(failed?'err':ready?'':'wait')+'">'+(failed?'Retry':ready?'Transcribed':'Converting')+'</span>'+icon('chevron-right')+'</a>'
  }).join('')+'</div>';
}
function home(){
  main.innerHTML=head('New meeting','Turn a recording into a transcript and shareable notes.','<span class="row date">'+icon('calendar-days')+new Date().toLocaleDateString('en-GB',{weekday:'long',day:'numeric',month:'long'})+'</span>')+
    '<section class="card upload" id="upload"></section><div class="bar sectionhead"><h2>Recent meetings</h2><a href="#meetings" class="link">View all '+icon('arrow-right')+'</a></div>'+list(meetings.slice(0,4));
  drawUpload();
}
function drawUpload(){
 const el=$('#upload');if(!el)return;
 if(!picked){
   el.innerHTML='<div class="drop" id="drop">'+art('cloud-upload')+'<h2>Upload a recording</h2><p>Drag and drop your audio or video here</p>'+action('choose','Choose file','upload','primary')+'</div>'+
     '<div class="bar uploadfoot"><span>MP3, MP4, WAV, M4A, MOV and more · Up to 2 GB</span><span class="row">'+icon('lock-keyhole')+'Local transcription</span></div>';
   const d=$('#drop');
   d.ondragover=e=>{e.preventDefault();d.classList.add('over')};
   d.ondragleave=()=>d.classList.remove('over');
   d.ondrop=e=>{e.preventDefault();d.classList.remove('over');selectFile(e.dataTransfer.files[0])};
   d.onclick=e=>{if(!e.target.closest('button'))file.click()};
   d.style.cursor='pointer';
 }else{
   el.innerHTML='<div class="pad"><h2>Ready to convert</h2><div class="file row"><span class="ico">'+icon('file-audio')+'</span><div class="grow"><strong>'+esc(picked.name)+'</strong><p>'+niceSize(picked.size)+'</p></div>'+action('remove','','x','flat','aria-label="Remove file"')+'</div><div class="bar"><small>Transcription runs on this device.</small>'+action('convert','Convert','audio-lines','primary')+'</div></div>';
 }
}
function selectFile(f){
 if(!f||busy)return;
 if(!/\.(mp3|wav|m4a|mp4|webm|ogg|flac|mov|aac)$/i.test(f.name)||!f.size||f.size>2147483648)return toast('Choose a supported recording up to 2 GB.');
 picked=f; if($('#upload'))drawUpload();else go('home');
}
function upload(f){
 return new Promise((resolve,reject)=>{
   const x=new XMLHttpRequest();x.open('POST','/api/upload?name='+encodeURIComponent(f.name));x.setRequestHeader('X-Lens','1');x.responseType='json';
   x.upload.onprogress=e=>{if($('#up')&&e.lengthComputable)$('#up').value=e.loaded/e.total};
   x.onload=()=>x.status===200?resolve(x.response):reject(Error(x.response?.detail||'Upload failed.'));
   x.onerror=()=>reject(Error('Upload interrupted. Check the local app and try again.'));x.send(f);
 });
}
async function convert(){
 if(!picked||busy)return;
 busy=true;
 const f=picked;
 $('#upload').innerHTML='<div class="pad"><h2>Uploading to this device</h2><progress id="up" max="1" value="0"></progress><p>'+esc(f.name)+'</p></div>';
 try{let m=await upload(f);await api('convert/'+m.id,{});picked=null;go('meeting/'+m.id)}
 catch(e){drawUpload();err(e)}finally{busy=false}
}
function journal(notesOnly){
 const data=meetings.filter(m=>!notesOnly||m.noteCount).map(m=>({...m,noteView:notesOnly}));
 main.innerHTML=head(notesOnly?'Notes':'Meetings',notesOnly?'Open a meeting to read, edit or download its notes.':'Your recordings and transcripts, newest first.')+
   (data.length?list(data):'<div class="card empty"><span class="ico">'+icon('notebook-pen')+'</span><h2>Create your first note</h2><p>Choose a transcript and select Create notes.</p><a class="primary" href="#meetings">Browse meetings</a></div>');
}
async function route(){
 const id=++version;searchIndex=[];clearTimeout(poll);search.value='';document.body.classList.remove('open');
 const [mode,mid,nid]=(location.hash.slice(1)||'home').split('/');
 document.querySelectorAll('[data-nav]').forEach(a=>a.classList.toggle('on',a.dataset.nav===(mode==='meeting'?'meetings':mode)));
 try{
  const fresh=await api('meetings');if(id!==version)return;meetings=fresh;
  if(mode==='meeting'){
   const current=await api('meetings/'+mid);if(id!==version)return;meeting=current;
   if(current.status==='ready')detail(nid==='latest'?current.notes[0]?.id:nid);
   else{
    const fail=current.status==='failed';
    main.innerHTML='<a class="back" href="#meetings">'+icon('arrow-left')+'Meetings</a>'+head(current.title)+
     '<div class="card pad"><div class="row"><span class="ico">'+icon(fail?'circle-alert':'audio-lines')+'</span><div class="grow"><h2>'+esc(fail?'Conversion stopped':current.stage||'Preparing recording')+'</h2></div>'+(current.progress?current.progress+'%':'')+'</div>'+
     (fail?'<div class="error">'+esc(current.error)+'</div>'+action('retry','Retry','refresh-cw','primary'):'<progress max="100" '+(current.progress?'value="'+current.progress+'"':'')+'></progress><p>Keep MeetingLens running. The transcript will open here when ready.</p>')+'</div>';
    if(!fail)poll=setTimeout(route,1600);
   }
  }else if(mode==='meetings'||mode==='notes')journal(mode==='notes');
  else home();
 }catch(e){if(id===version)main.innerHTML='<div class="error">'+esc(e.message)+'</div>'+action('refresh','Refresh','refresh-cw')}
}
const download=(item,fmt,label)=>'<a class="secondary" href="/api/export/'+meeting.id+'/'+item+'/'+fmt+'" download>'+icon('download')+label+'</a>';
function prose(text){
 let out='',ul=false;
 for(const row of text.split('\n')){
   const s=esc(row).replace(/\*\*(.+?)\*\*/g,'<strong>$1</strong>');
   if(/^[-*•] /.test(s)){if(!ul)out+='<ul>';ul=true;out+='<li>'+s.slice(2)+'</li>';continue}
   if(ul){out+='</ul>';ul=false}
   out+=/^#{1,5} /.test(s)?'<h3>'+s.replace(/^#+ /,'')+'</h3>':'<p>'+s+'</p>';
 }
 return out+(ul?'</ul>':'');
}
function detail(nid){
 const m=meeting;
 active=m.notes.find(n=>n.id===nid);
 const label=active?names[active.kind]:'Transcript';
 main.innerHTML='<a class="back" href="#meetings">'+icon('arrow-left')+'Meetings</a>'+
   head(m.title,(m.example?'Example recording':when(m.time))+'  ·  '+time(m.duration)+'  ·  '+m.rows.reduce((n,r)=>n+r.text.split(/\s+/).length,0).toLocaleString()+' words',action('notes','Create notes','sparkles','primary'))+
   (m.audio?'<audio controls preload="metadata" id="player" src="/api/media/'+m.id+'"></audio>':'')+
   '<section class="card"><div class="tabbar" '+(!m.notes.length?'hidden':'')+'><a class="tab '+(!active?'active':'')+'" href="#meeting/'+m.id+'">Transcript</a>'+
   m.notes.map((n,i)=>'<a class="tab '+(active===n?'active':'')+'" href="#meeting/'+m.id+'/'+n.id+'">'+esc(names[n.kind])+(m.notes.filter(a=>a.kind===n.kind).length>1?' '+m.notes.slice(i).filter(a=>a.kind===n.kind).length:'')+'</a>').join('')+'</div>'+
   '<div class="bar tools"><div><h3>'+label+'</h3><small>'+(active?esc(providers[active.provider])+' · '+when(active.time)+(active.edited?' · Edited':''):'Check names and dates before sharing.')+'</small></div><div class="actions">'+
   (active?action('edit','Edit','square-pen','flat'):'')+action('copy','Copy','copy','flat')+
   download(active?.id||'transcript','txt',active?'TXT':'Download TXT')+download(active?.id||'transcript','docx','Word')+
   (active?.kind==='teams'?action('teams','Open in Teams','send','primary'):'')+'</div></div>'+
   (active?'<div class="pad">'+(active.version&&active.version!==m.version?'<p class="notice">The transcript has changed since this note was created. Generate a new note to include your changes.</p>':'')+'<div class="prose">'+prose(active.text)+'</div></div>':
    '<div class="reading">'+m.rows.map((r,i)=>'<div class="line" id="line-'+i+'">'+action('seek',time(r.start),'','time','data-t="'+Number(r.start)+'" '+(m.audio?'':'disabled'))+
    '<span class="grow">'+(r.speaker?'<strong>'+esc(r.speaker)+'</strong>  ':'')+esc(r.text)+(r.original?' <small> · Edited</small>':'')+'</span>'+action('review','','pen-line','flat lineedit','data-index="'+i+'" aria-label="Edit transcript at '+time(r.start)+'" title="Edit line"')+'</div>').join('')+'</div>')+'</section>';
 if(!active&&m.rows.some(r=>r.original))main.querySelector('.card').insertAdjacentHTML('beforeend','<div class="bar original"><small>Downloads and new notes use your corrected text.</small>'+download('original','txt','Original TXT')+'</div>');
 if($('.tab.active'))$('.tab.active').parentElement.scrollLeft=Math.max(0,$('.tab.active').offsetLeft-500);
}
function show(title,content,foot=''){
 modal.innerHTML='<div class="bar"><h2>'+esc(title)+'</h2>'+action('close','','x','flat','aria-label="Close"')+'</div>'+content+'<div id="failure" role="alert"></div>'+(foot?'<div class="footer">'+foot+'</div>':'');
 if(!modal.open)modal.showModal();
}
const sourceNames={process:'Inherited environment',windows:'Windows user variable',project:'Project .env',manual:'Enter a key for this session',none:'No key'};
function claudeData(){
 const source=$('#claudeSource').value;
 return {claude:$('#claudeModel').value.trim(),claudeSource:source,claudeKey:source==='manual'?$('#claudeKey').value.trim():''};
}
function config(back=false){
 const init=cfg.claudeSource;
 const choices=[...cfg.claudeOptions,'manual','none'];
 const label=init==='manual'?'Session key':sourceNames[init];
 const current=cfg.configured.claude?label:'No key set';
 const opts=choices.map(s=>'<option value="'+s+'" '+(s===init?'selected':'')+'>'+esc(sourceNames[s])+'</option>').join('');
 show('Settings',
 '<details id="claudePanel" '+(back&&noteForm.provider==='claude'?'open':'')+'><summary class="file">Claude API · '+esc(current)+'</summary>'+
 '<label for="claudeSource">Key source</label><select class="field" id="claudeSource">'+opts+'</select>'+
 (cfg.claudeConflict?'<p class="notice">Different keys were found. Choose the one you used successfully and test it before saving.</p>':'')+
 '<div id="manualKey"><label for="claudeKey">Anthropic API key</label><input class="field" id="claudeKey" type="password" autocomplete="off" placeholder="'+(init==='manual'?'Leave blank to keep the session key':'Paste the key only')+'"></div>'+
 '<label for="claudeModel">Claude model ID</label><input class="field" id="claudeModel" value="'+esc(cfg.names.claude)+'">'+
 '<p>Test the selected key with a model lookup. No prompt, recording or transcript is sent.</p>'+
 action('testClaude','Test connection','shield-check','soft','id="testClaude"')+'<div id="claudeResult" role="status"></div></details>'+
 '<details '+(back&&noteForm.provider==='openai'?'open':'')+'><summary class="file">OpenAI API · '+(cfg.configured.openai?'Key configured':'No key set')+'</summary><label for="openaiModel">OpenAI model ID</label><input class="field" id="openaiModel" value="'+esc(cfg.names.openai)+'"><label for="openaiKey">API key</label><input class="field" type="password" autocomplete="off" id="openaiKey" placeholder="'+(cfg.configured.openai?'Leave blank to keep the current key':'Enter a key')+'">'+(cfg.configured.openai?'<label><input type="checkbox" id="openaiClear"> Clear key for this session</label>':'')+'</details>'+
 '<label for="speech">Transcription model</label><select id="speech" class="field">'+[...new Set([...cfg.models,cfg.model])].map(v=>'<option '+(v===cfg.model?'selected':'')+'>'+esc(v)+'</option>').join('')+'</select>'+
 '<p>Settings apply until the local server stops. Restart it after editing .env or a Windows variable.</p>',
 action('close','Cancel','','flat')+action(back?'saveback':'save','Save settings','check','primary'));
 const refresh=()=>{
   const source=$('#claudeSource').value;
   $('#manualKey').hidden=source!=='manual';
   $('#testClaude').disabled=source==='none'||(source==='manual'&&init!=='manual'&&!$('#claudeKey').value.trim());
   $('#claudeResult').textContent='';$('#claudeResult').className='';
 };
 for(const sel of ['#claudeSource','#claudeKey','#claudeModel'])$(sel).oninput=refresh;
 refresh();modal.scrollTop=0;
}
async function testClaude(){
 const out=$('#claudeResult'),btn=$('#testClaude'),fields=['#claudeSource','#claudeModel','#claudeKey','[data-act="saveback"]','[data-act="save"]'].map(s=>$(s)).filter(Boolean);
 const data=claudeData();
 out.textContent='Checking Claude…';out.className='notice';btn.disabled=true;
 fields.forEach(x=>x.disabled=true);
 try{const result=await api('settings/test-claude',data);out.textContent=result.message}
 catch(e){out.className='error';out.textContent=e.message}
 finally{fields.forEach(x=>x.disabled=false);btn.disabled=false;if(out.isConnected)out.scrollIntoView({block:'nearest'})}
}
function draft(){
 const f=noteForm;
 const available=['claude','openai'].filter(p=>cfg.configured[p]);
 if(f.kind==='custom'&&f.provider==='local')f.provider=available[0]||'claude';
 const cloud=f.provider!=='local';
 const choices=[['teams','message-square-text','Teams summary','A concise message to review and share.','violet'],['minutes','clipboard-list','Minutes of meeting','Discussion, decisions, actions and open questions.','teal'],['custom','sparkles','Ask Claude or ChatGPT','Give the full transcript to your chosen model.','']];
 show('Create notes',choices.map(([v,i,title,sub,c])=>'<button data-act="format" data-kind="'+v+'" class="choice '+(f.kind===v?'selected':'')+'" aria-pressed="'+(f.kind===v)+'"><span class="ico '+c+'">'+icon(i)+'</span><span class="grow"><strong>'+title+'</strong><small>'+sub+'</small></span><span class="dot"></span></button>').join('')+
 '<label for="provider">Generate with</label><select class="field" id="provider">'+(f.kind==='custom'?['claude','openai']:['local','claude','openai']).map(p=>'<option value="'+p+'" '+(f.provider===p?'selected':'')+'>'+esc(p==='local'?'On this device · Extract excerpts':p==='openai'?'OpenAI (ChatGPT models)':'Claude')+'</option>').join('')+'</select>'+
 (f.kind==='custom'?'<label for="prompt">What would you like to know?</label><textarea class="field" id="prompt" maxlength="4000" placeholder="For example, draft a follow-up email with decisions and owners.">'+esc(f.prompt)+'</textarea>':'')+
 (cloud?(cfg.configured[f.provider]?'<label class="confirm"><input type="checkbox" id="consent">Send this full transcript and request to '+esc(providers[f.provider])+' ('+esc(cfg.names[f.provider])+'). API charges may apply.</label>':'<p>Add an API key to use '+providers[f.provider]+'.</p>'+action('setup','Set up API key','settings','soft')):
 '<p>Local drafts select original lines. Choose Claude or OpenAI for rewritten notes.</p>'),
 action('close','Cancel','','flat')+action('generate','Generate notes','sparkles','primary','id="generate"'));
 const validate=()=>$('#generate').disabled=!!(cloud&&!$('#consent')?.checked||f.kind==='custom'&&!f.prompt.trim());
 $('#provider').onchange=e=>{f.provider=e.target.value;draft()};
 if($('#prompt'))$('#prompt').oninput=e=>{f.prompt=e.target.value;validate()};
 if($('#consent'))$('#consent').onchange=validate;
 validate();
}
async function generate(){
 if(drafting)return;
 const f=noteForm;const approved=!!$('#consent')?.checked;
 if(f.provider!=='local'&&!approved)return;
 drafting=true;
 const mid=meeting.id;
 show('Creating notes','<progress></progress><p>Working on '+esc(names[f.kind].toLowerCase())+' with '+esc(providers[f.provider])+'. You can find the result under Notes.</p>');
 try{
   const note=await api('notes/'+mid,{...f,model:cfg.names[f.provider],version:meeting.version,approved});
   if(modal.open&&modal.querySelector('progress')){modal.close();go('meeting/'+mid+'/'+note.id)}
   else toast('Notes saved. Open Notes to read them.');
 }catch(e){
   if(modal.open&&modal.querySelector('progress')){
     draft();err(e);
     if(f.provider==='claude'&&e.message.includes('401')){
       $('#failure').insertAdjacentHTML('beforeend',action('setup','Check Claude settings','settings','soft'));
       $('#failure').scrollIntoView({block:'nearest'});
     }
   }else toast(e.message);
 }finally{drafting=false}
}
async function copy(text){
 try{await navigator.clipboard.writeText(text);toast('Copied to clipboard')}
 catch{show('Copy text','<textarea rows="9" class="field" id="manual" readonly>'+esc(text)+'</textarea><p>Use Ctrl+C or Command+C to copy.</p>');$('#manual').select()}
}
function teams(){
 show('Share on Teams','<label for="recipient">Recipient’s work email</label><input type="email" required class="field" id="recipient" placeholder="name@company.com"><label for="message">Message</label><textarea class="field" id="message" rows="7">'+esc(active.text)+'</textarea><small>Opens a draft in Teams. Review it and press Send there. The draft is included in the Teams link and may appear in browser history.</small>',
 action('close','Cancel','','flat')+action('openchat','Open draft','external-link','primary'));
}
function help(){
 show('Using MeetingLens','<h3>Convert a recording</h3><p>Select an audio or video file on Home and click Convert. Leave the local app running until your transcript appears.</p><h3>Check and download</h3><p>Click a timestamp to listen where your browser supports the recording. Download a text file or Word document.</p><h3>Make notes</h3><p>Pick Teams, minutes or a custom AI request. Local notes use selected excerpts. For cloud notes, add an API key in Settings. Review any draft before sharing.</p><h3>Where are my files?</h3><p>New recordings and notes stay in data/studio. New transcript files are under data/output/_studio. Previously saved transcripts appear in Meetings.</p><a class="link" href="/assets/example.wav" download="Product review.wav">'+icon('download')+'Download practice recording</a>');
}
async function handle(b){
 const a=b.dataset.act;
 if(a==='menu'){document.body.classList.toggle('open');return}
 if(a==='close'){modal.close();return}
 if(a==='choose'){file.click();return}
 if(a==='new'){if(busy)return;file.click();return}
 if(a==='remove'){picked=null;drawUpload();return}
 if(a==='convert')return convert();
 if(a==='retry'){await api('convert/'+meeting.id,{});return route()}
 if(a==='refresh')return route();
 if(a==='settings'||a==='setup'){cfg=await api('settings');config(a==='setup');return}
 if(a==='help')return help();
 if(a==='testClaude')return testClaude();
 if(a==='save'||a==='saveback'){
   const data={model:$('#speech').value,...claudeData(),openai:$('#openaiModel').value,openaiKey:$('#openaiKey').value,openaiClear:!!$('#openaiClear')?.checked};
   cfg=await api('settings',data);modal.close();modal.innerHTML='';if(a==='saveback')draft();else toast('Settings saved for this session');return;
 }
 if(a==='notes'){
   if(drafting)return toast('A note is already being generated.');
   cfg=await api('settings');noteForm={kind:'teams',provider:cfg.configured.claude?'claude':cfg.configured.openai?'openai':'local',prompt:''};return draft()
 }
 if(a==='format'){if(noteForm.kind==='custom'&&!cfg.configured[noteForm.provider])noteForm.provider='local';noteForm.kind=b.dataset.kind;return draft()}
 if(a==='generate')return generate();
 if(a==='seek'){
   const player=$('#player');player.currentTime=Number(b.dataset.t);
   try{await player.play()}catch{toast('Your browser cannot play this format. The transcript is still available.')}return;
 }
 if(a==='review'){
   const i=Number(b.dataset.index),r=meeting.rows[i];
   return show('Edit transcript · '+time(r.start),'<textarea id="reviewline" class="field" rows="6" maxlength="15000">'+esc(r.text)+'</textarea><p>New notes and downloads will use this wording. The original is kept.</p>'+(r.original?'<p>Original wording</p><div class="wrap">'+esc(r.original)+'</div>'+action('restore','Restore original','','soft','data-index="'+i+'"'):''),action('close','Cancel','','flat')+action('commitline','Save line','check','primary','data-index="'+i+'"'));
 }
 if(a==='restore'){$('#reviewline').value=meeting.rows[Number(b.dataset.index)].original;return}
 if(a==='commitline'){
   const i=Number(b.dataset.index),r=meeting.rows[i], player=$('#player'),t=player?.currentTime||0;
   await api('review/'+meeting.id,{index:i,text:$('#reviewline').value,current:r.text});
   modal.close();await route();
   $('#line-'+i)?.scrollIntoView({block:'nearest'});
   if($('#player'))$('#player').currentTime=t;
   return;
 }
 if(a==='copy')return copy(active?.text||meeting.rows.map(r=>'['+time(r.start)+'] '+(r.speaker?r.speaker+': ':'')+r.text).join('\n'));
 if(a==='edit')return show('Edit note','<textarea class="field" rows="15" id="edit">'+esc(active.text)+'</textarea><small>Use ## for a heading and - for a bullet.</small>',action('close','Cancel','','flat')+action('saveedit','Save changes','check','primary'));
 if(a==='saveedit'){await api('edit/'+meeting.id+'/'+active.id,{text:$('#edit').value});modal.close();return route()}
 if(a==='teams')return teams();
 if(a==='openchat'){
   const r=$('#recipient'),text=$('#message').value.trim();if(!r.reportValidity())return;
   if(!text)throw Error('Enter a message.');
   const url=new URL('https://teams.microsoft.com/l/chat/0/0');url.searchParams.set('users',r.value.trim());url.searchParams.set('message',text);
   if(url.href.length>2000)throw Error('This draft is too long for a Teams link. Shorten the message or use Copy.');
   window.open(url.href,'_blank','noopener,noreferrer');modal.close();return;
 }
}
document.addEventListener('click',e=>{
 const b=e.target.closest('[data-act]');if(b)handle(b).catch(err);
 if(e.target.closest('a[href^="#"]')){document.body.classList.remove('open');search.value='';if(e.target.closest('a').hash===location.hash)route()}
});
file.onchange=()=>{selectFile(file.files[0]);file.value=''};
let searchIndex=[],searchRun=0;
search.oninput=async()=>{
 const i=++searchRun,q=search.value.trim().toLowerCase();
 if(!q)return route();
 ++version;clearTimeout(poll);
 try{
   if(!searchIndex.length)searchIndex=await api('search');
   if(i!==searchRun||!search.value.trim())return;
   const filtered=searchIndex.filter(m=>m.title.toLowerCase().includes(q)||m.body.toLowerCase().includes(q));
   main.innerHTML=head('Search results',filtered.length+' matching meeting'+(filtered.length===1?'':'s'))+list(filtered);
 }catch(e){err(e)}
};
document.addEventListener('keydown',e=>{
 if(modal.open)return;
 if(e.key==='/'&&!['INPUT','TEXTAREA'].includes(document.activeElement.tagName)){e.preventDefault();search.focus()}
 if(e.key==='Escape'){document.body.classList.remove('open');search.blur();route()}
});
modal.addEventListener('close',()=>{if(!modal.open)modal.innerHTML=''});
window.addEventListener('hashchange',route);
window.addEventListener('dragover',e=>e.preventDefault());
window.addEventListener('drop',e=>e.preventDefault());
route();

const mobileQuery=window.matchMedia('(max-width: 760px)');
function updateSearch(){search.placeholder=mobileQuery.matches?'Search':'Search meetings and notes'}
mobileQuery.addEventListener('change',updateSearch);updateSearch();
