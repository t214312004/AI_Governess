'use strict';
const $=id=>document.getElementById(id),audio=$('audio');
const state={data:null,token:'',content:'',revision:'',selected:new Set(),match:'any',query:'',unclassified:false,
  track:null,volume:.6,repeat:'none',view:'library',playback:'paused',handled:new Set(),busy:false,createSelected:new Set(),editId:null,deleteId:null};
let toastTimer,signature='',lastRefresh=0,reportQueue=Promise.resolve(),submitting=false,lastSynced='';
let dismissedJobs=new Set();try{dismissedJobs=new Set(JSON.parse(localStorage.getItem('sophia-music-dismissed-jobs')||'[]'))}catch{}
const icons=name=>{const s=document.createElementNS('http://www.w3.org/2000/svg','svg');const u=document.createElementNS(s.namespaceURI,'use');u.setAttribute('href','#i-'+name);s.append(u);return s};
const text=(tag,content,cls)=>{const e=document.createElement(tag);e.textContent=content;if(cls)e.className=cls;return e};
const fmt=n=>{n=Math.max(0,Math.floor(Number(n)||0));return Math.floor(n/60)+':'+String(n%60).padStart(2,'0')};
function toast(message){$('toast').textContent=message;$('toast').hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').hidden=true,5000)}
function save(){try{localStorage.setItem('sophia-music-v1',JSON.stringify({track_id:state.track,position:audio.currentTime||0,volume:state.volume,repeat:state.repeat,genres:[...state.selected],match:state.match,query:state.query,unclassified:state.unclassified}))}catch{}}
function restore(){try{const saved=JSON.parse(localStorage.getItem('sophia-music-v1')||'{}');return saved&&typeof saved==='object'&&!Array.isArray(saved)?saved:{}}catch{return {}}}
async function request(path,body){const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),4500);try{const response=await fetch(path,{signal:controller.signal,...(body?{method:'POST',headers:{'Content-Type':'application/json','X-Music-Token':state.token},body:JSON.stringify(body)}:{})});const data=await response.json();if(!response.ok)throw new Error(data.message_for_user||'連線暫時中斷，請稍後再試。');return data}finally{clearTimeout(timer)}}
function setUserVolume(value){const number=Number(value);state.volume=Number.isFinite(number)?Math.max(0,Math.min(1,number)):.6;if(window.__aiGovernessSetMediaVolume)window.__aiGovernessSetMediaVolume(audio,state.volume);else audio.volume=state.volume;$('volume').value=state.volume}
function clearTrack(){audio.pause();audio.removeAttribute('src');audio.load();state.track=null;state.playback='paused';updatePlayer();save()}
function current(){return state.data?.tracks.find(t=>t.track_id===state.track)}
function eligible(){const selected=[...state.selected];return (state.data?.tracks||[]).filter(t=>{
  if(state.unclassified&&t.genre_ids.length)return false;
  if(selected.length&&!(state.match==='all'?selected.every(g=>t.genre_ids.includes(g)):selected.some(g=>t.genre_ids.includes(g))))return false;
  const styles=state.data.styles.filter(g=>t.genre_ids.includes(g.id));
  const haystack=[t.title,t.style_notes,...(t.tags||[]),...styles.flatMap(s=>[s.zh,s.en,...s.aliases])].join(' ').toLocaleLowerCase();
  return !state.query||haystack.includes(state.query.toLocaleLowerCase());
})}
function playerFields(){return {track_id:state.track,playback_state:state.playback,position_seconds:Number.isFinite(audio.currentTime)?audio.currentTime:0,
  duration_seconds:Number.isFinite(audio.duration)?audio.duration:(current()?.duration_seconds||0),volume:state.volume,repeat:state.repeat,
  genre_ids:[...state.selected],genre_match:state.match,query:state.query,unclassified:state.unclassified,renderer_ready:true,message:state.playback==='needs_user_gesture'?'請按一次播放按鈕。':''}}
function semanticSignature(fields){return JSON.stringify(['track_id','playback_state','volume','repeat','genre_ids','genre_match','query','unclassified','renderer_ready'].map(k=>fields[k]))}
function report(command=null,status='applied',message=''){
  const body={...playerFields(),...(command?{command_id:command,command_status:status,message:message.slice(0,200)}:{})};
  reportQueue=reportQueue.catch(()=>{}).then(async()=>{const response=await request('/api/report',body);if(response.revision){state.revision=response.revision;lastSynced=semanticSignature(body)}return response});
  return reportQueue;
}
function coverColor(identifier){const n=parseInt((identifier||'00').slice(0,6),16)||0;const palettes=[['#ddceb2','#a1b5aa'],['#e8c7b3','#c9a5a0'],['#cbd7d8','#91a8b3'],['#e5d6b5','#b8bf9b'],['#d3c5d8','#a9b0c6'],['#e2c9a7','#bc986d']];return palettes[n%palettes.length]}
function paintCover(element,id){const c=coverColor(id);element.style.background=`linear-gradient(135deg,${c[0]},${c[1]})`}
function updatePlayer(){const t=current();$('now-title').textContent=t?.title||'選一首，開始聽聽';const labels={paused:'已暫停 · 讓旋律慢慢陪你',playing:'正在播放',buffering:'正在準備音樂…',ended:'這首歌播放完了',needs_user_gesture:'按一下播放，就能開始聽',error:'這首音樂暫時無法播放'};$('now-state').textContent=t?(labels[state.playback]||'準備播放'):'你的音樂會出現在這裡';$('play-icon').setAttribute('href',state.playback==='playing'?'#i-pause':'#i-play');$('play').setAttribute('aria-label',state.playback==='playing'?'暫停':'播放');$('mini-cover').classList.toggle('spinning',state.playback==='playing');paintCover($('mini-cover'),state.track);$('repeat').textContent='循環：'+({none:'關',one:'單曲',all:'曲庫'}[state.repeat]);$('elapsed').textContent=fmt(audio.currentTime);$('duration').textContent=fmt(audio.duration||t?.duration_seconds);$('seek').max=Number.isFinite(audio.duration)?audio.duration:1;if(document.activeElement!==$('seek'))$('seek').value=audio.currentTime||0;document.querySelectorAll('.track').forEach(e=>e.classList.toggle('current',e.dataset.track===state.track));}
function select(identifier,position=0){const t=state.data.tracks.find(t=>t.track_id===identifier);if(!t||!t.available)throw new Error('這首歌的音檔暫時找不到，其他歌曲仍可播放。');audio.pause();if(state.track!==identifier||!audio.getAttribute('src')){state.track=identifier;audio.src='/audio/'+identifier;audio.dataset.restore=String(position);audio.load()}state.playback='paused';updatePlayer();save()}
async function play(){if(!current()){const first=eligible().find(t=>t.available);if(!first)throw new Error('目前沒有可播放的歌曲。');select(first.track_id)}try{await audio.play();state.playback='playing';updatePlayer();return 'applied'}catch{state.playback='needs_user_gesture';updatePlayer();toast('按一下播放按鈕，就能開始聽音樂。');return 'needs_user_gesture'}}
async function skip(delta){const tracks=eligible().filter(t=>t.available);if(!tracks.length)throw new Error('目前沒有其他可播放的歌曲。');const playing=!audio.paused,index=tracks.findIndex(t=>t.track_id===state.track);const next=tracks[((index<0?(delta<0?0:-1):index)+delta+tracks.length)%tracks.length];select(next.track_id);return playing?await play():'applied'}
function chip(style,chosen,onClick,counts=false){const b=text('button',style.zh,'chip'+(chosen?' selected':''));b.type='button';b.append(text('small',style.en));if(counts)b.append(text('em',String(style.count)));b.setAttribute('aria-pressed',String(chosen));b.setAttribute('aria-label',`${style.zh} ${style.en}${counts?'，'+style.count+' 首':''}`);b.title=style.description;b.onclick=onClick;return b}
function toggleGenre(id){if(state.selected.has(id))state.selected.delete(id);else state.selected.add(id);state.unclassified=false;render();save();report().catch(()=>{})}
function renderStyles(){const f=$('filters'),grid=$('styles-view');f.replaceChildren();grid.replaceChildren();for(const style of state.data.styles){const chosen=state.selected.has(style.id);f.append(chip(style,chosen,()=>toggleGenre(style.id),true));const b=document.createElement('button');b.className='style-card'+(chosen?' selected':'');b.setAttribute('aria-pressed',String(chosen));b.append(text('strong',style.zh),text('small',style.en),text('p',style.description),text('span',style.count+' 首收藏','style-count'));b.onclick=()=>toggleGenre(style.id);grid.append(b)}$('match-label').hidden=state.selected.size<2;$('match-all').checked=state.match==='all';$('filter-caption').textContent=state.selected.size?`已選 ${state.selected.size} 種風格 · ${state.match==='all'?'同時具有':'符合任一風格'}`:'每種風格都值得認識';$('clear-filter').classList.toggle('active',!state.selected.size&&!state.unclassified);$('unclassified').classList.toggle('active',state.unclassified)}
function renderTracks(){const tracks=eligible(),container=$('tracks');container.replaceChildren();for(const t of tracks){const card=document.createElement('article');card.className='track'+(t.track_id===state.track?' current':'');card.dataset.track=t.track_id;const cover=document.createElement('div');cover.className='cover';paintCover(cover,t.track_id);cover.append(text('span','','record'));const p=document.createElement('button');p.className='cover-play';p.setAttribute('aria-label','播放 '+t.title);p.append(icons('play'));p.onclick=()=>{try{select(t.track_id);play().then(()=>report()).catch(e=>toast(e.message))}catch(e){toast(e.message)}};p.disabled=!t.available;cover.append(p);const title=document.createElement('div');title.className='track-title';title.append(text('strong',t.title));const edit=text('button','⋯','edit-track');edit.setAttribute('aria-label','管理歌曲：'+t.title);edit.onclick=()=>openEdit(t);title.append(edit);const tags=document.createElement('div');tags.className='track-tags';for(const id of t.genre_ids){const s=state.data.styles.find(s=>s.id===id);if(s)tags.append(text('span',s.zh+' / '+s.en,'track-tag'))}if(!t.genre_ids.length)tags.append(text('span','未分類 / Unclassified','track-tag'));const meta=document.createElement('div');meta.className='track-meta';meta.append(text('span',fmt(t.duration_seconds)),text('span',new Date(t.created_at*1000).toLocaleDateString('zh-TW',{month:'short',day:'numeric'})));card.append(cover,title,text('p',t.available?(t.style_notes||'每次聆聽，發現一點不同'):'音檔暫時找不到','track-description'),tags,meta);container.append(card)}$('result-count').textContent=tracks.length+' 首旋律';$('empty').hidden=tracks.length>0||state.view!=='library';$('empty-title').textContent=state.data.total?'這裡，還在等待新旋律':'第一首歌，從想像開始';$('empty-copy').textContent=state.selected.size?'目前還沒有符合的音樂，可以用這些風格創作一首。':'挑一種喜歡的風格，讓愛管家陪你創作。';}
function renderJobs(){const root=$('jobs');root.replaceChildren();const active=state.data.jobs.filter(j=>!['completed','cancelled'].includes(j.status)&&!dismissedJobs.has(j.job_id));for(const job of active.slice(0,5)){const row=document.createElement('div');row.className='job';const label=document.createElement('div');const running=['queued','running','validating'].includes(job.status);if(running)label.append(text('span','','pulse'));label.append(text('strong',job.title));label.append(text('div',({queued:'等待創作',running:'正在創作旋律，你可以繼續聊天',validating:'整理音訊並加入曲庫',failed:'創作未完成，請檢查服務設定',unknown_remote_result:'暫時無法確認結果，沒有自動重試'})[job.status]||job.status,'job-detail'));row.append(label);if(running){const b=text('button',job.cancel_requested?'正在取消…':'取消');b.disabled=job.cancel_requested;b.onclick=async()=>{try{await request('/api/cancel',{job_id:job.job_id});await refresh(true)}catch(e){toast(e.message)}};row.append(b)}else{const b=text('button','收起');b.onclick=()=>{dismissedJobs.add(job.job_id);try{localStorage.setItem('sophia-music-dismissed-jobs',JSON.stringify([...dismissedJobs].slice(-100)))}catch{}renderJobs()};row.append(b)}root.append(row)}const working=active.some(j=>['queued','running','validating'].includes(j.status));$('open-create').disabled=working;$('create-submit').disabled=working||submitting;}
function renderTrash(){const root=$('trash-view');root.replaceChildren();for(const t of state.data.trash||[]){const row=document.createElement('article');row.className='trash-item';const details=document.createElement('div');details.append(text('strong',t.title),text('p',t.genre_ids.map(id=>{const s=state.data.styles.find(s=>s.id===id);return s?s.zh+' / '+s.en:id}).join(' · ')));const restore=text('button','恢復歌曲','secondary');restore.onclick=async()=>{restore.disabled=true;try{await request('/api/restore',{track_id:t.track_id});await refresh(true);toast('歌曲已回到曲庫，沒有重新生成。')}catch(e){toast(e.message);restore.disabled=false}};row.append(details,restore);root.append(row)}if(!root.children.length)root.append(text('p','這裡空空的，所有旋律都好好地在曲庫裡。','trash-empty'));$('trash-total').textContent=(state.data.trash||[]).length}
function render(){if(!state.data)return;$('total').textContent=state.data.total;renderStyles();renderTracks();renderJobs();renderTrash();(state.view==='styles'?$('styles-view'):state.view==='trash'?$('trash-view'):$('tracks')).before(document.querySelector('.collection-heading'));$('tracks').hidden=state.view!=='library';$('styles-view').hidden=state.view!=='styles';$('trash-view').hidden=state.view!=='trash';$('filter-area').hidden=state.view==='trash';$('tab-trash').classList.toggle('active',state.view==='trash');$('collection-title').textContent=state.view==='styles'?'從一種風格，開始想像':state.view==='trash'?'暫時收好的旋律':'你的旋律收藏';$('result-count').hidden=state.view!=='library';$('tab-library').classList.toggle('active',state.view==='library');$('tab-styles').classList.toggle('active',state.view==='styles');updatePlayer()}
async function refresh(force=false){const data=await request('/api/state');state.token=data.token;state.content=data.content_id;state.revision=data.player.revision||state.revision;const nextSignature=JSON.stringify([data.tracks,data.styles,data.jobs,data.trash]);state.data=data;if(state.track&&!data.tracks.some(t=>t.track_id===state.track))clearTrack();if(force||signature!==nextSignature){signature=nextSignature;render()}lastRefresh=Date.now()}
async function applyCommand(c){if(state.handled.has(c.command_id))return;state.handled.add(c.command_id);const p=c.payload;let status='applied',message='';try{if(c.expires_at&&Date.now()>c.expires_at*1000)throw new Error('指令已過期。');if(p.content_id!==state.content)throw new Error('播放器內容已變更。');if(p.expected_revision!==state.revision||semanticSignature(playerFields())!==lastSynced)throw new Error('播放器狀態已改變，請重新確認。');if(p.track_id&&!state.data.tracks.some(t=>t.track_id===p.track_id))await refresh(true);switch(p.action){case 'select':select(p.track_id);break;case 'play':if(p.track_id&&p.track_id!==state.track)select(p.track_id);status=await play();break;case 'pause':audio.pause();state.playback='paused';break;case 'next':status=await skip(1);break;case 'previous':status=await skip(-1);break;case 'seek':if(!current()||!Number.isFinite(audio.duration))throw new Error('請先選擇並載入一首歌曲。');audio.currentTime=Math.min(Number(p.position_seconds),audio.duration);break;case 'set-volume':setUserVolume(p.volume);break;case 'set-repeat':state.repeat=p.repeat;break;case 'set-filter':state.selected=new Set(p.genre_ids||[]);state.match=p.genre_match||'any';state.query=p.query||'';state.unclassified=!!p.unclassified;$('query').value=state.query;render();break;default:throw new Error('不支援的播放器動作。')}if(status==='needs_user_gesture')message='請按一次播放按鈕。'}catch(e){status='error';message=e.message;toast(message)}save();updatePlayer();await report(c.command_id,status,message)}
async function poll(){if(state.busy||!state.data)return;state.busy=true;try{if(Date.now()-lastRefresh>2400)await refresh();await report();const result=await request('/api/commands');for(const command of result.commands)await applyCommand(command);await report()}catch{}finally{state.busy=false}}
function renderCreateStyles(){
  const root=$('create-styles'),selected=state.createSelected;
  root.replaceChildren();
  for(const style of state.data.styles){
    root.append(chip(style,selected.has(style.id),()=>{
      if(selected.has(style.id))selected.delete(style.id);else selected.add(style.id);
      renderCreateStyles();
    }));
  }
}
function openCreate(){state.createSelected=new Set(state.selected);renderCreateStyles();$('create-error').textContent='';$('lyrics-field').hidden=$('create-instrumental').value==='true';$('create-dialog').showModal()}
function openEdit(t){state.editId=t.track_id;$('edit-title').value=t.title;$('edit-dialog').showModal()}
$('open-create').onclick=openCreate;$('empty-create').onclick=openCreate;
document.querySelectorAll('.close-dialog').forEach(b=>b.onclick=()=>b.closest('dialog').close());
$('tab-trash').onclick=()=>{state.view='trash';render()};
$('tab-library').onclick=()=>{state.view='library';render()};$('tab-styles').onclick=()=>{state.view='styles';render()};
$('query').oninput=()=>{state.query=$('query').value;renderTracks();save();report().catch(()=>{})};
$('clear-filter').onclick=()=>{state.selected.clear();state.unclassified=false;state.query='';$('query').value='';render();save();report().catch(()=>{})};
$('unclassified').onclick=()=>{state.selected.clear();state.unclassified=!state.unclassified;render();save();report().catch(()=>{})};
$('match-all').onchange=()=>{state.match=$('match-all').checked?'all':'any';render();save();report().catch(()=>{})};
$('play').onclick=async()=>{try{if(!audio.paused){audio.pause();state.playback='paused'}else await play();updatePlayer();await report()}catch(e){toast(e.message)}};
$('next').onclick=()=>skip(1).then(()=>report()).catch(e=>toast(e.message));$('previous').onclick=()=>skip(-1).then(()=>report()).catch(e=>toast(e.message));
$('volume').oninput=()=>{setUserVolume($('volume').value);save();report().catch(()=>{})};
$('seek').oninput=()=>$('elapsed').textContent=fmt($('seek').value);$('seek').onchange=()=>{if(Number.isFinite(audio.duration)){audio.currentTime=Math.min(Number($('seek').value),audio.duration);save();report().catch(()=>{})}};
$('repeat').onclick=()=>{state.repeat=({none:'one',one:'all',all:'none'})[state.repeat];updatePlayer();save();report().catch(()=>{})};
audio.addEventListener('loadedmetadata',()=>{const position=Number(audio.dataset.restore)||0;delete audio.dataset.restore;if(position<audio.duration)audio.currentTime=position;updatePlayer()});
audio.addEventListener('timeupdate',()=>{updatePlayer();save()});
audio.addEventListener('playing',()=>{state.playback='playing';updatePlayer()});
audio.addEventListener('pause',()=>{if(state.playback!=='needs_user_gesture'){state.playback='paused';updatePlayer()}});
audio.addEventListener('waiting',()=>{state.playback='buffering';updatePlayer()});
audio.addEventListener('error',()=>{state.playback='error';updatePlayer();toast('音檔暫時無法播放，你可以先選其他歌曲。');report().catch(()=>{})});
audio.addEventListener('ended',async()=>{try{state.playback='ended';if(state.repeat==='one'){audio.currentTime=0;await play()}else if(state.repeat==='all'){await skip(1);await play()}updatePlayer();await report()}catch(e){toast(e.message)}});
$('create-instrumental').onchange=()=>$('lyrics-field').hidden=$('create-instrumental').value==='true';
$('create-form').onsubmit=async event=>{
  event.preventDefault();
  if(submitting)return;
  const instrumental=$('create-instrumental').value==='true';
  const title=$('create-title').value.trim();
  const prompt=$('create-prompt').value.trim();
  const lyrics=instrumental?'':$('create-lyrics').value.trim();
  if(!title&&!prompt&&!lyrics){
    $('create-error').textContent='請先寫下想做的音樂描述、歌名或歌詞喔。';
    return;
  }
  submitting=true;
  $('create-submit').disabled=true;
  $('create-error').textContent='';
  const body={title,genre_ids:[...state.createSelected],instrumental,requested_duration_seconds:Number($('create-length').value),prompt,lyrics};
  try{
    if(!window.aiGoverness||typeof window.aiGoverness.sendMessage!=='function'){
      throw new Error('目前無法連線到愛管家對話，請重新開啟音樂小天地。');
    }
    const result=await window.aiGoverness.sendMessage({kind:'music_request',payload:body});
    $('create-dialog').close();
    $('create-title').value='';
    $('create-prompt').value='';
    $('create-lyrics').value='';
    toast(result.message_for_user||'已送給 Sophia 審核與調整，請看右側對話區。');
  }catch(e){
    $('create-error').textContent=e.message||'目前無法送給 Sophia，請稍後再試。';
  }finally{
    submitting=false;
    renderJobs();
  }
};
$('edit-form').onsubmit=async event=>{
  event.preventDefault();
  try{
    await request('/api/rename',{track_id:state.editId,title:$('edit-title').value});
    $('edit-dialog').close();
    await refresh(true);
    toast('歌曲名稱已儲存。');
  }catch(e){toast(e.message)}
};
window.addEventListener('pagehide',()=>{save();audio.pause()});
(async()=>{try{const saved=restore();await refresh(true);const known=new Set(state.data.styles.map(s=>s.id));state.selected=new Set((Array.isArray(saved.genres)?saved.genres:[]).filter(g=>known.has(g)));state.match=saved.match==='all'?'all':'any';state.query=String(saved.query||'').slice(0,200);state.unclassified=!!saved.unclassified;setUserVolume(saved.volume??.6);state.repeat=['none','one','all'].includes(saved.repeat)?saved.repeat:'none';setUserVolume(state.volume);$('query').value=state.query;const requested=state.data.player.track_id;const identifier=requested||saved.track_id;if(identifier&&state.data.tracks.some(t=>t.track_id===identifier&&t.available))select(identifier,requested===identifier?(state.data.player.position_seconds||0):(saved.position||0));render();await report();setInterval(poll,900)}catch{toast('無法讀取曲庫，請關閉播放器後重新開啟。')}})();

$('open-delete').onclick=()=>{const t=state.data.tracks.find(t=>t.track_id===state.editId);if(!t)return;state.deleteId=t.track_id;$('delete-title').textContent=t.title;$('delete-error').textContent='';$('edit-dialog').close();$('delete-dialog').showModal()};
$('delete-cancel').onclick=()=>$('delete-dialog').close();
$('delete-form').onsubmit=async event=>{event.preventDefault();$('delete-confirm').disabled=true;$('delete-error').textContent='';try{if(state.track===state.deleteId)clearTrack();const result=await request('/api/delete',{track_id:state.deleteId});if(result.status!=='deleted')throw new Error('歌曲尚未移除，請重新確認。');$('delete-dialog').close();await refresh(true);await report();toast('歌曲已移到回收區，隨時可以恢復。')}catch(e){$('delete-error').textContent=e.message}finally{$('delete-confirm').disabled=false}};
