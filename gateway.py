"""Local smart-home temperature gateway. Python 3 standard library."""
import csv
import io
import json
import math
import os
import sqlite3
import time
import webbrowser
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
PORT = int(os.environ.get("THERMAL_PORT", "8766"))
db = sqlite3.connect(os.environ.get("THERMAL_DB", str(ROOT / "thermal.sqlite3")))
db.executescript("""
CREATE TABLE IF NOT EXISTS rooms(id INTEGER PRIMARY KEY, data TEXT);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, room INTEGER, stamp REAL, kind TEXT, note TEXT, incident INTEGER, run INTEGER, ms REAL);
CREATE TABLE IF NOT EXISTS samples(id INTEGER PRIMARY KEY, room INTEGER, stamp REAL, value REAL);
CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY, room INTEGER, name TEXT, expected INTEGER, status TEXT);
""")
def save(r):
    db.execute("INSERT OR REPLACE INTO rooms VALUES(?,?)",(r['id'],json.dumps(r)))
def rooms():
    return [json.loads(row[0]) for row in db.execute("SELECT data FROM rooms ORDER BY id")]
if not rooms():
    with db:
        for i,name in enumerate(["Living room","Kitchen","Bedroom"],1):
            save(dict(id=i,name=name,high=30,low=28,timeout=12,mode="Automatic",stop=True,last=None,value=None,stale=False,incident=None,ac="Off",owned=False,due=0,response="Confirm",job=None,ack=False,peak=None))
def event(r,kind,note,ms=None):
    return db.execute("INSERT INTO events(room,stamp,kind,note,incident,run,ms) VALUES(?,?,?,?,?,?,?)",(r['id'],time.time(),kind,note,r['incident'],(r['job'] or {}).get('id'),ms)).lastrowid
def cool(r,owned):
    if r['ac'] in ('Cooling','Pending'): return
    r.update(ac='Pending',owned=owned,command=time.time(),due=time.time()+(0.6 if r['response']=='Confirm' else 3))
    event(r,'Command','Cooling requested')
def sample(r,v):
    start=time.perf_counter()
    if not math.isfinite(v) or not -40<=v<=85: raise ValueError("Temperature must be between −40 and 85 °C")
    if r['stale']: event(r,'Sensor','Fresh readings resumed')
    r.update(value=v,last=time.time(),stale=False)
    db.execute("INSERT INTO samples(room,stamp,value) VALUES(?,?,?)",(r['id'],r['last'],v))
    if r['incident'] is None and v>=r['high']:
        ident=event(r,'Opened',f"High temperature · {v:g} °C",(time.perf_counter()-start)*1000)
        db.execute("UPDATE events SET incident=? WHERE id=?",(ident,ident))
        r.update(incident=ident,ack=False,peak=v)
        if r['mode']=='Automatic': cool(r,True)
    elif r['incident'] is not None:
        r['peak']=max(r['peak'],v)
        if v<=r['low']:
            event(r,'Recovered',f"Recovered at {v:g} °C · peak {r['peak']:g} °C")
            if r['owned'] and r['stop']:
                r.update(ac='Off',due=0,owned=False)
                event(r,'Device','Automatic cooling stopped')
            r.update(incident=None,ack=False)
def sequence(name,r):
    h,l=r['high'],r['low']
    return {'Heat and recovery':[l,h,h,l],'Threshold fluctuations':[l,h,(h+l)/2,h,(h+l)/2,l],'Silent sensor':[l,h,'wait',l],'Cooling without recovery':[l,h,h,h],'Normal temperatures':[l,(l+h)/2,l],'Lost peak':[l,'drop',l]}[name]
def tick():
    now=time.time()
    with db:
        for r in rooms():
            before=dict(r)
            if r['due'] and now>=r['due']:
                r.update(ac='Cooling' if r['response']=='Confirm' else 'Timed out',due=0)
                event(r,'Device',r['ac'],(now-r['command'])*1000)
            if r['last'] and not r['stale'] and now-r['last']>=r['timeout']:
                r['stale']=True
                event(r,'Sensor','Sensor silent · current temperature unknown')
            j=r['job']
            if j and not j['paused'] and now>=j['next']:
                if j['index']==len(j['steps']):
                    db.execute("UPDATE runs SET status='Complete' WHERE id=?",(j['id'],))
                    r['job']=None
                else:
                    item=j['steps'][j['index']]
                    j['index']+=1
                    j['next']=now+(r['timeout']+1 if item=='wait' else 1.2)
                    if isinstance(item,(int,float)): sample(r,item)
                    else: event(r,'Simulator','Reading withheld' if item=='drop' else 'Sensor transmission paused')
                save(r)
            elif r!=before: save(r)
def mutate(body):
    r=next((x for x in rooms() if x['id']==body.get('room')),None)
    if not r: raise ValueError("Select a room")
    action=body['action']
    if action=='settings':
        high,low,timeout=map(float,(body['high'],body['low'],body['timeout']))
        name=body['name'].strip()
        if not (-40<=low<high<=85 and 2<=timeout<=3600 and 0<len(name)<=60 and body['mode'] in ['Automatic','Ask first','Notify only']): raise ValueError('Check thresholds, room name, mode and timeout')
        if r['job']: raise ValueError('Finish the running scenario before changing settings')
        r.update(high=high,low=low,name=name,timeout=timeout,mode=body['mode'],stop=bool(body['stop']))
        event(r,'Settings','Room preferences updated')
    elif action=='scenario':
        if r['job']: raise ValueError('Scenario already running')
        name=body['scenario']; steps=sequence(name,r)
        expected=int(name!='Normal temperatures')
        rid=db.execute("INSERT INTO runs(room,name,expected,status) VALUES(?,?,?,?)",(r['id'],name,expected,'Running')).lastrowid
        r['job']=dict(id=rid,name=name,steps=steps,index=0,next=time.time(),paused=False)
    elif action=='pause' and r['job']: r['job']['paused']=not r['job']['paused']
    elif action=='sample' and not r['job']: sample(r,float(body['value']))
    elif action=='drop': event(r,'Simulator','Reading withheld before delivery')
    elif action=='response' and body['value'] in ['Confirm','No response'] and not r['due']: r['response']=body['value']
    elif action=='ack' and r['incident'] and not r['ack']:
        r['ack']=True
        event(r,'Acknowledged','Resident acknowledged alert')
    elif action=='cool': cool(r,False)
    elif action=='off':
        r.update(ac='Off',owned=False,due=0)
        event(r,'Device','Cooling stopped manually')
    else: raise ValueError('Action unavailable in current state')
    save(r)
def rows(sql,args=()):
    cur=db.execute(sql,args)
    return [dict(zip([c[0] for c in cur.description],row)) for row in cur]
def runs():
    return rows("""SELECT u.*,count(CASE WHEN e.kind='Opened' THEN 1 END) observed,
    avg(CASE WHEN e.kind='Opened' THEN ms END) mean_gateway_decision_ms,
    avg(CASE WHEN e.kind='Device' AND e.note='Cooling' THEN ms END) mean_simulated_confirmation_ms
    FROM runs u LEFT JOIN events e ON e.run=u.id GROUP BY u.id ORDER BY u.id DESC""")
def state():
    data=rooms()
    for r in data:
        r['samples']=rows("SELECT stamp,value FROM (SELECT * FROM samples WHERE room=? ORDER BY id DESC LIMIT 80) ORDER BY id",(r['id'],))
    return dict(rooms=data,events=rows("SELECT * FROM events ORDER BY id DESC LIMIT 1000"),runs=runs(),now=time.time())
class Handler(BaseHTTPRequestHandler):
    def reply(self,data,mime='application/json',code=200):
        if not isinstance(data,bytes): data=json.dumps(data).encode()
        self.send_response(code);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(data)
    def do_GET(self):
        path=urlsplit(self.path).path
        if path=='/api': return self.reply(state())
        if path=='/results.csv':
            output=io.StringIO(); records=runs()
            writer=csv.DictWriter(output,fieldnames=['id','room','name','expected','status','observed','mean_gateway_decision_ms','mean_simulated_confirmation_ms'])
            writer.writeheader();writer.writerows(records)
            return self.reply(output.getvalue().encode(),'text/csv')
        if path in ['/','/sim']: return self.reply((ROOT/'index.html').read_bytes(),'text/html; charset=utf-8')
        self.reply({},code=404)
    def do_POST(self):
        if self.path!='/api' or self.headers.get('Content-Type')!='application/json' or self.headers.get('Origin') not in (None,f'http://localhost:{PORT}',f'http://127.0.0.1:{PORT}'):
            return self.reply({},code=403)
        try:
            with db: mutate(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
            self.reply({'ok':True})
        except (ValueError,TypeError,KeyError) as err: self.reply({'error':str(err)},code=400)
    def log_message(self,*args): pass
class Gateway(HTTPServer):
    def service_actions(self): tick()
if __name__=='__main__':
    with Gateway(('127.0.0.1',PORT),Handler) as server:
        url=f'http://localhost:{PORT}'
        print('Thermal Gateway running at',url,flush=True)
        if not os.environ.get('THERMAL_HEADLESS'): webbrowser.open(url)
        server.serve_forever(poll_interval=.15)
