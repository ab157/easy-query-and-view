# Run from PowerShell with Docker Desktop running. Does not expose PostgreSQL.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (!(Test-Path -LiteralPath .env)) {
    $vars = foreach ($key in 'PG_OWNER_PASSWORD','QC_PASSWORD','ADMIN_TOKEN') {
        $key + '=' + [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
    }
    $vars | Set-Content -Encoding ascii .env
}
docker compose up --build -d
if ($LASTEXITCODE -ne 0) { throw 'Start Docker Desktop, then run this script again.' }
Write-Host 'Open http://127.0.0.1:8090 after startup. The private Operations token is in .env.'
