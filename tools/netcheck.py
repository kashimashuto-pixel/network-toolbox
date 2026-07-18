#!/usr/bin/env python3
"""DNS解決と複数TCPポートの接続時間を並列確認するツール。"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import socket
import sys
import time


def check_port(host: str, port: int, timeout: float) -> dict[str, object]:
    started = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=timeout) as connection:
            peer = connection.getpeername()[0]
        return {"port": port, "success": True, "peer": peer, "elapsed_ms": round((time.perf_counter() - started) * 1000, 2)}
    except Exception as exc:
        return {"port": port, "success": False, "elapsed_ms": round((time.perf_counter() - started) * 1000, 2), "error": f"{type(exc).__name__}: {exc}"}


def main() -> int:
    parser = argparse.ArgumentParser(description="DNS解決と複数TCPポートへの接続を並列に確認します。",
        epilog="実行例: netcheck db.example.com --ports 5432,3306,1433,1521 --timeout 5 --json")
    parser.add_argument("host", help="確認対象のホスト名またはIPアドレス")
    parser.add_argument("--ports", default="22,80,443", help="カンマ区切りのTCPポート")
    parser.add_argument("--timeout", type=float, default=3.0, help="ポートごとのタイムアウト秒数")
    parser.add_argument("--json", action="store_true", help="結果をJSON形式で出力")
    if len(sys.argv) == 1:
        parser.print_help()
        return 0
    args = parser.parse_args()
    try:
        ports = sorted({int(value.strip()) for value in args.ports.split(",") if value.strip()})
        if not ports or any(port < 1 or port > 65535 for port in ports):
            raise ValueError("ポートは1～65535で指定してください。")
        addresses = sorted({item[4][0] for item in socket.getaddrinfo(args.host, None)})
    except Exception as exc:
        print(json.dumps({"host": args.host, "success": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2

    with concurrent.futures.ThreadPoolExecutor(max_workers=min(len(ports), 32)) as executor:
        results = list(executor.map(lambda port: check_port(args.host, port, args.timeout), ports))
    output = {"host": args.host, "addresses": addresses, "ports": results, "success": all(item["success"] for item in results)}
    if args.json:
        print(json.dumps(output, ensure_ascii=False, indent=2))
    else:
        print(f"ホスト: {args.host}")
        print(f"DNS   : {', '.join(addresses)}")
        for item in results:
            status = "成功" if item["success"] else "失敗"
            detail = item.get("peer") or item.get("error")
            print(f"TCP {item['port']:5}: {status}  {item['elapsed_ms']:8.2f} ms  {detail}")
    return 0 if output["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
