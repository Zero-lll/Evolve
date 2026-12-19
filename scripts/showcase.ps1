# Local-only demo. Uses a dedicated DB and never modifies the developer database.
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$python = Join-Path $root '.venv/Scripts/python.exe'
if (-not $env:DATABASE_URL) { throw 'Set DATABASE_URL to your loopback evolve_showcase database first.' }
$db = [uri]$env:DATABASE_URL.Replace('postgresql+asyncpg','http')
if ($db.Host -ne '127.0.0.1' -or $db.AbsolutePath -ne '/evolve_showcase' -or $db.Query) {
    throw 'Expected 127.0.0.1 and database evolve_showcase.'
}
$env:PYTHONPATH = "$root\backend;$root"
$env:PYTHONUTF8 = '1'
$env:SECRET_KEY = & $python -c 'import secrets; print(secrets.token_hex(32))'
$env:EVOLVE_ANALYTICS = 'true'
$env:EVOLVE_SYNTHETIC = 'true'
$env:EVOLVE_PLAN_PROPOSALS = 'true'
$env:AGENT_ASYNC_WORKER_ENABLED = 'false'
$env:EVOLVE_MODELS = Join-Path $root '.venv/models'
$env:DEEPSEEK_API_KEY = ''
$env:EMBEDDING_API_KEY = ''
$env:WECHAT_APP_SECRET = ''
$web = Join-Path $root '.venv/showcase'
if ($env:EVOLVE_SHOWCASE_PORT -eq '18130') {
    $web = Join-Path $root '.venv/h5v3-local'
    if (-not (Test-Path -LiteralPath (Join-Path $web 'index.html'))) { throw 'Build V3 H5 for port 18130 first.' }
}
if (Test-Path -LiteralPath (Join-Path $web 'index.html')) {
    $env:EVOLVE_H5_DIR = $web
} else {
    $env:EVOLVE_H5_DIR = Join-Path $root 'miniapp/dist'
}
Push-Location (Join-Path $root 'backend')
try {
    & $python -m scripts.evolve_showcase
    if ($LASTEXITCODE) { throw 'Showcase startup failed.' }
} finally {
    Pop-Location
}
