param(
    [Parameter(Mandatory = $true)][string]$Package,
    [Parameter(Mandatory = $true)][string]$Dest,
    [string]$Channel = 'Preview'
)
$ErrorActionPreference = 'Stop'
$dll = Join-Path $PSScriptRoot 'BedrockLauncher.Core.dll'
if (-not (Test-Path -LiteralPath $dll)) { throw "缺少解码库：$dll" }

# 解码库是 .NET 程序集，用到 WinRT 投影；这两块必须先加载，
# 否则 PowerShell 只会报 TypeNotFound（找不到 CikKey 之类）。
foreach ($dep in 'WinRT.Runtime.dll', 'Microsoft.Windows.SDK.NET.dll') {
    $p = Join-Path $PSScriptRoot $dep
    if (Test-Path -LiteralPath $p) {
        [System.Reflection.Assembly]::LoadFrom($p) | Out-Null
    } else {
        throw "缺少解码依赖：$p"
    }
}

[System.Reflection.Assembly]::LoadFrom($dll) | Out-Null
$probe = 'BedrockLauncher.Core.GdkDecode.CikKey' -as [type]
if (-not $probe) { throw "解码库加载失败：找不到 CikKey 类型（$dll）" }

# 相对路径也能用（GUI 传进来的可能是绝对路径，命令行手跑常常是相对）
if (-not [System.IO.Path]::IsPathRooted($Package)) {
    $Package = (Resolve-Path -LiteralPath $Package).Path
}

# 内容密钥（与 BedrockBoot / BedrockLauncher.Core 一致）：Guid + TKey + DKey
$keys = @{
    Release = '91e7b9bd7cc93437e1a8bc602552df06c9a969fbfcbbf5f46d71250af226cf6ac7d15c25f9546344549391d16857391f'
    Preview = '3fd6491ff58b8d1fed7edbd89477dad9802814007571f6a353c710ba972ef113c6f250c54b315af61a33cca5de85b08a'
}
$hex = if ($Channel -eq 'Release') { $keys.Release } else { $keys.Preview }

$cik = [BedrockLauncher.Core.GdkDecode.CikKey]::new($hex)
$decoder = [BedrockLauncher.Core.GdkDecode.MsiXVDDecoder]::new($cik, $false)
$stream = [BedrockLauncher.Core.GdkDecode.MsiXVDStream]::new($Package)
try {
    $stream.Parse()
    $task = $stream.ExtractTaskAsync($Dest, $decoder, $null, [System.Threading.CancellationToken]::None)
    $task.GetAwaiter().GetResult()
} finally {
    try { $stream.Dispose() } catch { }
    try { $decoder.Dispose() } catch { }
}
'OK'
