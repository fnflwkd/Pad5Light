param([string]$DistPath = 'dist-1.3.4', [string]$PythonExe = '.venv/Scripts/python.exe', [switch]$ReuseNativeClient, [string]$QaReportDir = 'reports/qa-134')
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
New-Item -ItemType Directory -Force reports | Out-Null
if (!(Test-Path -LiteralPath $PythonExe)) {
    if ($PythonExe -ne '.venv/Scripts/python.exe') { throw 'Selected Python executable not found' }
    py -3.12 -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 가상환경 생성 실패' }
}
& $PythonExe -m pip install -r requirements-build.txt
if ($LASTEXITCODE -ne 0) { throw '의존성 설치 실패' }
if ($ReuseNativeClient) {
    & $PythonExe native/verify-vigem.py
    if ($LASTEXITCODE -ne 0) { throw 'Xbox native client verification failed' }
    if (!(Test-Path -LiteralPath 'work/native_toolchain/DS5LightViGEmClient-test.dll')) { throw 'Xbox native test client required' }
} else {
    & "$PSScriptRoot/native/build-vigem.ps1" -PythonExe $PythonExe
    if ($LASTEXITCODE -ne 0) { throw 'Xbox native client build failed' }
}
& $PythonExe scripts/run_qa134.py --label build-suite --report-dir $QaReportDir
if ($LASTEXITCODE -ne 0) { throw '테스트 실패' }
& $PythonExe scripts/build_qa134_helper.py --receipt (Join-Path $QaReportDir 'helper-build.json')
if ($LASTEXITCODE -ne 0) { throw 'Process capture helper build failed' }
& $PythonExe -m PyInstaller --noconfirm --clean --onedir --windowed --name DS5Light --distpath $DistPath --icon 'assets/dslight.ico' --version-file 'version_info.txt' --add-data 'assets;assets' --add-data 'vendor;vendor' --add-binary 'ProcessCapture.exe;.' --exclude-module matplotlib --exclude-module pandas --exclude-module torch --exclude-module IPython app.py
if ($LASTEXITCODE -ne 0) { throw '빌드 실패' }
# Windows 10/11 uses the operating system UCRT; omit locally collected OS DLLs.
$ds5Internal = (Resolve-Path "$DistPath/DS5Light/_internal").Path
Get-ChildItem -LiteralPath $ds5Internal -File | Where-Object { $_.Name -eq 'ucrtbase.dll' -or $_.Name -like 'api-ms-win-*.dll' } | ForEach-Object {
    if ($_.DirectoryName -ne $ds5Internal) { throw 'Unexpected DLL location' }
    Remove-Item -LiteralPath $_.FullName
}
& $PythonExe package_notices.py --exe "$DistPath/DS5Light/DS5Light.exe" --target "$DistPath/DS5Light/THIRD_PARTY"
if ($LASTEXITCODE -ne 0) { throw '라이선스 고지 준비 실패' }
Copy-Item CHANGELOG_134.txt,CHANGELOG_133.txt,CHANGELOG_132.txt,CHANGELOG_131.txt,CHANGELOG_130.txt,CHANGELOG_110.txt,CHANGELOG_100.txt,LICENSE.txt,LICENSE_EN.txt,README.txt,SETUP.md,SETUP_KO.md,DISTRIBUTION_POLICY_KO.md,default_config.json,README_KO.txt,SOURCES.md -Destination "$DistPath/DS5Light"
Copy-Item REMAPPING_KO.md,XBOX_KO.txt,DEVICE_SETTINGS_KO.txt -Destination "$DistPath/DS5Light"

Copy-Item -Recurse -Force studio-presets -Destination "$DistPath/DS5Light"

# Remove legacy Markdown READMEs left by an older build in the same output folder.
foreach ($ds5Readme in @('README.md','README_KO.md','studio-presets/README.md','studio-presets/README_KO.md')) {
    $ds5LegacyReadme = Join-Path "$DistPath/DS5Light" $ds5Readme
    if (Test-Path -LiteralPath $ds5LegacyReadme) { Remove-Item -LiteralPath $ds5LegacyReadme }
}
