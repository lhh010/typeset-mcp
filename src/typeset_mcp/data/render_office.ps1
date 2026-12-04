# Native desktop Office preview worker. Inputs and output paths are data.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$env:PSModulePath = $null
$config = [Console]::In.ReadToEnd() | ConvertFrom-Json
$isWord = [IO.Path]::GetExtension($config.source) -ieq '.docx'
$app = $null
$document = $null
$code = 'OFFICE_RENDERER_UNAVAILABLE'

function Write-WordPage($page, [string]$target, [int]$width, [int]$height) {
    $stream = [IO.MemoryStream]::new([byte[]]$page.EnhMetaFileBits)
    try {
        $picture = [Drawing.Imaging.Metafile]::new($stream)
        try {
            $bitmap = [Drawing.Bitmap]::new($width, $height)
            try {
                $graphics = [Drawing.Graphics]::FromImage($bitmap)
                try {
                    $graphics.Clear([Drawing.Color]::White)
                    $graphics.DrawImage($picture, [Drawing.Rectangle]::new(0, 0, $width, $height))
                } finally { $graphics.Dispose() }
                $bitmap.Save($target, [Drawing.Imaging.ImageFormat]::Png)
            } finally { $bitmap.Dispose() }
        } finally { $picture.Dispose() }
    } finally { $stream.Dispose() }
}

# Word/PowerPoint COM needs a writable TEMP directory in service contexts
# (Low Integrity processes can write the workspace but not %TEMP%)
$renderTemp = Join-Path $config.directory 'office-temp'
if (-not (Test-Path $renderTemp)) { New-Item -ItemType Directory -Force -Path $renderTemp | Out-Null }
$env:TEMP = $renderTemp
$env:TMP = $renderTemp

try {
    # Copy source to the render directory so Office can access it
    # (Low Integrity processes may not have read access to arbitrary paths)
    $localSource = Join-Path $renderTemp ([IO.Path]::GetFileName($config.source))
    Copy-Item -LiteralPath $config.source -Destination $localSource -Force
    $config.source = $localSource

    $program = if ($isWord) { 'Word.Application' } else { 'PowerPoint.Application' }
    $app = New-Object -ComObject $program
    $code = 'OFFICE_RENDER_FAILED'
    $security = $app.AutomationSecurity
    try {
        $app.AutomationSecurity = 3  # msoAutomationSecurityForceDisable
        if ($isWord) {
            $app.DisplayAlerts = 0
            $links = $app.Options.UpdateLinksAtOpen
            try {
                $app.Options.UpdateLinksAtOpen = $false
                $document = $app.Documents.Open($config.source, $false, $true, $false)
            } finally { $app.Options.UpdateLinksAtOpen = $links }
        } else {
            # Untitled, read-only copy with no editing window, even if the user has the file open.
            $document = $app.Presentations.Open($config.source, -1, -1, 0)
        }
    } finally { $app.AutomationSecurity = $security }

    if ($isWord) {
        Add-Type -AssemblyName System.Drawing
        $document.ActiveWindow.View.Type = 3  # wdPrintView
        $document.Repaginate()
        $collection = $document.ActiveWindow.Panes.Item(1).Pages
    } else {
        $collection = $document.Slides
    }
    $total = $collection.Count
    $numbers = @($config.pages)
    if ($numbers.Count -eq 0 -and $total -gt 0) {
        $numbers = @(1..([Math]::Min($total, $config.limit)))
    }
    foreach ($number in $numbers) {
        if ($number -lt 1 -or $number -gt $total) {
            $code = 'INVALID_PAGE'
            throw "Page $number is outside 1..$total."
        }
    }
    foreach ($number in ($numbers | Select-Object -First $config.limit)) {
        $page = $collection.Item([int]$number)
        if ($isWord) {
            $widthPt = $page.Width
            $heightPt = $page.Height
        } else {
            $widthPt = $document.PageSetup.SlideWidth
            $heightPt = $document.PageSetup.SlideHeight
        }
        $width = [Math]::Max(1, [int]($widthPt * $config.dpi / 72))
        $height = [Math]::Max(1, [int]($heightPt * $config.dpi / 72))
        if ([long]$width * $height -gt 64000000) { throw 'Page exceeds 64 megapixels. Reduce dpi.' }
        $target = Join-Path $config.directory "page-$number.png"
        if ($isWord) { Write-WordPage $page $target $width $height }
        else { $page.Export($target, 'PNG', $width, $height) }
    }
    $result = @{ totalPages = $total }
} catch {
    $result = @{ error = $code; message = $_.Exception.Message }
} finally {
    if ($document) {
        if ($isWord) {
            $discard = 0
            $document.Close([ref]$discard)
        } else { $document.Close() }
    }
    if ($app) {
        # PowerPoint may share an existing user session. Release just our reference.
        if ($isWord) { $app.Quit() }
        [void][Runtime.InteropServices.Marshal]::ReleaseComObject($app)
    }
}
$result | ConvertTo-Json -Compress
