# Cai dat SubBridge tren Windows: ./setup.ps1
# Dung uv de cai nhanh. May chua co uv thi tai vao thu muc .uv o day, chua co Python thi uv tu tai.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$uv = (Get-Command uv -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1).Source
if (-not $uv) {
    $uv = Join-Path $PSScriptRoot ".uv\uv.exe"
    if (-not (Test-Path -LiteralPath $uv)) {
        Write-Host "Dang tai uv..."
        $env:UV_UNMANAGED_INSTALL = Join-Path $PSScriptRoot ".uv"
        powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol = 'Tls12'; Invoke-RestMethod https://astral.sh/uv/0.14.0/install.ps1 | Invoke-Expression"
        if (-not (Test-Path -LiteralPath $uv)) { throw "Khong tai duoc uv. Kiem tra mang roi chay lai." }
    }
}
$fresh = -not (Test-Path .venv)
& $uv sync --locked
if ($LASTEXITCODE) {
    # Bo ban cai do dang, de lan mo sau cai lai tu dau.
    if ($fresh -and (Test-Path .venv)) { Remove-Item -Recurse -Force .venv }
    throw "Cai dat bi loi. Kiem tra mang roi chay lai."
}
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
Write-Host "Xong. Bam dup SubBridge.cmd de mo giao dien."
