#!/usr/bin/env python3
"""複数種類のDBへ接続し、軽量クエリまで確認する疎通診断ツール。"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import time
from dataclasses import asdict, dataclass
from typing import Any


DEFAULT_PORTS = {"postgresql": 5432, "mysql": 3306, "mssql": 1433, "oracle": 1521}
DEFAULT_QUERIES = {
    "postgresql": "SELECT 1",
    "mysql": "SELECT 1",
    "mssql": "SELECT 1",
    "oracle": "SELECT 1 FROM dual",
    "sqlite": "SELECT sqlite_version()",
}


@dataclass
class Result:
    success: bool
    db_type: str
    target: str
    dns_addresses: list[str]
    tcp_ms: float | None
    db_ms: float | None
    query: str
    row: Any = None
    error: str | None = None


def elapsed_ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 2)


def resolve_and_tcp(host: str, port: int, timeout: float) -> tuple[list[str], float]:
    addresses = sorted({item[4][0] for item in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)})
    started = time.perf_counter()
    with socket.create_connection((host, port), timeout=timeout):
        pass
    return addresses, elapsed_ms(started)


def password_from_env(name: str) -> str:
    value = os.environ.get(name)
    if value is None:
        raise ValueError(f"パスワード環境変数 {name} が設定されていません。")
    return value


def odbc_value(value: str) -> str:
    return "{" + value.replace("}", "}}") + "}"


def connect_and_query(args: argparse.Namespace, password: str | None) -> Any:
    query = args.query or DEFAULT_QUERIES[args.db_type]
    if args.db_type == "postgresql":
        import psycopg2

        connection = psycopg2.connect(
            host=args.host, port=args.port, dbname=args.database, user=args.user,
            password=password, connect_timeout=max(1, int(args.timeout)), sslmode=args.sslmode,
        )
    elif args.db_type == "mysql":
        import pymysql

        connection = pymysql.connect(
            host=args.host, port=args.port, database=args.database, user=args.user,
            password=password, connect_timeout=args.timeout, read_timeout=args.timeout,
            write_timeout=args.timeout,
        )
    elif args.db_type == "mssql":
        import pyodbc

        connection_string = ";".join(
            [
                f"DRIVER={odbc_value(args.odbc_driver)}",
                f"SERVER={odbc_value(args.host)}",
                f"PORT={args.port}",
                f"DATABASE={odbc_value(args.database)}",
                f"UID={odbc_value(args.user)}",
                f"PWD={odbc_value(password or '')}",
                "TDS_Version=7.4",
            ]
        )
        connection = pyodbc.connect(connection_string, timeout=max(1, int(args.timeout)))
    elif args.db_type == "oracle":
        import oracledb

        dsn = f"{args.host}:{args.port}/{args.service}"
        connection = oracledb.connect(user=args.user, password=password, dsn=dsn)
    else:
        import sqlite3

        connection = sqlite3.connect(args.database, timeout=args.timeout)

    try:
        cursor = connection.cursor()
        try:
            cursor.execute(query)
            row = cursor.fetchone() if cursor.description else None
            return list(row) if row is not None else None
        finally:
            cursor.close()
    finally:
        connection.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="DNS、TCP接続、DBログイン、軽量クエリをまとめて確認します。",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
        epilog="""実行例:
  DB_PASSWORD='password' dbcheck postgresql --host db.example.com --database appdb --user appuser
  DB_PASSWORD='password' dbcheck mysql --host mysql.example.com --database appdb --user appuser
  DB_PASSWORD='password' dbcheck mssql --host sql.example.com --database master --user appuser
  DB_PASSWORD='password' dbcheck oracle --host oracle.example.com --service ORCLPDB1 --user appuser
  dbcheck sqlite --database :memory: --json""",
    )
    parser.add_argument("db_type", choices=["postgresql", "mysql", "mssql", "oracle", "sqlite"])
    parser.add_argument("--host", help="DBサーバー名またはIPアドレス")
    parser.add_argument("--port", type=int, help="接続ポート")
    parser.add_argument("--database", help="データベース名。SQLiteではファイルパス")
    parser.add_argument("--service", help="Oracleのサービス名")
    parser.add_argument("--user", help="接続ユーザー")
    parser.add_argument("--password-env", default="DB_PASSWORD", help="パスワードを格納した環境変数名")
    parser.add_argument("--query", help="疎通確認に使用する読み取り専用クエリ")
    parser.add_argument("--timeout", type=float, default=5.0, help="タイムアウト秒数")
    parser.add_argument("--sslmode", default="prefer", help="PostgreSQLのsslmode")
    parser.add_argument("--odbc-driver", default="FreeTDS", help="SQL Server用ODBCドライバ名")
    parser.add_argument("--json", action="store_true", help="結果をJSON形式で出力")
    return parser


def validate(args: argparse.Namespace) -> None:
    if args.timeout <= 0:
        raise ValueError("--timeoutには0より大きい値を指定してください。")
    if args.db_type == "sqlite":
        args.database = args.database or ":memory:"
        return
    missing = [name for name in ("host", "database", "user") if not getattr(args, name)]
    if args.db_type == "oracle":
        missing = [name for name in ("host", "service", "user") if not getattr(args, name)]
    if missing:
        raise ValueError("必須オプションが不足しています: " + ", ".join(f"--{name}" for name in missing))
    args.port = args.port or DEFAULT_PORTS[args.db_type]


def main() -> int:
    parser = build_parser()
    if len(sys.argv) == 1:
        parser.print_help()
        return 0
    args = parser.parse_args()
    query = args.query or DEFAULT_QUERIES[args.db_type]
    result = Result(False, args.db_type, "", [], None, None, query)
    try:
        validate(args)
        if args.db_type == "sqlite":
            result.target = args.database
            password = None
        else:
            result.target = f"{args.host}:{args.port}"
            password = password_from_env(args.password_env)
            result.dns_addresses, result.tcp_ms = resolve_and_tcp(args.host, args.port, args.timeout)
        started = time.perf_counter()
        result.row = connect_and_query(args, password)
        result.db_ms = elapsed_ms(started)
        result.success = True
    except Exception as exc:  # 診断ツールなので、ドライバ固有例外も統一して報告する。
        result.error = f"{type(exc).__name__}: {exc}"

    if args.json:
        print(json.dumps(asdict(result), ensure_ascii=False, indent=2, default=str))
    else:
        print(f"結果       : {'成功' if result.success else '失敗'}")
        print(f"DB種別     : {result.db_type}")
        print(f"接続先     : {result.target or '-'}")
        print(f"DNS        : {', '.join(result.dns_addresses) or '-'}")
        print(f"TCP接続時間: {result.tcp_ms if result.tcp_ms is not None else '-'} ms")
        print(f"DB処理時間 : {result.db_ms if result.db_ms is not None else '-'} ms")
        print(f"クエリ     : {result.query}")
        print(f"結果行     : {result.row if result.row is not None else '-'}")
        if result.error:
            print(f"エラー     : {result.error}", file=sys.stderr)
    return 0 if result.success else 1


if __name__ == "__main__":
    raise SystemExit(main())
