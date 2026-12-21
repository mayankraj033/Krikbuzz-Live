// Client state tests with fixtures from the real Python scorer, without a browser.
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {readFileSync} from 'node:fs'
import vm from 'node:vm'

const {snapshot,ball,update}=JSON.parse(execFileSync('python',['-c',`
from store import Store,pack
db=Store(':memory:')
snap=db.snapshot()
snap.update(balls=db.innings(snap['state']),picks=[],user=None,summary=None,ai=False,leaderboard=[],chat=[])
ball,state=db.tick('Wd')
print(pack(dict(snapshot=snap,ball=ball,update=dict(type='state',**db.snapshot()))))
`]))
const html=readFileSync('web/index.html','utf8')
const elements=new Map()
for (const [,id] of html.matchAll(/ id="([^"]+)"/g)) {
  elements.set(id,{dataset:{},classList:{toggle(){}},innerHTML:'',textContent:'',value:'IND',hidden:false})
}
const el=id=>elements.get(id)
let sock,cache,closed=false
const context=vm.createContext({
  document:{getElementById:el, querySelectorAll:()=>[], addEventListener(){}},
  window:{addEventListener(){},matchMedia:()=>({addEventListener(){}})},
  location:{protocol:'http:',host:'localhost'},navigator:{onLine:true},
  localStorage:{getItem:()=>null,setItem:(key,value)=>{cache=JSON.parse(value)}},
  sessionStorage:{getItem:()=>null,removeItem(){}},
  setInterval(){},setTimeout(){},clearTimeout(){},AbortSignal,
  fetch:async()=>({ok:true,json:async()=>structuredClone(snapshot)}),
  WebSocket:class {constructor(url){sock=this;this.url=url} close(){closed=true}}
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
send({...ball,seq:ball.seq+2})
assert.ok(closed,'A gap should close the socket for replay')
console.log('Client bootstrap, rendering, offline snapshot, duplicate handling, escaping and sequence gap passed')
