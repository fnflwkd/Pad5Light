# DS5Light 1.3.4 최종 QA본의 통합 반영

2026-12-01(KST). 검증 완료한 단독 DS5Light의 수정·최적화를 기존 DS5Light/XInputLight 통합 앱에 반영한다. Bridge나 새 게임 진동/트리거 backend는 추가하지 않는다.

## 소스와 병합 기준

검증본 전체 commit은 `64b77a57030bb89b42beb09fd3260bfd6acd7a8b`, 제품 고정점은 `b3ca21d92df22f3c27a28eec8c4be84f444d7a88`이다. 302 tracked/329 inventory 파일과 인계 EXE·ZIP·manifest의 raw SHA를 다시 확인했다. 공개 태그나 최종 세 커밋만 사용하지 않고 로컬 1.3.4 누적 변경과 `c8bd2fb` 기능 QA까지 반영했다.

통합 시작은 `da5a9d8ebcc2eb517c09a3a6ce0f7eaf1b0273dd`와 미커밋 작업 트리다. 독립 import로 시작한 QA 저장소와 진짜 Git 공통 조상을 확인하지 못했다. 공개 내용, QA 인계/최종 소스, 편집 전 통합 snapshot의 파일별 문맥 차이를 비교했다. [117파일 판정과 근거](ds5-qa-integration-provenance.md), [캡처·DSP](ds5-qa-capture-merge.md), [수명주기·장치](ds5-qa-lifecycle-merge.md)를 따른다. 편집 전 소스·기존 delivery는 `reports/ds5-qa-integration/`에 보존했다.

DS5 기능·결함·최적화의 기준은 최종 QA본이다. 통합본이 전반적으로 더 우수하다고 판단한 것이 아니다. 단독본에 없는 출력 전환 보호와 겹치는 수정만 의도를 결합했다. 반영·동등한 수정 존재·통합 전용 조정·미적용과 이유로 추적하며, 단독 포장/성능 도구를 채택하지 않은 이유는 제품 기능 제거와 구별한다.

## 반영과 통합 조정

- 기존 Studio Xbox/PS·Mute/터보·리맵·읽기 전용 슬롯 일치 표시와 복구를 반영했다. 슬롯 일치를 활성 슬롯 확인이나 저장으로 취급하지 않는다.
- 단축키 key/HID와 Xbox HID close 실패는 같은 owner를 보존한다. 보조 barrier에서 실패하면 새 출력을 막고 명시적 재시도로만 진행한다.
- 캡처 초기 context/stream 등록, PID 변경 원인, helper/registry 독립 정리, controls 잠금과 현재 열린 stream 쌍 판정을 결합했다. 열거 중 남은 실패 PortAudio도 barrier에서 worker로 회수한다. helper 재시도 완료가 확인되면 그 일시 오류만 해제한다.
- preset 저장 성공/독립 game-link 실패 구분, 종료 독립 정리, 종료 취소·battery 세대·단일 timer를 반영했다. 통합 취소에서 화면 polling은 복원하지만 출력 lease는 재개하지 않는다. 예약 poll 안의 종료 취소도 timer 하나를 유지한다.
- 같은 채널값 갱신을 생략하는 기존 통합 수정은 50ms poll의 자동저장 지연 회귀 근거로 보존했다. 단독 QA의 1초 poll 측정을 그대로 일반화하지 않았다.
- 정상 complete-frame 전면 두 채널 byte 추출만 NumPy로 개선했다. 원문 fixture/hash·fallback·MIT/수정 고지, DSP 수식·계수·패킷/양자화 경계를 유지한다. viewport는 ctypes 타입만 재사용하고 모니터 값은 매번 조회한다.
- 늦은 Xbox 종료 후속 단축키/슬롯 조회는 통합 의도 세대를 확인한다. 복구 discover가 시작되지 않은 경우도 lock을 미완료 상태로 해제한다.

선택/실제 활성, 단일 owner, 전체 정지 우선·이전 세션 무효화, 정리 실패 보존, fallback 금지, 보조 barrier·명시적 복구, RuntimeGuard 형식·PID·장치 보호, 공통/출력별 설정 분리를 보존한다. DS5는 동글 DSP, XInput은 PC Studio 유래 DSP다. 선행 게임 입력/트리거 모의 계약은 유지하고 실제 transport는 미구현 상태다.

## 검증과 산출물

최종 전체 회귀와 새 실행 파일 빌드를 완료했다. 과거 단독 1,224개/통합 1,483개를 고정 통과 기준으로 사용하지 않았다. 실제 Windows 10 build 19045, Python 3.12.14/Tcl 8.6.12 환경이다.

| 검증 | 실제 결과 | 증거 (`reports/ds5-qa-integration/`) |
|---|---|---|
| 격리 전체 discovery | 1,649개 모두 통과, 247.554초, skip 없음; wrapper 250초/exit 0, 검사 전후 소스 지문 동일 | `full-suite.log/json` |
| 독립 PCM 회귀 | 기존 490,500프레임/1,800블록 float·PCM 동일 + 원문 최적화 전 oracle 92,160프레임 exact | 전체 log, `test_qa134_final_dsp.py` |
| 소스/동결 실제 Tk | 무출력 시작·640×400·양방향 전환·전체 정지·오래된 lease·초기화 실패/no fallback·정리 실패/재시도·종료 취소·설정 분리 통과 | `source-selftest.json`, `frozen-selftest.json` |
| 최종 DLL 독립 전체 체인 | 12설정·84패킷·35,256프레임, 최대 모터 오차 0 | `chain.json` |
| 전체 오프라인 재검토 | 필수 검사 통과, protocol 16/16. strict raw-host 계수의 기존 `2^-24` 차이는 그대로 기록 | `offline-review-summary.json` |
| EXE 실제 내장 코드/버전/자산 | 84앱 모듈 code object가 현재 소스와 동일, PE 1.3.4/x64 GUI, frozen 1,133파일과 helper/native receipt 일치 | `final-build-verification.json` |
| 보호 대상 지문 | 기존 40파일 중 38개 동일. RuntimeGuard 진단·단절 처리와 vendor byte 추출만 의도대로 변경 | `preserved-boundaries.json` |

부분 실행을 합쳐 고유 테스트 수로 주장하지 않는다. 중간에는 기존 복구 API fixture 차이, sandbox Tcl 접근 문제, 동시 편집 중 부분 runner의 지문 불일치가 있었다. 모두 로그를 남겼으며 최종 고정 입력 전체 실행과 구분한다. 병합에서 발견한 복구 조회 잠금과 예약 poll 종료취소 중복도 최종 회귀에 포함했다. 기존 Tk 테스트의 destroyed-root ThemeChanged 진단은 남지만 unittest 실패나 통합 callback 오류는 없다.

실행 파일은 `dist-unified/DS5Light/DS5Light.exe`이며 `_internal` 등 폴더 전체가 필요하다. SHA256은 `9b313fe8fb73e8db2cd9206c14b575c49044322c1c2ac5efde224591b5c12f93`이다. 최종 portable·대응 소스 ZIP 지문과 archive별 실제 바이트 대조는 `delivery.json`을 따른다. 기존 통합 portable은 `work/DS5Light-Unified-before-qa134.zip`, 이전 delivery는 `baseline-unified-delivery.json`으로 보존했다.

`build_unified.ps1`은 새 native DLL/helper → 임시 APPDATA/LOCALAPPDATA 전체 discovery → PyInstaller → frozen 합성/Tk self-test → 내장 code object/PE 1.3.4/receipt 검증 순서다. 컴파일 전후 helper receipt와 2세대 통합 receipt가 소스·DLL·도구·자산·동결 파일을 연결한다.

`docs/qa-134-*.md`는 앞 단계의 역사적 기록이다. 기존 성능 수치를 이번 통합 실측으로 표시하지 않는다. 실제 장치·모터 0/키 해제/트리거 전달·게임별 캡처(20348+)·Space Station·물리 지연·체감·장시간 안정성은 미검증이다. 드라이버·펌웨어·실제 사용자 설정을 변경하지 않는다.
