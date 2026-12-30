#!/usr/bin/env python3
"""Prueba HTTP desde el cliente; la URL debe corresponder a la EC2 de esta práctica."""
import argparse,json,time,urllib.request,urllib.error,uuid
def main():
    p=argparse.ArgumentParser();p.add_argument("url");a=p.parse_args();base=a.url.rstrip("/")
    if not base.startswith(("http://","https://")):raise SystemExit("URL requiere http(s)://")
    def call(path,body=None):
        req=urllib.request.Request(base+path,None if body is None else json.dumps(body).encode(),headers={"Content-Type":"application/json"})
        try:res=urllib.request.urlopen(req,timeout=10)
        except urllib.error.HTTPError as e:res=e
        with res:return res.status,json.load(res)
    def check(label,got,expected):
        assert got==expected,(label,got,expected)
        print("OK",label,got)
    print("URL:",base);print("UTC:",time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()))
    check("health",call("/health"),(200,{"status":"ok","db":"mysql"}))
    item={"id":"demo-"+uuid.uuid4().hex[:12],"nombre":"Teclado","cantidad":12}
    check("crear",call("/api/items",item),(201,item))
    check("consultar",call("/api/items/"+item["id"]),(200,item))
    check("duplicado",call("/api/items",item)[0],409)
    check("inexistente",call("/api/items/no-existe-"+uuid.uuid4().hex[:8])[0],404)
    print("URL de demostración:",base+"/api/items/"+item["id"])
    print("Registra esta URL y el ID para repetir la consulta después de reiniciar solo el contenedor.")
if __name__=="__main__":main()
