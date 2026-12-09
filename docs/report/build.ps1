# Rebuilds docs/Design-Document.pdf from design.html with Microsoft Edge (headless).
# Run from anywhere:  powershell -File docs/report/build.ps1
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$edge = "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"
$html = ([System.Uri](Join-Path $here "design.html")).AbsoluteUri
$pdf = Join-Path (Split-Path -Parent $here) "Design-Document.pdf"
& $edge --headless --disable-gpu --no-pdf-header-footer "--print-to-pdf=$pdf" $html | Out-Null
Write-Output "Wrote $pdf"
