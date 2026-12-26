# Local checks only. No model request and no persistent PATH changes.
[CmdletBinding()]
param([string]$CliPath, [switch]$AsObject)
$ErrorActionPreference = 'Stop'
# Native diagnostics can include full installation paths. Capture them locally.
$PSNativeCommandUseErrorActionPreference = $false
$failure = 'Cannot locate a verified local Codex CLI. Check the installation.'
try {
    $base = Join-Path $env:LOCALAPPDATA 'OpenAI\Codex\bin'
    $paths = if ($CliPath) {
        (Get-Item -LiteralPath $CliPath).FullName
    } else {
        if (Test-Path -LiteralPath $base) {
            Get-ChildItem -LiteralPath $base -Directory | ForEach-Object { Join-Path $_.FullName 'codex.exe' }
        }
        Get-Command codex.exe -All -CommandType Application -ErrorAction SilentlyContinue | ForEach-Object { $_.Source }
        # Antigravity may not inherit the Codex desktop process's private PATH.
        if (Get-Command Get-AppxPackage -ErrorAction SilentlyContinue) {
            Get-AppxPackage -Name OpenAI.Codex -ErrorAction SilentlyContinue | ForEach-Object {
                if ($_.InstallLocation) { Join-Path $_.InstallLocation 'app\resources\codex.exe' }
            }
        }
    }
    $failure = 'No signed OpenAI CLI >= 0.177.1 with the required flags. Check the installation and permissions.'
    $ready = foreach ($file in ($paths | Sort-Object -Unique)) {
        if (!(Test-Path -LiteralPath $file -PathType Leaf)) { continue }
        $sig = Get-AuthenticodeSignature -LiteralPath $file
        if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.GetNameInfo('SimpleName',$false) -notmatch '^OpenAI(?: |$)') { continue }
        $versionText = (& $file --version 2>$null | Out-String).Trim()
        if ($LASTEXITCODE -ne 0 -or $versionText -notmatch '^codex-cli (\d+\.\d+\.\d+)(-[\w.-]+)?$') { continue }
        $ver = [version]$Matches[1]
        $stable = !$Matches[2]
        if ($ver -lt [version]'0.177.1' -or (!$stable -and $ver -eq [version]'0.177.1')) { continue }
        $help = & $file exec --help 2>$null | Out-String
        if ($LASTEXITCODE -ne 0 -or ($help -notmatch '--no-subagents') -or ($help -notmatch '--ephemeral') -or ($help -notmatch '--json')) { continue }
        [pscustomobject]@{Path=$file;Version=$versionText;Stable=$stable;Core=$ver;Updated=(Get-Item -LiteralPath $file).LastWriteTimeUtc;Signer=$sig.SignerCertificate.GetNameInfo('SimpleName',$false)}
    }
    $cli = $ready | Sort-Object Stable,Core,Updated -Descending | Select-Object -First 1
    if (!$cli) { throw 'missing_cli' }
    $failure = 'Python 3.10+ is required. Select a local Python installation.'
    # Sidecar owns the interpreter selection. A standalone installation can still use PATH.
    $cfg = Join-Path $HOME '.gemini\config\sidecars\codex-research-resume\sidecar.json'
    if ($PSScriptRoot -and [IO.File]::Exists($cfg)) {
        $sidecar = [IO.File]::ReadAllText($cfg) | ConvertFrom-Json
        $exe = [string]$sidecar.command
        if ($exe -notmatch '^[A-Za-z]:\\.+\\python\.exe$' -or ![IO.File]::Exists($exe)) { throw 'invalid_sidecar_python' }
        $py = [pscustomobject]@{Source=$exe}
    } else {
        $py = Get-Command python.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1
    }
    if ($py.Source -match '\\WindowsApps\\') { throw 'windows_alias' }
    $pyVer = & $py.Source -I -B -S -c 'import sys; print(sys.version.split()[0]); sys.exit(sys.version_info < (3,10))' 2>$null
    if ($LASTEXITCODE -ne 0 -or $pyVer -notmatch '^\d+\.\d+\.\d+[\w.-]*$') { throw 'invalid_python' }
    $cli | Add-Member NoteProperty Python $py.Source
    $cli | Add-Member NoteProperty PythonVersion $pyVer
    # Trusted local callers need paths. Never print this object in a model-facing terminal.
    if ($AsObject) { return $cli }
    $failure = 'Check the local ChatGPT login. Do not paste credentials into chat.'
    # Windows PowerShell 5.1 may represent native stderr as a nonterminating error.
    $ErrorActionPreference = 'Continue'
    $loginText = (& $cli.Path login status 2>&1 | Out-String)
    $loginCode = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($loginCode -ne 0 -or $loginText -notmatch 'using chatgpt') { throw 'login_required' }
    [pscustomobject]@{
        Version = $cli.Version
        Stable = $cli.Stable
        Publisher = 'OpenAI'
        PythonVersion = $cli.PythonVersion
        Login = 'ChatGPT'
    } | Format-List
} catch {
    # Do not echo exception text, native output, paths, or command invocations.
    [Console]::Error.WriteLine($failure)
    exit 2
}
