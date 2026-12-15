param([string]$InDir, [string]$OutDir)
# Windows built-in OCR (Windows.Media.Ocr, Korean). Reads every PNG in InDir, writes UTF-8 txt per page to OutDir.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
        $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [type]$t) {
    $task = $asTaskGeneric.MakeGenericMethod($t).Invoke($null, @($op))
    $task.Wait(-1) | Out-Null
    $task.Result
}
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new('ko'))
if ($null -eq $engine) { throw 'Korean OCR engine not available' }
New-Item -ItemType Directory -Force $OutDir | Out-Null
$sw = [Diagnostics.Stopwatch]::StartNew()
$n = 0
foreach ($f in (Get-ChildItem $InDir -Filter *.png | Sort-Object Name)) {
    $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($f.FullName)) ([Windows.Storage.StorageFile])
    $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
    $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bmp = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $res = Await ($engine.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
    # one line per OCR line: left<TAB>top<TAB>height<TAB>text (rows are rebuilt later by vertical position)
    $text = ($res.Lines | ForEach-Object {
            $r = $_.Words | ForEach-Object { $_.BoundingRect }
            $l = ($r | Measure-Object -Property X -Minimum).Minimum
            $t = ($r | Measure-Object -Property Y -Minimum).Minimum
            $b = ($r | ForEach-Object { $_.Y + $_.Height } | Measure-Object -Maximum).Maximum
            "{0}`t{1}`t{2}`t{3}" -f [int]$l, [int]$t, [int]($b - $t), $_.Text
        }) -join "`n"
    [IO.File]::WriteAllText((Join-Path $OutDir ($f.BaseName + '.txt')), $text, (New-Object Text.UTF8Encoding $false))
    $bmp.Dispose(); $stream.Dispose()
    $n++
}
"pages=$n seconds=$([math]::Round($sw.Elapsed.TotalSeconds,1)) maxdim=$([Windows.Media.Ocr.OcrEngine]::MaxImageDimension)"
