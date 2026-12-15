# 打包 LiveTranslate。用法：powershell -ExecutionPolicy Bypass -File packaging\build.ps1 -Variant cpu|gpu
# 需要先把 llama.cpp 解壓到 packaging\vendor\llama-cpu 與 packaging\vendor\llama-cuda（見 README「從原始碼打包」）。
param(
    [ValidateSet("cpu", "gpu")][string]$Variant = "cpu",
    [string]$Version = "1.0.0"
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$llamaSrc = if ($Variant -eq "gpu") { "packaging\vendor\llama-cuda" } else { "packaging\vendor\llama-cpu" }
if (-not (Test-Path "$llamaSrc\llama-server.exe")) { throw "找不到 $llamaSrc\llama-server.exe" }

if ($Variant -eq "gpu") { uv sync --extra gpu } else { uv sync }
if ($LASTEXITCODE -ne 0) { throw "uv sync 失敗" }

$env:LT_VARIANT = $Variant
$work = "build\$Variant"
$dist = "dist\$Variant"
if (Test-Path $dist) { Remove-Item -Recurse -Force $dist }
uv run pyinstaller packaging\livetranslate.spec --noconfirm --clean --workpath $work --distpath $dist
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 失敗" }

# llama-server 只需要它本身與 DLL，不需要其他工具程式
$app = "$dist\LiveTranslate"
New-Item -ItemType Directory -Force "$app\llama" | Out-Null
Copy-Item "$llamaSrc\llama-server.exe" "$app\llama\"
Copy-Item "$llamaSrc\*.dll" "$app\llama\"
Copy-Item "$llamaSrc\LICENSE*" "$app\llama\" -ErrorAction SilentlyContinue
# llama-server 需要 VC++ 執行階段；沒裝 VC++ 可轉散發套件的電腦只會在 exe 同資料夾找，所以複製一份
Copy-Item "$app\_internal\msvcp140*.dll", "$app\_internal\vcruntime140*.dll" "$app\llama\"
Copy-Item "README.md", "THIRD_PARTY_LICENSES.md", "LICENSE" "$app\" -ErrorAction SilentlyContinue

$zip = "dist\LiveTranslate-$Variant-v$Version.zip"
if (Test-Path $zip) { Remove-Item -Force $zip }
# Compress-Archive 對 2 GB 以上檔案不可靠，改用 tar（Windows 10 起內建）
& "$env:SystemRoot\System32\tar.exe" -c --format zip -f $zip -C $dist LiveTranslate
if ($LASTEXITCODE -ne 0) { throw "壓縮失敗" }

$sizeDir = (Get-ChildItem -Recurse $app | Measure-Object Length -Sum).Sum / 1MB
$sizeZip = (Get-Item $zip).Length / 1MB
Write-Host ("完成：{0}（資料夾 {1:N0} MB，zip {2:N0} MB）" -f $zip, $sizeDir, $sizeZip)
if ($sizeZip -ge 2000) { Write-Warning "zip 超過 GitHub Releases 單檔 2 GB 上限" }
