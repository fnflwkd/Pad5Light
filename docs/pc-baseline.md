# PC 처리 회귀 기준

## 소스와 변경 범위

- 개발 소스: https://github.com/fnflwkd/DS5Light
- 기준 커밋: `da5a9d8ebcc2eb517c09a3a6ce0f7eaf1b0273dd` (조회일 2026-11-30의 공개 HEAD와 동일).
- 저장소 루트에 원본 Git 이력을 가져왔고 `work/pc-baseline` 브랜치를 만들었다. `upstream`은 원본 조회용 remote이다. 원격 쓰기·push·새 커밋은 하지 않았다.
- 원본 `audio.py`는 아래 PCM 경계 분리를 위해 수정했다. 원본 테스트, fixtures, `LICENSE.txt`, `LICENSE_EN.txt`, `SOURCES.md`, `vendor/LICENSE-Studio.txt`, `licenses/`는 보존했다. 전체 체크아웃에 포함된 이미지의 권한 문제는 원본 고지 그대로이며 앱 제작·배포에 사용한 것은 아니다.
- xinputlight 작업에서 추가한 것은 프로젝트 지침·상태 문서, 이 문서, `scripts/run_pc_baseline.py`, `test_engine_pcm_matrix.py`, `pcm_processing.py`, `test_pcm_processing.py`이다. `.gitignore`에서는 지침/상태 문서 제외 규칙만 제거했다. 원본의 공식 수정판이나 배포판을 의미하지 않는다.

## 실행 환경과 재실행

검증 환경: Windows 10 빌드 19045, Python 3.12.14 x64, 프로젝트 전용 `.venv`.
원본 `requirements.txt`의 NumPy 2.4.4, SciPy 1.17.1, PyAudioWPatch 0.2.12.8, hidapi 0.15.0을 설치했다. 새 제품 의존성을 추가하지 않았다.

PowerShell에서 저장소 루트를 기준으로 실행한다.

```powershell
Set-Location E:\work\xinputlight
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe scripts\run_pc_baseline.py
```

처음 가상환경을 만드는 다른 환경에서는 설치된 Python 3.12 x64 실행 파일로 `-m venv .venv`를 실행한 다음 `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`를 사용한다. 이번 환경에는 `py` 런처가 없어 다음 Python으로 생성했다(이 경로는 다른 PC에서 보장되지 않는다).

```powershell
& 'C:\Users\TAEHWA\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

실행기는 unittest 결과를 `reports/pc-baseline/latest.log`에, 커밋·브랜치·작업 트리·Python/패키지 버전·테스트 선택·결과·관련 소스 SHA256을 `latest.json`에 기록한다. 실패하면 종료 코드 1이다. 이 두 파일은 재실행 때 덮어쓰며 `reports/`는 Git에서 제외된다. 버전 관리되는 기준 결과는 아래 표와 `status.md`에 남긴다. 원본 호환성 테스트도 `reports/compatibility_0.2.json`을 생성한다.

## 선정한 기존 검증

| 테스트 | 확인 범위 / 한계 |
|---|---|
| `test_compat` (6개) | 원본 브리지 해시, 실제 원본 `run`과 AST 로더 경로의 44.1/48/96kHz × 1/2/6ch bypass 바이트 일치, 전체 int16 범위, 필터 전환, 4ch 복제. 오디오 스트림은 가짜다. |
| `test_channel_mix` (10개) | 채널 선택·센터 제외·계수 전환·클리핑/좌우 연동 제한, 실제 `Engine._run`에서 합산 후 채널 추출하는 순서, 프리셋 이전. 장치/guard는 mock이다. |
| `test_center` (5개) | 센터 합산·청크 분할·기존 fixture 비교·프리셋 이전. |
| `test_optimization` (3개) | 원본 실행 루프가 실제 복제 매핑을 호출하는지, 2/6/8ch 상태 있는 채널 처리와 PCM 파이프라인 비교. |
| `test_exact_optimization` (4개) | 이전 fixture 대비 필터 1,800블록/490,500프레임 float·PCM 바이트 일치, OutputProcessor 400블록 및 모드 전환, 지연 초기화, 버퍼 소유권. |
| `test_process_policy` (4개) | 오래된 입력 폐기, 오류 시 pending 비우기, 새 PCM 전달, 모의 재연결 시 전체 장치 캡처로 전환하지 않음. 실제 프로세스 캡처를 실행하지 않는다. |
| `test_engine_lifecycle` (3개) | 모의 worker 종료/오류 표시, 미측정 지연을 0으로 표시하지 않음. 실장치 수명주기 검증은 아니다. |
| `test_core`에서 4개만 | silence/tiny, antiphase, background 전환, invalid audio. 앞의 세 항목은 `offline.process_array`를 쓰는 보조 검증이며 Engine 경로를 증명하지 않는다. |

`test_core`의 StreamingResampler/FrameRing/MockRumble 검증은 이번 실행에서 제외했다. 현재 Engine이 쓰지 않는 경로를 운영 경로의 회귀 근거로 삼지 않기 위해서다. 새로운 DSP 복제나 기대값 재생성은 추가하지 않았다.

## 기준 실행 결과 — 2026-11-30

- **39개 통과, 실패 0, 오류 0, 건너뜀 0.** unittest 실행 25.156초, 로더 포함 29.354초. 성능 목표나 실시간 지연 측정값이 아니다.
- `pip check`: `No broken requirements found.`
- 원본 브리지 SHA256: `b5a76b746e952ecb736dd424f3306e93c962d5a67174b4b4cb2a17422ea2e390`.
- 초기 기준 실행 당시 추적 파일 변경은 `.gitignore`뿐이었으며 기능·테스트 코드는 원본과 동일했다.

## Engine 통합 검증 보강 — 2026-11-30

`test_engine_pcm_matrix.py`에 44.1/48/96kHz × 2/6/8ch × 필터 ON/OFF × hard/soft의 **36개** 테스트를 추가했다. 각 조합에서 서로 다른 채널 신호, 전방 무음/후방 입력, 과입력, 무음 구간을 포함한 480프레임 패킷 16개를 연속 처리한다. 합산 옵션은 center/rear/lfe ON으로 두며 개별 OFF 동작은 기존 부품 테스트에서 다룬다.

- 실제 `Engine._run`, AST 원본 브리지, 현재 채널 합산·리샘플링·복제·OutputProcessor·Processor를 실행한다. 장치 목록·PortAudio·RuntimeGuard·브리지 충돌 조회만 가짜로 제공한다. 오디오 처리 구현을 대체하지 않는다.
- 보존된 `channel_mix_preoptimization.py`, `core_before_exact.py`, `audio_before_exact.py` fixture를 참조로 사용한다. 원본 브리지 리샘플러·매핑은 공유하므로 그 알고리즘 자체의 독립적 정확성 증명은 아니다. 브리지 무변경은 기존 해시 테스트로 확인한다.
- 필터 직전 PCM과 최종 출력 패킷별 바이트 일치, 채널 복제, 입력·출력 open 형식, 처리 횟수, 정상 종료 시 stream/guard 정리를 확인한다. bypass는 입력 전달 중단이 아니며 필터 객체를 생성하지 않는지도 확인한다.
- 고정된 모드의 정상 실행 검증이다. 런타임 ON/OFF 전환, 비동기 필터 준비, 실제 7.1 배치 검사, 실제 장치 재연결은 새 행렬의 범위가 아니다.

단독 명령: `.\.venv\Scripts\python.exe -m unittest test_engine_pcm_matrix -v` → 36개 통과.
통합 명령: `.\.venv\Scripts\python.exe scripts\run_pc_baseline.py` → **75개 통과, 실패/오류/건너뜀 0**, unittest 16.944초. 이 단계에서의 결과이며 실행 시간 차이는 성능 개선을 의미하지 않는다.

추가로 메모리에서만 `unittest.mock.patch`를 사용해 필터 처리와 채널 합산을 각각 생략시켰을 때 44.1kHz/8ch/필터 ON/soft 사례가 모두 실패하는 것을 확인했다. 소스 파일 변형은 하지 않았다. 이 검사는 대표 오류 두 가지의 탐지 확인이며 모든 회귀를 탐지한다는 의미는 아니다.

## Stereo PCM 경계 분리 — 2026-11-30

`pcm_processing.suppress_stereo_pcm(x, controls, processor, clock=...)`로 기존 240프레임 처리 루프를 옮겼다. 필터 수식은 기존 `core.Processor`를 호출하며 복제하지 않는다.

| 책임 | 현재 위치 |
|---|---|
| 입력 | 공통 함수는 채널 합산·리샘플링 이후의 48kHz 정규화 float32 `(frames, 2)` PCM만 받는다. 샘플레이트는 호출자 계약이며 배열에서 검출하지 않는다. |
| PC 억제 | 공통 함수는 normal/필터 ON만 받으며 별도 메모리의 동일 형식 PCM을 반환한다. 240프레임 분할과 원래 패킷 경계를 유지한다. |
| 필터 상태 | 호출자가 생성·소유한 기존 Processor를 재사용한다. 현재는 OutputProcessor/Engine이 초기화·준비·리셋·bypass/pure 정책을 계속 소유한다. |
| Studio 포장 | `audio.OutputProcessor`가 4ch int16에서 앞 2ch float를 추출하고, 공통 처리 뒤 반올림·클리핑·int16 변환·4ch 복제를 수행한다. bypass는 기존 바이트를 그대로 반환한다. |

이는 모든 공통 처리/장치 수명주기를 분리한 상태가 아니다. Engine에는 여전히 Studio 장치 확인이 결합되어 있다. 함수 입력/출력은 오디오 PCM이며 분석된 강도나 XInput 값이 아니다. `pcm_processing.py`에 원본 유래·라이선스 위치와 xinputlight 변경을 표시했다.

검증 명령은 동일하다. 기존 75개에 `test_pcm_processing` 3개, 기존 `FilterPreparationTests` 4개, 기존 `ReactivationTests` 2개를 추가해 **84개 통과, 실패/오류/건너뜀 0**, unittest 20.476초를 확인했다. `latest.*`는 이 결과를 기록한다. 새 경계의 상태 유지·입력 계약·소유권·기준 어댑터 PCM 일치와 장치 모듈 없는 별도 프로세스 실행, 기존 비동기 준비·실패 후 재시도·재활성화를 검증했다.

이는 **Windows에서 실행한 오프라인 자동 검증**이다. 실제 WASAPI 캡처, Studio 동글, ProcessCapture.exe, XInput 패드, Space Station을 실행·검증하지 않았다. 전체 테스트 검색, 배포 빌드, GUI 회귀, Studio DSP 수치 동등성도 범위 밖이다. 동작 보존 비교의 출발점이며 원본 코드 전체의 정확성이나 체감 품질을 보증하지 않는다.
