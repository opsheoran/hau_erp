#Requires -RunAsAdministrator
<#
.SYNOPSIS
    Installs and starts CCS HAU ERP as a permanent, auto-starting Windows Service (HAUERP)
    behind IIS ARR at http://14.139.232.173/hauerp (with /hau_erp auto-redirecting to /hauerp/).

.DESCRIPTION
    Idempotent installer:
      1. Backs up C:\inetpub\wwwroot\web.config and ensures HAUERP IIS reverse-proxy rules exist.
      2. Stops any stray Python process listening on port 5012.
      3. Installs/updates the 'HAUERP' Windows Service using C:\nssm\win64\nssm.exe running
         C:\Python313\python.exe d:\hau_erp\run.py --waitress (48 Waitress threads, 64 DB pool).
      4. Configures automatic startup, auto-restart on crash, and 10 MB rotating logs in d:\hau_erp\logs\.
      5. Starts the service and verifies HTTP 200/302 responses via IIS!
#>

$ErrorActionPreference = 'Stop'

$ServiceName = 'HAUERP'
$AppDir      = 'd:\hau_erp'
$PythonExe   = 'C:\Python313\python.exe'
$NssmExe     = 'C:\nssm\win64\nssm.exe'
$WebConfig   = 'C:\inetpub\wwwroot\web.config'
$LogDir      = Join-Path $AppDir 'logs'
$Port        = 5012

Write-Host '================================================================' -ForegroundColor Cyan
Write-Host '  CCS HAU ERP - Permanent IIS + NSSM Windows Service Installer  ' -ForegroundColor Cyan
Write-Host '================================================================' -ForegroundColor Cyan

if (-not (Test-Path $PythonExe)) { throw "Python not found at $PythonExe" }
if (-not (Test-Path $NssmExe))   { throw "NSSM not found at $NssmExe" }
if (-not (Test-Path $AppDir))    { throw "App directory not found at $AppDir" }
if (-not (Test-Path $LogDir))    { New-Item -ItemType Directory -Path $LogDir -Force | Out-Null }

# 1. Ensure IIS web.config has HAUERP rules (with timestamped backup)
Write-Host "`n[1/5] Checking IIS web.config ($WebConfig)..." -ForegroundColor Yellow
if (Test-Path $WebConfig) {
    $raw = Get-Content -Path $WebConfig -Raw -Encoding UTF8
    if ($raw -notmatch 'name="Proxy HAUERP"') {
        $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
        $bak = "$WebConfig.$stamp.bak"
        Copy-Item -Path $WebConfig -Destination $bak -Force
        Write-Host "  Backed up web.config to $bak" -ForegroundColor Gray

        [xml]$xml = $raw
        $rulesNode = $xml.SelectSingleNode('/configuration/system.webServer/rewrite/rules')
        if (-not $rulesNode) { throw 'Could not locate <rewrite><rules> in web.config' }

        $rulesFrag = $xml.CreateDocumentFragment()
        $rulesFrag.InnerXml = @"
        <!-- CCS HAU ERP (d:\hau_erp, Waitress WSGI Windows Service on port $Port) -->
        <rule name="HAUERP Alias Underscore" stopProcessing="true">
          <match url="^hau_erp(?:/(.*))?$" ignoreCase="true" />
          <action type="Redirect" url="hauerp/{R:1}" redirectType="Found" />
        </rule>
        <rule name="HAUERP No Slash" stopProcessing="true">
          <match url="^hauerp$" ignoreCase="true" />
          <action type="Redirect" url="hauerp/" redirectType="Permanent" />
        </rule>
        <rule name="Proxy HAUERP" stopProcessing="true">
          <match url="^hauerp/(.*)" ignoreCase="true" />
          <action type="Rewrite" url="http://127.0.0.1:$Port/hauerp/{R:1}" />
        </rule>
"@
        $rulesNode.AppendChild($rulesFrag) | Out-Null

        if (-not $xml.SelectSingleNode("/configuration/location[@path='hauerp']")) {
            $locFrag = $xml.CreateDocumentFragment()
            $locFrag.InnerXml = @"
  <!-- CCS HAU ERP: Allow up to 60 MB uploads (question papers, SAR/ACR PDFs, backups) -->
  <location path="hauerp">
    <system.webServer>
      <security>
        <requestFiltering>
          <requestLimits maxAllowedContentLength="62914560" />
        </requestFiltering>
      </security>
    </system.webServer>
  </location>
"@
            $xml.configuration.AppendChild($locFrag) | Out-Null
        }

        $settings = New-Object System.Xml.XmlWriterSettings
        $settings.Indent = $true
        $settings.IndentChars = '  '
        $settings.Encoding = New-Object System.Text.UTF8Encoding($false)
        $writer = [System.Xml.XmlWriter]::Create($WebConfig, $settings)
        $xml.Save($writer)
        $writer.Close()
        Write-Host '  Added HAUERP proxy rules + 60 MB upload limit to web.config.' -ForegroundColor Green
    } else {
        Write-Host '  HAUERP proxy rules already present in web.config (unchanged).' -ForegroundColor Green
    }
}

# 2. Stop existing HAUERP service (if upgrading) and free port 5012
Write-Host "`n[2/5] Stopping any existing HAUERP service or dev process on port $Port..." -ForegroundColor Yellow
$existingSvc = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
if ($existingSvc) {
    if ($existingSvc.Status -ne 'Stopped') {
        & $NssmExe stop $ServiceName | Out-Null
        Start-Sleep -Seconds 2
    }
}

$listeners = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($listeners) {
    $pids = $listeners | Select-Object -ExpandProperty OwningProcess -Unique
    foreach ($p in $pids) {
        if ($p -gt 4) {
            Write-Host "  Stopping process PID $p holding port $Port..." -ForegroundColor Gray
            Stop-Process -Id $p -Force -ErrorAction SilentlyContinue
        }
    }
    Start-Sleep -Seconds 1
}

# 3. Install / Configure NSSM Windows Service
Write-Host "`n[3/5] Installing & configuring Windows Service '$ServiceName'..." -ForegroundColor Yellow
if (-not $existingSvc) {
    & $NssmExe install $ServiceName $PythonExe "`"$AppDir\run.py`" --waitress"
    if ($LASTEXITCODE -ne 0) { throw "nssm install failed with exit code $LASTEXITCODE" }
} else {
    & $NssmExe set $ServiceName Application $PythonExe | Out-Null
    & $NssmExe set $ServiceName AppParameters "`"$AppDir\run.py`" --waitress" | Out-Null
}

& $NssmExe set $ServiceName AppDirectory $AppDir | Out-Null
& $NssmExe set $ServiceName DisplayName 'CCS HAU ERP (Waitress WSGI)' | Out-Null
& $NssmExe set $ServiceName Description 'CCS Haryana Agricultural University ERP running on Waitress WSGI behind IIS (/hauerp)' | Out-Null
& $NssmExe set $ServiceName Start SERVICE_AUTO_START | Out-Null
& $NssmExe set $ServiceName AppExit Default Restart | Out-Null
& $NssmExe set $ServiceName AppRestartDelay 3000 | Out-Null
& $NssmExe set $ServiceName AppStopMethodSkip 0 | Out-Null
& $NssmExe set $ServiceName AppStopMethodConsole 5000 | Out-Null

# Production Waitress & DB Pool environment (overrides .env DEBUG=True)
& $NssmExe set $ServiceName AppEnvironmentExtra `
    'DEBUG=false' `
    'USE_WAITRESS=true' `
    'HOST=0.0.0.0' `
    "PORT=$Port" `
    'WAITRESS_THREADS=48' `
    'WAITRESS_CONN_LIMIT=2000' `
    'WAITRESS_BACKLOG=2048' `
    'DB_POOL_SIZE=64' `
    'APP_PREFIX=/hauerp' `
    'PYTHONPATH=C:\Users\HP\AppData\Roaming\Python\Python313\site-packages' `
    'PYTHONUNBUFFERED=1' | Out-Null

# Rotating stdout/stderr logs (10 MB max per file)
& $NssmExe set $ServiceName AppStdout (Join-Path $LogDir 'service_stdout.log') | Out-Null
& $NssmExe set $ServiceName AppStderr (Join-Path $LogDir 'service_stderr.log') | Out-Null
& $NssmExe set $ServiceName AppRotateFiles 1 | Out-Null
& $NssmExe set $ServiceName AppRotateOnline 1 | Out-Null
& $NssmExe set $ServiceName AppRotateBytes 10485760 | Out-Null

# 4. Start Service
Write-Host "`n[4/5] Starting '$ServiceName' service..." -ForegroundColor Yellow
& $NssmExe start $ServiceName
Start-Sleep -Seconds 4

$svc = Get-Service -Name $ServiceName
Write-Host "  Service Status: $($svc.Status) (StartType: $($svc.StartType))" -ForegroundColor Green
if ($svc.Status -ne 'Running') {
    throw "Service '$ServiceName' did not reach Running state. Check $LogDir\service_stderr.log"
}

# 5. Live HTTP Verification through IIS
Write-Host "`n[5/5] Verifying live HTTP endpoints through IIS..." -ForegroundColor Yellow
$checks = @(
    @{ Name = 'Waitress Direct';    Url = "http://127.0.0.1:$Port/auth/splash";         Expect = 200 },
    @{ Name = 'IIS /hauerp/splash'; Url = 'http://127.0.0.1/hauerp/auth/splash';        Expect = 200 },
    @{ Name = 'IIS /hauerp/logo';   Url = 'http://127.0.0.1/hauerp/static/images/logo.png'; Expect = 200 },
    @{ Name = 'IIS /hau_erp alias'; Url = 'http://127.0.0.1/hau_erp';                   Expect = 302 }
)

foreach ($chk in $checks) {
    try {
        $req = [System.Net.HttpWebRequest]::Create($chk.Url)
        $req.AllowAutoRedirect = $false
        $req.Timeout = 10000
        $resp = $req.GetResponse()
        $code = [int]$resp.StatusCode
        $loc  = $resp.Headers['Location']
        $resp.Close()
    } catch [System.Net.WebException] {
        if ($_.Exception.Response) {
            $code = [int]$_.Exception.Response.StatusCode
            $loc  = $_.Exception.Response.Headers['Location']
        } else {
            $code = 0
            $loc  = $_.Exception.Message
        }
    }
    $color = if ($code -eq $chk.Expect) { 'Green' } else { 'Red' }
    Write-Host ("  [{0}] {1} -> HTTP {2} {3}" -f $(if ($code -eq $chk.Expect) {'PASS'} else {'FAIL'}), $chk.Name, $code, $loc) -ForegroundColor $color
}

Write-Host "`n================================================================" -ForegroundColor Cyan
Write-Host '  DONE! CCS HAU ERP is now running permanently on IIS:' -ForegroundColor Green
Write-Host '    Primary URL : http://14.139.232.173/hauerp/' -ForegroundColor White
Write-Host '    Alias URL   : http://14.139.232.173/hau_erp  (auto-redirects)' -ForegroundColor White
Write-Host '    Student URL : http://14.139.232.173/hauerp/student/login' -ForegroundColor White
Write-Host "    Logs Folder : $LogDir" -ForegroundColor Gray
Write-Host '================================================================' -ForegroundColor Cyan
