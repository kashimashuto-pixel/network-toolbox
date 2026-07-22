[CmdletBinding()]
param(
    [string]$Image = "localhost/network-toolbox:latest",
    [ValidateSet("auto", "podman", "docker")]
    [string]$Engine = "auto"
)

$ErrorActionPreference = "Stop"
$PodmanUserPath = Join-Path $env:LOCALAPPDATA "Programs\Podman\podman.exe"
if ($Engine -eq "auto") {
    if ((Get-Command podman -ErrorAction SilentlyContinue) -or (Test-Path -LiteralPath $PodmanUserPath)) { $Engine = "podman" }
    elseif (Get-Command docker -ErrorAction SilentlyContinue) { $Engine = "docker" }
    else { throw "PodmanまたはDockerが見つかりません。インストール状況とPATHを確認してください。" }
}
$EngineCommand = $Engine
if ($Engine -eq "podman" -and -not (Get-Command podman -ErrorAction SilentlyContinue) -and (Test-Path -LiteralPath $PodmanUserPath)) {
    $EngineCommand = $PodmanUserPath
}

$commands = @(
    @("id"),
    @("curl", "--fail", "--silent", "--show-error", "https://example.com/"),
    @("tracepath", "-m", "2", "127.0.0.1"),
    @("tcpdump", "--version"),
    @("mount.nfs", "--version"),
    @("showmount", "--version"),
    @("python3", "-c", "import psycopg2, pymysql, pyodbc, oracledb, sqlalchemy, requests, dns, yaml, libnfs; print('Pythonライブラリ import: OK')"),
    @("odbcinst", "-q", "-d"),
    @("grpcurl", "-version"),
    @("kubectl", "version", "--client"),
    @("oc", "version", "--client"),
    @("python3", "-c", "files=['/opt/network-toolbox-web/server.py','/usr/local/bin/httpcheck','/usr/local/bin/tlscheck','/usr/local/bin/netwatch','/usr/local/bin/nfscheck']; [compile(open(f, encoding='utf-8').read(), f, 'exec') for f in files]; print('Python構文: OK')"),
    @("network-toolbox", "tools"),
    @("dbcheck"),
    @("netcheck"),
    @("httpcheck"),
    @("tlscheck"),
    @("netwatch"),
    @("nfscheck", "--help"),
    @("dbcheck", "sqlite", "--database", ":memory:", "--json"),
    @("netcheck", "example.com", "--ports", "80,443", "--json")
)

foreach ($command in $commands) {
    Write-Host "テスト: $($command -join ' ')"
    & $EngineCommand run --rm $Image @command
    if ($LASTEXITCODE -ne 0) { throw "テストに失敗しました: $($command -join ' ')" }
}

Write-Host "テスト: NET_RAWを付与した非root ping"
& $EngineCommand run --rm --security-opt no-new-privileges --cap-drop ALL --cap-add NET_RAW $Image ping -c 1 127.0.0.1
if ($LASTEXITCODE -ne 0) { throw "pingのcapabilityテストに失敗しました。" }

Write-Host "テスト: NET_RAWとNET_ADMINを付与した非root tcpdump"
& $EngineCommand run --rm --security-opt no-new-privileges --cap-drop ALL --cap-add NET_RAW --cap-add NET_ADMIN $Image `
    sh -c 'tcpdump -ni any -c 1 icmp >/tmp/capture.log 2>&1 & capture_pid=$!; sleep 1; ping -c 1 127.0.0.1 >/dev/null; wait "$capture_pid"; cat /tmp/capture.log'
if ($LASTEXITCODE -ne 0) { throw "tcpdumpのパケットキャプチャテストに失敗しました。" }

Write-Host "テスト: 認証付きWeb API"
$webContainer = "network-toolbox-web-test-$PID"
$clientCode = @'
import json, urllib.request, urllib.error
url = "http://127.0.0.1:8080/api/check"
data = json.dumps({"tool": "ipcalc", "cidr": "192.0.2.10/24"}).encode()
try:
    urllib.request.urlopen(urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}))
    raise RuntimeError("未認証要求が受理されました。")
except urllib.error.HTTPError as exc:
    assert exc.code == 401, exc.code
request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", "Authorization": "Bearer test-token"})
result = json.load(urllib.request.urlopen(request))
print(json.dumps(result, ensure_ascii=False, indent=2))
assert result["success"]
'@
$clientBase64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($clientCode))
try {
    & $EngineCommand run -d --name $webContainer --read-only `
        --tmpfs /tmp:rw,mode=1777 --tmpfs /work:rw,mode=0777 `
        --cap-drop ALL --cap-add NET_RAW --cap-add NET_ADMIN `
        -e NETTOOL_WEB_TOKEN=test-token $Image web | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Webコンテナを起動できませんでした。" }
    Start-Sleep -Seconds 2
    & $EngineCommand exec $webContainer python3 -c "import base64;exec(base64.b64decode('$clientBase64'))"
    if ($LASTEXITCODE -ne 0) { throw "Web APIテストに失敗しました。" }
}
finally {
    & $EngineCommand rm -f $webContainer 2>$null | Out-Null
}
