# Remove only reproducible stills from this review after checking the completed films.
[CmdletBinding(SupportsShouldProcess)]
param([switch]$Remove)
$ErrorActionPreference = 'Stop'
$lab = (Get-Item -LiteralPath (Join-Path $PSScriptRoot '..')).FullName
$cache = Join-Path $lab '.cache'
$report = Join-Path $lab 'reports/v2-r25'
function Read-LabReport([string]$name) {
    Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $report $name) | ConvertFrom-Json
}
$package = Read-LabReport 'review-package.json'
$verified = Read-LabReport 'offline-check.json'
$video = Read-LabReport 'video-check.json'
if ($package.revision -ne 'v2-r25' -or $verified.zip -ne $package.zipSha256 -or
    (Get-FileHash -LiteralPath (Join-Path $report 'Sophia-r25-review.zip')).Hash -ne $package.zipSha256) {
    throw 'Review package is missing or unverified'
}
if ((Get-Item -LiteralPath $cache).Attributes -band [IO.FileAttributes]::ReparsePoint) {
    throw 'Unexpected cache link'
}
$groups = [ordered]@{
    'v2-video-frames' = 'transitions-demo'
    'v2-full-frames' = 'full-body'
    'v2-speech-frames' = 'speech-60s'
    'v2-all-frames' = 'all-42'
    'v2-dialogue-frames' = 'dialogue'
    'v2-event-frames' = 'events'
    'v2-explanation' = 'explanation'
}
$stills = foreach ($folder in $groups.Keys) {
    $slug = $groups[$folder]
    $dir = Get-Item -LiteralPath (Join-Path $cache $folder)
    if ($dir.Parent.FullName -ne $cache -or ($dir.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Unexpected path $folder"
    }
    $movie = Get-Item -LiteralPath (Join-Path $report "$slug.mp4")
    $digest = $package.files."$slug.mp4"
    if ($digest) {
        if ((Get-FileHash -LiteralPath $movie.FullName).Hash -ne $digest) {throw "Film changed $slug"}
    } elseif ($slug -notin 'transitions-demo','full-body' -or $movie.LastWriteTimeUtc -gt
        (Get-Item -LiteralPath (Join-Path $report 'video-check.json')).LastWriteTimeUtc) {
        throw "Film not checked $slug"
    }
    $expected = switch ($slug) {
        'events' {(Read-LabReport 'events-video.json').decoded}
        'dialogue' {(Read-LabReport 'dialogue-video.json').decoded}
        'explanation' {(Read-LabReport 'explanation.json').frames}
        default {$video.$slug.decoded}
    }
    $list = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $dir.FullName 'manifest.json') | ConvertFrom-Json
    if (!$expected -or $list.Count -ne $expected -or $movie.Length -lt 1MB) {throw "Incomplete film $slug"}
    foreach ($entry in $list) {
        if ($entry.file -cnotmatch '^(f_[0-9]{4}|[dx][0-9]{1,4})\.png$') {throw 'Unexpected frame name'}
        $file = Join-Path $dir.FullName $entry.file
        if (!(Test-Path -LiteralPath $file -PathType Leaf)) {continue}
        $item = Get-Item -LiteralPath $file
        if ($item.DirectoryName -ne $dir.FullName -or $item.LastWriteTimeUtc -gt $movie.LastWriteTimeUtc -or
            ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {throw "Unexpected frame $file"}
        $item
    }
}
$totals = $stills | Measure-Object -Property Length -Sum
if ($Remove -and $totals.Count -and $PSCmdlet.ShouldProcess($cache, "Remove $($totals.Count) verified PNG frames")) {
    Remove-Item -LiteralPath $stills.FullName
}
$totals | Select-Object Count,Sum
