$ErrorActionPreference = 'Stop'
$compiler = Join-Path $env:SystemRoot 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $compiler)) {
    $compiler = Join-Path $env:SystemRoot 'Microsoft.NET\Framework\v4.0.30319\csc.exe'
}
$output = Join-Path (Split-Path -Parent $PSScriptRoot) '打开 Codex 用量面板.exe'
$icon = Join-Path $PSScriptRoot 'meter.ico'
$source = Join-Path $PSScriptRoot 'Launcher.cs'
& $compiler /nologo /codepage:65001 /target:winexe /platform:anycpu /optimize+ /reference:System.Windows.Forms.dll "/win32icon:$icon" "/out:$output" $source
if ($LASTEXITCODE -ne 0) { throw "csc.exe 退出码为 $LASTEXITCODE" }
