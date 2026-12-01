param([string]$PythonExe = '.venv/Scripts/python.exe', [string]$DistPath = 'dist-xinput')
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (!(Test-Path -LiteralPath $PythonExe)) { throw 'Python virtual environment missing; see XINPUTLIGHT_README.md' }
New-Item -ItemType Directory -Force 'build/native', 'reports/xinput-build' | Out-Null
$env:PYINSTALLER_CONFIG_DIR = Join-Path $PSScriptRoot 'work/pyinstaller-cache'
& $PythonExe -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Dependency check failed' }
& $PythonExe scripts/build_studio_runtime.py --with-reference
if ($LASTEXITCODE -ne 0) { throw 'Native Studio runtime build failed' }
& $PythonExe -m unittest test_xinput_capture test_xinput_output test_xinput_pipeline test_xinput_engine test_xinput_app test_xinput_build test_smoke_xinput_capture test_studio_runtime -v
if ($LASTEXITCODE -ne 0) { throw 'XInputLight checks failed' }
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /platform:x64 /target:exe /out:ProcessCapture.exe '.\native\ProcessCapture.cs'
if ($LASTEXITCODE -ne 0) { throw 'Process loopback helper build failed' }
& $PythonExe scripts/build_provenance.py snapshot build/xinput-build-inputs.json
if ($LASTEXITCODE -ne 0) { throw 'Build input snapshot failed' }
& $PythonExe -m PyInstaller --noconfirm --clean --onedir --windowed --name XInputLight --distpath $DistPath --workpath build/xinput-pyinstaller --specpath build --add-data "$PSScriptRoot/vendor/ds5audio_original.py;vendor" --add-data "$PSScriptRoot/build/xinput-build-inputs.json;." --add-binary "$PSScriptRoot/ProcessCapture.exe;." --add-binary "$PSScriptRoot/build/native/studio_runtime.dll;native" --exclude-module matplotlib --exclude-module pandas --exclude-module torch --exclude-module IPython "$PSScriptRoot/xinput_app.py"
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller build failed' }
& $PythonExe scripts/build_provenance.py record "$DistPath/XInputLight"
if ($LASTEXITCODE -ne 0) { throw 'Frozen build provenance check failed' }
& $PythonExe scripts/package_xinput.py "$DistPath/XInputLight"
if ($LASTEXITCODE -ne 0) { throw 'Notice/source packaging failed' }
$xinputExecutable = (Resolve-Path "$DistPath/XInputLight/XInputLight.exe").Path
$xinputReport = Join-Path $PSScriptRoot 'reports/xinput-build/frozen-selftest.json'
if (Test-Path -LiteralPath $xinputReport) { Remove-Item -LiteralPath $xinputReport }
$xinputProcess = Start-Process -FilePath $xinputExecutable -ArgumentList @('--self-test', ('"' + $xinputReport + '"'), '--gui-smoke') -WindowStyle Hidden -PassThru
if (!$xinputProcess.WaitForExit(60000)) {
    if (!$xinputProcess.HasExited) { $xinputProcess.Kill() }
    throw 'Frozen synthetic/GUI self-test timed out after 60 seconds'
}
$xinputProcess.Refresh()
if ($xinputProcess.ExitCode -ne 0 -or !(Test-Path -LiteralPath $xinputReport)) { throw 'Frozen application smoke test failed' }
$xinputCheck = Get-Content -Raw -LiteralPath $xinputReport | ConvertFrom-Json
if (!$xinputCheck.passed -or !$xinputCheck.frozen -or !$xinputCheck.gui_widgets_created) { throw 'Incomplete frozen smoke result' }
Write-Host "Built: $xinputExecutable"
