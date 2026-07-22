[CmdletBinding()]
param(
    [string]$Image = "localhost/network-toolbox:latest",
    [switch]$SkipOracle,
    [switch]$SkipKubernetes,
    [switch]$KeepResources
)

# PowerShell 5.1はPodmanがstderrへ出す正常なpull進捗もErrorRecordへ変換する。
# ネイティブコマンドは各所で終了コードを明示判定するため、ここではContinueとする。
$ErrorActionPreference = "Continue"
$PodmanUserPath = Join-Path $env:LOCALAPPDATA "Programs\Podman\podman.exe"
$Podman = if (Get-Command podman -ErrorAction SilentlyContinue) { "podman" } elseif (Test-Path $PodmanUserPath) { $PodmanUserPath } else { throw "Podmanが見つかりません。" }
$Root = Split-Path -Parent $PSScriptRoot
$Services = Join-Path $Root "tests\services"
$ReportDir = Join-Path $Root "artifacts\integration"
$ReportPath = Join-Path $ReportDir "integration-report.json"
$Network = "nettool-it"
$Results = New-Object System.Collections.Generic.List[object]
$Containers = New-Object System.Collections.Generic.List[string]
$StartedAt = Get-Date

New-Item -ItemType Directory -Force -Path $ReportDir | Out-Null

function Add-Result {
    param([string]$Name, [string]$Status, [double]$ElapsedMs, [string]$Detail = "")
    $Results.Add([pscustomobject]@{ name=$Name; status=$Status; elapsedMs=[math]::Round($ElapsedMs,2); detail=$Detail })
    $color = if ($Status -eq "passed") { "Green" } elseif ($Status -eq "skipped") { "Yellow" } else { "Red" }
    Write-Host "[$($Status.ToUpper())] $Name" -ForegroundColor $color
    if ($Detail -and $Status -ne "passed") { Write-Host $Detail }
}

function Invoke-Test {
    param([string]$Name, [scriptblock]$Action)
    $watch = [Diagnostics.Stopwatch]::StartNew()
    try {
        $output = & $Action 2>&1 | Out-String
        if ($LASTEXITCODE -ne 0) { throw "終了コード: $LASTEXITCODE`n$output" }
        $watch.Stop(); Add-Result $Name "passed" $watch.Elapsed.TotalMilliseconds ($output.Trim() | Select-Object -First 1)
        return $true
    }
    catch {
        $watch.Stop(); Add-Result $Name "failed" $watch.Elapsed.TotalMilliseconds $_.Exception.Message
        return $false
    }
}

function Remove-TestContainer {
    param([string]$Name)
    & $Podman container exists $Name
    if ($LASTEXITCODE -eq 0) { & $Podman rm -f $Name | Out-Null }
}

function Remove-TestNetwork {
    & $Podman network exists $Network
    if ($LASTEXITCODE -eq 0) { & $Podman network rm $Network | Out-Null }
}

function Start-TestContainer {
    param([string]$Name, [string[]]$RunArguments)
    Remove-TestContainer $Name
    $all = @("run","-d","--name",$Name,"--network",$Network) + $RunArguments
    $output = & $Podman @all 2>&1
    if ($LASTEXITCODE -ne 0) { throw "コンテナ起動失敗: $Name`n$($output -join "`n")" }
    $Containers.Add($Name)
}

function Wait-Port {
    param([string]$HostName, [int]$Port, [int]$TimeoutSeconds = 90)
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    do {
        & $Podman run --rm --network $Network $Image netcheck $HostName --ports $Port --timeout 1 --json 2>$null | Out-Null
        if ($LASTEXITCODE -eq 0) { return $true }
        Start-Sleep -Seconds 2
    } while ((Get-Date) -lt $deadline)
    return $false
}

function Invoke-ToolTest {
    param([string]$Name, [string[]]$Arguments, [string[]]$Environment = @(), [string[]]$ExtraRunArguments = @())
    return Invoke-Test $Name {
        $run = @("run","--rm","--network",$Network) + $ExtraRunArguments
        foreach ($item in $Environment) { $run += @("-e",$item) }
        $run += $Image; $run += $Arguments
        & $Podman @run
    }
}

function Wait-Database {
    param([string[]]$Arguments, [string]$Password, [int]$TimeoutSeconds = 120)
    $deadline=(Get-Date).AddSeconds($TimeoutSeconds)
    do {
        & $Podman run --rm --network $Network -e "DB_PASSWORD=$Password" $Image @Arguments 2>$null | Out-Null
        if ($LASTEXITCODE -eq 0) { return $true }
        Start-Sleep -Seconds 3
    } while ((Get-Date) -lt $deadline)
    return $false
}

function Stop-Group {
    param([string[]]$Names)
    foreach ($name in $Names) { Remove-TestContainer $name }
}

try {
    # 厳密にこのテスト専用名だけを事前清掃する。
    $known = @("nettool-it-dns","nettool-it-http","nettool-it-iperf","nettool-it-protocols","nettool-it-redis","nettool-it-postgres","nettool-it-mariadb","nettool-it-ldap","nettool-it-kafka","nettool-it-snmp","nettool-it-nfs","nettool-it-web","nettool-it-mssql","nettool-it-oracle","nettool-it-k3s")
    foreach ($name in $known) { Remove-TestContainer $name }
    Remove-TestNetwork
    & $Podman network create --subnet 10.89.77.0/24 $Network | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "統合テスト用ネットワークを作成できませんでした。" }

    $serviceMount = $Services.Replace("\","/")
    Start-TestContainer "nettool-it-dns" @("--ip","10.89.77.53","-v","${serviceMount}:/tests:ro","docker.io/coredns/coredns:1.12.2","-conf","/tests/Corefile")
    Start-TestContainer "nettool-it-http" @($Image,"python3","-m","http.server","8081")
    Start-TestContainer "nettool-it-iperf" @($Image,"iperf3","-s")
    Start-TestContainer "nettool-it-protocols" @("-v","${serviceMount}:/tests:ro","--entrypoint","sh","docker.io/library/python:3.12-slim","-c","pip install --no-cache-dir grpcio grpcio-health-checking grpcio-reflection websockets >/tmp/pip.log && python /tests/protocol_servers.py")
    Start-TestContainer "nettool-it-redis" @("-e","REDIS_PASSWORD=RedisTest-2026!","docker.io/library/redis:8-alpine","redis-server","--requirepass","RedisTest-2026!")
    Start-TestContainer "nettool-it-postgres" @("-e","POSTGRES_DB=appdb","-e","POSTGRES_USER=appuser","-e","POSTGRES_PASSWORD=PgTest-2026!","docker.io/library/postgres:17-alpine")
    Start-TestContainer "nettool-it-mariadb" @("-e","MARIADB_DATABASE=appdb","-e","MARIADB_USER=appuser","-e","MARIADB_PASSWORD=MariaTest-2026!","-e","MARIADB_ROOT_PASSWORD=RootMaria-2026!","docker.io/library/mariadb:11.4")
    Start-TestContainer "nettool-it-ldap" @("docker.io/rroemhild/test-openldap:latest")
    Start-TestContainer "nettool-it-kafka" @("docker.io/redpandadata/redpanda:latest","redpanda","start","--overprovisioned","--smp","1","--memory","512M","--reserve-memory","0M","--node-id","0","--check=false","--kafka-addr","internal://0.0.0.0:9092","--advertise-kafka-addr","internal://nettool-it-kafka:9092")
    Start-TestContainer "nettool-it-snmp" @("-v","${serviceMount}:/tests:ro","--entrypoint","sh","docker.io/library/alpine:3.22","-c","apk add --no-cache net-snmp >/tmp/apk.log && snmpd -f -Lo -C -c /tests/snmpd.conf")
    # ユーザー空間NFSサーバーを試験基盤として起動する。検査対象イメージは非rootのまま。
    Start-TestContainer "nettool-it-nfs" @("docker.io/vasilev/nfs-ganesha:latest")

    Invoke-Test "サービス待受: DNS" { if (-not (Wait-Port "nettool-it-dns" 53 60)) { throw "DNS待受タイムアウト" } }
    Invoke-Test "サービス待受: HTTP" { if (-not (Wait-Port "nettool-it-http" 8081 60)) { throw "HTTP待受タイムアウト" } }
    Invoke-Test "サービス待受: gRPC" { if (-not (Wait-Port "nettool-it-protocols" 50051 180)) { throw "gRPC待受タイムアウト" } }
    Invoke-Test "サービス待受: WebSocket" { if (-not (Wait-Port "nettool-it-protocols" 8765 30)) { throw "WebSocket待受タイムアウト" } }
    Invoke-Test "サービス待受: Kafka" { if (-not (Wait-Port "nettool-it-kafka" 9092 120)) { throw "Kafka待受タイムアウト" } }
    # rroemhild/test-openldap は非rootユーザーで 10389/TCP を使用する。
    Invoke-Test "サービス待受: LDAP" { if (-not (Wait-Port "nettool-it-ldap" 10389 120)) { throw "LDAP待受タイムアウト" } }
    Invoke-Test "サービス待受: SNMPコンテナ" { & $Podman ps --filter name=nettool-it-snmp --filter status=running --format '{{.Names}}' | Select-String nettool-it-snmp | Out-Null; if ($LASTEXITCODE -ne 0) { throw "SNMP停止" } }
    Invoke-Test "サービス待受: NFS" { if (-not (Wait-Port "nettool-it-nfs" 2049 120)) { & $Podman logs nettool-it-nfs --tail 80; throw "NFS待受タイムアウト" } }

    Invoke-ToolTest "DNS: Podman --dnsとカスタムAレコード" @("dig","+short","custom.integration.test") @() @("--dns","10.89.77.53")
    Invoke-ToolTest "HTTP: httpcheck実サーバー" @("httpcheck","http://nettool-it-http:8081/","--json")
    Invoke-ToolTest "TCP: netcheck複数ポート" @("netcheck","nettool-it-protocols","--ports","50051,8765","--json")
    Invoke-ToolTest "gRPC: reflection一覧" @("grpcurl","-plaintext","nettool-it-protocols:50051","list")
    Invoke-ToolTest "gRPC: health RPC" @("grpcurl","-plaintext","-d","{}","nettool-it-protocols:50051","grpc.health.v1.Health/Check")
    Invoke-ToolTest "WebSocket: echo" @("sh","-c","printf 'hello`n' | websocat -1 ws://nettool-it-protocols:8765 | grep 'echo:hello'")
    Invoke-ToolTest "Redis: 認証PING" @("redis-cli","--no-auth-warning","-h","nettool-it-redis","PING") @("REDISCLI_AUTH=RedisTest-2026!")
    Invoke-ToolTest "Kafka: broker metadata" @("kcat","-b","nettool-it-kafka:9092","-L","-J")
    Invoke-ToolTest "LDAP: bindと検索" @("ldapsearch","-x","-LLL","-H","ldap://nettool-it-ldap:10389","-D","cn=admin,dc=planetexpress,dc=com","-w","GoodNewsEveryone","-b","dc=planetexpress,dc=com","(uid=leela)","dn")
    Invoke-ToolTest "SNMP: sysDescr取得" @("snmpget","-v2c","-c","public","nettool-it-snmp","1.3.6.1.2.1.1.1.0")
    Invoke-ToolTest "NFS: exportとlibnfs直接アクセス" @("nfscheck","nettool-it-nfs","--exports","--url","nfs://nettool-it-nfs/export","--path","/","--json")
    Invoke-ToolTest "iperf3: 実スループット" @("iperf3","-c","nettool-it-iperf","-t","1","-J")
    Invoke-ToolTest "nmap: HTTPポート検出" @("nmap","-Pn","-p","8081","nettool-it-http")
    Invoke-ToolTest "netcat: HTTPポート接続" @("nc","-vz","-w","3","nettool-it-http","8081")
    Invoke-ToolTest "TLS: 外部証明書検証" @("tlscheck","example.com","--port","443","--json")
    Invoke-ToolTest "WHOIS: 外部問い合わせ" @("whois","example.com")
    Invoke-ToolTest "netwatch: 1回記録" @("netwatch","nettool-it-http","--ports","8081","--count","1")

    $pgArgs=@("dbcheck","postgresql","--host","nettool-it-postgres","--database","appdb","--user","appuser","--query","SELECT current_database()","--json")
    $myArgs=@("dbcheck","mysql","--host","nettool-it-mariadb","--database","appdb","--user","appuser","--query","SELECT DATABASE()","--json")
    Invoke-Test "PostgreSQL: 起動・認証待ち" { if (-not (Wait-Database $pgArgs "PgTest-2026!" 120)) { throw "PostgreSQL準備タイムアウト" } }
    Invoke-ToolTest "PostgreSQL: dbcheck実クエリ" $pgArgs @("DB_PASSWORD=PgTest-2026!")
    Invoke-Test "MariaDB: 起動・認証待ち" { if (-not (Wait-Database $myArgs "MariaTest-2026!" 120)) { throw "MariaDB準備タイムアウト" } }
    Invoke-ToolTest "MariaDB: dbcheck実クエリ" $myArgs @("DB_PASSWORD=MariaTest-2026!")

    Start-TestContainer "nettool-it-web" @("--read-only","--tmpfs","/tmp:rw,mode=1777","--tmpfs","/work:rw,mode=0777","--cap-drop","ALL","--cap-add","NET_RAW","--cap-add","NET_ADMIN","-e","NETTOOL_WEB_TOKEN=IntegrationWebToken-2026!","-v","${serviceMount}:/tests:ro",$Image,"web")
    Invoke-Test "Webポータル: 許可メニュー実サービス診断" {
        if (-not (Wait-Port "nettool-it-web" 8080 60)) { throw "Web待受タイムアウト" }
        & $Podman exec -e NETTOOL_WEB_TOKEN=IntegrationWebToken-2026! nettool-it-web python3 /tests/web_api_integration.py
    }

    # 重量級DBは順次起動する。
    Start-TestContainer "nettool-it-mssql" @("-e","ACCEPT_EULA=Y","-e","MSSQL_PID=Developer","-e","MSSQL_SA_PASSWORD=SqlServerTest-2026!","mcr.microsoft.com/mssql/server:2022-latest")
    $msArgs=@("dbcheck","mssql","--host","nettool-it-mssql","--database","master","--user","sa","--query","SELECT @@VERSION","--json","--timeout","10")
    Invoke-Test "SQL Server: 起動・認証待ち" { if (-not (Wait-Database $msArgs "SqlServerTest-2026!" 180)) { & $Podman logs nettool-it-mssql --tail 50; throw "SQL Server準備タイムアウト" } }
    Invoke-ToolTest "SQL Server: FreeTDS/ODBC実クエリ" $msArgs @("DB_PASSWORD=SqlServerTest-2026!")
    Stop-Group @("nettool-it-mssql")

    if ($SkipOracle) { Add-Result "Oracle: 実クエリ" "skipped" 0 "-SkipOracle指定" }
    else {
        Start-TestContainer "nettool-it-oracle" @("-e","ORACLE_PASSWORD=OracleSystem-2026!","-e","APP_USER=appuser","-e","APP_USER_PASSWORD=OracleApp-2026!","docker.io/gvenzl/oracle-free:23-slim-faststart")
        $oraArgs=@("dbcheck","oracle","--host","nettool-it-oracle","--service","FREEPDB1","--user","appuser","--query","SELECT SYS_CONTEXT('USERENV','DB_NAME') FROM dual","--json","--timeout","10")
        Invoke-Test "Oracle Free: 起動・認証待ち" { if (-not (Wait-Database $oraArgs "OracleApp-2026!" 300)) { & $Podman logs nettool-it-oracle --tail 80; throw "Oracle準備タイムアウト" } }
        Invoke-ToolTest "Oracle Free: python-oracledb thin実クエリ" $oraArgs @("DB_PASSWORD=OracleApp-2026!")
        Stop-Group @("nettool-it-oracle")
    }

    if ($SkipKubernetes) { Add-Result "Kubernetes: kubectl/oc API" "skipped" 0 "-SkipKubernetes指定" }
    else {
        # Podman machineはrootlessのまま使用する。K3sエージェント（kubelet）だけを
        # 無効化し、実際のAPI Server/etcd/controllerでCLIの通信・認証を検証する。
        Start-TestContainer "nettool-it-k3s" @("--privileged","--hostname","nettool-it-k3s","docker.io/rancher/k3s:v1.33.1-k3s1","server","--disable-agent","--write-kubeconfig","/tmp/nettool-k3s.yaml","--disable","traefik","--disable","servicelb")
        $k3sReady = Invoke-Test "K3s: API起動" {
            if (-not (Wait-Port "nettool-it-k3s" 6443 240)) { & $Podman logs nettool-it-k3s --tail 100; throw "K3s API準備タイムアウト" }
            # 6443/TCPのlistenがkubeconfigの書込み完了より先になるため、ファイルも待つ。
            $configDeadline=(Get-Date).AddSeconds(60)
            do {
                & $Podman exec nettool-it-k3s test -s /tmp/nettool-k3s.yaml 2>$null
                if ($LASTEXITCODE -eq 0) { break }
                Start-Sleep -Seconds 1
            } while ((Get-Date) -lt $configDeadline)
            if ($LASTEXITCODE -ne 0) { & $Podman logs nettool-it-k3s --tail 100; throw "K3s kubeconfig生成タイムアウト" }
        }
        if ($k3sReady) {
            $kubeconfig = Join-Path $ReportDir "k3s.yaml"
            & $Podman cp "nettool-it-k3s:/tmp/nettool-k3s.yaml" $kubeconfig
            if ($LASTEXITCODE -ne 0) { throw "Kubeconfig取得失敗" }
            $content=Get-Content -Raw -LiteralPath $kubeconfig
            $content=$content.Replace("https://127.0.0.1:6443","https://nettool-it-k3s:6443")
            Set-Content -LiteralPath $kubeconfig -Value $content -Encoding ascii
            $kubeMount=$kubeconfig.Replace("\","/")
            Invoke-ToolTest "kubectl: K3s API get namespaces" @("kubectl","--kubeconfig","/work/kubeconfig","get","namespaces") @() @("-v","${kubeMount}:/work/kubeconfig:ro")
            Invoke-ToolTest "oc 4.20: K3s互換API get pods" @("oc","--kubeconfig","/work/kubeconfig","get","pods","-A") @() @("-v","${kubeMount}:/work/kubeconfig:ro")
            Invoke-ToolTest "oc 4.20: auth can-i" @("oc","--kubeconfig","/work/kubeconfig","auth","can-i","get","pods","--all-namespaces") @() @("-v","${kubeMount}:/work/kubeconfig:ro")
        }
    }
}
catch {
    Add-Result "統合テスト基盤" "failed" 0 $_.Exception.Message
}
finally {
    $finished=Get-Date
    $passed=@($Results | Where-Object status -eq "passed").Count
    $failed=@($Results | Where-Object status -eq "failed").Count
    $skipped=@($Results | Where-Object status -eq "skipped").Count
    $report=[ordered]@{
        startedAt=$StartedAt.ToString("o"); finishedAt=$finished.ToString("o"); durationSeconds=[math]::Round(($finished-$StartedAt).TotalSeconds,2)
        image=$Image; passed=$passed; failed=$failed; skipped=$skipped; results=$Results
    }
    $report | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $ReportPath -Encoding UTF8
    Write-Host "レポート: $ReportPath"
    Write-Host "成功=$passed 失敗=$failed スキップ=$skipped"
    if (-not $KeepResources) {
        foreach ($name in $Containers) { Remove-TestContainer $name }
        foreach ($name in $known) { Remove-TestContainer $name }
        Remove-TestNetwork
    }
    # 管理者資格情報を含む一時kubeconfigは、資源保持指定の有無にかかわらず残さない。
    foreach ($temporaryConfig in @("k3s.yaml","k3s-targeted.yaml")) {
        $temporaryPath=Join-Path $ReportDir $temporaryConfig
        if (Test-Path -LiteralPath $temporaryPath) { Remove-Item -LiteralPath $temporaryPath -Force }
    }
    if ($failed -gt 0) { exit 1 }
}
