# DS5Light QA134 통합의 소스 근거와 변경 추적

2026-12-01(KST). 이 문서는 이식 근거와 파일별 의사결정이며, 실제 통합 검증 결과는 최종 통합 보고서와 `reports/ds5-qa-integration/`의 실행별 기록을 따른다. Bridge는 추가하지 않는다.

## 정확한 비교 기준

- 통합 시작: HEAD `da5a9d8ebcc2eb517c09a3a6ce0f7eaf1b0273dd` + 미커밋 통합 작업 트리. 편집 전 376파일을 `integrated-before.zip/json`에 보존했다. ZIP SHA256 `a34543e8b5f9d4db178b7270415116b44e41e2c63e380c9f88aef63eb47b2c1d`. 기존 통합/QA 기록도 snapshot에 포함했다.
- 검증본: 전체 commit `64b77a57030bb89b42beb09fd3260bfd6acd7a8b`, 제품 고정 `b3ca21d92df22f3c27a28eec8c4be84f444d7a88`. 302 tracked + 329 source-inventory 파일 raw SHA, EXE/portable/source ZIP 및 delivery가 참조하는 manifest/receipt 지문을 실제 재확인했다. source inventory SHA256 `53a730929c6320915c803d05ebbf20864bc21dada71c72e7153b211363a3867f`.
- 검증본 Git은 `b5eb353ab71e4e6c45ca3c367482b499e53fb50f`에서 독립 시작했고 공개 HEAD 객체가 없다. **진짜 공통 Git 조상을 확정하지 않았다.** 공개 HEAD는 보존된 내용 비교 기준으로만 썼다. 제공 로컬 1.3.4 → QA 최종의 별도 차이도 기록했다.
- `scripts/audit_ds5_qa_merge.py`는 원시 Git blob을 `cat-file --batch`로 읽는다. `git archive`의 checkout 줄바꿈 필터를 원문 blob으로 오인하지 않는다. CRLF/LF 차이는 텍스트 byte 단위로 구분하며 raw 지문은 별도 유지한다.
- 초기 `comparison-before.json`의 비UTF8 vendor `Client.h` 1건은 UTF8 decode 실패 때문에 줄바꿈을 내용 변경으로 잘못 분류했다. 최신 `comparison.json`에서 수정했으며 제품/기준 파일은 수정하지 않았다. `Client.h`는 실질 변경 없음이다.
- QA 원본 인계의 delivery/manifest/receipt/공개 비교 기록은 `reports/ds5-qa-integration/qa-handoff/`에 원시 바이트로 보존했다. `comparison.json`은 공개/QA import/QA final/통합 전/통합 현재 지문을 함께 제공한다.

## 중복 수정과 통합 경계

| 변경 의도 | 분류 | 결정 |
|---|---|---|
| CAP-02 정리 실패 stream/PortAudio owner 보존 | 동등한 수정 존재 + 통합 전용 조정 | 기존 통합 정리 registry/barrier를 유지하고 QA의 초기 context 등록·독립 정리·PID 원인 보존을 결합한다. |
| GUI-02 실제 준비 완료 판정 | 동등한 수정 존재 + 반영 | 통합의 현재 열린 stream 쌍/active 판정을 유지하고 단독 App badge 회귀를 반영한다. |
| L04 닫기 의도/늦은 복구 결과 | 동등한 수정 존재 + 통합 전용 조정 | 기존 통합 close latch·명시적 복구 gate를 유지하며 no-slot/timeout/드레인 결과를 병합한다. |
| GUI-03 모든 보조 owner 정지 | 동등한 수정 존재 + 반영 | 통합 desktop barrier의 독립 정지 시도를 보존하고 단독 App/Recovery의 동일 결함 수정을 반영한다. |
| 같은 channel.set 반복 | 통합 전용 조정 | 단독은 실제쓰기 0으로 최적화 미채택이었지만 통합 50ms poll에서는 debounce starvation 회귀가 있었으므로 기존 조건부 갱신을 보존한다. |
| DS5 vs XInput 분석 경로 | 통합 전용 조정 | DS5는 PC 억제 후 동글 DSP, XInput은 PC Studio 유래 DSP·모터 변환. 선택/활성·단일 owner·stop lease·cleanup/barrier·설정분리 경계를 유지한다. |
| 게임 진동/트리거 | 미적용과 이유 | 새 Bridge/게임 요청 획득/Flydigi 전송은 구현하지 않는다. 이식한 기존 DS5 Studio Xbox 기능은 XInputLight 입력 구현이 아니다. |

## 파일별 결정

아래 표는 공개 비교 기준과 실질 차이가 있는 검증본 파일 전부를 추적한다. 줄바꿈만 다른 파일은 `comparison.json`에서 지문으로 대조한다. 원문이 없는 생성물은 삭제 지시로 취급하지 않는다. 기존 파일은 문맥 diff를 검토·적용했고 새 파일은 정확한 인계 지문을 확인했다. 전체 파일 최신 우선 덮어쓰기를 하지 않았다.

| 파일 | 분류 | 이유 |
|---|---|---|
| `.gitattributes` | 반영 | 원문 독립 fixture를 -text로 고정해 raw SHA를 보존한다. |
| `BUILD_FROM_SOURCE_KO.txt` | 통합 전용 조정 | 기존 설명에 검증본/통합 빌드 경로 차이를 명시한다. |
| `CHANGELOG_130.txt` | 반영 | 로컬 1.3.0~1.3.4의 기존 기능 변경 의도와 이력을 보존한다. |
| `CHANGELOG_131.txt` | 반영 | 로컬 1.3.0~1.3.4의 기존 기능 변경 의도와 이력을 보존한다. |
| `CHANGELOG_132.txt` | 반영 | 로컬 1.3.0~1.3.4의 기존 기능 변경 의도와 이력을 보존한다. |
| `CHANGELOG_133.txt` | 반영 | 로컬 1.3.0~1.3.4의 기존 기능 변경 의도와 이력을 보존한다. |
| `CHANGELOG_134.txt` | 반영 | 로컬 1.3.0~1.3.4의 기존 기능 변경 의도와 이력을 보존한다. |
| `README.md` | 미적용과 이유 | 단독 README 축약은 적용하지 않고 통합 제품 설명과 현재 통합 안내를 유지한다. |
| `SOURCES.md` | 반영 | vendor 최적화 원문 SHA·출처·MIT와 로컬 수정 고지를 추가한다. |
| `XBOX_KO.txt` | 반영 | 이식한 기존 DS5 Xbox 기능·한계 설명을 갱신한다. XInputLight 게임 입력과 구분한다. |
| `app.py` | 통합 전용 조정 | preset 저장과 game-link 실패 분리, 실제 준비 상태, 종료 stop 독립 시도, timer/battery 세대 보호를 이식하며 통합 자동저장·출력 hook을 유지한다. |
| `assets/ATTRIBUTION.md` | 미적용과 이유 | QA에서 빠진 기존 자산 고지를 삭제하지 않는다. 기존 출처 보존이 우선이다. |
| `audio.py` | 통합 전용 조정 | 초기 PortAudio 등록, 같은 owner 보존, 독립 cleanup, PID 실패 진단을 병합한다. 현재 stream 준비 판정·통합 외부 stop lease를 유지한다. |
| `automatic_recovery.py` | 반영 | 확인된 동일 장치 단절과 일반 오류를 구분하고 관리/수동복구 작업 배타와 journal 순서를 보존한다. |
| `battery.py` | 반영 | 작업별 event와 세대를 사용해 취소 후 늦은 결과를 폐기한다. 5분/최소화 정책을 유지한다. |
| `build.ps1` | 통합 전용 조정 | 단독 빌드 의미를 보존하며 helper 컴파일 receipt 및 버전 정보를 반영한다. 통합 최종 빌드는 build_unified.ps1이다. |
| `common_remap.py` | 반영 | 같은 장치의 동작 전 조건을 다시 확인하고 일반 리맵 복원·취소 조건을 보존한다. |
| `connection_recovery.py` | 통합 전용 조정 | no-slot 결과·명시적 복구·timeout·모든 owner 정리를 이식한다. 통합 복구 gate/barrier와 닫기 의도 latch를 유지한다. |
| `device_read_state.py` | 반영 | 공유 장치 조회 상태와 복구 대상/종료 상태를 일관되게 판정한다. |
| `device_settings_ui.py` | 반영 | 장치 조회·설정 작업의 늦은 결과와 복구 상태를 구분한다. |
| `docs/qa-134-build.md` | 반영 | 앞 단계 단독 검증 기록을 역사적 증거로 보존한다. 이번 통합 실행 결과로 표시하지 않는다. |
| `docs/qa-134-final-dsp.md` | 반영 | 앞 단계 단독 검증 기록을 역사적 증거로 보존한다. 이번 통합 실행 결과로 표시하지 않는다. |
| `docs/qa-134-final-gui.md` | 반영 | 앞 단계 단독 검증 기록을 역사적 증거로 보존한다. 이번 통합 실행 결과로 표시하지 않는다. |
| `docs/qa-134-final-independent.md` | 반영 | 앞 단계 단독 검증 기록을 역사적 증거로 보존한다. 이번 통합 실행 결과로 표시하지 않는다. |
| `docs/qa-134-final.md` | 반영 | 앞 단계 단독 검증 기록을 역사적 증거로 보존한다. 이번 통합 실행 결과로 표시하지 않는다. |
| `docs/qa-134-handoff.md` | 반영 | 앞 단계 단독 검증 기록을 역사적 증거로 보존한다. 이번 통합 실행 결과로 표시하지 않는다. |
| `docs/qa-134-report.md` | 반영 | 앞 단계 단독 검증 기록을 역사적 증거로 보존한다. 이번 통합 실행 결과로 표시하지 않는다. |
| `hidhide.py` | 반영 | 외부 allowlist 변경과 inverse 상태를 재검사하고 검증 없이 기존 journal/설정을 덮어쓰지 않는다. |
| `input_preview.py` | 반영 | 실제 입력 단절과 잘못된 report/큐 오류를 구분하며 관찰 상태를 정리한다. |
| `keyboard_preview.py` | 반영 | 실제로 소유한 Raw Input 등록만 해제한다. |
| `mute_shortcut.py` | 반영 | HID close/key release를 독립 시도하고 실패한 같은 handle과 오류를 보존해 새 작업을 차단한다. |
| `native/build-vigem.ps1` | 반영 | 오래된 PC venv 기본값을 현재 소스 .venv로 바꾸고 compiler/helper 근거를 보존한다. |
| `native/verify-vigem.py` | 반영 | ViGEm ABI/동결 입력의 검증 근거를 보존한다. |
| `remap_ui.py` | 통합 전용 조정 | 확인 대화상자 후 snapshot/owner를 재검사하고 입력테스트·단절/임시 편집 처리를 갱신한다. 통합 출력 gate는 유지한다. |
| `requirements-qa134.txt` | 반영 | 검증본의 고정 의존성 버전 기준을 명시한다. 기존 venv를 복사하지 않는다. |
| `runtime_guard.py` | 반영 | 장치/PID/형식 보호를 그대로 유지하고 확인된 부재 및 PID 변경 원인을 보존한다. |
| `scripts/benchmark_qa134_dsp.py` | 미적용과 이유 | 단독 성능 측정 도구다. 이번 범위에서 성능 측정을 다시 했다고 주장하지 않으며 기존 결과는 역사적 자료로 보존한다. |
| `scripts/benchmark_qa134_gui.py` | 미적용과 이유 | 단독 GUI 성능 측정 도구다. 통합 lifecycle/Tk 검증을 사용하고 기존 성능 수치를 통합 실측으로 전환하지 않는다. |
| `scripts/build_qa134_helper.py` | 반영 | 단독 검증 도구의 원래 범위를 유지하고 통합의 격리 실행·빌드 검증에 필요한 연결만 반영한다. |
| `scripts/check_qa134_windows.py` | 미적용과 이유 | 단독 app.py/exe용 GUI 자동 실행 도구다. 통합 source/frozen self-test를 사용한다. |
| `scripts/package_qa134_final.py` | 미적용과 이유 | 단독 전용 패키지명·고정 기준·배포 위치를 통합에 이식하지 않는다. 통합 packaging/receipt 검증을 사용한다. |
| `scripts/qa134-runtime-modules.json` | 반영 | 단독 검증 도구의 원래 범위를 유지하고 통합의 격리 실행·빌드 검증에 필요한 연결만 반영한다. |
| `scripts/run_qa134.py` | 반영 | 단독 검증 도구의 원래 범위를 유지하고 통합의 격리 실행·빌드 검증에 필요한 연결만 반영한다. |
| `scripts/soak_qa134_engine.py` | 미적용과 이유 | 이전 단독 Engine soak 도구와 기존 측정 결과다. 이번 통합 회귀와 실제 장치 검증을 구별한다. |
| `scripts/verify_qa134_build.py` | 통합 전용 조정 | 단독 검증 도구의 원래 범위를 유지하고 통합의 격리 실행·빌드 검증에 필요한 연결만 반영한다. |
| `shutdown_cleanup.py` | 반영 | 정리 실패는 owner와 오류를 보존한다. 취소는 앱 종료 취소이며 출력 자동 재개가 아니다. |
| `studio_slot_match.py` | 반영 | 장치 읽기 전용으로 유일하게 일치한 현재 설정을 표시한다. 활성 슬롯을 추측하거나 저장하지 않는다. |
| `studio_slots.py` | 반영 | 읽기 전용 slot matching을 기존 직렬 장치 실행 경로에 연결한다. |
| `studio_ui.py` | 반영 | 현재 슬롯 미확인/최근 일치/임시 리맵 전 일치를 구분하고 shortcut retained-owner 차단·명시적 조회 재시도를 보존한다. |
| `task_exclusion.py` | 통합 전용 조정 | shortcut 잔류 owner와 입력테스트 교차 배타를 기존 통합 gate 및 잔류 오디오 정리 설명과 결합한다. |
| `temporary_remap.py` | 반영 | 실패한 rollback의 같은 lock을 보존하고 후속 검증 복구 대상으로 표시한다. owned_temporary_base는 같은 장치/동일 expected일 때만 원본을 읽는다. |
| `test_automatic_recovery.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_compat.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_crash_compat_review.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_device_settings.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_disconnect_recovery.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_engine_lifecycle.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_final_flow_fixes.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_final_queue_audit.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_firmware_review.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_flow_cleanup.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_flow_review_20261122.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_guard_reconnect.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_hidhide_coexist.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_input_preview.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_keyboard_preview.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_keyboard_recovery.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_live_review.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_minimal_reconnect.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_optimization_audit.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_preset_cross.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_program_review.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_qa134_build.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_qa134_capture.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_qa134_final_adversarial.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_qa134_final_dsp.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_qa134_final_package.py` | 미적용과 이유 | 미사용 단독 package_qa134_final 도구 전용 검사다. 통합 packaging 회귀를 유지한다. |
| `test_qa134_final_viewport.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_qa134_gui.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_qa134_lifecycle.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_recovery_priority.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_recovery_remap_20261126.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_reset_protocol.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_review_state.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_save_queue.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_stability_20261122.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_studio_slot_match.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_studio_ui.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_submit_review.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_temporary_remap.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_toggle_recheck.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_watchdog_service.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_xbox.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_xbox_error_recovery.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_xbox_live_settings.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_xbox_preview.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `test_xbox_source_remap.py` | 반영 | 검증본 회귀의 실패 조건/fixture 계약을 보존한다. 통합 전용 fixture 조정은 별도 회귀에서 검증한다. |
| `tests/fixtures/ds5audio_before_qa134.py` | 반영 | 검증본 최적화 이전 원문을 독립 oracle로 보존한다. 실제 운영 모듈과 혼동하지 않는다. |
| `translations.py` | 반영 | 종료 취소 안내와 실패 의미를 한국어/영어에서 유지한다. |
| `ui_viewport.py` | 반영 | MONITORINFO와 포인터 타입만 재사용하고 실제 모니터 좌표는 매 호출 다시 읽는다. |
| `vendor/ds5audio_original.py` | 반영 | 완전 frame 정상 buffer의 front 2채널 byte 추출만 NumPy로 바꾸고 원문 fallback/오류·경계·고지를 유지한다. |
| `vendor/vigem/DS5LightClient-manifest.json` | 미적용과 이유 | QA Git의 비추적 생성물/고지 누락을 삭제 지시로 해석하지 않는다. 통합 재빌드의 실제 DLL/소스 manifest와 라이선스 고지를 보존한다. |
| `vendor/vigem/DS5LightClient-notices/Zig-MIT.txt` | 미적용과 이유 | QA Git의 비추적 생성물/고지 누락을 삭제 지시로 해석하지 않는다. 통합 재빌드의 실제 DLL/소스 manifest와 라이선스 고지를 보존한다. |
| `vendor/vigem/DS5LightClient-notices/libcxx.txt` | 미적용과 이유 | QA Git의 비추적 생성물/고지 누락을 삭제 지시로 해석하지 않는다. 통합 재빌드의 실제 DLL/소스 manifest와 라이선스 고지를 보존한다. |
| `vendor/vigem/DS5LightClient-notices/libcxxabi.txt` | 미적용과 이유 | QA Git의 비추적 생성물/고지 누락을 삭제 지시로 해석하지 않는다. 통합 재빌드의 실제 DLL/소스 manifest와 라이선스 고지를 보존한다. |
| `vendor/vigem/DS5LightClient-notices/libunwind.txt` | 미적용과 이유 | QA Git의 비추적 생성물/고지 누락을 삭제 지시로 해석하지 않는다. 통합 재빌드의 실제 DLL/소스 manifest와 라이선스 고지를 보존한다. |
| `vendor/vigem/DS5LightClient-notices/mingw-COPYING.txt` | 미적용과 이유 | QA Git의 비추적 생성물/고지 누락을 삭제 지시로 해석하지 않는다. 통합 재빌드의 실제 DLL/소스 manifest와 라이선스 고지를 보존한다. |
| `version_info.txt` | 반영 | 로컬 1.3.4 기반 버전/PE 정보를 유지하며 공개 릴리스로 표시하지 않는다. |
| `watchdog_service.py` | 반영 | 승인된 manual 요청 실행 직전에 서비스 시작 유형을 다시 확인한다. 자동 Xbox 연동은 추가하지 않는다. |
| `xbox_input.py` | 반영 | 입력 단절/이전 stop_event/설정 queue와 실패한 HID owner를 보존한다. neutral/rumble/device 정리를 독립 추적한다. |
| `xbox_preview.py` | 반영 | publish와 finish를 직렬화하여 종료 뒤 늦은 입력이 표시를 되살리지 못하게 한다. |
| `xbox_remap_session.py` | 반영 | 동일 장치 session의 리맵 전환·복원·유효성 확인을 유지한다. |
| `xbox_rumble.py` | 반영 | 닫힌 handle 재전송을 막고 명시적 0 전달과 장치 부재/실패를 구분한다. |
| `xbox_settings_job.py` | 반영 | submit/cancel을 잠그고 요청의 stop_event와 실제 owner를 실행 직전 다시 확인한다. |
| `xbox_source_remap.py` | 반영 | 기존 DS5 Studio Xbox의 PS/Mute와 일반 버튼 소스를 독립 처리한다. XInputLight 게임 입력 기능이 아니다. |
| `xbox_turbo.py` | 반영 | 기존 DS5 PS/Mute·face button turbo/toggle 독립 설정 및 UI를 보존한다. |
| `xbox_ui.py` | 통합 전용 조정 | 정상 종료 후 shortcut/slot 조회와 오류 종류별 정리를 이식한다. 통합 선택/활성 gate와 늦은 popup 차단을 유지한다. |

## 검증 증거의 해석

- `remaining-runtime-regression.log/json`: 임시 설정 경로에서 `test_temporary_remap`과 `test_studio_slot_match` 13개 통과. 실제 장치 쓰기/출력은 없다.
- `remaining-tests.patch` 및 `remaining-tests-applied.json`: 임시 리맵 + 33개 회귀 파일의 검토한 문맥 hunk와 적용 후 원문 일치를 보존한다. 이후 통합 전용 fixture 보정은 최종 현재 지문/전체 회귀로 확인한다.
- 단독 QA 보고서의 과거 성능 측정과 현재 통합 실행은 다르다. 기존 1,224개/통합 1,483개를 고정 통과 기준으로 삼지 않으며 현재 discovery의 실제 실행 수·오류·skip·source 지문을 기록한다.
- 실제 Studio/DualSense/Flydigi 전환, 실제 모터 0/키 해제/트리거 해제 전달, 20348+ 게임별 캡처·체감/지연·장시간 실기 검증을 이식/모의 통과로 대신하지 않는다.
