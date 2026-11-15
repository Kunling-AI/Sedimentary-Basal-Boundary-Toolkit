param([Parameter(Mandatory=$true)][string]$ImagePath,[string]$Language='')
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=New-Object System.Text.UTF8Encoding($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.BitmapDecoder,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Globalization.Language,Windows.Foundation,ContentType=WindowsRuntime]
$asTask=([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethodDefinition -and $_.GetGenericArguments().Count -eq 1 -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1)
function Wait-Result($operation,[Type]$resultType) {
    $task=$asTask.MakeGenericMethod($resultType).Invoke($null,@($operation))
    try {$task.Wait()} catch {throw ($resultType.FullName + ': ' + $_.Exception.GetBaseException().Message)}
    return $task.Result
}
$fileStream=[System.IO.File]::OpenRead((Resolve-Path -LiteralPath $ImagePath).Path)
$stream=[System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($fileStream)
try {
    $decoder=Wait-Result ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap=Wait-Result ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    try {
        if ($Language) {
            $languageObject=New-Object Windows.Globalization.Language($Language)
            $engine=[Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($languageObject)
            if ($null -eq $engine) {$engine=[Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()}
        } else {$engine=[Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()}
        if ($null -eq $engine) {throw 'No installed OCR language is available.'}
        $result=Wait-Result ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
        $words=@(foreach ($line in $result.Lines) {foreach ($word in $line.Words) {
            @{text=$word.Text;x=$word.BoundingRect.X;y=$word.BoundingRect.Y;width=$word.BoundingRect.Width;height=$word.BoundingRect.Height;line=$line.Text}
        }})
        @{words=$words;text=$result.Text;language=$engine.RecognizerLanguage.LanguageTag} | ConvertTo-Json -Depth 5 -Compress
    } finally {$bitmap.Dispose()}
} finally {$stream.Dispose();$fileStream.Dispose()}
