$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$root = Split-Path -Parent $PSScriptRoot
$logDir = Join-Path $root 'logs'
if (-not (Test-Path -LiteralPath $logDir)) { New-Item -ItemType Directory -Path $logDir | Out-Null }
$outLog = Join-Path $logDir 'server_out.log'
$errLog = Join-Path $logDir 'server_err.log'
$url = 'http://127.0.0.1:5000'

function Find-FlaskPython {
    $candidates = @(
        (Join-Path $root '.venv\Scripts\python.exe'),
        (Join-Path $env:USERPROFILE 'miniconda3\python.exe'),
        (Join-Path $env:USERPROFILE 'anaconda3\python.exe'),
        (Join-Path (Split-Path -Parent $root) 'ai-board-assistant\.venv\Scripts\python.exe')
    )
    $fromPath = Get-Command python -All -ErrorAction SilentlyContinue | ForEach-Object { $_.Source }
    $candidates += $fromPath

    foreach ($exe in ($candidates | Select-Object -Unique)) {
        if (-not $exe -or -not (Test-Path -LiteralPath $exe)) { continue }
        try {
            & $exe -c "import flask, numpy" 2>$null
            if ($LASTEXITCODE -eq 0) { return $exe }
        } catch {}
    }
    return $null
}

function Find-AppBrowser {
    $browsers = @(
        "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
        "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
        "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe",
        "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe",
        "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"
    )
    foreach ($b in $browsers) {
        if (Test-Path -LiteralPath $b) { return $b }
    }
    return $null
}

$py = Find-FlaskPython
if (-not $py) {
    Write-Host "[오류] flask가 설치된 Python을 찾지 못했습니다." -ForegroundColor Red
    Write-Host "PowerShell에서 'pip install -r requirements.txt'를 실행해 주세요." -ForegroundColor Yellow
    Write-Host "`n아무 키나 누르면 창을 닫습니다..."
    $null = [Console]::ReadKey($true)
    exit 1
}

# 이미 5000번 포트에 떠 있는 서버가 있으면 정리
$existing = Get-NetTCPConnection -LocalPort 5000 -State Listen -ErrorAction SilentlyContinue
if ($existing) {
    Write-Host "기존 5000번 포트 서버(PID: $($existing[0].OwningProcess))를 정리하고 새로 시작합니다..." -ForegroundColor Yellow
    $existing | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Milliseconds 500
}

$env:PYTHONUTF8 = '1'
$serverProc = Start-Process -FilePath $py -ArgumentList 'app.py' -WorkingDirectory $root -WindowStyle Hidden -PassThru -RedirectStandardOutput $outLog -RedirectStandardError $errLog
$browserProc = $null

try {
    Write-Host "정글 AI 게시판 서버를 시작하는 중..." -ForegroundColor Cyan
    $ready = $false
    for ($i = 0; $i -lt 40; $i++) {
        if ($serverProc.HasExited) { break }
        $listen = Get-NetTCPConnection -LocalPort 5000 -State Listen -ErrorAction SilentlyContinue
        if ($listen) { $ready = $true; break }
        Start-Sleep -Milliseconds 250
    }

    if (-not $ready) {
        Write-Host "`n[오류] 서버 시작에 실패했습니다." -ForegroundColor Red
        if (Test-Path -LiteralPath $errLog) { Get-Content -LiteralPath $errLog -Encoding UTF8 -Tail 20 }
        Write-Host "`n아무 키나 누르면 창을 닫습니다..."
        $null = [Console]::ReadKey($true)
        exit 1
    }

    $browserExe = Find-AppBrowser
    if ($browserExe) {
        # 전용 프로필 폴더로 실행: 기존 크롬 창들과 완전히 분리되어 이 전용 창만 추적·종료 가능
        $profileDir = Join-Path $env:LOCALAPPDATA 'JungleAIBoardChrome'
        $browserArgs = @(
            "--app=$url",
            "--user-data-dir=$profileDir",
            "--window-size=1280,860",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-extensions"
        )
        $browserProc = Start-Process -FilePath $browserExe -ArgumentList $browserArgs -PassThru
    } else {
        Start-Process $url
    }

    Clear-Host
    Write-Host "====================================================" -ForegroundColor Green
    Write-Host "  정글 AI 게시판 전용 앱 실행 중" -ForegroundColor Green
    Write-Host "  주소  : $url" -ForegroundColor White
    Write-Host "  서버  : PID $($serverProc.Id)" -ForegroundColor DarkGray
    if ($browserProc) {
        Write-Host "  전용창: PID $($browserProc.Id) (기존 크롬과 독립 실행)" -ForegroundColor DarkGray
    }
    Write-Host "====================================================" -ForegroundColor Green
    Write-Host ""
    Write-Host "종료 방법 (둘 중 아무거나):" -ForegroundColor Yellow
    Write-Host "  1) 크롬 전용 창을 닫으면 서버와 이 창이 자동 종료됩니다." -ForegroundColor White
    Write-Host "  2) 여기서 아무 키나 누르면 크롬 전용 창과 서버가 함께 닫힙니다." -ForegroundColor White

    # 양방향 감지 루프: 전용 창 닫힘 OR 아무 키 입력 시 즉시 둘 다 종료
    while ($true) {
        if ($browserProc -and $browserProc.HasExited) { break }
        if ($serverProc.HasExited) { break }
        if ([Console]::KeyAvailable) {
            $null = [Console]::ReadKey($true)
            break
        }
        Start-Sleep -Milliseconds 200
    }
}
finally {
    if ($browserProc -and -not $browserProc.HasExited) {
        & taskkill /PID $browserProc.Id /T /F 2>$null | Out-Null
    }
    if ($serverProc -and -not $serverProc.HasExited) {
        & taskkill /PID $serverProc.Id /T /F 2>$null | Out-Null
    }
    Write-Host "`n전용 창과 서버를 모두 깔끔하게 종료했습니다." -ForegroundColor Cyan
}