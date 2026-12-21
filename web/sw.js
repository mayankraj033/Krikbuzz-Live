const CACHE='krikbuzz-shell-v1'
const files=['/','/app.js','/style.css','/stadium.svg','/icon.svg','/manifest.webmanifest']
self.addEventListener('install',event=>event.waitUntil(caches.open(CACHE).then(c=>c.addAll(files)).then(()=>self.skipWaiting())))
self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()))
self.addEventListener('fetch',e=>{
  const url=new URL(e.request.url)
  if(url.origin!==location.origin || e.request.method!=='GET' || !files.includes(url.pathname))return
  e.respondWith(fetch(e.request).then(async r=>{
    if(r.ok)await (await caches.open(CACHE)).put(url.pathname,r.clone())
    return r
  }).catch(()=>caches.match(url.pathname)))
})
