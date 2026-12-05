[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$OldSnapshot,
    [Parameter(Mandatory = $true)]
    [string]$NewSnapshot,
    [string]$OutputPath,
    [string]$OldSourceRoot,
    [string]$NewSourceRoot
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'snapshot-output.ps1')

$old = Get-Content -Raw -Encoding UTF8 -LiteralPath $OldSnapshot -ErrorAction Stop | ConvertFrom-Json
$new = Get-Content -Raw -Encoding UTF8 -LiteralPath $NewSnapshot -ErrorAction Stop | ConvertFrom-Json

function ConvertTo-FileMap {
    param(
        [object]$Snapshot,
        [string]$Label
    )

    if ($null -eq $Snapshot -or
        ($Snapshot.schema_version -isnot [int] -and $Snapshot.schema_version -isnot [long]) -or
        $Snapshot.schema_version -notin @(1, 2) -or
        $Snapshot.files -isnot [System.Array]) {
        throw ($Label + ' snapshot must use schema_version 1 or 2 and contain a files array.')
    }
    if (($Snapshot.file_count -isnot [int] -and $Snapshot.file_count -isnot [long]) -or
        $Snapshot.file_count -ne $Snapshot.files.Count) {
        throw ($Label + ' snapshot file_count does not match the files array.')
    }

    $byPath = [System.Collections.Generic.Dictionary[string, object]]::new(
        [System.StringComparer]::Ordinal
    )
    $seenPaths = [System.Collections.Generic.HashSet[string]]::new(
        [System.StringComparer]::OrdinalIgnoreCase
    )
    foreach ($file in $Snapshot.files) {
        if ($null -eq $file -or $file.path -isnot [string] -or
            [string]::IsNullOrWhiteSpace($file.path)) {
            throw ($Label + ' snapshot contains a file with an invalid path.')
        }
        $segments = @($file.path.Split([char]'/'))
        if ($file.path.Contains('\') -or
            $file.path -match '[\x00-\x1F\x7F]' -or
            [System.IO.Path]::IsPathRooted($file.path) -or
            $segments.Count -eq 0 -or
            @($segments | Where-Object {
                [string]::IsNullOrEmpty($_) -or $_ -eq '.' -or $_ -eq '..'
            }).Count -gt 0) {
            throw ($Label + ' snapshot path must be a canonical relative path using forward slashes.')
        }
        if ($file.sha256 -isnot [string] -or
            $file.sha256 -notmatch '^[0-9A-Fa-f]{64}$') {
            throw ($Label + ' snapshot contains an invalid SHA-256 for: ' + $file.path)
        }
        if (-not $seenPaths.Add($file.path)) {
            throw ($Label + ' snapshot contains a duplicate path: ' + $file.path)
        }
        $byPath[$file.path] = $file
    }

    return $byPath
}

function Get-SnapshotSourceRoot {
    param(
        [object]$Snapshot,
        [string]$Label,
        [string]$ExplicitRoot
    )

    if ($Snapshot.schema_version -eq 2) {
        if ($Snapshot.source_root -isnot [string] -or $Snapshot.source_root -cne 'data/scripts') {
            throw ($Label + ' schema 2 snapshot must use the logical source_root data/scripts.')
        }
        if ([string]::IsNullOrWhiteSpace($ExplicitRoot)) { return $null }
        return [System.IO.Path]::GetFullPath($ExplicitRoot)
    }
    $isWindowsAbsolute = $Snapshot.source_root -is [string] -and
        ($Snapshot.source_root -match '^[A-Za-z]:[\\/]' -or
        $Snapshot.source_root -match '^\\\\[^\\/]+[\\/][^\\/]+(?:[\\/]|$)')
    $isUnixAbsolute = [System.IO.Path]::DirectorySeparatorChar -eq '/' -and
        $Snapshot.source_root -is [string] -and
        $Snapshot.source_root.StartsWith('/')
    if ($Snapshot.source_root -isnot [string] -or [string]::IsNullOrWhiteSpace($Snapshot.source_root) -or
        (-not $isWindowsAbsolute -and -not $isUnixAbsolute)) {
        throw ($Label + ' snapshot must contain an absolute source_root.')
    }

    try {
        if (-not [string]::IsNullOrWhiteSpace($ExplicitRoot)) {
            return [System.IO.Path]::GetFullPath($ExplicitRoot)
        }
        return [System.IO.Path]::GetFullPath($Snapshot.source_root)
    }
    catch {
        throw ($Label + ' snapshot contains an invalid source_root.')
    }
}

function Test-PathWithinRoot {
    param(
        [string]$Path,
        [string]$Root
    )

    $rootPrefix = $Root.TrimEnd(
        [System.IO.Path]::DirectorySeparatorChar,
        [System.IO.Path]::AltDirectorySeparatorChar
    ) + [System.IO.Path]::DirectorySeparatorChar
    return $Path.Equals($Root, [System.StringComparison]::OrdinalIgnoreCase) -or
        $Path.StartsWith($rootPrefix, [System.StringComparison]::OrdinalIgnoreCase)
}

$oldByPath = ConvertTo-FileMap $old 'Old'
$newByPath = ConvertTo-FileMap $new 'New'
$oldRootForGuard = Get-SnapshotSourceRoot $old 'Old' $OldSourceRoot
$newRootForGuard = Get-SnapshotSourceRoot $new 'New' $NewSourceRoot

$paths = [System.Collections.Generic.SortedSet[string]]::new(
    [System.StringComparer]::Ordinal
)
foreach ($path in $oldByPath.Keys) {
    [void]$paths.Add($path)
}
foreach ($path in $newByPath.Keys) {
    [void]$paths.Add($path)
}
$changes = @(
    foreach ($path in $paths) {
        $oldFile = $oldByPath[$path]
        $newFile = $newByPath[$path]

        if ($null -eq $oldFile) {
            [pscustomobject]@{ Status = 'Added'; Path = $path; OldHash = $null; NewHash = $newFile.sha256 }
        }
        elseif ($null -eq $newFile) {
            [pscustomobject]@{ Status = 'Removed'; Path = $path; OldHash = $oldFile.sha256; NewHash = $null }
        }
        elseif ($oldFile.sha256 -ne $newFile.sha256) {
            [pscustomobject]@{ Status = 'Changed'; Path = $path; OldHash = $oldFile.sha256; NewHash = $newFile.sha256 }
        }
    }
)

if ([string]::IsNullOrWhiteSpace($OutputPath)) {
    if ($changes.Count -eq 0) {
        Write-Host 'No file changes.'
    }
    else {
        $changes
    }
}
else {
    if ([string]::IsNullOrWhiteSpace($oldRootForGuard) -or [string]::IsNullOrWhiteSpace($newRootForGuard)) {
        throw 'Writing a report for schema 2 snapshots requires -OldSourceRoot and -NewSourceRoot for read-only source protection.'
    }
    $fullOutput = [System.IO.Path]::GetFullPath($OutputPath)
    if ([System.IO.Path]::GetExtension($fullOutput) -ine '.json') {
        throw ('Output path must use a .json extension: ' + $fullOutput)
    }
    $oldFullPath = (Resolve-Path -LiteralPath $OldSnapshot).Path
    $newFullPath = (Resolve-Path -LiteralPath $NewSnapshot).Path
    if ($fullOutput -ieq $oldFullPath -or $fullOutput -ieq $newFullPath) {
        throw 'Output path must not overwrite an input snapshot.'
    }
    if ((Test-PathWithinRoot $fullOutput $oldRootForGuard) -or
        (Test-PathWithinRoot $fullOutput $newRootForGuard)) {
        throw 'Output path must be outside both read-only DST source roots.'
    }
    $report = [ordered]@{
        schema_version = 2
        old_snapshot = [System.IO.Path]::GetFileName($oldFullPath)
        new_snapshot = [System.IO.Path]::GetFileName($newFullPath)
        old_snapshot_sha256 = (Get-FileHash -LiteralPath $oldFullPath -Algorithm SHA256).Hash.ToLowerInvariant()
        new_snapshot_sha256 = (Get-FileHash -LiteralPath $newFullPath -Algorithm SHA256).Hash.ToLowerInvariant()
        added = @($changes | Where-Object Status -eq 'Added').Count
        removed = @($changes | Where-Object Status -eq 'Removed').Count
        changed = @($changes | Where-Object Status -eq 'Changed').Count
        files = $changes
    }

    $json = $report | ConvertTo-Json -Depth 6
    Write-DstSnapshotJson -OutputPath $fullOutput -Json $json -SourceRoots @($oldRootForGuard, $newRootForGuard)
    Get-Item -LiteralPath $fullOutput
}
