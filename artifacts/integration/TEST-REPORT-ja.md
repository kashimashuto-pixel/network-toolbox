# 全体統合テスト結果

- 実施日時: 2026-07-19 00:52～00:55 JST
- 対象: `localhost/network-toolbox:latest`
- イメージID: `2d9b029c2eaf5e2142a6dd4ca43db781fb3fb464e733c707d48d63a731eace18`
- OCI archive SHA256: `c8ccb5ac3eea1f8d363ae153e3abff8fa5a68860cdf2f349915f0fc072f25853`
- 実行環境: Windows上のPodman 5.8.2、rootless Podman machine
- 結果: **成功36、失敗0、スキップ0**
- 所要時間: 180.67秒

## 確認結果

### 基本・ネットワーク機能

DNS、HTTP、TCP、TLS、WHOIS、WebSocket、gRPC reflection/health、Redis認証、
Kafka metadata、LDAP bind/search、SNMP、iperf3、nmap、netcat、netwatchを、
テスト専用ネットワーク上の実サービスまたは外部の公開テスト先に対して確認しました。

別途`./scripts/test.ps1`も実行し、UID 10001の非root動作、curl、tracepath、
Python/SQLライブラリimport、SQLite、各カスタムコマンドの日本語ヘルプ、
`NET_RAW`を付与したping、`NET_RAW`と`NET_ADMIN`を付与したtcpdumpの実ICMP取得、
Web APIの未認証拒否とBearer token認証成功を確認しました。

### データベース

次のDBサーバーを実コンテナとして起動し、`dbcheck`から認証および読み取りクエリを
実行しました。単なるTCPポート確認ではありません。

- PostgreSQL 17: `psycopg2`経由
- MariaDB 11.4: `PyMySQL`経由
- Microsoft SQL Server 2022: FreeTDS/ODBC経由
- Oracle Free 23: `python-oracledb` thin mode経由
- SQLite: インメモリーDB

### Web診断ポータル

Bearer token認証を有効にした実サーバーへアクセスし、ping、DNS、TCP、HTTP、
PostgreSQL、Redis、gRPC、Kafka、SNMP、ipcalc、kubectl、ocの許可済みメニューを
API経由で実行しました。未認証要求がHTTP 401で拒否されることも確認しました。

### kubectl・oc

K3s v1.33.1の実API Server/etcd/controllerを起動し、次を確認しました。

- `kubectl v1.33.1 get namespaces`
- `oc 4.20.29 get pods -A`
- `oc 4.20.29 auth can-i get pods --all-namespaces`

Podman machine自体はrootlessのままです。K3sは試験基盤として特権コンテナで起動し、
kubeletを無効化しています。検査対象のnetwork-toolboxはUID 10001で動作しました。

## 留意点

OpenShift 4.20の実クラスタはこのローカル環境にはないため、`oc`のバージョン、
Kubernetes互換APIへの通信・認証、OpenShift用マニフェストの静的内容までが今回の
確認範囲です。SCC、Route、OpenShift DNS Operator、任意UID割当てを含む最終確認は、
実際のOpenShift 4.20クラスタへのデプロイ時に実施してください。

機械可読な全36件の詳細、各所要時間、エラー欄は`integration-report.json`にあります。
