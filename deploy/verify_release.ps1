[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$File,
    [string]$Tag = 'v0.32.0'
)
$ErrorActionPreference = 'Stop'
if ($Tag -notmatch '^v[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]+)?$') { throw '非法发行标签' }
$local = Get-Item -LiteralPath $File
if ($local.PSIsContainer -or $local.Extension -notin @('.exe', '.zip')) { throw '只接受本地 exe 或 zip 文件' }
$repo = 'ManSui5201314Love/RemielleAssistant'
$uri = "https://api.github.com/repos/$repo/releases/tags/$Tag"
$release = Invoke-RestMethod -Uri $uri -Headers @{ Accept = 'application/vnd.github+json'; 'User-Agent' = 'RemielleAssistant-release-verifier' }
if ($release.tag_name -cne $Tag -or $release.draft) { throw '发行标签不匹配或仍为草稿' }
$assets = @($release.assets | Where-Object { $_.name -ceq $local.Name })
if ($assets.Count -ne 1) { throw '发行资产缺失或名称重复' }
$asset = $assets[0]
if ($asset.digest -notmatch '^sha256:[0-9a-fA-F]{64}$') { throw '发行资产没有有效 SHA256 digest，拒绝推测校验值' }
$size = 0L
if (-not [long]::TryParse([string]$asset.size, [ref]$size) -or $size -le 0) { throw '非法资产大小' }
$expectedUrl = "https://github.com/$repo/releases/download/$Tag/$($local.Name)"
if ($asset.browser_download_url -cne $expectedUrl) { throw '资产下载地址与自有仓库不匹配' }
if ($local.Length -ne $size) { throw '文件大小不匹配' }
$actual = (Get-FileHash -LiteralPath $local.FullName -Algorithm SHA256).Hash
if ($actual -ine $asset.digest.Substring(7)) { throw 'SHA256 不匹配' }
$signatureStatus = 'NotApplicable'
if ($local.Extension -ieq '.exe') {
    $signature = Get-AuthenticodeSignature -LiteralPath $local.FullName
    $signatureStatus = [string]$signature.Status
    if ($signature.Status -eq 'NotSigned') {
        Write-Warning '此发行文件未签名；已验证 GitHub Release 资产大小和 SHA256，未验证签名者身份。'
    } elseif ($signature.Status -ne 'Valid') {
        throw "Authenticode 签名无效：$signatureStatus"
    }
}
[pscustomobject]@{ File = $local.FullName; Tag = $Tag; Size = $size; SHA256 = $actual; Signature = $signatureStatus; Verified = $true }
# 此工具只读取文件，不启动安装器或便携版。
