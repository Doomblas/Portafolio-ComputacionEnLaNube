#!/usr/bin/env python3
"""Integración nativa: MySQL real por TCP y TLS verificado, API Go, persistencia.
Requiere distribución binaria MySQL 8.4, openssl y binario Go compilado.
No usa Docker o AWS. Crea datos temporales y elimina solo sus propios procesos.
"""
import argparse, json, os, pathlib, socket, subprocess, tempfile, time, urllib.request, urllib.error, secrets, resource

def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1",0));return s.getsockname()[1]
def wait(fn,label):
    for _ in range(150):
        try:
            if fn(): return
        except (OSError,subprocess.SubprocessError): pass
        time.sleep(.1)
    raise RuntimeError(label)
def check(label,actual,expected):
    assert actual==expected, (label,actual,expected)
    print(f"OK {label}: {actual}",flush=True)
def main():
    p=argparse.ArgumentParser();p.add_argument("--mysql-home",required=True);p.add_argument("--app",required=True);a=p.parse_args()
    home=pathlib.Path(a.mysql_home).resolve(); app=str(pathlib.Path(a.app).resolve());dbp=port();apip=port()
    with tempfile.TemporaryDirectory(prefix="ape10-mysql-") as t:
        root=pathlib.Path(t);data=root/"data";data.mkdir();log=root/"mysql.log";api_log=root/"api.log"
        def run(args,**kw):return subprocess.run(args,check=True,**kw)
        def openssl(*args):run(["openssl",*args],cwd=root,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        openssl("req","-x509","-newkey","rsa:2048","-nodes","-keyout","ca-key.pem","-out","ca.pem","-days","2","-subj","/CN=APE10 local CA")
        openssl("req","-newkey","rsa:2048","-nodes","-keyout","server-key.pem","-out","server.csr","-subj","/CN=localhost")
        (root/"san.cnf").write_text("subjectAltName=DNS:localhost,IP:127.0.0.1\nextendedKeyUsage=serverAuth\n")
        openssl("x509","-req","-in","server.csr","-CA","ca.pem","-CAkey","ca-key.pem","-CAcreateserial","-out","server-cert.pem","-days","2","-extfile","san.cnf")
        base=[str(home/"bin/mysqld"),"--no-defaults",f"--basedir={home}",f"--datadir={data}","--innodb-use-native-aio=OFF"]
        run([*base,"--initialize-insecure"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        sqlbase=[str(home/"bin/mysql"),"--no-defaults","--protocol=TCP","--host=127.0.0.1",f"--port={dbp}","--user=root","--ssl-mode=REQUIRED","--batch","--skip-column-names"]
        def sql(q):
            return subprocess.check_output(sqlbase,input=q,text=True,stderr=subprocess.DEVNULL).strip()
        def call(path,body=None):
            data=None if body is None else json.dumps(body).encode()
            req=urllib.request.Request(f"http://127.0.0.1:{apip}"+path,data,headers={"Content-Type":"application/json"})
            try:res=urllib.request.urlopen(req,timeout=5)
            except urllib.error.HTTPError as e:res=e
            with res:return res.status,json.load(res)
        processes=[];files=[]
        def db():
            f=log.open("a");files.append(f)
            x=subprocess.Popen([*base,"--bind-address=127.0.0.1",f"--port={dbp}","--socket=","--mysqlx=OFF",f"--ssl-ca={root/'ca.pem'}",f"--ssl-cert={root/'server-cert.pem'}",f"--ssl-key={root/'server-key.pem'}","--require-secure-transport=ON","--skip-log-bin",f"--pid-file={root/'mysql.pid'}"],stdout=f,stderr=subprocess.STDOUT)
            processes.append(x);wait(lambda:sql("SELECT 1")=="1","MySQL no inició");return x
        def server(env):
            f=api_log.open("a");files.append(f)
            x=subprocess.Popen([app,"serve"],env=env,stdout=f,stderr=subprocess.STDOUT);processes.append(x)
            wait(lambda:call("/health")[0]==200,"API no inició");return x
        def stop(x):
            if x.poll() is None:x.terminate();x.wait(timeout=20)
        try:
            d=db()
            version=sql("SELECT VERSION()");print("MySQL versión:",version)
            pw=secrets.token_hex(24)
            sql("CREATE DATABASE inventario CHARACTER SET utf8mb4; CREATE USER 'ape10'@'127.0.0.1' IDENTIFIED BY '"+pw+"' REQUIRE SSL; GRANT SELECT, INSERT, CREATE ON inventario.* TO 'ape10'@'127.0.0.1';")
            env={**os.environ,"PORT":str(apip),"DB_ADDR":f"127.0.0.1:{dbp}","DB_NAME":"inventario","DB_USER":"ape10","DB_PASSWORD":pw,"DB_TLS":"verify","DB_CA_FILE":str(root/"ca.pem")}
            # Prueba negativa: el certificado RDS real no debe confiar en el servidor local.
            bad=env.copy();bad.pop("DB_CA_FILE")
            neg=subprocess.run([app,"serve"],env=bad,capture_output=True,text=True,timeout=15)
            assert neg.returncode!=0 and "certificate signed by unknown authority" in neg.stderr
            print("OK certificado no confiable: conexión rechazada")
            x=server(env)
            item={"id":"lab-ape10","nombre":"Teclado","cantidad":12}
            check("GET /health",call("/health"),(200,{"db":"mysql","status":"ok"}))
            check("POST /api/items",call("/api/items",item),(201,item))
            check("GET /api/items/lab-ape10",call("/api/items/lab-ape10"),(200,item))
            check("POST duplicado",call("/api/items",item)[0],409)
            check("POST inválido",call("/api/items",{"id":"bad id","nombre":"","cantidad":-1})[0],400)
            check("GET inexistente",call("/api/items/no-existe")[0],404)
            check("SELECT en MySQL",sql("SELECT CONCAT(id,':',nombre,':',cantidad) FROM inventario.items"),"lab-ape10:Teclado:12")
            check("TLS obligatorio servidor",sql("SELECT @@require_secure_transport"),"1")
            check("estado conexión app",subprocess.check_output([app,"health"],env=env,text=True).strip(),"HTTP 200: API y conexión MySQL correctas")
            # Estadística local: no equivale a consumo de EC2/RDS.
            for label,proc in (("API",x),("MySQL",d)):
                status=pathlib.Path(f"/proc/{proc.pid}/status").read_text().splitlines()
                print(label," ".join(line.strip() for line in status if line.startswith(("VmRSS:","Threads:"))))
            stop(d)
            check("GET /health DB detenida",call("/health")[0],503)
            stop(x);d=db();x=server(env)
            check("lectura después de reiniciar API y MySQL",call("/api/items/lab-ape10"),(200,item))
            print("RESULTADO: integración local aprobada.")
        finally:
            for x in reversed(processes):stop(x)
            for f in files:f.close()
            print("\n--- LOG API ---\n"+(api_log.read_text() if api_log.exists() else ""))
            if log.exists():print("--- LOG MYSQL (últimas 20 líneas) ---\n"+"\n".join(log.read_text().splitlines()[-20:]))
if __name__=="__main__":main()
