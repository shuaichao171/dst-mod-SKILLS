# Shared output handling. Dot-sourcing this file does not read or write anything.
function Assert-DstSnapshotPlainPath {
    param([Parameter(Mandatory)][string]$Path)
    $cursor = [IO.Path]::GetFullPath($Path)
    while (-not [string]::IsNullOrEmpty($cursor)) {
        $item = $null
        try { $item = Get-Item -LiteralPath $cursor -Force -ErrorAction Stop }
        catch {
            if ($_.CategoryInfo.Category -ne [Management.Automation.ErrorCategory]::ObjectNotFound) {
                throw 'Cannot inspect a snapshot path ancestor; output was not authorized.'
            }
        }
        if ($null -ne $item -and ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'Snapshot output and source-root guards require physical paths without symlink/junction ancestors.'
        }
        if ($cursor -eq [IO.Path]::GetPathRoot($cursor)) { break }
        $next = [IO.Path]::GetDirectoryName($cursor.TrimEnd([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar))
        if ($next -eq $cursor) { break }
        $cursor = $next
    }
}

function Write-DstSnapshotJson {
    param(
        [Parameter(Mandatory)][string]$OutputPath,
        [Parameter(Mandatory)][string]$Json,
        [Parameter(Mandatory)][string[]]$SourceRoots
    )
    $ErrorActionPreference = 'Stop'
    $output = [IO.Path]::GetFullPath($OutputPath)
    foreach ($root in $SourceRoots) {
        $fullRoot = [IO.Path]::GetFullPath($root)
        Assert-DstSnapshotPlainPath $fullRoot
        $prefix = $fullRoot.TrimEnd([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar
        if ($output.Equals($fullRoot, [StringComparison]::OrdinalIgnoreCase) -or
            $output.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)) {
            throw 'Snapshot output must be outside read-only source roots.'
        }
    }
    Assert-DstSnapshotPlainPath $output
    $parent = [IO.Path]::GetDirectoryName($output)
    [IO.Directory]::CreateDirectory($parent) | Out-Null
    Assert-DstSnapshotPlainPath $output
    $temporary = Join-Path $parent ('.dst-snapshot-' + [guid]::NewGuid().ToString('N') + '.tmp')
    try {
        $bytes = [Text.Encoding]::UTF8.GetBytes($Json)
        $stream = [IO.File]::Open($temporary, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
        try { $stream.Write($bytes, 0, $bytes.Length); $stream.Flush($true) }
        finally { $stream.Dispose() }
        foreach ($root in $SourceRoots) { Assert-DstSnapshotPlainPath $root }
        Assert-DstSnapshotPlainPath $output
        # Replace the directory entry, never truncate an existing hard-linked inode.
        if ([IO.File]::Exists($output)) { [IO.File]::Replace($temporary, $output, [NullString]::Value) }
        else { [IO.File]::Move($temporary, $output) }
    } finally {
        Assert-DstSnapshotPlainPath $parent
        if ([IO.File]::Exists($temporary)) { [IO.File]::Delete($temporary) }
    }
}
