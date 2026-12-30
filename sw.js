const CACHE="barbacoa-shell-v13-0-6";
const ROOT=new URL("./",self.location.href).href;
const INDEX=new URL("index.html",ROOT).href;
self.addEventListener("install",event=>event.waitUntil(caches.open(CACHE).then(cache=>cache.addAll([INDEX,new URL("manifest.webmanifest",ROOT).href,new URL("icon.svg",ROOT).href]))));
self.addEventListener("activate",event=>event.waitUntil((async()=>{for(const key of await caches.keys())if(key.startsWith("barbacoa-shell-")&&key!==CACHE)await caches.delete(key);await self.clients.claim();})()));
self.addEventListener("fetch",event=>{
 const req=event.request; const url=new URL(req.url);
 if(req.method!=="GET"||url.origin!==self.location.origin||!url.href.startsWith(ROOT))return;
 if(req.mode==="navigate"&&(url.pathname===new URL(ROOT).pathname||url.pathname===new URL(INDEX).pathname)){
  event.respondWith((async()=>{try{const res=await fetch(req,{cache:"no-store"});if(res.ok){const cache=await caches.open(CACHE);await cache.put(INDEX,res.clone());return res;}throw Error("No disponible");}catch(e){return (await caches.match(INDEX))||new Response("Abre Barbacoa Manager con conexión para prepararlo.",{status:503});}})());
 }else if(["manifest.webmanifest","icon.svg"].some(name=>url.href===new URL(name,ROOT).href)){
  event.respondWith((async()=>{const cached=await caches.match(req);return cached||fetch(req);})());
 }
});