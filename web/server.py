#!/usr/bin/env python3
"""認証・許可リスト方式のネットワーク診断Web API。"""
from __future__ import annotations
import hmac, json, os, re, shlex, subprocess, sys, tempfile, threading, time, uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

HOST_RE=re.compile(r"^[A-Za-z0-9_.:%\-\[\]]{1,253}$")
NAME_RE=re.compile(r"^[A-Za-z0-9_.:/@\-]{1,300}$")
NFS_PATH_RE=re.compile(r"^/[A-Za-z0-9_.@/\-]{0,299}$")
TOOLS=["ping","tracepath","dns","tcp","http","tls","db","grpc","ldap","kafka","redis","websocket","snmp","nfs","tcpdump","whois","ipcalc","kubectl","oc"]
MAX_BODY=65536; MAX_OUTPUT=65536; MAX_TIMEOUT=30
SEMAPHORE=threading.BoundedSemaphore(int(os.getenv("NETTOOL_WEB_CONCURRENCY","4")))
COUNTERS={"requests":0,"success":0,"failed":0,"rejected":0}; LOCK=threading.Lock()

def text(v,name="値",pattern=NAME_RE):
    v=str(v or "").strip()
    if not pattern.fullmatch(v) or v.startswith("-"): raise ValueError(f"{name}の形式が不正です。")
    return v
def integer(v,name,low,high):
    n=int(v)
    if not low<=n<=high: raise ValueError(f"{name}は{low}～{high}で指定してください。")
    return n
def boolean(v): return v is True or str(v).lower() in ("1","true","yes","on")
def url(v,schemes):
    p=urlparse(str(v));
    if p.scheme not in schemes or not p.hostname: raise ValueError(f"URLは{'/'.join(schemes)}形式で指定してください。")
    return str(v)
def env_with(secret_name,secret):
    e=os.environ.copy()
    if secret: e[secret_name]=str(secret)
    return e

def build(payload):
    tool=payload.get("tool"); timeout=min(float(payload.get("timeout",10)),MAX_TIMEOUT); stdin=None; env=os.environ.copy(); cleanup=None
    if tool not in TOOLS: raise ValueError("未許可のツールです。")
    if tool=="ping": cmd=["ping","-c",str(integer(payload.get("count",4),"count",1,10)),text(payload.get("target"),"target",HOST_RE)]
    elif tool=="tracepath": cmd=["tracepath","-m",str(integer(payload.get("hops",16),"hops",1,64)),text(payload.get("target"),"target",HOST_RE)]
    elif tool=="dns":
        rtype=str(payload.get("record_type","A")).upper();
        if rtype not in ("A","AAAA","CNAME","MX","NS","PTR","SOA","TXT","SRV"): raise ValueError("record_typeが不正です。")
        cmd=["dig","+time=5","+tries=1"]
        if payload.get("server"): cmd.append("@"+text(payload["server"],"server",HOST_RE))
        cmd += [text(payload.get("name"),"name",HOST_RE),rtype]
    elif tool=="tcp": cmd=["netcheck",text(payload.get("host"),"host",HOST_RE),"--ports",text(payload.get("ports","80,443"),"ports",re.compile(r"^[0-9,]{1,100}$")),"--timeout",str(timeout),"--json"]
    elif tool=="http": cmd=["httpcheck",url(payload.get("url"),("http","https")),"--method",str(payload.get("method","GET")).upper(),"--timeout",str(timeout),"--json"] + (["--no-verify"] if boolean(payload.get("no_verify")) else [])
    elif tool=="tls": cmd=["tlscheck",text(payload.get("host"),"host",HOST_RE),"--port",str(integer(payload.get("port",443),"port",1,65535)),"--timeout",str(timeout),"--json"]
    elif tool=="db":
        kind=str(payload.get("db_type")); cmd=["dbcheck",kind,"--timeout",str(timeout),"--json"]
        query=str(payload.get("query","")).strip()
        if query and not re.match(r"^(select|show|explain|with)\b",query,re.I): raise ValueError("Webでは読み取り専用クエリだけ実行できます。")
        for key in ("host","port","database","service","user","query"):
            if payload.get(key) not in (None,""): cmd += ["--"+key.replace("_","-"),str(payload[key])]
        env=env_with("DB_PASSWORD",payload.get("password"))
    elif tool=="grpc": cmd=["grpcurl"]+(["-plaintext"] if boolean(payload.get("plaintext")) else [])+[text(payload.get("target"),"target"),"list"]
    elif tool=="ldap":
        cmd=["ldapsearch","-x","-LLL","-H",url(payload.get("url"),("ldap","ldaps")),"-b",str(payload.get("base","")),str(payload.get("filter","(objectClass=*)"))]
        if payload.get("bind_dn"):
            f=tempfile.NamedTemporaryFile(mode="w",delete=False,dir="/tmp",encoding="utf-8"); f.write(str(payload.get("password",""))); f.close(); os.chmod(f.name,0o600); cleanup=f.name
            cmd[1:1]=["-D",str(payload["bind_dn"]),"-y",f.name]
    elif tool=="kafka": cmd=["kcat","-L","-J","-b",text(payload.get("broker"),"broker")]
    elif tool=="redis":
        cmd=["redis-cli","--no-auth-warning","-h",text(payload.get("host"),"host",HOST_RE),"-p",str(integer(payload.get("port",6379),"port",1,65535))]+(["--tls"] if boolean(payload.get("tls")) else [])+["PING"]
        env=env_with("REDISCLI_AUTH",payload.get("password"))
    elif tool=="websocket": cmd=["websocat","-1",url(payload.get("url"),("ws","wss"))]; stdin=str(payload.get("message",""))+"\n"
    elif tool=="snmp": cmd=["snmpget" if not boolean(payload.get("walk")) else "snmpwalk","-v2c","-c",str(payload.get("community","public")),text(payload.get("host"),"host",HOST_RE),text(payload.get("oid","1.3.6.1.2.1.1.1.0"),"oid",re.compile(r"^[0-9.]{1,100}$"))]
    elif tool=="nfs":
        host=text(payload.get("host"),"host",HOST_RE); cmd=["nfscheck",host,"--port",str(integer(payload.get("port",2049),"port",1,65535)),"--timeout",str(timeout),"--json"]
        if boolean(payload.get("exports")): cmd.append("--exports")
        if payload.get("url"): cmd += ["--url",url(payload["url"],("nfs",)),"--path",text(payload.get("path","/"),"path",NFS_PATH_RE)]
    elif tool=="tcpdump":
        cmd=["tcpdump","-nn","-i",text(payload.get("interface","any"),"interface",re.compile(r"^[A-Za-z0-9_.-]{1,32}$")),"-c",str(integer(payload.get("count",10),"count",1,50))]
        expression=str(payload.get("filter","")).strip()
        if expression:
            tokens=shlex.split(expression)
            if any(x.startswith("-") for x in tokens): raise ValueError("tcpdumpフィルターにオプションは指定できません。")
            cmd += tokens
    elif tool=="whois": cmd=["whois",text(payload.get("target"),"target",HOST_RE)]
    elif tool=="ipcalc": cmd=["ipcalc",text(payload.get("cidr"),"cidr",re.compile(r"^[0-9A-Fa-f:.]+/[0-9]{1,3}$"))]
    else:
        verb=str(payload.get("verb","version")); allowed_verbs=("version","cluster-info","get","describe","logs")
        if verb not in allowed_verbs: raise ValueError("Webでは読み取り専用verbだけ使用できます。")
        cmd=[tool,verb]
        if verb in ("get","describe","logs"):
            resource=str(payload.get("resource","pods")).lower(); allowed=("pods","pod","services","service","deployments","deployment","statefulsets","daemonsets","nodes","events","namespaces","ingresses","routes")
            if resource not in allowed: raise ValueError("このリソースはWebから参照できません。")
            if verb=="logs":
                if resource not in ("pod","pods") or not payload.get("name"): raise ValueError("logsにはPod名が必要です。")
                cmd.append(text(payload["name"],"name"))
            else:
                cmd.append(resource)
                if payload.get("name"): cmd.append(text(payload["name"],"name"))
            if payload.get("namespace"): cmd += ["-n",text(payload["namespace"],"namespace",HOST_RE)]
            if verb=="get": cmd += ["-o","wide"]
        elif verb=="version": cmd += ["--client"]
    return tool,cmd,timeout,stdin,env,cleanup

def execute(payload):
    tool,cmd,timeout,stdin,env,cleanup=build(payload); started=time.perf_counter()
    try:
        try:
            p=subprocess.run(cmd,input=stdin,capture_output=True,text=True,timeout=timeout,env=env,errors="replace")
            return {"success":p.returncode==0,"tool":tool,"exit_code":p.returncode,"elapsed_ms":round((time.perf_counter()-started)*1000,2),"stdout":p.stdout[-MAX_OUTPUT:],"stderr":p.stderr[-MAX_OUTPUT:],"truncated":len(p.stdout)>MAX_OUTPUT or len(p.stderr)>MAX_OUTPUT}
        except subprocess.TimeoutExpired as exc:
            return {"success":False,"tool":tool,"timed_out":True,"elapsed_ms":round((time.perf_counter()-started)*1000,2),"stdout":str(exc.stdout or "")[-MAX_OUTPUT:],"stderr":str(exc.stderr or "")[-MAX_OUTPUT:]}
    finally:
        if cleanup:
            try: os.unlink(cleanup)
            except OSError: pass

class Handler(BaseHTTPRequestHandler):
    server_version="NetworkToolboxWeb/1.0"
    def log_message(self,fmt,*args): pass
    def send_json(self,status,obj):
        data=json.dumps(obj,ensure_ascii=False).encode(); self.send_response(status); self.send_header("Content-Type","application/json; charset=utf-8"); self.send_header("Content-Length",str(len(data))); self.send_header("Cache-Control","no-store"); self.end_headers(); self.wfile.write(data)
    def authorized(self):
        expected=os.getenv("NETTOOL_WEB_TOKEN","")
        if not expected: return False
        supplied=self.headers.get("Authorization","").removeprefix("Bearer ")
        return hmac.compare_digest(supplied,expected)
    def do_GET(self):
        if self.path=="/healthz": return self.send_json(200,{"status":"ok"})
        if self.path=="/api/tools": return self.send_json(200,{"tools":TOOLS,"authentication":"Bearer token required"})
        if self.path=="/metrics":
            if not self.authorized(): return self.send_json(401,{"error":"認証が必要です。"})
            with LOCK: lines=[f"network_toolbox_{k}_total {v}" for k,v in COUNTERS.items()]
            data=("\n".join(lines)+"\n").encode(); self.send_response(200); self.send_header("Content-Type","text/plain; version=0.0.4"); self.send_header("Content-Length",str(len(data))); self.end_headers(); return self.wfile.write(data)
        if self.path in ("/","/index.html"):
            data=(Path(__file__).parent/"static/index.html").read_bytes(); self.send_response(200); self.send_header("Content-Type","text/html; charset=utf-8"); self.send_header("Content-Length",str(len(data))); self.send_header("Cache-Control","no-store"); self.end_headers(); return self.wfile.write(data)
        self.send_json(404,{"error":"見つかりません。"})
    def do_POST(self):
        request_id=str(uuid.uuid4()); started=time.perf_counter()
        with LOCK: COUNTERS["requests"]+=1
        if self.path!="/api/check": return self.send_json(404,{"error":"見つかりません。"})
        if not self.authorized():
            with LOCK: COUNTERS["rejected"]+=1
            return self.send_json(401,{"error":"Bearer tokenが正しくありません。","request_id":request_id})
        try:
            length=int(self.headers.get("Content-Length","0"));
            if not 0<length<=MAX_BODY: raise ValueError("リクエストサイズが不正です。")
            payload=json.loads(self.rfile.read(length));
            if not SEMAPHORE.acquire(blocking=False): return self.send_json(429,{"error":"同時実行数の上限です。","request_id":request_id})
            try: result=execute(payload)
            finally: SEMAPHORE.release()
            result["request_id"]=request_id; status=200
        except (ValueError,TypeError,json.JSONDecodeError) as exc: result={"success":False,"error":str(exc),"request_id":request_id}; status=400
        except Exception as exc: result={"success":False,"error":f"内部エラー: {type(exc).__name__}","request_id":request_id}; status=500
        with LOCK: COUNTERS["success" if result.get("success") else "failed"]+=1
        audit={"event":"diagnostic","request_id":request_id,"tool":payload.get("tool") if 'payload' in locals() else None,"success":result.get("success"),"client":self.client_address[0],"elapsed_ms":round((time.perf_counter()-started)*1000,2)}
        print(json.dumps(audit,ensure_ascii=False),flush=True); self.send_json(status,result)

def main():
    port=int(os.getenv("NETTOOL_WEB_PORT","8080"));
    if not os.getenv("NETTOOL_WEB_TOKEN"): print("警告: NETTOOL_WEB_TOKEN未設定のため診断APIは利用できません。",file=sys.stderr)
    server=ThreadingHTTPServer(("0.0.0.0",port),Handler); print(f"ネットワーク診断Webサーバーを0.0.0.0:{port}で開始しました。",flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()
if __name__=="__main__": main()
