[CmdletBinding()]
param(
    [string]$Image = "localhost/network-toolbox:latest",
    [ValidateSet("auto", "podman", "docker")]
    [string]$Engine = "auto",
    [switch]$ExportOci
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

if ($Engine -eq "podman") {
    & $EngineCommand build --format oci --pull -t $Image .
} else {
    & $EngineCommand build --pull -t $Image .
}
if ($LASTEXITCODE -ne 0) { throw "イメージのビルドに失敗しました。" }

if ($ExportOci) {
    New-Item -ItemType Directory -Force -Path artifacts | Out-Null
    $archive = Join-Path (Resolve-Path artifacts) "network-toolbox.oci.tar"
    if ($Engine -eq "podman") {
        & $EngineCommand save --format oci-archive -o $archive $Image
    } else {
        & $EngineCommand image save -o $archive $Image
        Write-Warning "DockerではDocker archive形式になります。厳密なOCI archiveが必要な場合は、skopeo copy docker-daemon:$Image oci-archive:$archiveを使用してください。"
    }
    if ($LASTEXITCODE -ne 0) { throw "イメージのエクスポートに失敗しました。" }
    $digest = (Get-FileHash -Algorithm SHA256 -LiteralPath $archive).Hash.ToLowerInvariant()
    Set-Content -LiteralPath "$archive.sha256" -Encoding ascii -NoNewline `
        -Value "$digest  network-toolbox.oci.tar`n"
    Write-Host "出力先: $archive"
    Write-Host "SHA256: $digest"
}

Write-Host "ビルド完了: $Image"
