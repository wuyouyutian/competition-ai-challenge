param(
    [Parameter(Mandatory=$true)][string]$ListFile,
    [string]$OutDir = '.\_ocr_out',
    [string]$Lang = 'zh-Hans-CN'
)

# Windows built-in OCR (Windows.Media.Ocr). No tesseract, no network needed.
# Called by mp_parse.py when a page has no text layer.
# Input : ListFile = UTF-8 text file, one absolute image path per line
# Output: OutDir\<image-basename>.txt
#
# NOTE: this file is intentionally ASCII-only. Windows PowerShell 5.1 reads
# UTF-8 files without a BOM as ANSI, which desyncs multi-byte characters and
# can corrupt the parser. Text post-processing lives in Python instead.

$ErrorActionPreference = 'Stop'

[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
[Windows.Storage.StorageFile, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
[Windows.Globalization.Language, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
Add-Type -AssemblyName System.Runtime.WindowsRuntime

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]

function Await($t, $rt) {
    $m = $asTaskGeneric.MakeGenericMethod($rt)
    $nt = $m.Invoke($null, @($t))
    $nt.Wait(-1) | Out-Null
    $nt.Result
}

$eng = $null
try {
    $eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new($Lang))
} catch { }
if (-not $eng) {
    try { $eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() } catch { }
}
if (-not $eng) {
    Write-Output "FAIL: no OCR engine available (lang=$Lang)"
    exit 3
}

if (-not (Test-Path $OutDir)) { New-Item -ItemType Directory -Path $OutDir -Force | Out-Null }

$paths = Get-Content -Path $ListFile -Encoding UTF8 | Where-Object { $_.Trim() -ne '' }
$ok = 0
$fail = 0

foreach ($p in $paths) {
    $p = $p.Trim()
    if (-not (Test-Path $p)) {
        Write-Output "SKIP(missing) $p"
        $fail++
        continue
    }
    try {
        $f = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($p)) ([Windows.Storage.StorageFile])
        $s = Await ($f.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
        $dec = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($s)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bmp = Await ($dec.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $res = Await ($eng.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
        $parts = New-Object System.Collections.Generic.List[string]
        foreach ($ln in $res.Lines) { $parts.Add($ln.Text) }
        $text = [string]::Join("`n", $parts)
        $base = [System.IO.Path]::GetFileNameWithoutExtension($p)
        $out = Join-Path $OutDir ($base + '.txt')
        [System.IO.File]::WriteAllText($out, $text, (New-Object System.Text.UTF8Encoding($false)))
        Write-Output ("OK {0} chars={1}" -f $base, $text.Length)
        $ok++
        $s.Dispose()
    } catch {
        Write-Output ("FAIL {0}: {1}" -f $p, $_.Exception.Message)
        $fail++
    }
}
Write-Output ("DONE ok={0} fail={1}" -f $ok, $fail)
