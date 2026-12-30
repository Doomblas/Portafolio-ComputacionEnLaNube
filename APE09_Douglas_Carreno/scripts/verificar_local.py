#!/usr/bin/env python3
"""Pruebas de integración sin Docker (procesos nativos, Redis real)."""
import argparse, json, os, pathlib, socket, subprocess, tempfile, time, urllib.error, urllib.request

def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]

def wait_for(check, label):
    for _ in range(100):
        try:
            if check(): return
        except (OSError, subprocess.CalledProcessError): pass
        time.sleep(.1)
    raise RuntimeError(label)

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--app",required=True);ap.add_argument("--redis-server",default="redis-server");ap.add_argument("--redis-cli",default="redis-cli");args=ap.parse_args()
    port,dbport=free_port(),free_port()
    while port==dbport: dbport=free_port()
    env={**os.environ,"PORT":str(port),"REDIS_ADDR":f"127.0.0.1:{dbport}"}
    def cli(*cmd):
        return subprocess.check_output([args.redis_cli,"-h","127.0.0.1","-p",str(dbport),*cmd],text=True).strip()
    def call(path,payload=None):
        body=None if payload is None else json.dumps(payload).encode()
        req=urllib.request.Request(f"http://127.0.0.1:{port}"+path,body,headers={"Content-Type":"application/json"})
        try: res=urllib.request.urlopen(req,timeout=5)
        except urllib.error.HTTPError as e: res=e
        with res: return res.status,json.load(res)
    def check(label, got, expected):
        assert got==expected, f"{label}: {got!r} != {expected!r}"
        print(f"OK {label}: {got}",flush=True)
    with tempfile.TemporaryDirectory() as td:
        p=pathlib.Path(td)
        log=p/"redis.log"; app_log=p/"app.log"
        files=[]; processes=[]
        def db():
            f=log.open("a");files.append(f)
            proc=subprocess.Popen([args.redis_server,"--bind","127.0.0.1","--port",str(dbport),"--dir",td,"--appendonly","yes","--appendfsync","everysec","--save",""],stdout=f,stderr=subprocess.STDOUT);processes.append(proc)
            wait_for(lambda: cli("PING")=="PONG","Redis no inició");return proc
        def app():
            f=app_log.open("a");files.append(f)
            proc=subprocess.Popen([args.app,"serve"],env=env,stdout=f,stderr=subprocess.STDOUT);processes.append(proc)
            wait_for(lambda:call("/health")[0]==200,"API no inició");return proc
        def stop(proc):
            proc.terminate(); proc.wait(timeout=10)
        try:
            print(subprocess.check_output([args.redis_server,"--version"],text=True).strip())
            d=db(); a=app()
            p1={"id":"lab-001","nombre":"Teclado","cantidad":12}
            check("GET /health",call("/health"),(200,{"status":"ok","db":"redis"}))
            check("POST /api/items",call("/api/items",p1),(201,p1))
            check("GET /api/items/lab-001",call("/api/items/lab-001"),(200,p1))
            check("POST duplicado",call("/api/items",p1)[0],409)
            check("POST inválido",call("/api/items",{"id":"bad id","nombre":"","cantidad":-1})[0],400)
            check("GET inexistente",call("/api/items/no-existe")[0],404)
            check("redis-cli GET",json.loads(cli("GET","ape09:item:lab-001")),p1)
            check("comando app health",subprocess.check_output([args.app,"health"],env=env,text=True).strip(),"HTTP 200: API y conexión Redis correctas")
            stop(d)
            check("GET /health con DB detenida",call("/health")[0],503)
            stop(a)
            d=db();a=app()
            check("GET persistente después de reiniciar ambos procesos",call("/api/items/lab-001"),(200,p1))
            check("AOF habilitado",cli("CONFIG","GET","appendonly").splitlines()[-1],"yes")
            print("Archivos persistentes:",", ".join(x.name for x in sorted((p/"appendonlydir").iterdir())))
        finally:
            for proc in reversed(processes):
                if proc.poll() is None:stop(proc)
            for f in files:f.close()
            for label,path in (("LOG APP",app_log),("LOG REDIS",log)):
                print("\n--- "+label+" ---")
                if path.exists(): print(path.read_text(),end="")
if __name__=="__main__":main()
