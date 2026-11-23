$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path -Parent $PSScriptRoot
$taskOutput = Join-Path $taskRoot 'presentations\dofbot_vision_sorting'
$taskDeck = Join-Path $taskRoot 'DOFBOT_presentation_10slides.pptx'
$taskPdf = Join-Path $taskOutput 'DOFBOT_presentation_10slides.pdf'
$taskImages = Join-Path $taskOutput 'previews_10slides'
New-Item -ItemType Directory -Path $taskImages -Force | Out-Null
try {
    $taskPowerPoint = [Runtime.InteropServices.Marshal]::GetActiveObject('PowerPoint.Application')
} catch {
    $taskPowerPoint = New-Object -ComObject PowerPoint.Application
}
$taskPowerPoint.Visible = -1
$taskPresentation = $null
foreach ($taskCandidate in $taskPowerPoint.Presentations) {
    if ($taskCandidate.Name -eq 'DOFBOT_presentation_10slides.pptx') {
        $taskPresentation = $taskCandidate
        break
    }
}
if ($null -eq $taskPresentation) {
    $taskPresentation = $taskPowerPoint.Presentations.Open($taskDeck, 0, 0, -1)
}
if ($taskPresentation.Slides.Count -ne 10) {
    throw 'Unexpected slide count in PowerPoint.'
}
$taskPresentation.SaveCopyAs($taskPdf, 32)
$taskPresentation.Export($taskImages, 'PNG', 1600, 900)
$taskOverflow = @()
foreach ($taskSlide in $taskPresentation.Slides) {
    foreach ($taskShape in $taskSlide.Shapes) {
        if ($taskShape.HasTextFrame -eq -1 -and $taskShape.TextFrame2.HasText -eq -1) {
            $taskFrame = $taskShape.TextFrame2
            $taskAvailableHeight = $taskShape.Height - $taskFrame.MarginTop - $taskFrame.MarginBottom
            if ($taskFrame.TextRange.BoundHeight -gt $taskAvailableHeight + 2) {
                $taskOverflow += @{
                    slide = $taskSlide.SlideIndex
                    shape = $taskShape.Name
                    text = $taskFrame.TextRange.Text
                    available_height_pt = [Math]::Round($taskAvailableHeight, 2)
                    actual_height_pt = [Math]::Round($taskFrame.TextRange.BoundHeight, 2)
                }
            }
        }
    }
}
$taskAudit = @{
    application = 'Microsoft PowerPoint'
    slides = $taskPresentation.Slides.Count
    opened_name = $taskPresentation.Name
    exported_pdf = 'DOFBOT_presentation_10slides.pdf'
    exported_png_count = @(Get-ChildItem -LiteralPath $taskImages -Filter '*.PNG').Count
    text_overflow = $taskOverflow
}
[IO.File]::WriteAllText((Join-Path $taskOutput 'powerpoint_audit_10slides.json'), (ConvertTo-Json -InputObject $taskAudit -Depth 6), [Text.UTF8Encoding]::new($false))
Copy-Item -LiteralPath $taskPdf -Destination (Join-Path $taskRoot 'DOFBOT_presentation_10slides.pdf') -Force
$taskPresentation.Windows.Item(1).Activate()
$taskPresentation.Windows.Item(1).View.GotoSlide(1)
Write-Output (ConvertTo-Json -InputObject @{slides=$taskPresentation.Slides.Count; png_count=$taskAudit.exported_png_count; overflow_count=$taskOverflow.Count; active_name=$taskPresentation.Name} -Compress)
