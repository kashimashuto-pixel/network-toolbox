#!/usr/bin/env python3
"""HTTP応答、リダイレクト、DNS、所要時間を確認する。"""
import argparse, json, socket, sys, time, urllib.parse
import requests

def main():
    p=argparse.ArgumentParser(description="HTTPステータス、リダイレクト、応答時間を確認します。",
        epilog="実行例: httpcheck https://example.com/ --method GET --timeout 10 --json")
    p.add_argument("url"); p.add_argument("--method", choices=["GET","HEAD"], default="GET")
    p.add_argument("--timeout", type=float, default=10); p.add_argument("--no-verify", action="store_true"); p.add_argument("--json", action="store_true")
    if len(sys.argv)==1: p.print_help(); return 0
    a=p.parse_args(); started=time.perf_counter(); parsed=urllib.parse.urlparse(a.url); result={"success":False,"url":a.url}
    try:
        if parsed.scheme not in ("http","https") or not parsed.hostname: raise ValueError("http/https URLを指定してください。")
        result["addresses"]=sorted({x[4][0] for x in socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme=="https" else 80), type=socket.SOCK_STREAM)})
        r=requests.request(a.method,a.url,timeout=a.timeout,verify=not a.no_verify,allow_redirects=True,stream=True)
        result.update(success=r.ok,status=r.status_code,reason=r.reason,final_url=r.url,redirects=[{"status":h.status_code,"url":h.url} for h in r.history],headers=dict(r.headers),server=r.headers.get("server"))
        r.close()
    except Exception as exc: result["error"]=f"{type(exc).__name__}: {exc}"
    result["elapsed_ms"]=round((time.perf_counter()-started)*1000,2)
    print(json.dumps(result,ensure_ascii=False,indent=2) if a.json else "\n".join(f"{k:12}: {v}" for k,v in result.items()))
    return 0 if result["success"] else 1
if __name__=="__main__": raise SystemExit(main())
