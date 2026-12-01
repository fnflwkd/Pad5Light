# 개발 원칙

## 목표와 범위

- Windows 10/11의 게임 오디오를 XInput 진동으로 변환한다. 우선 대상은 전용 2.4GHz 동글 연결 Flydigi APEX 5와 VADER 5 Pro이며, DualSense 미지원 또는 기본 진동이 단조로운 게임을 대상으로 한다.
- 동작 참고 기준은 **DS5Light + DS5Dongle-Studio**의 전체 오디오햅틱 경로다. DS5Light PC 필터만으로 전체 DSP를 재현했다고 설명하지 않는다.
- 세션마다 사용자가 선택한 작은 목표 하나를 조사·구현·검증한다. 완료 후 다음 기능으로 자동 확장하지 않는다. 기능 구현은 사용자가 선택한 세션 목표 안에서만 진행한다.
- 최종 확장 목표는 오디오햅틱·게임 기본 진동·APEX 5 트리거 효과의 공존이다. 새로운 DualSense 호환/에뮬레이션을 자동 추가하지 않는다. APEX 5와 VADER 5 Pro의 기능·프로토콜을 동일시하지 않으며, 실기기 없는 계약·모의 검증을 실제 호환성·체감 검증으로 설명하지 않는다.
- Space Station은 병용 가능성을 검토하되 필요하면 몸체 진동·트리거 제어 범위에서 대체할 수 있다. 전체 설정 UI·펌웨어 업데이트·매크로 복제는 범위 밖이다. 종료·제어권 탈취·장치 모드 변경을 기본 동작으로 확정하지 않는다. 구체적인 병용·인계 방식은 근거와 대안을 검토한다.

## 책임과 데이터 경계

| 역할 | 책임 / 경계 |
|---|---|
| 캡처 | DS5Light 장치 전체·게임별 캡처를 우선 재사용. PCM과 샘플 형식·채널 배치·캡처 상태를 전달한다. |
| 공통 전처리 | 기존 채널 합산·배치·리샘플링 의미를 보존하고 PCM을 전달한다. |
| PC 억제 | 기존 배경 억제·순간음 보호·프리셋·설정 의미를 보존한다. 출력은 여전히 PCM이다. |
| Studio 유래 분석 | 관련 저역통과·대역 기여도·Envelope·Gate·강도 처리의 PC 실행 경계를 검증한다. PCM과 분석된 강도·특성값을 구별한다. |
| 진동 변환·출력 | 분석값을 XInput 두 모터 값으로 변환하고 장치 전송·출력 수명주기를 관리한다. 기존 오디오 단독 경로는 정지·캡처 오류·오래된 입력·연결 해제 시 출력을 종료한다. 다중 입력에서는 입력별 실패 정책과 전체 정지를 구분한다. |

- 위 표는 책임 구분이며 확정된 클래스·파일·스레드 구조가 아니다. 공통 처리부는 특정 패드나 Studio 동글의 존재를 요구하지 않아야 한다.
- Studio 장치/HID 확인, RAM Audio Haptics 상태, 4채널 출력은 기존 Studio 출력 방식의 책임으로 분리하는 방향이다. 기존 RuntimeGuard의 캡처 형식·프로세스 식별 보호까지 함께 제거하지 않는다.
- PC 필터 OFF와 전체 오디오햅틱 OFF를 혼동하지 않는다. Studio의 DualSense 파형 합성과 XInput 모터 강도 변환은 별개다. 90Hz 파형 샘플을 XInput에 직접 전달하지 않는다.
- Studio의 1.5승 곡선은 Intensity 설정값에 적용된다. 반송파 이후 tanh와 Mix 추가 제한을 Envelope 변환으로 동일시하지 않는다. native 기여가 0인 Mix도 Replace와 다르다. 근거·제안 경계는 `docs/studio-gain-boundary.md`에 있다.
- XInput 두 모터를 오디오 좌우와 동일시하지 않는다. 모터 곡선·채널 역할·갱신 주기·모델별 보정·출력 만료 시간은 검증할 항목이며 임의의 최종값으로 고정하지 않는다.
- 게임 기본 진동은 별도 입력 경로에서 얻고 오디오 모터 강도와 명시적인 정책으로 혼합한다. Studio Mix/Native는 이 혼합과 다르다. 기존 Studio 전용 ViGEm 피드백 경로와 XInputLight의 미구현 게임 입력 경로를 구분한다. 최종 출력이 입력으로 재수집되지 않도록 출처·대상 게임·논리 컨트롤러·물리 출력의 대응을 확인한다.
- 연속 오디오의 만료와 게임 진동·지속형 트리거의 상태 유지를 구분한다. 명시적 0, 입력 없음, 오래됨, 소스 종료, 비활성화, 연결 해제를 별도 상태로 다룬다. 전체 정지는 소유한 모든 출력보다 우선하며, 늦은 요청·이전 세션·이전 연결 세대의 요청으로 재활성화하지 않는다.
- 몸체와 트리거의 논리 요청·장치별 전송을 분리하고 한 물리 장치의 출력 소유권을 조정한다. XInput 슬롯은 영구 식별자가 아니다. 트리거 해제는 몸체 0과 별개로 확인하며, 정리 실패 소유권·미확인 결과를 보존한다. 고정 프리셋·오디오 연동·게임 정보 기반 효과를 구분하고 추측한 전용 프로토콜을 구현하지 않는다.
- DSP 이식 정확성, 모의 혼합·수명주기 검증, 실제 장치 호환성·체감 품질을 따로 평가한다.

## 재사용과 회귀 방지

- 실제 호출 경로를 근거로 재사용한다. 보조 클래스·테스트 구현을 운영 경로로 오인하지 않는다. 기존 Python/Tkinter·NumPy/SciPy·PyAudioWPatch·C# 캡처 구현을 우선 검토하되 새 구조를 미리 확정하지 않는다.
- 향후 DS5Light의 출력 방식 하나로 통합할 수 있게 한다. 실험 실행기가 필요하면 공통 처리부를 복제하지 않는 작은 형태를 우선 검토한다. 대규모 재작성은 기본 전략이 아니다.
- DS5Light를 수정하면 기존 오디오·설정·장치 보호와 기존 기능의 회귀를 검증한다. 사용자 경험·주요 의존성·아키텍처 경계·지원 범위를 크게 바꾸기 전에는 근거와 대안을 정리하여 사용자와 조율한다.
- 게임별 캡처는 Windows 빌드 20348 이상이 필요하다. 일반 Windows 10은 장치 전체 캡처 기준으로 설명한다. 게임별 캡처 실패 시 전체 캡처로 조용히 전환하지 않는다.
- 제공 Studio 프로필은 참고 자료이며 사용자의 현재 설정이 아니다. 외부 소스의 커밋·라이선스·출처와 수정 고지를 보존한다. 파일별 고지가 루트 라이선스와 다를 수 있으므로 이식 전에 확인한다.

## 세션 운영과 자료

- 시작 시 이 파일과 `status.md`, 해당 코드, 실제 Git/파일 상태를 대조한다. 기록보다 실제 저장소 상태를 우선한다. 사용자가 지정한 목표와 완료 기준을 짧게 정리하고 이미 요청한 작업의 승인을 다시 묻지 않는다.
- 종료 시 `status.md`에 기준 버전, 변경, 실제 검증, 미검증·막힌 이유, 결정 이유, 다음 후보 1~3개를 갱신한다. 후보는 실행 허가가 아니다. 장기 계획표나 대화록을 누적하지 않는다.
- 소스 조사, 오프라인 자동 검증, Windows 프로그램 실행, 실제 컨트롤러 검증을 구분한다. 계획한 검증을 수행한 것처럼 기록하지 않는다.
- 확인한 상태 조회 명령: `Get-Location`, `Get-ChildItem -Force`, `rg --files`, `git status --short --branch`, `git rev-parse HEAD`. Git 명령은 저장소가 있을 때만 유효하다. 첫 세션 폴더에는 `.git`이 없었다.
- 조사 커밋·소스 링크·빌드 안내와 검증 한계는 `status.md`에 있다. 빌드 안내를 읽었다는 사실은 빌드 성공을 뜻하지 않는다.
- 저장소 루트에서 확인한 오프라인 검증 명령은 `.\.venv\Scripts\python.exe scripts\run_pc_baseline.py`와 `.\.venv\Scripts\python.exe -m pip check`다. 환경 구성·선정 범위·기준 결과는 `docs/pc-baseline.md`, 실행별 증거는 `reports/pc-baseline/`에 있다. 실제 장치·Studio DSP·전체 앱 검증과 구분한다.
- Studio 부분 DSP 비교 명령은 `.\.venv\Scripts\python.exe scripts\compare_studio_analysis.py`다. 고정 Zig 도구체인·실행 조건은 `docs/studio-dsp-comparison.md`, 출처/원문/라이선스는 `tests/reference/studio/`, 실행 증거는 `reports/studio-analysis/`에 있다. 호스트 수치 일치와 실제 펌웨어·패드 검증을 구분한다.
- 계수 영향/처리식 분리 검증은 `.\.venv\Scripts\python.exe scripts\audit_studio_coefficients.py`다. `docs/studio-coefficient-policy.md`의 고정밀 계수 기준·동일 계수 처리식 일치·실제 계수 응답 진단을 구분한다. 관측된 오차를 임의의 일반 허용치로 바꾸지 않는다.
- Gate 검증은 `.\.venv\Scripts\python.exe scripts\compare_studio_gate.py`와 `.\.venv\Scripts\python.exe -m unittest test_studio_gate test_studio_split -v`다. 범위·결과는 `docs/studio-gate-comparison.md`, 실행 증거는 `reports/studio-gate/`에 있다.
- 설정 배율 검증은 `.\.venv\Scripts\python.exe scripts\compare_studio_gain.py`와 `.\.venv\Scripts\python.exe -m unittest test_studio_gain -v`다. `docs/studio-gain-comparison.md`의 유효 설정 계약과 실제 배율/모터 값의 차이를 유지한다.
- 블록 연결/시간 측정은 `.\.venv\Scripts\python.exe scripts\benchmark_analysis_blocks.py`다. `docs/analysis-blocks.md` 참조. PC 억제의 패킷/240프레임 통계 경계와 Studio 이후의 샘플별 분할 불변성을 구분한다. 오프라인 계측 통과를 실시간 성능 확보로 설명하지 않는다.
- 전체 오프라인 재검토는 `.\.venv\Scripts\python.exe scripts\run_offline_review.py`로 순차 실행한다. `docs/offline-review.md`와 `docs/README.md` 참조. -O/-OO로 검사를 생략하지 않는다. 실행별 보고서와 실제 소스 지문을 대조하고, 알려진 raw host 계수 차이를 일반 실패 또는 실제 장치 동등성 통과와 혼동하지 않는다.
- 별도 실행기는 `xinput_app.py`, 전체 빌드는 `.\build_xinput.ps1`다. `XINPUTLIGHT_README.md`, `docs/xinput-build.md`, `docs/studio-runtime.md`의 실제 경로와 범위를 확인한다. DLL은 기존 Python 분석의 수치 기준을 보존하며, 모터 변환은 독립 실험 정책이다.
- 새 체인 비교는 `.\.venv\Scripts\python.exe scripts\verify_xinput_chain.py`, 패키지 검사는 `XInputLight.exe --self-test REPORT.json --gui-smoke`다. 후자는 합성 PCM/Tk만 사용한다. 실제 캡처 확인 명령 `scripts/smoke_xinput_capture.py`는 2초간 입력을 열지만 PCM 저장·모터 출력을 하지 않는다. 장치 검증과 혼동하지 않는다.
- 재포장은 `scripts/package_xinput.py dist-xinput/XInputLight --portable`로 수행한다. 빌드 입력 snapshot/receipt가 현재 코드·DLL·동결 파일과 다르면 재빌드한다. 문서/테스트 갱신을 실제 코드 빌드로 오인하지 않는다. 전체 재검토 근거는 `docs/xinput-review.md`에 있다.
- 통합 실행기는 `unified_app.py`, 빌드는 `build_unified.ps1`다. 출력 선택과 실제 활성을 구별하고 `UnifiedSession`의 이전 소유권 정리·DS5 보조 작업 barrier가 완료된 뒤에만 다음 출력을 시작한다. 내부 리맵의 오디오 일시정지와 사용자 전체 정지를 구분한다. 경로·설정·오프라인 계약의 운영 연결 여부는 `docs/unified-architecture.md`를 따른다.
- 통합 전체 QA는 `scripts/run_unified_qa.py`로 새 테스트 프로세스의 `LOCALAPPDATA`와 `APPDATA`를 임시 경로에 격리한다. 기존 복구 journal·설정에 닿지 않도록 모듈 import 전에 환경을 설정한다. 실제 Tk·동결 패키지 검사와 실제 장치 검증은 구분한다. 복구 오류 자체가 복구 진입을 영구 차단하지 않게 하되, 기존 출력 owner의 정리 확인은 우회하지 않는다.
