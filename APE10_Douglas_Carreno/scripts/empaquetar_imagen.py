#!/usr/bin/env python3
"""Ensamblar archivo de imagen compatible con docker load desde el mismo binario Go.
No equivale a docker build; el workflow de GHCR es la construcción Docker normal.
"""
import argparse,hashlib,io,json,pathlib,tarfile
p=argparse.ArgumentParser();p.add_argument("--binary",required=True);p.add_argument("--output",required=True);p.add_argument("--evidence",default="evidencias/imagen.json");a=p.parse_args()
binary=pathlib.Path(a.binary).read_bytes();output=pathlib.Path(a.output);output.parent.mkdir(parents=True,exist_ok=True)
def sha(b):return hashlib.sha256(b).hexdigest()
def encode(obj):return json.dumps(obj,separators=(",",":")).encode()
def add(tar,name,data,mode=0o644):
 info=tarfile.TarInfo(name);info.mode=mode;info.size=len(data);tar.addfile(info,io.BytesIO(data))
layer=io.BytesIO()
with tarfile.open(fileobj=layer,mode="w",format=tarfile.USTAR_FORMAT) as t:add(t,"app",binary,0o755)
layer=layer.getvalue();layer_id=sha(layer)
config={"architecture":"amd64","os":"linux","config":{"User":"65532:65532","Env":["PORT=8080","DB_NAME=inventario","DB_TLS=verify"],"ExposedPorts":{"8080/tcp":{}},"Entrypoint":["/app"],"Cmd":["serve"],"Healthcheck":{"Test":["CMD","/app","health"],"Interval":15000000000,"Timeout":5000000000,"Retries":3}},"rootfs":{"type":"layers","diff_ids":["sha256:"+layer_id]},"history":[{"created_by":"COPY /app /app (static Go binary)"}]}
conf=encode(config);cid=sha(conf);cf=cid+".json";lf=layer_id+"/layer.tar"
manifest=encode([{"Config":cf,"RepoTags":["ape10-inventario:local"],"Layers":[lf]}])
with tarfile.open(output,"w:gz",format=tarfile.USTAR_FORMAT) as t:
 add(t,cf,conf);add(t,lf,layer);add(t,"manifest.json",manifest)
with tarfile.open(output,"r:gz") as t:
 m=json.load(t.extractfile("manifest.json"))[0]
 c=t.extractfile(m["Config"]).read();l=t.extractfile(m["Layers"][0]).read()
 assert sha(c)==cid and sha(l)==layer_id
 with tarfile.open(fileobj=io.BytesIO(l)) as q:assert q.extractfile("app").read()==binary
result={"method":"Archivo de imagen ensamblado desde binario Go estático, verificado por SHA-256; Docker Engine load/build no ejecutado","platform":"linux/amd64","tag":"ape10-inventario:local","binary_bytes":len(binary),"binary_sha256":sha(binary),"layer_tar_bytes":len(layer),"image_config_digest":"sha256:"+cid,"layer_diff_id":"sha256:"+layer_id,"archive_bytes":output.stat().st_size,"archive_sha256":sha(output.read_bytes())}
pathlib.Path(a.evidence).write_text(json.dumps(result,indent=2)+"\n");print(json.dumps(result,indent=2))
