# Pad5Light 1.4.0 Beta — source build / 소스 빌드

The source archive corresponds to the distributed executable. Existing filename/module/settings identifiers remain for compatibility; user-facing product/version are Pad5Light1.4.0 Beta.

## Windows x64

Validated with Python3.12.14; use Python3.12 and the pinned requirements in `requirements.txt`, `requirements-build.txt`, `requirements-qa134.txt`. Create `.venv`, install those requirements, and provide the .NET Framework C# compiler and Zig0.13.0 used by the native scripts. See `docs/xinput-build.md`, `docs/studio-runtime.md` and `native/build-vigem.ps1` for toolchain lookup. A build needs network access if dependency/toolchain caches are absent; installed Python must include working Tcl/Tk.

```powershell
.\.venv\Scripts\python.exe -m pip check
.\build_unified.ps1 -QaReportDir reports/pad5-release
.\.venv\Scripts\python.exe scripts/package_unified.py dist-pad5/Pad5Light --portable
```

`build_unified.ps1` builds native DSP/ViGEm/capture helper, runs isolated full regression, snapshots inputs, freezes Pad5Light.exe with version/icon, packages notices/corresponding source, runs frozen synthetic/Tk checks and verifies frozen module bytes/PE version. It stops on failures. Do not edit inputs while this runs. Final portable ZIP creation is the separate command above.

Output: `dist-pad5/Pad5Light/Pad5Light.exe`, `Pad5Light-source.zip`, and `dist-pad5/Pad5Light-1.4.0-beta-Windows-x64.zip`. An onedir distribution has one user launcher plus required internal DLL/helper files; it is not a standalone copied EXE.

한국어: 위 명령은 빌드·격리 회귀·동결 검사·대응 소스 지문을 확인합니다. Tcl/Tk가 포함된 Python과 고정 도구체인이 필요하며 상세 경로는 기존 빌드 문서를 참조합니다. 검사가 끝난 후 portable 명령으로 배포 ZIP을 만듭니다. 검사 로그/조사 폴더/이전 이미지는 배포하지 않습니다. Xbox 설치 안내를 유지하기 위해 드라이버 설치 파일은 남깁니다.

The archive includes code, tests, build scripts, required resources and notices. Audit reports and research `work/` snapshots are intentionally excluded. Research comparisons may require obtaining their pinned upstream inputs; they are not hardware tests. Do not remove third-party notices or corresponding MPL sources when redistributing.
