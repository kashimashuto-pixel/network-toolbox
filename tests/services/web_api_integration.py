#!/usr/bin/env python3
"""起動済みWebポータルの許可済み診断メニューを実サービスに対して確認する。"""
import json
import os
import sys
import urllib.error
import urllib.request

URL = "http://127.0.0.1:8080/api/check"
TOKEN = os.environ["NETTOOL_WEB_TOKEN"]

CASES = [
    {"tool": "ping", "target": "nettool-it-http", "count": 1},
    {"tool": "dns", "name": "custom.integration.test", "record_type": "A", "server": "10.89.77.53"},
    {"tool": "tcp", "host": "nettool-it-postgres", "ports": "5432"},
    {"tool": "http", "url": "http://nettool-it-http:8081/", "method": "GET"},
    {"tool": "db", "db_type": "postgresql", "host": "nettool-it-postgres", "port": 5432, "database": "appdb", "user": "appuser", "password": "PgTest-2026!"},
    {"tool": "redis", "host": "nettool-it-redis", "port": 6379, "password": "RedisTest-2026!"},
    {"tool": "grpc", "target": "nettool-it-protocols:50051", "plaintext": True},
    {"tool": "kafka", "broker": "nettool-it-kafka:9092"},
    {"tool": "snmp", "host": "nettool-it-snmp", "community": "public", "oid": "1.3.6.1.2.1.1.1.0"},
    {"tool": "nfs", "host": "nettool-it-nfs", "port": 2049, "exports": True, "url": "nfs://nettool-it-nfs/export", "path": "/"},
    {"tool": "ipcalc", "cidr": "192.0.2.10/24"},
    {"tool": "kubectl", "verb": "version"},
    {"tool": "oc", "verb": "version"},
]

def request(payload, token=True):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + TOKEN
    req = urllib.request.Request(URL, data=json.dumps(payload).encode(), headers=headers)
    return json.load(urllib.request.urlopen(req, timeout=35))

def main():
    try:
        request({"tool": "ipcalc", "cidr": "192.0.2.1/24"}, token=False)
        raise RuntimeError("未認証要求が受理されました")
    except urllib.error.HTTPError as exc:
        if exc.code != 401:
            raise
    failures = []
    for case in CASES:
        result = request(case)
        print(json.dumps({"tool": case["tool"], "success": result.get("success"), "elapsed_ms": result.get("elapsed_ms"), "stderr": result.get("stderr", "")[-300:]}, ensure_ascii=False))
        if not result.get("success"):
            failures.append({"case": case["tool"], "result": result})
    if failures:
        print(json.dumps(failures, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
