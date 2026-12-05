param([Parameter(Mandatory)][string]$WorkDir)
$ErrorActionPreference = 'Stop'
$testRoot = Join-Path ([IO.Path]::GetFullPath($WorkDir)) ('snapshots-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $testRoot | Out-Null
$scripts = Join-Path $PSScriptRoot '../scripts'
$snapshot = Join-Path $scripts 'snapshot-dst-source.ps1'
$compare = Join-Path $scripts 'compare-dst-snapshots.ps1'
$oldRoot = Join-Path $testRoot 'synthetic-old'
$newRoot = Join-Path $testRoot 'synthetic-new'
$oldPath = Join-Path $testRoot 'old.json'
$newPath = Join-Path $testRoot 'new.json'
$reportPath = Join-Path $testRoot 'report.json'
$script:checks = 0
function Assert($condition, $message) {
    $script:checks++
    if (-not $condition) { throw $message }
}
function Reject([scriptblock]$Action, [string]$Message) {
    $failed = $false
    try { & $Action | Out-Null } catch { $failed = $true }
    Assert $failed $Message
}
foreach ($root in @($oldRoot, $newRoot)) {
    New-Item -ItemType Directory -Path (Join-Path $root 'components') -Force | Out-Null
    Set-Content -LiteralPath (Join-Path $root 'main.lua') -Value 'function Start() end' -Encoding UTF8
}
Set-Content -LiteralPath (Join-Path $oldRoot 'components/removed.lua') -Value 'local Old = function() end' -Encoding UTF8
Set-Content -LiteralPath (Join-Path $newRoot 'components/added.lua') -Value 'local New = function() end' -Encoding UTF8
Add-Content -LiteralPath (Join-Path $newRoot 'main.lua') -Value 'Changed = function() end' -Encoding UTF8
& $snapshot -Root $oldRoot -OutputPath $oldPath | Out-Null
& $snapshot -Root $newRoot -OutputPath $newPath | Out-Null
$old = Get-Content -LiteralPath $oldPath -Raw | ConvertFrom-Json
$new = Get-Content -LiteralPath $newPath -Raw | ConvertFrom-Json
Assert ($old.schema_version -eq 2 -and $old.source_root -ceq 'data/scripts') 'Snapshot must contain only a logical source root.'
Assert ($old.file_count -eq 2 -and $old.files.Count -eq 2) 'Snapshot must preserve every relative file record.'
Assert (@($old.files | Where-Object path -eq 'components/removed.lua')[0].functions -contains 'Old') 'Assigned Lua function index must remain supported.'
$changes = @(& $compare -OldSnapshot $oldPath -NewSnapshot $newPath)
Assert ($changes.Count -eq 3) 'Schema 2 comparison without roots must work without writing a report.'
Assert (@($changes | Where-Object Status -eq 'Changed').Count -eq 1) 'Changed file must be retained.'
& $compare -OldSnapshot $oldPath -NewSnapshot $newPath -OutputPath $reportPath -OldSourceRoot $oldRoot -NewSourceRoot $newRoot | Out-Null
$report = Get-Content -LiteralPath $reportPath -Raw | ConvertFrom-Json
Assert ($report.schema_version -eq 2 -and $report.old_snapshot -ceq 'old.json' -and $report.new_snapshot -ceq 'new.json') 'Report must not embed snapshot absolute paths.'
Assert ($report.old_snapshot_sha256 -eq (Get-FileHash $oldPath).Hash.ToLowerInvariant()) 'Report must identify its source snapshot by hash.'
foreach ($path in @($oldPath, $newPath, $reportPath)) {
    $content = Get-Content -LiteralPath $path -Raw
    Assert (-not $content.Contains($testRoot) -and -not $content.Contains($testRoot.Replace('\', '\\'))) 'Public artifact must not contain the synthetic absolute root.'
}
Reject { & $compare -OldSnapshot $oldPath -NewSnapshot $newPath -OutputPath (Join-Path $testRoot 'no-roots.json') } 'Schema 2 output needs explicit source guards.'
Reject { & $compare -OldSnapshot $oldPath -NewSnapshot $newPath -OutputPath (Join-Path $oldRoot 'report.json') -OldSourceRoot $oldRoot -NewSourceRoot $newRoot } 'Report cannot overwrite the old source tree.'
Reject { & $compare -OldSnapshot $oldPath -NewSnapshot $newPath -OutputPath (Join-Path $newRoot 'report.json') -OldSourceRoot $oldRoot -NewSourceRoot $newRoot } 'Report cannot overwrite the new source tree.'
Reject { & $compare -OldSnapshot $oldPath -NewSnapshot $newPath -OutputPath $oldPath -OldSourceRoot $oldRoot -NewSourceRoot $newRoot } 'Report cannot overwrite an input snapshot.'
Reject { & $snapshot -Root $oldRoot -OutputPath (Join-Path $oldRoot 'snapshot.json') } 'Snapshot cannot write into its source tree.'

# Legacy compatibility uses synthetic roots only; never read a real game installation.
$legacyPath = Join-Path $testRoot 'legacy.json'
$old.schema_version = 1
$old.source_root = $oldRoot
$old | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $legacyPath -Encoding UTF8
$legacyChanges = @(& $compare -OldSnapshot $legacyPath -NewSnapshot $newPath)
Assert ($legacyChanges.Count -eq 3) 'Legacy schema 1 must still compare with schema 2.'
& $compare -OldSnapshot $legacyPath -NewSnapshot $newPath -OutputPath (Join-Path $testRoot 'mixed.json') -NewSourceRoot $newRoot | Out-Null
Assert (Test-Path -LiteralPath (Join-Path $testRoot 'mixed.json')) 'Legacy stored root may supply its side of the output guard.'
$old.source_root = 'not-an-absolute-root'
$old | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $legacyPath -Encoding UTF8
Reject { & $compare -OldSnapshot $legacyPath -NewSnapshot $newPath } 'Malformed legacy roots must remain rejected.'
$old.schema_version = 2
$old.source_root = $oldRoot
$old | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $legacyPath -Encoding UTF8
Reject { & $compare -OldSnapshot $legacyPath -NewSnapshot $newPath } 'Schema 2 must reject embedded absolute roots.'
$old.source_root = 'data/scripts'
$old.files[0].path = 'components/../main.lua'
$old | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $legacyPath -Encoding UTF8
Reject { & $compare -OldSnapshot $legacyPath -NewSnapshot $newPath } 'Canonical relative-path validation must inspect all segments.'
$old.files[0].path = 'components/removed.lua'
$old.source_root = @('data/scripts')
$old | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $legacyPath -Encoding UTF8
Reject { & $compare -OldSnapshot $legacyPath -NewSnapshot $newPath } 'Schema 2 logical root must be a string, not an array.'
# Updating an existing report remains supported without truncating hard-link aliases.
& $compare -OldSnapshot $oldPath -NewSnapshot $newPath -OutputPath $reportPath -OldSourceRoot $oldRoot -NewSourceRoot $newRoot | Out-Null
Assert ((Get-Content -LiteralPath $reportPath -Raw | ConvertFrom-Json).changed -eq 1) 'An existing report can be replaced.'
$inputHash = (Get-FileHash -LiteralPath $oldPath).Hash
$hardLink = Join-Path $testRoot 'input-hardlink.json'
New-Item -ItemType HardLink -Path $hardLink -Target $oldPath | Out-Null
& $compare -OldSnapshot $oldPath -NewSnapshot $newPath -OutputPath $hardLink -OldSourceRoot $oldRoot -NewSourceRoot $newRoot | Out-Null
Assert ((Get-FileHash -LiteralPath $oldPath).Hash -eq $inputHash) 'A hard-linked output must not change the input snapshot.'
Assert ((Get-Content -LiteralPath $hardLink -Raw | ConvertFrom-Json).changed -eq 1) 'The hard-link directory entry becomes a report.'
$sourceFile = Join-Path $oldRoot 'main.lua'
$sourceHash = (Get-FileHash -LiteralPath $sourceFile).Hash
$sourceLink = Join-Path $testRoot 'source-hardlink.json'
New-Item -ItemType HardLink -Path $sourceLink -Target $sourceFile | Out-Null
& $snapshot -Root $oldRoot -OutputPath $sourceLink | Out-Null
Assert ((Get-FileHash -LiteralPath $sourceFile).Hash -eq $sourceHash) 'Snapshot saving must not change a hard-linked source file.'

$junction = Join-Path $testRoot 'source-alias'
New-Item -ItemType Junction -Path $junction -Target $oldRoot | Out-Null
try {
    Reject { & $snapshot -Root $oldRoot -OutputPath (Join-Path $junction 'snapshot.json') } 'A linked output ancestor cannot bypass source protection.'
    Reject { & $compare -OldSnapshot $oldPath -NewSnapshot $newPath -OutputPath (Join-Path $junction 'report.json') -OldSourceRoot $oldRoot -NewSourceRoot $newRoot } 'Report writing must reject linked output ancestors.'
    Reject { & $snapshot -Root $junction -OutputPath (Join-Path $oldRoot 'snapshot.json') } 'A linked source root cannot hide a real-tree output.'
    Reject { & $compare -OldSnapshot $oldPath -NewSnapshot $newPath -OutputPath (Join-Path $oldRoot 'report.json') -OldSourceRoot $junction -NewSourceRoot $newRoot } 'A linked source guard cannot hide a real-tree output.'
    Assert (-not (Test-Path -LiteralPath (Join-Path $oldRoot 'snapshot.json')) -and -not (Test-Path -LiteralPath (Join-Path $oldRoot 'report.json'))) 'Rejected alias paths must leave the source tree unchanged.'
} finally {
    # Delete this exact test-owned junction entry, never recurse into its target.
    [IO.Directory]::Delete($junction)
}
Assert (@(Get-ChildItem -LiteralPath $testRoot -Filter '.dst-snapshot-*.tmp' -File).Count -eq 0) 'Completed saves must clean their temporary files.'
Write-Output "PASS $script:checks snapshot invariants (synthetic roots only)"
