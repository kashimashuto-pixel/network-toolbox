#!/usr/bin/env python3
"""NFSのDNS・TCP・export・libnfs直接アクセスを確認する。"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import queue as queue_module
import socket
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from typing import Any


@dataclass
class Check:
    success: bool
    elapsed_ms: float | None = None
    detail: Any = None
    error: str | None = None


def resolve(host: str) -> list[str]:
    return sorted({item[4][0] for item in socket.getaddrinfo(host, None)})


def tcp_check(host: str, port: int, timeout: float) -> Check:
    started = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            return Check(True, round((time.perf_counter() - started) * 1000, 2), sock.getpeername()[0])
    except OSError as exc:
        return Check(False, round((time.perf_counter() - started) * 1000, 2), error=str(exc))


def export_check(host: str, timeout: float) -> Check:
    started = time.perf_counter()
    try:
        proc = subprocess.run(
            ["showmount", "--no-headers", "--exports", host],
            text=True,
            capture_output=True,
            timeout=timeout,
            errors="replace",
        )
        lines = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
        error = proc.stderr.strip() or None
        return Check(proc.returncode == 0, round((time.perf_counter() - started) * 1000, 2), lines, error)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return Check(False, round((time.perf_counter() - started) * 1000, 2), error=str(exc))


def _libnfs_worker(url: str, path: str, queue: mp.Queue) -> None:
    try:
        import libnfs

        client = libnfs.NFS(url)
        queue.put({"success": True, "detail": list(client.listdir(path))})
    except Exception as exc:  # C拡張由来の例外も診断結果へ変換する。
        queue.put({"success": False, "error": f"{type(exc).__name__}: {exc}"})


def libnfs_check(url: str, path: str, timeout: float) -> Check:
    started = time.perf_counter()
    queue: mp.Queue = mp.Queue()
    process = mp.Process(target=_libnfs_worker, args=(url, path, queue), daemon=True)
    process.start()
    process.join(timeout)
    if process.is_alive():
        process.terminate()
        process.join(2)
        return Check(False, round((time.perf_counter() - started) * 1000, 2), error="libnfsアクセスがタイムアウトしました。")
    try:
        result = queue.get(timeout=1)
    except queue_module.Empty:
        result = {"success": False, "error": f"libnfs子プロセス終了コード: {process.exitcode}"}
    return Check(bool(result.get("success")), round((time.perf_counter() - started) * 1000, 2), result.get("detail"), result.get("error"))


def parser() -> argparse.ArgumentParser:
    value = argparse.ArgumentParser(
        description="NFSサーバーのDNS、2049/TCP、export一覧、Python libnfsアクセスを確認します。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""実行例:
  nfscheck nfs.example.com --exports --json
  nfscheck nfs.example.com --url nfs://nfs.example.com/export --path / --json

カーネルマウント例（SYS_ADMIN等が許可された環境のみ）:
  mount.nfs -o ro,vers=4.1 nfs.example.com:/export /work/nfs

OpenShiftではPod内からmountせず、NFS PersistentVolume/PVCを利用してください。""",
    )
    value.add_argument("host", help="NFSサーバー名またはIPアドレス")
    value.add_argument("--port", type=int, default=2049, help="NFS TCPポート（既定: 2049）")
    value.add_argument("--exports", action="store_true", help="showmountでNFSv3 export一覧も確認")
    value.add_argument("--url", help="libnfsで確認するnfs://形式のURL")
    value.add_argument("--path", default="/", help="libnfsでlistdirするパス（既定: /）")
    value.add_argument("--timeout", type=float, default=5.0, help="各確認のタイムアウト秒数")
    value.add_argument("--json", action="store_true", help="JSON形式で出力")
    return value


def main() -> int:
    args = parser().parse_args()
    if not 1 <= args.port <= 65535 or not 0.1 <= args.timeout <= 60:
        parser().error("portまたはtimeoutが範囲外です。")
    if args.url and not args.url.startswith("nfs://"):
        parser().error("--urlはnfs://形式で指定してください。")
    result: dict[str, Any] = {"host": args.host, "port": args.port, "success": False}
    try:
        result["addresses"] = resolve(args.host)
    except OSError as exc:
        result.update({"addresses": [], "error": f"DNS解決失敗: {exc}"})
        print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else result["error"])
        return 1
    tcp = tcp_check(args.host, args.port, args.timeout)
    result["tcp"] = asdict(tcp)
    checks = [tcp.success]
    if args.exports:
        exports = export_check(args.host, args.timeout)
        result["exports"] = asdict(exports)
        checks.append(exports.success)
    if args.url:
        direct = libnfs_check(args.url, args.path, args.timeout)
        result["libnfs"] = asdict(direct)
        checks.append(direct.success)
    result["success"] = all(checks)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"NFS {args.host}:{args.port} TCP: {'成功' if tcp.success else '失敗'}")
        if "exports" in result:
            print("exports:", *(result["exports"]["detail"] or [result["exports"]["error"]]), sep="\n  ")
        if "libnfs" in result:
            print("libnfs:", result["libnfs"]["detail"] if result["libnfs"]["success"] else result["libnfs"]["error"])
    return 0 if result["success"] else 1


if __name__ == "__main__":
    sys.exit(main())
