#!/usr/bin/env python3
"""TLSハンドシェイクとサーバー証明書を確認する。"""
import argparse, datetime, json, socket, ssl, sys, time

def main():
    p = argparse.ArgumentParser(description="TLSバージョン、暗号、証明書期限、SANを確認します。",
        epilog="実行例: tlscheck example.com --port 443 --server-name example.com --json")
    p.add_argument("host"); p.add_argument("--port", type=int, default=443)
    p.add_argument("--server-name"); p.add_argument("--timeout", type=float, default=5); p.add_argument("--json", action="store_true")
    if len(sys.argv)==1: p.print_help(); return 0
    a = p.parse_args(); started = time.perf_counter(); result = {"success": False, "host": a.host, "port": a.port}
    try:
        context = ssl.create_default_context()
        with socket.create_connection((a.host, a.port), timeout=a.timeout) as raw:
            with context.wrap_socket(raw, server_hostname=a.server_name or a.host) as sock:
                cert = sock.getpeercert(); expires = ssl.cert_time_to_seconds(cert["notAfter"])
                result.update(success=True, peer=sock.getpeername()[0], tls_version=sock.version(), cipher=sock.cipher()[0],
                    subject=dict(x[0] for x in cert.get("subject", [])), issuer=dict(x[0] for x in cert.get("issuer", [])),
                    not_before=cert.get("notBefore"), not_after=cert.get("notAfter"),
                    expires_in_days=round((expires-time.time())/86400, 1), san=[v for k,v in cert.get("subjectAltName",[]) if k=="DNS"])
    except Exception as exc: result["error"] = f"{type(exc).__name__}: {exc}"
    result["elapsed_ms"] = round((time.perf_counter()-started)*1000,2)
    if a.json: print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        for k,v in result.items(): print(f"{k:16}: {v}")
    return 0 if result["success"] else 1
if __name__ == "__main__": raise SystemExit(main())
