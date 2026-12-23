// Client state tests with fixtures from the real Python scorer, without a browser.
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {readFileSync} from 'node:fs'
import vm from 'node:vm'

const {snapshot,ball,update,missed,after,rollover,nextState}=JSON.parse(execFileSync('python',['-c',`
from store import Store,pack
db=Store(':memory:')
snap=db.snapshot()
snap.update(balls=db.innings(snap['state']),picks=[],user=None,summary=None,ai=False,leaderboard=[],chat=[])
ball,state=db.tick('Wd')
update=dict(type='state',**db.snapshot())
missed=[db.tick(event)[0] for event in ['Wd',4,'W']]
after=dict(type='state',**db.snapshot())
rollover=[]
while db.snapshot()['state']['innings']==1:
    rollover.append(db.tick(0)[0])
print(pack(dict(snapshot=snap,ball=ball,update=update,missed=missed,after=after,
                rollover=rollover,nextState=dict(type='state',**db.snapshot()))))
`]))
const html=readFileSync('web/index.html','utf8')
const elements=new Map()
for (const [,id] of html.matchAll(/ id="([^"]+)"/g)) {
  elements.set(id,{dataset:{},classList:{toggle(){}},innerHTML:'',textContent:'',value:'IND',hidden:false})
}
const el=id=>elements.get(id)
let sock,cache,closed=false
const listeners={}
const context=vm.createContext({
  document:{getElementById:el, querySelectorAll:()=>[], addEventListener(){}},
  window:{addEventListener(name,cb){listeners[name]=cb},matchMedia:()=>({addEventListener(){}})},
  location:{protocol:'http:',host:'localhost'},navigator:{onLine:true},
  localStorage:{getItem:()=>null,setItem:(key,value)=>{cache=JSON.parse(value)}},
  sessionStorage:{getItem:()=>null,removeItem(){}},
  setInterval(){},setTimeout(){},clearTimeout(){},AbortSignal,
  fetch:async()=>({ok:true,json:async()=>structuredClone(snapshot)}),
  WebSocket:class {constructor(url){sock=this;this.url=url;this.readyState=1} close(){closed=true;this.readyState=3}}
})
vm.runInContext(readFileSync('web/app.js','utf8'),context)
await new Promise(resolve=>setImmediate(resolve))
assert.ok(sock.url.endsWith('since='+snapshot.seq))
const send=message=>sock.onmessage({data:JSON.stringify(message)})
send({type:'state',...snapshot})
assert.equal(el('status').textContent,'LIVE')
send(ball)
send(ball)
send(update)
assert.equal(cache.seq,ball.seq)
assert.equal(cache.balls.length,snapshot.balls.length+1)
assert.match(el('score').innerHTML,new RegExp(update.state.runs+'/'+update.state.wickets))
assert.match(el('recent').innerHTML,/Wd/)
assert.match(el('stats').innerHTML,/Batting/)
send({type:'chat',id:5,name:'<b>fake</b>',text:'<script>x</script>',timestamp:Date.now()})
assert.ok(el('messages').innerHTML.includes('&lt;script&gt;'))
await new Promise(resolve=>setImmediate(resolve))
function offline(){
  context.navigator.onLine=false
  listeners.offline()
  assert.equal(el('status').textContent,'OFFLINE')
  assert.match(el('notice').textContent,/Last delivery at/)
}
async function resume(saved){
  context.navigator.onLine=true
  await listeners.online()
  assert.ok(sock.url.endsWith('since='+saved),'Resume at the last confirmed scorecard')
}

// Disconnect between a ball and its matching state. No partial cache or stale updates.
const confirmed=cache.seq
send(missed[0])
send({type:'commentary',seq:ball.seq,commentary:'Saved line',source:'model'})
assert.equal(cache.seq,confirmed)
assert.equal(cache.balls.at(-1).seq,confirmed)
const stale=sock
offline()
await resume(confirmed)
stale.onmessage({data:JSON.stringify(after)})
assert.equal(cache.seq,confirmed)
send(missed[0])
send(missed[1])
offline()
await resume(confirmed)
send(missed[0])
send(missed[0])
send(missed[1])
send(missed[2])
assert.equal(cache.seq,confirmed)
snapshot.balls[0].commentary='Commentary restored from server'
snapshot.balls[0].source='model'
send(after)
await new Promise(resolve=>setImmediate(resolve))
assert.equal(cache.balls[0].commentary,'Commentary restored from server')
assert.equal(cache.seq,after.seq)
assert.equal(cache.balls.length,snapshot.balls.length+4)
assert.equal(el('toast').textContent,'Caught up · 3 deliveries · 5 runs · 1 wicket')
assert.equal(el('status').textContent,'LIVE')

// Crossing an innings during a gap keeps only the new innings in the feed.
offline()
await resume(after.seq)
for(const msg of rollover)send(msg)
send(nextState)
assert.equal(cache.seq,nextState.seq)
assert.equal(cache.balls.length,1)
assert.equal(cache.balls[0].innings,2)
assert.ok(el('toast').textContent.includes(rollover.length+' deliveries'))
closed=false
send({...ball,seq:nextState.seq+2})
assert.ok(closed,'A gap should close the socket for replay')
console.log('Score, escaping, offline cache, interrupted replay, recap and innings transition passed')
