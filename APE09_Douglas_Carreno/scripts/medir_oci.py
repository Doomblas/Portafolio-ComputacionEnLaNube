#!/usr/bin/env python3
"""Medición alternativa OCI en Linux/amd64; no invoca Docker Engine.
Requiere Python 3.10+, Go 1.24.11 y acceso a Docker Hub.
Genera layouts OCI en un directorio temporal o suministrado por --output.
"""
import argparse, gzip, hashlib, io, json, os, pathlib, shutil, subprocess, tarfile, urllib.parse, urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
MANIFEST = "sha256:1a97fbadb2eb46ba8e4bce6b08f45bc24ef0180d1f3b3192886a080c8268ba71"
REPO = "library/golang"
BASE = "https://registry-1.docker.io/v2/" + REPO
OCI = "application/vnd.oci.image."
CREATED = "2026-12-30T00:00:00Z"

def canonical(v):
    return json.dumps(v, ensure_ascii=False, separators=(",", ":")).encode()

def sha(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()

def descriptor(data, media):
    return {"mediaType": media, "digest": sha(data), "size": len(data)}

def wget(url, headers=None):
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=120)

def get_base(cache):
    cache.mkdir(parents=True, exist_ok=True)
    params = urllib.parse.urlencode({"service": "registry.docker.io", "scope": "repository:"+REPO+":pull"})
    with wget("https://auth.docker.io/token?" + params) as r:
        h = {"Authorization": "Bearer " + json.load(r)["token"], "Accept": OCI+"manifest.v1+json"}
    mf = cache / "manifest.json"
    if not mf.exists():
        with wget(BASE+"/manifests/"+MANIFEST, h) as r: mf.write_bytes(r.read())
    raw = mf.read_bytes()
    assert sha(raw) == MANIFEST, "Digest del manifiesto no coincide"
    m = json.loads(raw)
    for d in [m["config"], *m["layers"]]:
        p = cache / d["digest"].split(":")[1]
        if not p.exists():
            with wget(BASE+"/blobs/"+d["digest"], h) as r, p.open("wb") as f:
                shutil.copyfileobj(r, f)
        assert p.stat().st_size == d["size"] and sha(p.read_bytes()) == d["digest"], "Blob alterado"
    return m, json.loads((cache/m["config"]["digest"].split(":")[1]).read_bytes())

def tar_layer(files, dirs=()):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w", format=tarfile.PAX_FORMAT) as tf:
        for directory in dirs:
            ti = tarfile.TarInfo(directory); ti.type=tarfile.DIRTYPE; ti.mode=0o755
            tf.addfile(ti)
        for name,path,mode in files:
            data=path.read_bytes()
            ti=tarfile.TarInfo(name);ti.size=len(data);ti.mode=mode
            tf.addfile(ti,io.BytesIO(data))
    raw=stream.getvalue()
    return raw,gzip.compress(raw,mtime=0)

def build_layout(directory, name, base_layers, base_config, cache, additions, runtime):
    blobs=directory/"blobs"/"sha256";blobs.mkdir(parents=True,exist_ok=True)
    def store(data, media):
        desc=descriptor(data,media)
        (blobs/desc["digest"].split(":")[1]).write_bytes(data)
        return desc
    layers=list(base_layers)
    diffids=list(base_config.get("rootfs",{}).get("diff_ids",[]))
    history=list(base_config.get("history",[]))
    for desc in layers:
        p=cache/desc["digest"].split(":")[1]
        dest=blobs/p.name
        if not dest.exists(): shutil.copyfile(p,dest)
    for raw,zipped,instruction in additions:
        layers.append(store(zipped, OCI+"layer.v1.tar+gzip"))
        diffids.append(sha(raw))
        history.append({"created":CREATED,"created_by":instruction})
    config={"created":CREATED,"architecture":"amd64","os":"linux","rootfs":{"type":"layers","diff_ids":diffids},"history":history,
            "config":{"Env":["PORT=8080","REDIS_ADDR=db:6379"],"ExposedPorts":{"8080/tcp":{}},"Entrypoint":["/app"],"Cmd":["serve"]}}
    if runtime: config["config"]["User"]="65532:65532"
    else:
        config["config"]["WorkingDir"]="/src"
        config["config"]["Env"]=base_config.get("config",{}).get("Env",[])+config["config"]["Env"]
    config_desc=store(canonical(config),OCI+"config.v1+json")
    manifest=store(canonical({"schemaVersion":2,"mediaType":OCI+"manifest.v1+json","config":config_desc,"layers":layers}),OCI+"manifest.v1+json")
    index={"schemaVersion":2,"manifests":[dict(manifest,annotations={"org.opencontainers.image.ref.name":name},platform={"architecture":"amd64","os":"linux"})]}
    (directory/"index.json").write_bytes(canonical(index));(directory/"oci-layout").write_text('{"imageLayoutVersion":"1.0.0"}\n')
    uncompressed=0
    for d,diff in zip(layers,diffids,strict=True):
        p=blobs/d["digest"].split(":")[1]; z=p.read_bytes()
        assert sha(z)==d["digest"] and len(z)==d["size"]
        raw=gzip.decompress(z); assert sha(raw)==diff
        uncompressed+=len(raw)
    return {"manifest":manifest["digest"],"layers":len(layers),"compressed_layer_bytes":sum(d["size"] for d in layers),"uncompressed_tar_bytes":uncompressed}

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--output",type=pathlib.Path,required=True);ap.add_argument("--cache",type=pathlib.Path);ap.add_argument("--go",default="go")
    args=ap.parse_args()
    out=args.output.resolve();out.mkdir(parents=True,exist_ok=True)
    cache=args.cache or out/"base"
    env=dict(os.environ,CGO_ENABLED="0",GOOS="linux",GOARCH="amd64")
    version=subprocess.check_output([args.go,"version"],text=True).strip()
    assert "go1.24.11 " in version, "Se requiere Go 1.24.11"
    binary=out/"app"
    subprocess.run([args.go,"build","-buildvcs=false","-trimpath","-ldflags=-s -w","-o",str(binary),"."],cwd=ROOT,env=env,check=True)
    m,c=get_base(cache)
    src=tar_layer([("src/go.mod",ROOT/"go.mod",0o644),("src/main.go",ROOT/"main.go",0o644)],["src"])
    app=tar_layer([("app",binary,0o755)])
    before=build_layout(out/"single","ape09-inventario:single",m["layers"],c,cache,[(*src,"COPY go.mod main.go /src/"),(*app,"RUN go build -buildvcs=false -trimpath -ldflags=-s -w")],False)
    after=build_layout(out/"multi","ape09-inventario:multi",[],{},cache,[(*app,"COPY --from=builder /app /app")],True)
    result={"method":"OCI layouts assembled from verified official base layers and locally compiled static binary; not docker build/image inspect",
            "platform":"linux/amd64","go":version,"base_manifest":MANIFEST,"binary_bytes":binary.stat().st_size,"binary_sha256":sha(binary.read_bytes()),"single":before,"multi":after}
    for key in ("compressed_layer_bytes","uncompressed_tar_bytes"):
        result["reduction_"+key+"_pct"]=round(100*(1-after[key]/before[key]),2)
    result["source_sha256"]=sha((ROOT/"main.go").read_bytes())
    (out/"medicion-oci.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,indent=2))

if __name__=="__main__":main()
