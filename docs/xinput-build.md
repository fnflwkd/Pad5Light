# XInputLight 실행기와 빌드

2026-12-01. 사용자가 이번 세션 범위를 전체 프로그램 빌드까지 확대했다. 기존 DS5Light GUI에 큰 변경을 넣기 전에 공통 처리부를 가져다 쓰는 별도 Tkinter 실행기로 연결했다. Python GUI/캡처·NumPy/SciPy와 기존 C# 프로세스 캡처를 유지한다. Python Studio 진단 루프의 10ms 입력당 수십 ms 비용 때문에, 같은 계산을 기존 Zig로 빌드한 작은 C ABI DLL로 실행한다. Python 진단 구현은 독립 비교 기준으로 남긴다.

## 실제 경로

| 파일 | 책임과 전달 데이터 |
|---|---|
| `xinput_app.py` | 장치/슬롯·PC·Studio·모터 설정, 명시적 시작/정지, 설정 저장. 자동 출력 없음. |
| `xinput_capture.py` | 기존 PyAudioWPatch/ProcessCaptureStream, ChannelMixer, vendor resample 재사용. 480 source-frame 읽기 → 48kHz int16 stereo PCM + perf_counter/QPC 시각·형식. Studio 장치를 열지 않음. |
| `xinput_pipeline.py` | 기존 Processor/suppress_stereo_pcm → 기존 int16 양자화 경계 → Studio 분석·파형. `MotorAdapter`는 파형 에너지의 평활·곡선·배율로 normalized low/high 모터 강도 생성. |
| `studio_runtime.py`, `native/studio_runtime.cpp` | 공통 PCM → LPF/split/Envelope/Gate 분석 → 설정 배율/carrier/tanh/Mix/AA PCM. 특정 패드·동글에 무관. |
| `xinput_engine.py` | 캡처/처리 worker 수명주기. 캡처·처리 오류/잘못된·오래된 PCM은 출력 종료. 실패한 정리 소유권을 보존. |
| `xinput_output.py` | Windows system XInput DLL. 0..3 슬롯, normalized low/high → WORD. 별도 출력 스레드에서 만료·전송 실패 감시, 명시적 재시작. |

PC 필터 bypass는 PCM을 그대로 통과시키면서 Studio를 계속 처리한다. UI 설정은 정지 중 스냅샷으로 변경하므로 새 시작 시 세션 상태를 초기화한다. 기존 DS5Light 앱의 동적 bypass/reset 동작을 바꾸지 않았다. 44.1/96kHz 입력은 vendor의 기존 패킷 단위 리샘플러를 재사용하므로 향후 resampler 품질 개선은 별도 논의다.

`CapturePacket.captured_at`, 엔진 age, 출력 기본 clock과 캡처 smoke는 모두 `time.perf_counter()` 초 단위다. Windows helper의 Stopwatch/QPC 시각을 그대로 전달하며 같은 패킷의 분할 읽기는 같은 시각을 유지한다. Python3.12의 `monotonic()`은 해상도가 더 낮은 GetTickCount64이므로 두 시계 사이의 offset 변환을 하지 않는다. WASAPI는 QPC 관측 시각에서 큐 길이/입력 rate를 뺀 age 추정이며 실제 음향 지연이 아니다. 테스트에 clock을 주입하면 명시적 입력 시각도 같은 epoch를 사용해야 한다. 실제 stale/future/역순 거부 및 출력 정지 정책은 유지한다.

Mix Native 입력은 DS5Light `duplicate`의 후처리 PCM 복제를 재현한다. 게임 자체 진동을 획득한 것이 아니다. Studio `auto_haptics_enable=0`은 native PCM 경로를 남기는 `Native only`로 표시하고, 앱 전체 정지는 별도 버튼으로 구분한다. 프로필 가져오기는 관련 오디오 설정만 적용한다. front/rear DSP source는 이 duplicate 경로에서 같은 PCM이다.

XInput 두 모터는 실제 주파수를 지정할 수 있는 오디오 액추에이터가 아니다. 합산 에너지 → 두 모터의 현재 변환은 임시 정책이다. 원본 90Hz 파형과 nonlinear 제한의 시간별 에너지를 반영하지만 동일한 감각을 보장하지 않는다. Studio 전송용 3kHz/int8/BT 단계와 실제 하드웨어는 미재현/미검증이다.

## 검증 계층

- 단위 검증: 캡처/출력/엔진/GUI는 가짜 장치로 정상·오류·만료·동시 정지·정리 실패를 검사한다. 모터 분석과 일부 파이프라인 검사는 실제 DLL을 사용한다.
- native DSP: canonical 계수의 Python 비교 및 별도 원문 호스트 파형 참조. 기존 raw host `expf` 차이를 제거했다고 주장하지 않는다.
- `scripts/verify_xinput_chain.py`: 실제 파이프라인의 PC/int16·분석/Gate·파형과 독립 에너지 변환 비교. 소스/DLL 지문 보존.
- `xinput_app.py --self-test REPORT --gui-smoke`: 합성 PCM 전체 체인과 숨긴 Tk UI 생성. 오디오/패드 출력 없음. 패키징 후 동일 검사를 실행한다.
- `scripts/smoke_xinput_capture.py`: 실제 기본 WASAPI endpoint를 2초간 열고 PCM 패킷을 읽은 뒤 종료. PCM 저장·재생·모터 출력 없음. 선택된 실제 패드 동작을 검증하는 명령이 아니다.
- `scripts/run_pc_baseline.py`: 기존 선정 PC 회귀. 원본 모든 앱 기능/테스트를 실행한 것으로 확대하지 않는다.

실행별 결과는 `reports/xinput-build/`, `reports/studio-runtime/`, `reports/pc-baseline/`에 있다. 현재 완료 결과는 `status.md`를 확인한다. Windows 게임별 캡처, 실제 APEX/VADER·Space Station 병용, 게임 진동 충돌·장시간 안정성은 별도 실기 확인이 필요하다.

## 패키지

`build_xinput.ps1`은 DLL/ProcessCapture.exe를 빌드하고 선택 테스트 → PyInstaller → notices/source → frozen self-test를 수행한다. 새 GUI는 DS5Light의 아이콘/로고를 사용하지 않는다. `_internal/native/studio_runtime.dll`, `_internal/ProcessCapture.exe`, 기존 vendor 소스가 포함된다. 실행 시 컴파일러가 필요 없다.

`scripts/package_xinput.py`는 기존 package_notices를 사용하고 Studio 파일별 MPL/MIT, 수정 고지, 대응 소스 zip과 지문을 추가한다. 실행 파일 하나만 분리해서 전달하면 안 된다. 외부 공개·배포·설치 또는 코드 커밋은 이번 빌드에서 수행하지 않는다.
