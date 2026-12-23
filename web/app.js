'use strict'
const $ = id => document.getElementById(id)
const all = s => [...document.querySelectorAll(s)]
const icons = {
  radio:'M8 8a6 6 0 0 0 0 8m8-8a6 6 0 0 1 0 8M5 5a10 10 0 0 0 0 14M19 5a10 10 0 0 1 0 14M11 12a1 1 0 1 0 2 0a1 1 0 1 0-2 0',
  bell:'M5 10a7 7 0 1 1 14 0c0 4 2 5 2 7H3c0-2 2-3 2-7m5 10q2 2 4 0',
  spark:'M10 4q1 8 8 9-7 1-8 9-1-8-8-9 7-1 8-9ZM19 2v6m-3-3h6',
  card:'M4 4h16v16H4zM4 9h16M9 9v11m4-7h4m-4 3h4',
  cup:'M6 3h12v5q0 7-6 7T6 8ZM6 5H2q0 7 5 7m11-7h4q0 7-5 7m-5 3v5m-5 1h10',
  target:'M20 10a9 9 0 1 1-6-6M16 12a4 4 0 1 1-4-4m0 4 8-8m-3 3V4l3-3v3h3l-3 3Z',
  chat:'M21 11a9 9 0 0 1-12 9l-6 1 1-5a9 9 0 1 1 17-5ZM8 12h.2m3.8 0h.2m3.8 0h.2',
  send:'m21 3-7 18-3-8-8-3zM11 13l10-10',close:'M6 6l12 12M6 18 18 6',
  mic:'M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0ZM5 11a7 7 0 0 0 14 0m-7 7v4',
  activity:'M2 12h5l3-8 4 16 3-8h5'
}
const icon = name => '<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="'+icons[name]+'"/></svg>'
all('[data-icon]').forEach(e=> e.outerHTML=icon(e.dataset.icon))
const escapeHTML = value => String(value).replace(/[&<>"']/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const set = (id,html)=>{ if($(id).innerHTML!==html) $(id).innerHTML=html }
let token=sessionStorage.getItem('token')||'', user=null, state=null, target=null
let seq=0, balls=[], board=[], messages=[], picks=[], view='live', filter='all', limit=20
let live=false, signup=false, alerts=false, toastTimer, socket, reconnectTimer, retries=0, pending=false
let summary=null, firstLoad=true, loading=false, lastUpdate=0, revision=0
function toast(text){
  $('toast').textContent=text
  $('toast').hidden=false
  clearTimeout(toastTimer)
  toastTimer=setTimeout(()=>$('toast').hidden=true,3600)
}
async function api(path, data){
  const url=path.startsWith('/')?path:'/api/matches/demo/'+path
  const r=await fetch(url,{method:data?'POST':'GET',headers:{
    ...(token?{Authorization:'Bearer '+token}:{}),...(data?{'Content-Type':'application/json'}:{})
  },body:data?JSON.stringify(data):undefined,signal:AbortSignal.timeout(10000)})
  const obj=await r.json()
  if(!r.ok){
    if(r.status===401 && !url.includes('auth/'))clearUser()
    throw Error(obj.error||'Request failed. Try again.')
  }
  return obj
}
function connection(ok){
  live=ok
  $('status').textContent=ok?'LIVE':navigator.onLine?'SYNCING':'OFFLINE'
  $('status').classList.toggle('on',ok)
  $('chatStatus').textContent=ok?'Live':'Paused'
  $('chatStatus').classList.toggle('on',ok)
  $('notice').hidden=ok
  drawPicks()
  if(ok)return
  const saved=balls.at(-1)?.timestamp
  const at=saved?' at '+new Date(saved).toLocaleString([],{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit',second:'2-digit'}):''
  const fallback=saved?'Last delivery'+at+'. ':''
  $('notice').textContent=fallback+(navigator.onLine?(state?'Reconnecting…':'Connecting to the match…'):'Offline. Updates resume when you reconnect.')
}
function record(){
  try {localStorage.setItem('match-v1',JSON.stringify({state,seq,balls,summary}))}catch{}
}
function modelStatus(status){
  if(!status)return
  $('mode').textContent=({ready:'AI connected',starting:'AI starting',unavailable:'AI unavailable · local facts',fallback:'Local commentary & match facts'})[status]
}
function hydrate(data){
  user=data.user
  if(!user)clearUser()
  messages=data.chat
  board=data.leaderboard
  picks=data.picks
  summary=data.summary
  modelStatus(data.aiStatus)
  $('account').textContent=user?user.name.split(' ')[0]:'Sign in'
  drawMessages()
  drawBoard()
  drawPicks()
  drawSummary()
}
async function refresh(){
  const current=++revision
  const identity=token
  try{
    const data=await api('centre')
    if(current!==revision || token!==identity || data.state.game!==state?.game)return
    const latestId=data.chat.at(-1)?.id??0
    data.chat.push(...messages.filter(m=>m.id>latestId))
    // Model updates for earlier deliveries may have landed while disconnected.
    if(state.innings===data.state.innings){
      const bySeq=new Map(data.balls.map(b=>[b.seq,b]))
      let changed=false
      for(const ball of balls){
        const saved=bySeq.get(ball.seq)
        if(saved?.source==='model' && ball.source!=='model'){
          Object.assign(ball,{commentary:saved.commentary,source:saved.source})
          changed=true
        }
      }
      if(changed){drawFeed();record()}
    }
    hydrate(data)
  }catch(e){toast(e.message)}
}
function retry(){
  connection(false)
  clearTimeout(reconnectTimer)
  if(navigator.onLine)reconnectTimer=setTimeout(connect,Math.min(10000,500*2**Math.min(retries++,5)))
}
function recap(count,runs,wickets){
  const label=(n,one,many)=>n+' '+(n===1?one:many)
  return 'Caught up · '+label(count,'delivery','deliveries')+' · '+label(runs,'run','runs')+' · '+label(wickets,'wicket','wickets')
}
async function connect(){
  if(loading || (socket && socket.readyState<2))return
  clearTimeout(reconnectTimer)
  if(live || !navigator.onLine)connection(false)
  if(!navigator.onLine)return
  try{
    if(firstLoad){
      loading=true
      const data=await api('centre')
      if(!navigator.onLine)return
      state=data.state;seq=data.seq;target=data.next;balls=data.balls
      hydrate(data)
      render()
      firstLoad=false
    }
    // Stage replay per socket. A dropped connection discards only unconfirmed
    // deliveries, leaving the visible score and reconnect cursor in sync.
    let cursor=seq, staged=[], runs=0, wickets=0, crossed=false
    const ws=socket=new WebSocket((location.protocol==='https:'?'wss://':'ws://')+location.host+'/ws?matchId=demo&view=centre&since='+seq)
    lastUpdate=Date.now()
    ws.onmessage=({data})=>{
      if(ws!==socket || ws.readyState>=2)return
      lastUpdate=Date.now()
      const msg=JSON.parse(data)
      if(msg.type==='ball'){
        if(msg.seq<=cursor)return
        if(msg.seq!==cursor+1){ws.close();return}
        cursor=msg.seq
        const prior=staged.at(-1)||state
        if(prior.game!==msg.game || prior.innings!==msg.innings){
          staged=[];crossed=true
        }
        staged.push(msg)
        runs+=msg.runs
        if(msg.wicket)wickets++
      }else if(msg.type==='state'){
        if(cursor!==msg.seq){ws.close();return}
        const count=cursor-seq
        const changed=!live||crossed
        if(crossed){balls=[];limit=20}
        balls.push(...staged)
        seq=cursor
        state=msg.state;target=msg.next;modelStatus(msg.aiStatus)
        if(!live){
          connection(true);retries=0
          if(count)toast(recap(count,runs,wickets))
        }else if(alerts && staged.at(-1)?.wicket)wicket(staged.at(-1))
        staged=[];runs=0;wickets=0;crossed=false
        if(changed || (user && balls.at(-1)?.complete))refresh()
        render()
      }else if(msg.type==='chat'){
        appendChat(msg)
      }else if(msg.type==='commentary'){
        const ball=balls.find(b=>b.seq===msg.seq)
        if(ball){Object.assign(ball,{commentary:msg.commentary,source:msg.source});drawFeed();record()}
      }else if(msg.type==='leaderboard'){
        board=msg.leaderboard;drawBoard();drawPicks()
      }else if(msg.type==='summary'){
        summary=msg;drawSummary();record()
      }
    }
    ws.onclose=()=>{if(socket===ws)retry()}
    ws.onerror=()=>ws.close()
  }catch{retry()}finally{loading=false}
}
// Recover half-open connections when the radio changes networks.
setInterval(()=>{
  if(socket && socket.readyState<2 && Date.now()-lastUpdate>12000){
    const stalled=socket
    socket=null
    stalled.close()
    retry()
  }
},4000)
window.addEventListener('online',connect)
window.addEventListener('offline',()=>{
  clearTimeout(reconnectTimer)
  const old=socket
  socket=null
  old?.close()
  connection(false)
})
window.addEventListener('pageshow',()=>{if(!firstLoad)connect()})
document.addEventListener('visibilitychange',()=>{if(!document.hidden && !firstLoad)connect()})
function render(){
  drawScore()
  drawFeed()
  drawStats()
  drawPicks()
  drawSummary()
  record()
}
function flag(team){
  return team==='IND'?'<span aria-hidden="true" class="flag india"><span>☸</span></span>':'<span aria-hidden="true" class="flag aus"><span>✦</span><small>✦<br>✦ ✦<br>✦</small></span>'
}
function chip(value){
  return '<span class="chip c'+value+'">'+(value==='0'?'0':value)+'</span>'
}
function drawScore(){
  const s=state, a=s.first
  const secondary=a?a.runs+'/'+a.wickets+' <small>('+a.overs+')</small>':'Yet to bat'
  set('score','<span class="team">'+flag(s.team)+s.team+'</span><strong>'+s.runs+'/'+s.wickets+'</strong><small>('+s.overs+')</small><span class="vs">vs</span><span class="team second">'+flag(s.other)+s.other+'</span><span class="secondary">'+secondary+'</span>')
  const remaining=120-s.legal
  $('context').textContent=s.result||(a?'Australia need '+(a.runs+1-s.runs)+' runs from '+remaining+' balls':'India batting first')
  set('rate','CRR <b>'+s.rate.toFixed(2)+'</b>')
  set('recent',s.recent.map(chip).join('')+Array(Math.max(0,6-s.recent.filter(x=>x!=='Wd').length)).fill('<span class="chip blank"></span>').join(''))
}
function drawFeed(){
  const filtered=balls.filter(b=>filter==='all'||(filter==='big'?[4,6].includes(b.runs):b.wicket)).reverse()
  $('more').hidden=filtered.length<=limit
  set('feed',filtered.slice(0,limit).map(b=>{
    const end=b.complete && filter==='all'?'<div class="overEnd"><b>'+ (b.inningsEnd?'End of innings':'End of over '+b.over)+'</b><span>'+b.overRuns+' runs</span><b>'+b.team+' '+b.score.runs+'/'+b.score.wickets+'</b></div>':''
    return end+'<article class="delivery"><span class="ballNo">'+b.label+'</span>'+chip(b.event)+'<div><h3>'+escapeHTML(b.bowler)+' <span>to</span> '+escapeHTML(b.batter)+'</h3><p>'+escapeHTML(b.commentary)+'</p></div></article>'
  }).join('')||'<p class="empty">No '+(filter==='out'?'wickets':filter==='big'?'boundaries':'deliveries')+' yet this innings.</p>')
}
function drawStats(){
  if(!state)return
  const selector=$('innings')
  const signature=state.game+'-'+state.innings
  if(selector.dataset.key!==signature){
    selector.dataset.key=signature
    selector.innerHTML='<option>'+state.team+'</option>'+(state.first?'<option>IND</option>':'')
  }
  const s=selector.value===state.team?state:state.first
  const rows=s.batting.map((p,i)=>'<tr><td>'+escapeHTML(p.name)+(s===state && !s.done && i===s.strike?' *':'')+'<small>'+(p.out?'Out':p.balls?'Not out':'—')+'</small></td><td><b>'+p.runs+'</b></td><td>'+p.balls+'</td><td>'+p.fours+'</td><td>'+p.sixes+'</td><td>'+(p.balls?(100*p.runs/p.balls).toFixed(1):'—')+'</td></tr>').join('')
  const bowlers=Object.entries(s.bowling).map(([name,b])=>'<tr><td>'+escapeHTML(name)+'</td><td>'+Math.floor(b.balls/6)+'.'+b.balls%6+'</td><td>'+b.runs+'</td><td>'+b.wickets+'</td><td>'+(b.balls?(6*b.runs/b.balls).toFixed(2):'—')+'</td></tr>').join('')
  set('stats','<table><thead><tr><th>Batting</th><th>R</th><th>B</th><th>4s</th><th>6s</th><th>SR</th></tr></thead><tbody>'+rows+'</tbody></table><div class="overEnd"><b>Extras '+s.wide+' wd</b><b>'+s.runs+'/'+s.wickets+' ('+s.overs+')</b></div><table><thead><tr><th>Bowling</th><th>O</th><th>R</th><th>W</th><th>Econ</th></tr></thead><tbody>'+bowlers+'</tbody></table>')
}
function drawSummary(){
  $('summary').hidden=!summary
  if(summary)set('summary','<h2>Innings highlights</h2><p>'+escapeHTML(summary.score)+'</p><ul>'+summary.highlights.map(x=>'<li>'+escapeHTML(x)+'</li>').join('')+'</ul>')
}
function drawBoard(){
  set('leaders',board.length?'<table><thead><tr><th>Rank</th><th>Fan</th><th>Overs</th><th>Exact</th><th>Pts</th></tr></thead><tbody>'+board.map((p,i)=>'<tr class="'+(p.id===user?.id?'mine':'')+'"><td>'+(i+1)+'</td><td>'+escapeHTML(p.name)+'</td><td>'+p.played+'</td><td>'+p.correct+'</td><td><b>'+p.points+'</b></td></tr>').join('')+'</tbody></table>':'<p class="empty">Make the first prediction to join the leaderboard.</p>')
}
function drawPicks(){
  const saved=picks.find(p=>target && p.game===target.game && p.innings===target.innings && p.over===target.over)
  const last=picks.filter(p=>p.points!==null).at(-1)
  $('points').innerHTML=icon('cup')+(board.find(p=>p.id===user?.id)?.points||0)+' pts'
  set('prompt',target?'How many runs in <b>over '+target.over+'</b>?':'Next picks open in the new innings.')
  all('[data-bucket]').forEach(b=>{
    b.disabled=!live||!target||!!saved||pending
    b.classList.toggle('picked',saved?.bucket===b.dataset.bucket)
  })
  $('hint').textContent=saved?'Pick saved. Scored when the over ends.':last?'Over '+last.over+' · '+last.bucket+' runs · +'+last.points+' pts':'10 pts for exact · 3 pts for adjacent'
}
all('[data-bucket]').forEach(b=>b.onclick=async()=>{
  if(!user)return openAuth()
  if(!target || pending)return
  const pick={...target,bucket:b.dataset.bucket}
  pending=true;drawPicks()
  try{picks=(await api('predictions',pick)).picks;revision++;toast('Pick saved for over '+pick.over)}
  catch(e){toast(e.message);refresh()}finally{pending=false;drawPicks()}
})
function appendChat(m){
  if(messages.some(x=>x.id===m.id))return
  messages.push(m);messages=messages.slice(-60);drawMessages()
}
function drawMessages(){
  const el=$('messages')
  const atEnd=el.scrollHeight-el.clientHeight-el.scrollTop<55
  set('messages',messages.map(m=>'<div class="message"><span class="avatar a'+m.id%4+'">'+escapeHTML(m.name.slice(0,1).toUpperCase())+'</span><div><b>'+escapeHTML(m.name)+'</b> <time>'+new Date(m.timestamp).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'})+'</time><p>'+escapeHTML(m.text)+'</p></div></div>').join('')||'<div class="empty">'+icon('chat')+'<b>Start the conversation</b>Be the first to cheer on your team.</div>')
  if(atEnd)el.scrollTop=el.scrollHeight
}
$('chatForm').onsubmit=async e=>{
  e.preventDefault()
  if(!user)return openAuth()
  const input=$('chatInput')
  if(!input.value.trim())return
  const text=input.value
  input.value=''
  try{appendChat(await api('chat',{text}));$('messages').scrollTop=$('messages').scrollHeight}
  catch(err){if(!input.value)input.value=text;toast(err.message)}
}
function selectView(next){
  view=next
  $('columns').dataset.view=view
  all('[data-view]').filter(b=>b.tagName==='BUTTON').forEach(b=>{
    if(b.dataset.view===view)b.setAttribute('aria-current','page')
    else b.removeAttribute('aria-current')
  })
  $('feedPanel').hidden=view!=='live'
  $('scorePanel').hidden=view!=='scorecard'
  $('boardPanel').hidden=view!=='board'
  if(view==='chat')$('messages').scrollTop=$('messages').scrollHeight
}
window.matchMedia('(min-width: 761px)').addEventListener('change',e=>{
  if(e.matches && view==='chat')selectView('live')
})
all('button[data-view]').forEach(b=>b.onclick=()=>selectView(b.dataset.view))
$('points').onclick=()=>selectView('board')
$('innings').onchange=drawStats
$('more').onclick=()=>{limit+=20;drawFeed()}
all('[data-filter]').forEach(b=>b.onclick=()=>{
  filter=b.dataset.filter;limit=20
  all('[data-filter]').forEach(btn=>btn.setAttribute('aria-pressed',btn===b))
  drawFeed()
})
function clearUser(){
  user=null;token='';picks=[];sessionStorage.removeItem('token')
  $('account').textContent='Sign in'
  drawPicks();drawBoard()
}
function authMode(create){
  signup=create
  $('authTitle').textContent=user?user.name:signup?'Create account':'Sign in'
  $('profile').hidden=!user
  $('authForm').hidden=!!user
  $('address').textContent=user?.email||''
  $('nameBox').hidden=!signup
  $('name').required=signup
  $('password').autocomplete=signup?'new-password':'current-password'
  $('authError').textContent=''
  $('submitAuth').textContent=signup?'Create account':'Sign in'
  $('switch').textContent=signup?'Already registered? Sign in':'New here? Create an account'
}
function openAuth(){
  authMode(false)
  $('authModal').showModal()
  if(!user)$('email').focus()
}
$('account').onclick=openAuth
$('switch').onclick=()=>authMode(!signup)
$('authForm').onsubmit=async e=>{
  e.preventDefault()
  $('submitAuth').disabled=true
  const data={email:$('email').value,password:$('password').value}
  if(signup)data.name=$('name').value
  try{
    const result=await api('/api/auth/'+(signup?'signup':'login'),data)
    token=result.token;sessionStorage.setItem('token',token)
    user=result.user
    $('authModal').close();$('authForm').reset()
    await refresh()
    toast('Signed in as '+result.user.name)
  }catch(err){$('authError').textContent=err.message}
  finally{$('submitAuth').disabled=false}
}
$('logout').onclick=async()=>{
  try{await api('/api/auth/logout',{})}catch{toast('Signed out on this device.')}
  clearUser();$('authModal').close()
}
all('.close').forEach(b=>b.onclick=()=>b.closest('dialog').close())
$('askOpen').onclick=()=>{$('askModal').showModal();$('question').focus()}
all('.suggestions button').forEach(b=>b.onclick=()=>{$('question').value=b.textContent;$('askForm').requestSubmit()})
$('askForm').onsubmit=async e=>{
  e.preventDefault()
  const input=$('question'), question=input.value.trim()
  if(!question)return
  input.value=''
  const answers=$('answers'), q=document.createElement('b'), a=document.createElement('p')
  q.textContent=question;a.textContent='Checking the scorecard…'
  answers.append(q,a);answers.scrollTop=answers.scrollHeight
  try{
    const data=await api('ask',{question})
    a.textContent=data.answer
    const source=document.createElement('small')
    source.textContent='Match records · delivery #'+data.seq
    a.append(source)
  }catch(err){a.textContent=err.message}
  answers.scrollTop=answers.scrollHeight
}
const Recognition=window.SpeechRecognition||window.webkitSpeechRecognition
if(Recognition){
  $('mic').hidden=false
  $('mic').onclick=()=>{
    const rec=new Recognition()
    rec.lang='en-IN'
    rec.onresult=e=>{$('question').value=e.results[0][0].transcript;$('askForm').requestSubmit()}
    rec.onerror=()=>{$('question').placeholder='Voice unavailable. Type here…'}
    rec.onend=()=>$('mic').classList.remove('listening')
    rec.start();$('mic').classList.add('listening')
  }
}
$('notify').onclick=async()=>{
  alerts=!alerts
  if(alerts && 'Notification' in window && Notification.permission==='default'){
    try{await Notification.requestPermission()}catch{}
  }
  $('notify').setAttribute('aria-pressed',alerts)
  toast(alerts?'Wicket alerts on while this tab is open.':'Wicket alerts off.')
}
function wicket(b){
  const body=b.batter+' is out. '+b.team+' '+b.score.runs+'/'+b.score.wickets
  toast('Wicket! '+body)
  if('Notification' in window && Notification.permission==='granted' && navigator.serviceWorker){
    navigator.serviceWorker.ready.then(r=>r.showNotification('Wicket!',{body,icon:'/icon.svg'})).catch(()=>{})
  }
}
if('serviceWorker' in navigator)navigator.serviceWorker.register('/sw.js').catch(()=>{})
try{
  const old=JSON.parse(localStorage.getItem('match-v1'))
  if(old && Array.isArray(old.balls) && old.state && old.balls.at(-1)?.seq===old.seq){
    state=old.state;seq=old.seq;balls=old.balls;summary=old.summary
    render()
    // A page reopened offline should resume the saved cursor when the radio returns.
    if(!navigator.onLine)firstLoad=false
  }
}catch{}
connection(false)
connect()
