$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path -Parent $PSScriptRoot
$taskOutput = Join-Path $taskRoot 'presentations\dofbot_vision_sorting'
$taskStem = 'DOFBOT_main_final_20261124'
$taskDeck = Join-Path $taskOutput ($taskStem + '.pptx')
$taskImages = Join-Path $taskOutput 'previews_final_20261124'
New-Item -ItemType Directory -Path $taskImages -Force | Out-Null
$taskCreatedApp = $false
try { $taskApp = [Runtime.InteropServices.Marshal]::GetActiveObject('PowerPoint.Application') }
catch { $taskApp = New-Object -ComObject PowerPoint.Application; $taskCreatedApp = $true }
$taskPresentation = $null
try {
    $taskPresentation = $taskApp.Presentations.Open($taskDeck, -1, 0, 0)
    if ($taskPresentation.Slides.Count -ne 10) { throw 'Unexpected slide count' }
    $taskPdf = Join-Path $taskOutput ($taskStem + '.pdf')
    $taskPresentation.SaveCopyAs($taskPdf, 32)
    $taskPresentation.Export($taskImages, 'PNG', 1600, 900)
    $taskOverflow = @()
    foreach ($taskSlide in $taskPresentation.Slides) {
        foreach ($taskShape in $taskSlide.Shapes) {
            if ($taskShape.HasTextFrame -eq -1 -and $taskShape.TextFrame2.HasText -eq -1) {
                $taskFrame = $taskShape.TextFrame2
                $taskHeight = $taskShape.Height - $taskFrame.MarginTop - $taskFrame.MarginBottom
                if ($taskFrame.TextRange.BoundHeight -gt $taskHeight + 2) {
                    $taskOverflow += @{slide=$taskSlide.SlideIndex; shape=$taskShape.Name; text=$taskFrame.TextRange.Text; available=$taskHeight; actual=$taskFrame.TextRange.BoundHeight}
                }
            }
        }
    }
    $taskAudit = @{application='Microsoft PowerPoint'; slides=10; exported_png_count=@(Get-ChildItem -LiteralPath $taskImages -Filter '*.PNG').Count; text_overflow=$taskOverflow; pdf=$taskPdf}
    [IO.File]::WriteAllText((Join-Path $taskOutput 'powerpoint_audit_final_20261124.json'), (ConvertTo-Json -InputObject $taskAudit -Depth 8), [Text.UTF8Encoding]::new($false))
    Copy-Item -LiteralPath $taskPdf -Destination (Join-Path $taskRoot ($taskStem+'.pdf')) -Force
    Write-Output (ConvertTo-Json -InputObject @{slides=10; overflow_count=$taskOverflow.Count; png_count=$taskAudit.exported_png_count} -Compress)
} finally {
    if ($null -ne $taskPresentation) { $taskPresentation.Close() }
    if ($taskCreatedApp) { $taskApp.Quit() }
}
