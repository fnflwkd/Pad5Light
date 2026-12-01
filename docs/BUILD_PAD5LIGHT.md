# Build Pad5Light / 소스 빌드

Windows x64, Python 3.12 with Tcl/Tk, .NET Framework C# compiler and Zig 0.13.0 are required.

1. Create a virtual environment and install requirements.txt and requirements-build.txt.
2. Extract Zig 0.13.0 to `work/native_toolchain/zig-windows-x86_64-0.13.0/` (see native/vigem-client/BUILD.txt).
3. Run the following from the repository root:

```powershell
.\build_unified.ps1
.\.venv\Scripts\python.exe scripts/package_unified.py dist-pad5/Pad5Light --portable
```

The build compiles the required helper/DLLs, creates Pad5Light.exe, and verifies the frozen application's synthetic startup and source/file fingerprints. It does not run the development regression suite. Output is under `dist-pad5/`.

한국어: 위 환경을 준비하고 명령을 실행하면 helper/DLL과 실행 파일을 빌드하고 배포 ZIP을 만듭니다. 공개 저장소에는 실행·빌드 소스, 사용자 문서, 필수 고지를 포함합니다. 대규모 개발 테스트와 조사 자료는 포함하지 않습니다. 동결 실행 파일의 최소 시작 확인과 파일 지문 확인은 유지합니다.

Keep the complete output folder. Required notices and corresponding source must remain available when redistributing.
