param([string]$PythonExe = '.venv/Scripts/python.exe', [string]$DistPath = 'dist-pad5', [string]$QaReportDir = 'reports/unified-build')
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (!(Test-Path -LiteralPath $PythonExe)) { throw 'Python environment missing; see docs/BUILD_PAD5LIGHT.md' }
New-Item -ItemType Directory -Force 'build/native', $QaReportDir | Out-Null
$env:PYTHONUTF8 = '1'
$env:PYTHONNOUSERSITE = '1'
$env:PYINSTALLER_CONFIG_DIR = Join-Path $PSScriptRoot 'work/pyinstaller-cache'
$env:ZIG_GLOBAL_CACHE_DIR = Join-Path $PSScriptRoot 'work/zig-cache-global'
$env:ZIG_LOCAL_CACHE_DIR = Join-Path $PSScriptRoot 'work/zig-cache-local'
& $PythonExe -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Dependency check failed' }
# PyInstaller silently excludes tkinter when Tcl initialization is inaccessible.
# Fail before compiling/freezing instead of producing a GUI-less executable.
& $PythonExe -c "import tkinter; print('Tcl preflight:', tkinter.Tcl().eval('info patchlevel'))"
if ($LASTEXITCODE -ne 0) { throw 'Tcl preflight failed; build from an environment with access to the Python Tcl/Tk installation' }
& $PythonExe scripts/build_studio_runtime.py
if ($LASTEXITCODE -ne 0) { throw 'Native Studio runtime build failed' }
& "$PSScriptRoot/work/native_toolchain/zig-windows-x86_64-0.13.0/zig.exe" cc -std=c11 -O2 native/rumble_probe.c -ladvapi32 -o build/native/RumbleProbe.exe
if ($LASTEXITCODE -ne 0) { throw 'USB observation helper build failed' }
& "$PSScriptRoot/build/native/RumbleProbe.exe" --self-test
if ($LASTEXITCODE -ne 0) { throw 'USB observation decoder self-test failed' }
& "$PSScriptRoot/native/build-vigem.ps1" -PythonExe $PythonExe
if ($LASTEXITCODE -ne 0) { throw 'Native ViGEm client build failed' }
& $PythonExe scripts/build_process_capture.py --receipt build/unified-helper-build.json
if ($LASTEXITCODE -ne 0) { throw 'Process capture helper build failed' }
& $PythonExe scripts/unified_build_provenance.py snapshot build/unified-build-inputs.json
if ($LASTEXITCODE -ne 0) { throw 'Unified build input snapshot failed' }
# Preserve existing Xbox/HidHide installer flow; exclude only Python caches.
$pad5Stage = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot 'build/pad5-vendor'))
$pad5BuildRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot 'build'))
if (!$pad5Stage.StartsWith($pad5BuildRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) { throw 'Unsafe staging path' }
if (Test-Path -LiteralPath $pad5Stage) { Remove-Item -LiteralPath $pad5Stage -Recurse -Force }
New-Item -ItemType Directory -Force $pad5Stage | Out-Null
Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot 'vendor') -Recurse -File | Where-Object { $_.Extension -ne '.pyc' } | ForEach-Object {
    $relative = $_.FullName.Substring((Join-Path $PSScriptRoot 'vendor').Length + 1)
    $destination = Join-Path $pad5Stage $relative
    New-Item -ItemType Directory -Force (Split-Path $destination) | Out-Null
    Copy-Item -LiteralPath $_.FullName -Destination $destination
}
& $PythonExe -m PyInstaller --noconfirm --clean --onedir --windowed --name Pad5Light --distpath $DistPath --workpath build/unified-pyinstaller --specpath build --icon "$PSScriptRoot/assets/pad5/pad5light.ico" --add-data "$PSScriptRoot/assets/pad5/pad5light.ico;assets/pad5" --add-data "$PSScriptRoot/assets/dualsense-ui.png;assets" --version-file "$PSScriptRoot/pad5_version_info.txt" --add-data "$PSScriptRoot/build/pad5-vendor;vendor" --add-data "$PSScriptRoot/build/unified-build-inputs.json;." --add-binary "$PSScriptRoot/ProcessCapture.exe;." --add-binary "$PSScriptRoot/build/native/studio_runtime.dll;native" --add-binary "$PSScriptRoot/build/native/RumbleProbe.exe;native" --exclude-module matplotlib --exclude-module pandas --exclude-module torch --exclude-module IPython "$PSScriptRoot/unified_app.py"
if ($LASTEXITCODE -ne 0) { throw 'Unified PyInstaller build failed' }
# This is a startup runtime input loaded next to sys.executable; bind it before
# recording the receipt, not only when collecting documents/notices afterward.
Copy-Item -LiteralPath default_config.json -Destination "$DistPath/Pad5Light/default_config.json"
# Match the existing DS5Light packaging policy: Windows supplies its own UCRT.
$unifiedInternal = (Resolve-Path "$DistPath/Pad5Light/_internal").Path
Get-ChildItem -LiteralPath $unifiedInternal -File | Where-Object { $_.Name -eq 'ucrtbase.dll' -or $_.Name -like 'api-ms-win-*.dll' } | ForEach-Object {
    if ($_.DirectoryName -ne $unifiedInternal) { throw 'Unexpected DLL location' }
    Remove-Item -LiteralPath $_.FullName
}
& $PythonExe scripts/unified_build_provenance.py record "$DistPath/Pad5Light"
if ($LASTEXITCODE -ne 0) { throw 'Unified frozen provenance check failed' }
& $PythonExe scripts/package_unified.py "$DistPath/Pad5Light"
if ($LASTEXITCODE -ne 0) { throw 'Unified notice/source packaging failed' }
$unifiedExecutable = (Resolve-Path "$DistPath/Pad5Light/Pad5Light.exe").Path
$unifiedReport = Join-Path (Join-Path $PSScriptRoot $QaReportDir) 'frozen-selftest.json'
if (Test-Path -LiteralPath $unifiedReport) { Remove-Item -LiteralPath $unifiedReport }
# Isolate the child BEFORE Python imports modules with profile-dependent paths.
$unifiedProfileRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot 'work'))
$unifiedProfile = Join-Path $unifiedProfileRoot ('unified-frozen-profile-' + [guid]::NewGuid().ToString('N'))
$unifiedSavedLocal = $env:LOCALAPPDATA
$unifiedSavedRoaming = $env:APPDATA
New-Item -ItemType Directory -Force (Join-Path $unifiedProfile 'local'), (Join-Path $unifiedProfile 'roaming') | Out-Null
try {
    $env:LOCALAPPDATA = Join-Path $unifiedProfile 'local'
    $env:APPDATA = Join-Path $unifiedProfile 'roaming'
    $unifiedProcess = Start-Process -FilePath $unifiedExecutable -ArgumentList @('--self-test', ('"' + $unifiedReport + '"'), '--gui-smoke') -WindowStyle Hidden -PassThru
    if (!$unifiedProcess.WaitForExit(60000)) {
        if (!$unifiedProcess.HasExited) { $unifiedProcess.Kill(); $unifiedProcess.WaitForExit() }
        throw 'Unified frozen synthetic/GUI self-test timed out after 60 seconds'
    }
    $unifiedProcess.Refresh()
} finally {
    $env:LOCALAPPDATA = $unifiedSavedLocal
    $env:APPDATA = $unifiedSavedRoaming
    $unifiedProfileResolved = [IO.Path]::GetFullPath($unifiedProfile)
    if (!$unifiedProfileResolved.StartsWith($unifiedProfileRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) { throw 'Unexpected frozen profile cleanup path' }
    if (Test-Path -LiteralPath $unifiedProfileResolved) { Remove-Item -LiteralPath $unifiedProfileResolved -Recurse -Force }
}
if ($unifiedProcess.ExitCode -ne 0 -or !(Test-Path -LiteralPath $unifiedReport)) { throw 'Unified frozen smoke test failed' }
$unifiedCheck = Get-Content -Raw -LiteralPath $unifiedReport | ConvertFrom-Json
if (!$unifiedCheck.passed -or !$unifiedCheck.frozen -or !$unifiedCheck.gui_widgets_created) { throw 'Incomplete unified frozen smoke result' }
& $PythonExe scripts/verify_unified_build.py "$DistPath/Pad5Light" --report (Join-Path $QaReportDir 'final-build-verification.json')
if ($LASTEXITCODE -ne 0) { throw 'Unified frozen code/version verification failed' }
Write-Host "Built: $unifiedExecutable"
