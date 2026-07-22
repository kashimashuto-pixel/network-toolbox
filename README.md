# OpenShift対応・rootlessネットワーク診断ツール

Alpine LinuxをベースにしたOCI互換のネットワーク診断用コンテナイメージです。
次のツールを収録しています。

- 基本疎通確認: `ping`、`curl`、`tracepath`、`traceroute`、`mtr`
- DNS確認: `dig`、`nslookup`
- ポート・通信確認: `nc`、`nmap`、`socat`、`iperf3`
- パケットキャプチャ: `tcpdump`
- NFS: `mount.nfs`、`mount.nfs4`、`showmount`、`nfsstat`、Python `libnfs`
- その他: `ip`、`ss`、`ethtool`、`openssl`、`jq`、`ssh`
- Python: Python 3、`psycopg2`、`PyMySQL`、`pyodbc`、`oracledb`、
  `SQLAlchemy`、`requests`、`dnspython`、`PyYAML`、`libnfs`
- DBクライアント: `psql`、`pg_isready`、`mariadb`、`mariadb-admin`、`tsql`、
  `isql`、`sqlite3`
- サービス診断: `grpcurl`、`ldapsearch`、`kcat`、`redis-cli`、`websocat`、
  `snmpget`、`snmpwalk`、`whois`、`ipcalc`
- クラスタ操作: `kubectl`、OpenShift 4.20用`oc`
- 自作診断: `httpcheck`、`tlscheck`、`netwatch`、Web診断ポータル

イメージはデフォルトでUID 10001の非rootユーザーとして動作します。OpenShiftが
実行時に任意の非root UIDを割り当てる運用にも対応しており、特権コンテナは使用しません。
Deploymentでは`fsGroup`を設定しているため、イメージのルートファイルシステムを
読み取り専用にしたまま、OpenShiftが割り当てたUIDで`/work`へキャプチャ結果を保存できます。

## ビルドとテスト

厳密なOCI archiveを生成できるPodmanの利用を推奨します。

```powershell
.\scripts\build.ps1 -Engine podman -ExportOci
.\scripts\test.ps1 -Engine podman
```

### 全体統合テスト

実際のサービスへ接続する全体試験は、PowerShellから次のように実行します。

```powershell
.\scripts\integration-test.ps1
```

テスト専用のPodmanネットワークとコンテナを作成し、終了時に自動削除します。初回は
PostgreSQL、MariaDB、Microsoft SQL Server、Oracle Free、Redis、LDAP、Kafka、
CoreDNS、K3sなどの公式または公開テストイメージを取得するため、数GBの空き容量と
インターネット接続が必要です。主な確認内容は次のとおりです。

- DNS、HTTP、TCP、TLS、WHOIS、ping系、nmap、netcat、iperf3、NFS
- gRPC、WebSocket、Redis、Kafka、LDAP、SNMP
- `dbcheck`によるPostgreSQL、MariaDB、SQL Server、Oracleへの実クエリ
- Web診断ポータルの認証済みAPIと、メニューから実行できる診断機能
- K3sの実API Serverに対する`kubectl`とOpenShift 4.20用`oc`の通信・認証

結果は`artifacts/integration/integration-report.json`へJSONで保存されます。
Oracleを省略する場合は`-SkipOracle`、Kubernetes API試験を省略する場合は
`-SkipKubernetes`を指定できます。K3sは試験基盤としてのみ特権コンテナで起動しますが、
検査対象のnetwork-toolboxイメージは非rootのまま実行されます。

生成物は`artifacts/network-toolbox.oci.tar`です。SHA256チェックサムは隣接する
`network-toolbox.oci.tar.sha256`に出力されます。

OCI archiveをPodmanへ読み込む場合は、次のコマンドを実行します。

```powershell
podman load -i .\artifacts\network-toolbox.oci.tar
```

ローカルでの実行例:

```powershell
podman run --rm localhost/network-toolbox:latest ping -c 4 1.1.1.1
podman run --rm localhost/network-toolbox:latest curl -v https://example.com/
podman run --rm --cap-drop ALL --cap-add NET_RAW --cap-add NET_ADMIN `
  localhost/network-toolbox:latest tcpdump -ni any -c 20
```

## DNSサーバーの指定・変更

イメージの書き換えやroot権限は不要です。コンテナランタイムまたはPodの設定から
`/etc/resolv.conf`が実行時に生成されます。read-only root filesystemでも利用できます。

### Podman／Podman Desktop

コンテナ起動時に`--dns`、`--dns-search`、`--dns-option`を指定します。

```powershell
podman run --rm `
  --dns 10.0.0.53 `
  --dns 10.0.0.54 `
  --dns-search corp.example.com `
  --dns-option ndots:1 `
  localhost/network-toolbox:latest `
  dig server01.corp.example.com
```

Webサーバーにも同じオプションを指定できます。

```powershell
podman run --rm -p 8080:8080 `
  --dns 10.0.0.53 `
  --dns-search corp.example.com `
  --cap-drop ALL --cap-add NET_RAW --cap-add NET_ADMIN `
  -e NETTOOL_WEB_TOKEN=$token `
  localhost/network-toolbox:latest web
```

確認方法:

```sh
cat /etc/resolv.conf
nslookup server01.corp.example.com
dig server01.corp.example.com
```

### OpenShiftのPod単位設定

Deploymentの`spec.template.spec`へ次を追加すると、PodのDNSを完全に置き換えられます。

```yaml
dnsPolicy: None
dnsConfig:
  nameservers:
    - 10.0.0.53
    - 10.0.0.54
  searches:
    - corp.example.com
  options:
    - name: ndots
      value: "1"
```

`dnsPolicy: None`では、指定DNSが対応していないと`kubernetes.default.svc`や
`service.namespace.svc.cluster.local`などのクラスタ内部名を解決できなくなります。
Pod内から`kubectl`や`oc`を使う場合は特に注意してください。

標準のクラスタDNSを維持する場合は`dnsPolicy: ClusterFirst`を使用します。社内ドメイン
など特定ゾーンだけを別DNSへ転送する場合は、クラスタ管理者がOpenShift DNS Operatorへ
条件付きフォワードを設定する方法が適しています。

```yaml
apiVersion: operator.openshift.io/v1
kind: DNS
metadata:
  name: default
spec:
  servers:
    - name: corp-dns
      zones:
        - corp.example.com
      forwardPlugin:
        policy: Sequential
        upstreams:
          - 10.0.0.53
          - 10.0.0.54
```

### Web画面から問い合わせ先DNSだけを指定

Pod全体のDNSを変更せず、DNS診断一回ごとに問い合わせ先を指定できます。通常の診断では
この方法が最も安全です。

```json
{
  "tool": "dns",
  "name": "server01.corp.example.com",
  "record_type": "A",
  "server": "10.0.0.53"
}
```

## NFSの確認とマウント

`mount.nfs`、`mount.nfs4`、`showmount`、`nfsstat`を収録しています。また、カーネルの
mount権限を使わずNFSへアクセスするPython `libnfs`と、日本語診断コマンド
`nfscheck`も利用できます。

まず、rootlessのままDNS、2049/TCP、NFSv3 export一覧、NFSディレクトリ参照を確認します。

```sh
nfscheck nfs.example.com --exports --json
nfscheck nfs.example.com \
  --url nfs://nfs.example.com/export --path / --json
```

`showmount --exports`は主にNFSv3のmountdへ問い合わせます。NFSv4専用サーバーで一覧を
取得できない場合でも、2049/TCPまたは`--url`の直接アクセスで確認してください。

Pythonコードから読み取る例:

```python
import libnfs

nfs = libnfs.NFS("nfs://nfs.example.com/export")
print(nfs.listdir("/"))
```

### `mount.nfs`を直接使う場合

Linuxのmountシステムコールには通常`CAP_SYS_ADMIN`とコンテナ内UID 0が必要です。
この操作は本イメージの通常のrootless実行モードではありません。管理されたrootful環境で、
ランタイムがmountを明示的に許可している場合に限り、次のように実行できます。

```powershell
podman run --rm -it `
  --user 0 `
  --cap-drop ALL --cap-add SYS_ADMIN `
  localhost/network-toolbox:latest sh
```

```sh
mkdir -p /work/nfs
mount.nfs -o ro,vers=4.1 nfs.example.com:/export /work/nfs
ls -la /work/nfs
umount /work/nfs
```

rootless Podmanではユーザー名前空間やseccompなどの制約により、`--user 0`と`SYS_ADMIN`を
指定してもカーネルmountは通常`Operation not permitted`で拒否されます。その場合はPython
`libnfs`を使うか、Podman machine／ホスト側でNFSをマウントし、そのディレクトリを
読み取り専用bind mountします。

```powershell
podman run --rm -v /host/nfs:/mnt/nfs:ro `
  localhost/network-toolbox:latest ls -la /mnt/nfs
```

### OpenShift 4.20

通常のOpenShift Podへ`SYS_ADMIN`を追加してPod内からmountする構成は推奨しません。
NFS PersistentVolume/PersistentVolumeClaimをクラスタ側で作成し、Podへvolumeとして
マウントしてください。例は`openshift/40-nfs-pv-pvc-example.yaml`です。

```bash
# ファイル内のNFS_SERVERと/export/pathを実環境値へ置換してから適用
oc apply -f openshift/40-nfs-pv-pvc-example.yaml
```

DeploymentではPVCを次のように参照します。

```yaml
spec:
  template:
    spec:
      containers:
        - name: network-toolbox
          volumeMounts:
            - name: nfs
              mountPath: /mnt/nfs
              readOnly: true
      volumes:
        - name: nfs
          persistentVolumeClaim:
            claimName: network-toolbox-nfs
```

## カスタムコマンドのヘルプ

収録した自作コマンドは、引数なしまたは`--help`で日本語の説明、オプション、実行例を
表示します。コンテナ全体の一覧は`tools`で確認できます。

```sh
network-toolbox tools
dbcheck
netcheck --help
httpcheck --help
tlscheck --help
netwatch --help
nfscheck --help
```

Podmanから確認する場合:

```powershell
podman run --rm localhost/network-toolbox:latest tools
podman run --rm localhost/network-toolbox:latest dbcheck --help
podman run --rm localhost/network-toolbox:latest tlscheck --help
```

| コマンド | 用途 |
|---|---|
| `dbcheck` | DNS、TCP、DBログイン、軽量クエリの一括確認 |
| `netcheck` | DNS解決と複数TCPポートの並列確認 |
| `httpcheck` | HTTPステータス、リダイレクト、応答時間の確認 |
| `tlscheck` | TLSバージョン、暗号、証明書期限、SANの確認 |
| `netwatch` | TCP疎通の定期監視とJSONL／CSV記録 |
| `nfscheck` | NFSのDNS、2049/TCP、export、Python直接アクセスを確認 |
| `web` | 認証付きWeb診断ポータルの起動 |

## SQL／DB疎通確認

DB別に次の標準コマンドを利用できます。

| DB | ログイン・クエリ | 軽量な疎通確認例 |
|---|---|---|
| PostgreSQL | `psql` | `pg_isready -h HOST -p 5432` |
| MySQL/MariaDB | `mariadb` | `mariadb-admin -h HOST -P 3306 ping` |
| SQL Server | `tsql`または`isql` | `tsql -H HOST -p 1433 -U USER` |
| Oracle | Pythonの`oracledb` thin mode | `dbcheck oracle ...` |
| SQLite | `sqlite3` | `sqlite3 FILE 'SELECT sqlite_version();'` |

### dbcheck

`dbcheck`は、DNS解決、TCP接続、DBログイン、軽量クエリを一度に確認する
日本語のPythonツールです。パスワードはコマンド履歴やプロセス一覧へ露出させないよう、
デフォルトでは`DB_PASSWORD`環境変数から取得します。

PostgreSQL:

```sh
export DB_PASSWORD='password'
dbcheck postgresql --host postgres.example.com --database appdb --user appuser
```

MySQL/MariaDB:

```sh
export DB_PASSWORD='password'
dbcheck mysql --host mysql.example.com --database appdb --user appuser
```

SQL Server（FreeTDS ODBC）:

```sh
export DB_PASSWORD='password'
dbcheck mssql --host sqlserver.example.com --database master --user appuser
```

Oracle（Oracle Client不要のthin mode）:

```sh
export DB_PASSWORD='password'
dbcheck oracle --host oracle.example.com --service ORCLPDB1 --user appuser
```

SQLiteおよびJSON出力:

```sh
dbcheck sqlite --database /work/test.db
dbcheck sqlite --database :memory: --json
```

接続確認にはDBごとの読み取り専用クエリを使用します。任意クエリを使う場合は
`--query 'SELECT ...'`を指定できます。利用できる全オプションは`dbcheck --help`で
確認してください。

### netcheck

`netcheck`は、ホスト名のDNS解決と複数TCPポートへの接続を並列に確認します。
DBサーバー、ロードバランサー、プロキシなどの到達性をまとめて確認するときに便利です。

```sh
netcheck db.example.com --ports 5432,3306,1433,1521
netcheck db.example.com --ports 443,5432 --timeout 5 --json
```

## その他の便利な診断コマンド

```sh
# HTTPのDNS、リダイレクト、ステータス、応答時間
httpcheck https://example.com/ --json

# TLSバージョン、暗号、証明書期限、SAN
tlscheck example.com --port 443 --json

# TCP疎通を継続監視してJSON Linesへ保存
netwatch db.example.com --ports 5432,443 --interval 5 \
  --output /work/db-monitor.jsonl

# gRPC server reflection
grpcurl grpc.example.com:443 list

# LDAP、Kafka、Redis、WebSocket、SNMP
ldapsearch -x -H ldaps://ldap.example.com -b dc=example,dc=com
kcat -b kafka.example.com:9092 -L
redis-cli -h redis.example.com PING
websocat wss://example.com/socket
snmpget -v2c -c public 192.0.2.1 1.3.6.1.2.1.1.1.0
```

## Web診断ポータル

コンテナをWebサーバーとして起動し、ブラウザまたはAPIクライアントから、この
コンテナを起点に別デバイスやサービスを診断できます。

対応メニュー:

- ping、tracepath、DNS、TCPポート
- HTTP、TLS証明書、gRPC、WebSocket
- PostgreSQL、MySQL/MariaDB、SQL Server、Oracle、SQLite
- LDAP、Kafka、Redis、SNMP、NFS
- tcpdump、WHOIS、CIDR計算
- kubectl、ocによる読み取り専用クラスタ情報

### ローカル起動

APIトークンには十分に長いランダム値を設定してください。

```powershell
$tokenBytes = New-Object byte[] 32
$rng = [Security.Cryptography.RandomNumberGenerator]::Create()
$rng.GetBytes($tokenBytes)
$rng.Dispose()
$token = [Convert]::ToBase64String($tokenBytes)
podman run --rm -p 8080:8080 `
  --cap-drop ALL --cap-add NET_RAW --cap-add NET_ADMIN `
  -e NETTOOL_WEB_TOKEN=$token `
  localhost/network-toolbox:latest web
```

ブラウザで`http://localhost:8080/`を開き、生成したトークンを入力します。

APIから実行する場合:

```bash
curl -H "Authorization: Bearer $NETTOOL_WEB_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"tool":"tcp","host":"example.com","ports":"80,443"}' \
  http://localhost:8080/api/check
```

### OpenShift 4.20へのデプロイ

`IMAGE_REFERENCE`をレジストリ上のイメージへ置き換えた後、Secretを生成して
マニフェストを適用します。トークンはYAMLへ平文保存しません。

```bash
TOKEN="$(openssl rand -base64 32)"
oc create secret generic network-toolbox-web-auth \
  --from-literal=token="$TOKEN"

oc apply -f openshift/00-scc-rbac.yaml
oc apply -f openshift/30-web.yaml
oc rollout status deployment/network-toolbox-web
oc get route network-toolbox-web
```

`openshift/30-web.yaml`はService、TLS edge Route、専用Deployment、プロジェクト内の
読み取り専用`view` RoleBindingを作成します。`view`ロールはSecretの読み取りを許可
しません。ServiceAccountトークンはWeb用Podだけにマウントされます。

### Web機能の安全設計

- APIはBearer token認証必須
- 任意シェルや任意コマンドは実行不可
- 許可済みツールごとに引数を検証
- DBクエリは読み取り専用構文に限定
- NFSは疎通、export、読み取り確認だけを許可し、Webからmountは実行しない
- Web版kubectl/ocは許可リソースへの読み取り専用verbに限定
- 最大30秒、出力最大64KiB、デフォルト同時4件
- パスワードを監査ログへ記録しない
- read-only root filesystem、非root、`no-new-privileges`

Webサーバー自体は`NET_RAW`と`NET_ADMIN`を持つため、信頼できる管理ネットワークから
だけアクセスできるよう、RouteやNetworkPolicy、外部認証プロキシも併用してください。

## rootを使わずにtcpdumpを動かす仕組み

パケットキャプチャにはカーネル上の権限が必要ですが、UID 0、つまりrootユーザーで
実行する必要はありません。この構成ではコンテナを非rootのまま維持し、実行時に次の
Linux capabilityだけを付与します。

- `NET_RAW`: raw socket／packet socketを開くための権限
- `NET_ADMIN`: インターフェースのプロミスキャスモードやキャプチャ関連操作の権限

capabilityはバイナリへ恒久的に設定せず、OCIランタイムによるコンテナ起動時だけ
付与します。OpenShift用マニフェストにもこの設定を明記しており、
`privileged: true`は使用していません。

`NET_ADMIN`を持つプロセスはPodのネットワーク名前空間内の設定を変更できるため、
付属SCCの利用権限は専用ServiceAccountだけに限定してください。診断完了後はPodを
削除する運用を推奨します。

なお、`tcpdump -p`でプロミスキャスモードを無効にできる用途では、環境によっては
`NET_RAW`だけでもキャプチャできます。標準マニフェストは一般的なキャプチャ用途を
カバーするため、`NET_RAW`と`NET_ADMIN`の両方を許可しています。

## OpenShiftへのデプロイ

最初に、イメージをOpenShiftクラスタから参照できるコンテナレジストリへpushします。
その後、`openshift/10-deployment.yaml`内の`IMAGE_REFERENCE`を、pushしたイメージの
参照先へ置き換えてください。

カスタムSCCとClusterRoleの作成にはクラスタ管理者権限が必要です。クラスタ管理者が
権限定義を適用した後、プロジェクト利用者がDeploymentを作成できます。

```bash
oc apply -f openshift/00-scc-rbac.yaml
oc apply -f openshift/10-deployment.yaml
oc rollout status deployment/network-toolbox
oc exec -it deployment/network-toolbox -- sh
```

コンテナ内での実行例:

```sh
id
ping -c 4 1.1.1.1
curl -v https://example.com/
tracepath example.com
tcpdump -ni any -c 20
```

適用されたSCC、実行ユーザー、実効capabilityを確認する場合:

```bash
oc get pod -l app.kubernetes.io/name=network-toolbox \
  -o jsonpath='{.items[0].metadata.annotations.openshift\.io/scc}{"\n"}'
oc exec deployment/network-toolbox -- id
oc exec deployment/network-toolbox -- sh -c \
  'grep -E "^(CapBnd|CapEff|NoNewPrivs)" /proc/self/status'
```

## tcpdumpを使わないrestricted-v2モード

パケットキャプチャが不要な場合は追加capabilityを削除し、クラスタ標準の
`restricted-v2` SCCで実行できます。作成済みのDeploymentに付属パッチを適用します。

```bash
oc patch deployment network-toolbox --type=strategic \
  --patch-file openshift/20-restricted-deployment-patch.yaml
```

同等の変更をインラインで適用する場合:

```bash
oc patch deployment network-toolbox --type=json -p='[
  {"op":"replace","path":"/spec/template/spec/serviceAccountName","value":"default"},
  {"op":"replace","path":"/spec/template/spec/containers/0/securityContext/capabilities","value":{"drop":["ALL"]}}
]'
```

このモードで非特権`ping`が動作するかは、クラスタの
`net.ipv4.ping_group_range`設定に依存します。`curl`、DNSツール、`nc`、`ss`などは
パケットキャプチャ用SCCを必要としません。

## キャプチャできる範囲

付属Deploymentから確認できるのは、そのPod自身のネットワーク名前空間で見える
通信だけです。他のワークロードの通信を確認する場合は、クラスタのポリシーが許す
範囲で、対象Podのエフェメラルデバッグコンテナまたはサイドカーとして使用してください。

ノード全体の通信をキャプチャするには`hostNetwork`などのホストレベル権限が必要です。
権限を過剰に広げないため、このプロジェクトでは意図的に有効化していません。

## ライセンスとセキュリティ

本プロジェクト独自のコードは[Apache License 2.0](LICENSE)で提供します。イメージに
含まれるサードパーティーソフトウェアには、それぞれのライセンスが適用されます。
詳細は[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)を参照してください。

Web診断ポータルの公開範囲、Linux capability、脆弱性報告方法など、運用前に確認すべき
事項は[SECURITY.md](SECURITY.md)にまとめています。
