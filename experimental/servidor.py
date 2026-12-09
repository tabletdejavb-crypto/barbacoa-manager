#!/usr/bin/env python3
"""Temporal: un navegador registra localmente; la tablet conserva una copia y muestra ingresos.
Sin dependencias externas. No publicar bases de datos ni respaldos en GitHub."""
import argparse, datetime, ipaddress, json, math, pathlib, re, sqlite3, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

p=argparse.ArgumentParser()
p.add_argument("--tablet",required=True)
p.add_argument("--writer",required=True)
p.add_argument("--viewer",required=True)
p.add_argument("--db",default="compartida-prueba.db")
a=p.parse_args()
for addr in (a.tablet,a.writer,a.viewer):
    if ipaddress.ip_address(addr) not in ipaddress.ip_network("100.64.0.0/10"):
        p.error("Usa las direcciones Tailscale 100.x de tus dispositivos.")
dbpath=pathlib.Path(a.db).resolve()
html=pathlib.Path(__file__).resolve().with_name("experimental.html").read_bytes()
MAX=15_000_000
allowed={a.writer,a.viewer,a.tablet,"127.0.0.1"}
hosts={a.tablet+":8080","127.0.0.1:8080","localhost:8080"}
with sqlite3.connect(dbpath) as db:
    db.execute("CREATE TABLE IF NOT EXISTS snapshot (id INTEGER PRIMARY KEY CHECK(id=1), client TEXT, seq INTEGER, saved REAL, data TEXT)")
    db.execute("PRAGMA journal_mode=WAL")
viewer_html=b"""<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Barbacoa - visor</title>
<style>body{background:#17191e;color:#eee;font:16px system-ui;padding:20px;max-width:600px;margin:auto}section{background:#222630;border-radius:14px;padding:16px;margin:12px 0}h1{color:#d6a56d}strong{font-size:28px;display:block}small{color:#bac1ce}#status{padding:12px;border:1px solid #667;border-radius:8px}</style>
<h1>Barbacoa Manager</h1><p>Visor temporal - solo consulta</p><p id="status">Conectando...</p><section><small>Fecha de la tablet</small><p id="date">-</p><small>Ventas propias</small><strong id="own">-</strong></section><section><small>Total cobrado</small><strong id="total">-</strong><small>Operaciones</small><strong id="count">-</strong></section><section><small>Efectivo esperado (si caja abierta)</small><strong id="cash">-</strong><small id="box"></small></section><section><small>Ultima copia recibida</small><p id="updated">-</p></section>
<script>
const el=id=>document.getElementById(id),money=v=>v==null?"-":v.toLocaleString("es-MX",{style:"currency",currency:"MXN"});
async function refresh(){try{const c=new AbortController(),t=setTimeout(()=>c.abort(),4000);let r;try{r=await fetch("/api/summary",{cache:"no-store",signal:c.signal})}finally{clearTimeout(t)}if(!r.ok)throw Error();const d=await r.json();if(!d.ready){el("status").textContent="Sin copia de caja recibida";return;}el("date").textContent=d.date;el("own").textContent=money(d.own);el("total").textContent=money(d.total);el("count").textContent=d.count;el("cash").textContent=money(d.cash);el("box").textContent=d.box;el("updated").textContent=new Date(d.saved*1000).toLocaleString("es-MX");el("status").textContent=d.age>25?"Copia atrasada: revisa el telefono de caja":"Copia reciente (consulta automatica)";}catch(e){el("status").textContent="Sin conexion: los importes mostrados pueden estar atrasados";}}
refresh();setInterval(refresh,3000);
</script></html>"""
def number(v):
    return v if type(v) in (int,float) and math.isfinite(v) else 0
def summary(data,saved):
    # Mexico City time, independent of browser settings.
    today=(datetime.datetime.now(datetime.timezone.utc)-datetime.timedelta(hours=6)).date().isoformat()
    sales=[s for s in data.get("sales",[]) if isinstance(s,dict) and s.get("date")==today]
    total=sum(number(s.get("total")) for s in sales)
    own=sum(number(s.get("businessTotal",s.get("total"))) for s in sales)
    day=data.get("cashDays",{}).get(today,{})
    moves=day.get("movements",[])
    out=sum(number(m.get("amount")) for m in moves if isinstance(m,dict) and m.get("source")=="cash" and m.get("type") in ("expense","sister","thirdParty","owner"))
    return dict(ready=True,date=today,total=round(total,2),own=round(own,2),count=len(sales),cash=round(number(day.get("opening"))+total-out,2) if day.get("opened") else None,box="Caja cerrada" if day.get("closed") else "Caja abierta" if day.get("opened") else "Caja sin abrir",saved=saved,age=round(max(0,time.time()-saved)))
class Handler(BaseHTTPRequestHandler):
    def reply(self,status,body,kind="application/json; charset=utf-8"):
        if isinstance(body,dict): body=json.dumps(body,allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type",kind)
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Referrer-Policy","no-referrer")
        self.end_headers()
        try: self.wfile.write(body)
        except (BrokenPipeError,ConnectionResetError): pass
    def authorized(self,writer=False):
        peer=self.client_address[0]
        if self.headers.get("Host") not in hosts or peer not in allowed or (writer and peer!=a.writer):
            self.reply(403,{"error":"Dispositivo no autorizado"});return False
        return True
    def do_GET(self):
        if not self.authorized():return
        path=urlsplit(self.path).path
        if path=="/":
            if self.client_address[0]==a.writer:
                self.reply(200,html,"text/html; charset=utf-8")
            else:self.reply(200,viewer_html,"text/html; charset=utf-8")
        elif path=="/visor":
            self.reply(200,viewer_html,"text/html; charset=utf-8")
        elif path=="/api/summary":
            with sqlite3.connect(dbpath,timeout=5) as db:
                row=db.execute("SELECT saved,data FROM snapshot WHERE id=1").fetchone()
            self.reply(200,summary(json.loads(row[1]),row[0]) if row else {"ready":False})
        else:self.reply(404,{"error":"No encontrado"})
    def do_POST(self):
        if not self.authorized(writer=True):return
        if self.path!="/api/snapshot" or self.headers.get("Origin")!="http://"+self.headers["Host"] or self.headers.get("Content-Type")!="application/json":
            self.reply(403,{"error":"Solicitud no autorizada"});return
        client=self.headers.get("X-BM-Client","")
        if not re.fullmatch("[0-9a-f]{32}",client):
            self.reply(400,{"error":"Cliente invalido"});return
        try:
            length=int(self.headers.get("Content-Length","0"))
            if not 0<length<=MAX: raise ValueError()
            self.connection.settimeout(8)
            payload=json.loads(self.rfile.read(length))
            seq=payload["seq"];data=payload["data"]
            if type(seq) is not int or not 0<seq<2**53 or not isinstance(data,dict) or not isinstance(data.get("sales"),list) or not isinstance(data.get("cashDays"),dict) or not isinstance(data.get("prices"),dict) or not isinstance(data.get("inventory"),dict):raise ValueError()
            if any(not isinstance(day,dict) or not isinstance(day.get("movements",[]),list) for day in data["cashDays"].values()):raise ValueError()
            serialized=json.dumps(data,allow_nan=False,separators=(",",":"))
        except (ValueError,KeyError,TypeError,TimeoutError):
            self.reply(400,{"error":"Copia invalida"});return
        with sqlite3.connect(dbpath,timeout=5) as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT client,seq FROM snapshot WHERE id=1").fetchone()
            if row and (row[0]!=client or seq<=row[1]):
                self.reply(409,{"error":"Otra sesion o copia anterior"});return
            db.execute("INSERT OR REPLACE INTO snapshot VALUES(1,?,?,?,?)",(client,seq,time.time(),serialized))
        self.reply(200,{"ok":True,"seq":seq})
print("Barbacoa experimental: http://"+a.tablet+":8080",flush=True)
print("Caja:",a.writer,"Visor:",a.viewer,"Base:",dbpath.name,flush=True)
print("CTRL+C para detener. Sin datos reales hasta verificar.",flush=True)
ThreadingHTTPServer(("0.0.0.0",8080),Handler).serve_forever()
