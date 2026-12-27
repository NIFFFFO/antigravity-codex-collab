# Use -File with an external PowerShell process. All input files are UTF-8.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Project,
    [Parameter(Mandatory)][string]$TaskFile,
    [ValidateSet('review','research','implement')][string]$Mode='review',
    [ValidateNotNullOrEmpty()][string]$Model,
    [ValidateNotNullOrEmpty()][string]$Effort,
    [ValidateSet('low','medium','high','xhigh','max')][string]$SuggestedEffort,
    [ValidateSet('ultra','persistent')][string]$UserNamedMode,
    [string]$CliPath,
    [ValidateRange(30,7200)][int]$TimeoutSec=900,
    [switch]$AllowNonGit,
    [switch]$Authorized,
    [switch]$PrivacyChecked,
    [ValidateSet('unknown','exhausted','rate_limited')][string]$QuotaState='unknown',
    [ValidateSet('independent','core','assigned','crosscheck','dependent')][string]$TaskRole='core',
    [switch]$CodexOnly,
    [string]$ConversationId,
    [string]$ResumeCheckpoint,
    [ValidatePattern('^[0-9a-f]{64}$')][string]$BaselineFingerprint,
    [switch]$Audit,
    [switch]$CheckUsage,
    [switch]$QueueIfBlocked,
    [switch]$Run
)
$ErrorActionPreference = 'Stop'
if ($Run -or $CheckUsage -or $QueueIfBlocked -or $ResumeCheckpoint) {
    $state = Join-Path $env:LOCALAPPDATA 'CodexResearchCollab\collab-state-v1\collaboration.mode'
    if (![IO.File]::Exists($state) -or [IO.File]::ReadAllText($state) -cnotin @('on','both')) {
        [Console]::Error.WriteLine('Collaboration is off. Use the desktop AI switch first.')
        exit 2
    }
}
if ($env:CODEX_COLLAB_WORKER) { [Console]::Error.WriteLine('Nested delegation is prohibited.'); exit 2 }
if (($Run -or $CheckUsage) -and (!$Authorized -or !$PrivacyChecked)) { [Console]::Error.WriteLine('Pre-existing authorization and privacy review required.'); exit 2 }
$cli = & "$PSScriptRoot\check-codex.ps1" -AsObject -CliPath $CliPath
if (!$cli) { exit 2 }
$items = @('-I','-B','-S','-X','utf8',"$PSScriptRoot\dispatch.py",'--cli',$cli.Path,'--project',$Project,'--task',$TaskFile,'--mode',$Mode.ToLowerInvariant(),'--timeout',$TimeoutSec)
if ($Model) { $items += @('--model',$Model.ToLowerInvariant()) }
if ($SuggestedEffort) { $items += @('--suggested-effort',$SuggestedEffort.ToLowerInvariant()) }
if ($UserNamedMode) { $items += @('--user-named-mode',$UserNamedMode.ToLowerInvariant()) }
if ($Effort) { $items += @('--effort',$Effort.ToLowerInvariant()) }
if ($AllowNonGit) { $items += '--allow-non-git' }
$items += @('--quota-state',$QuotaState.ToLowerInvariant())
$items += @('--task-role',$TaskRole.ToLowerInvariant())
if ($CodexOnly) { $items += '--codex-only' }
if ($ConversationId) { $items += @('--conversation-id',$ConversationId) }
if ($ResumeCheckpoint) { $items += @('--resume-checkpoint',$ResumeCheckpoint) }
if ($Audit) { $items += '--audit' }
if ($BaselineFingerprint) { $items += @('--baseline-fingerprint',$BaselineFingerprint) }
if ($QueueIfBlocked) { $items += '--queue-if-blocked' }
if ($CheckUsage) { $items += '--check-usage' }
if ($Run) { $items += '--run' }
if ($Run -or $CheckUsage) { $items += @('--authorized','--privacy-checked') }
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
& $cli.Python @items
exit $LASTEXITCODE
