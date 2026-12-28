# Run manually on Windows. Only reloads the existing local read-only phone backend.
[CmdletBinding()]
param([switch]$Apply)
$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$listeners = @(Get-NetTCPConnection -State Listen -LocalAddress 127.0.0.1 -LocalPort 18899)
if ($listeners.Count -ne 1) { throw 'Expected one local phone listener on 127.0.0.1:18899.' }
$listenerId = [int]$listeners[0].OwningProcess
$process = Get-Process -Id $listenerId
$owner = Get-CimInstance -ClassName Win32_Process -Filter "ProcessId=$listenerId"
if ($process.ProcessName -notin 'pythonw','python' -or $process.Path -ne $owner.ExecutablePath) {
    throw 'Unexpected process, leaving it running.'
}
$pattern = '(?i)(?:^|\s)-m\s+controller\.phone_access\s+--host\s+"?([a-z0-9-]+\.[a-z0-9-]+\.ts\.net(?::8443|:10000)?)"?\s*$'
if ($owner.CommandLine -notmatch $pattern) { throw 'Unexpected phone command, leaving it running.' }
$dnsName = $Matches[1]
$interpreter = Join-Path (Split-Path -Parent $process.Path) 'python.exe'
$check = 'import sys;sys.path.insert(0,sys.argv[1]);from controller import publish_phone as p;p.phone.application(sys.argv[2],p.phone.read_password());p.verify_local(sys.argv[2])'
& $interpreter -EsB -c $check $repoRoot $dnsName
if ($LASTEXITCODE -ne 0) { throw 'Phone preflight failed, leaving it running.' }
if (-not $Apply) { Write-Output 'Verified phone backend. Use -Apply to reload it.'; return }
$start = 'import sys;sys.path.insert(0,sys.argv[1]);from controller import publish_phone as p;p.start_backend(sys.argv[2]);p.verify_local(sys.argv[2])'
if ($process.HasExited) { throw 'The phone process changed.' }
Stop-Process -InputObject $process -ErrorAction Stop
if (-not $process.WaitForExit(5000)) { throw 'Timed out waiting for the old backend.' }
& $interpreter -EsB -c $start $repoRoot $dnsName
if ($LASTEXITCODE -ne 0) { throw 'Could not restart the phone backend. Check the phone launcher.' }
Write-Output 'Phone backend reloaded. Sign in again on your phone with the same password.'
