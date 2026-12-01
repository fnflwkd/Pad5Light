# DS5 1.3.4 QA 수명주기·장치 경계 반영

2026-12-01(KST). 입력은 `64b77a57030bb89b42beb09fd3260bfd6acd7a8b`의 실제 파일이며 제품 고정본은 `b3ca21d92df22f3c27a28eec8c4be84f444d7a88`이다. 공개 `da5a9d8...`와 로컬 인계 `b5eb353...`의 Git 공통 조상은 확인되지 않는다. 아래 비교는 공개 파일, 보존한 통합 작업 트리(`reports/ds5-qa-integration/integrated-before.zip`), QA 최종 파일의 내용별 비교다. 공개 파일을 Git 공통 조상이라고 취급하지 않는다.

검토한 차이를 문맥 패치로 적용했다. 기존 통합 변경과 겹치는 네 파일은 그대로 덮어쓰지 않았다. `xbox_ui.py`와 `remap_ui.py`는 공개 파일을 내용 비교 기준으로 이용한 세 입력 hunk 병합 뒤 통합 gate를 확인했다. `connection_recovery.py`와 `task_exclusion.py`는 QA 동작과 통합 owner 경계를 수동 결합했다. 줄바꿈만 다른 경우는 동작 변경으로 세지 않았다.

| 파일 | 판정 | 의도와 보존/조정 근거 |
|---|---|---|
| `automatic_recovery.py` | 반영 | 실제 입력 단절만 해당 장치 종료/복구로 연결. 일반 오류·메타데이터 재조회 때문에 미적용 편집을 버리지 않음. 원래 장치만 재조회. |
| `device_read_state.py` | 반영 | 단절 대상 경로와 재조회 상태를 보존하며 성공한 같은 장치에서만 해제. |
| `input_preview.py` | 반영 | 관측 오류와 실제 입력 단절을 `input_lost`로 구분. 기존 observer/close owner 유지. |
| `keyboard_preview.py` | 반영 | 등록 실패 callback을 해제하고 실제 등록한 Raw Input만 해제. 부분 정리 상태 유지. |
| `mute_shortcut.py` | 반영 | 키 해제와 HID close를 독립 시도. 실패한 동일 핸들·held 키를 보존하고 새 worker 시작을 차단. |
| `task_exclusion.py` | 통합 전용 조정 | QA의 retained shortcut/Xbox/audio·shutdown 실패 gate를 추가. 기존 출력 선택/실행 gate를 가장 먼저 확인하고 오디오 owner 정리 안내 유지. 일반 작업 차단과 명시적 복구 입구를 구분. |
| `shutdown_cleanup.py` | 반영 | process/audio 정리를 각각 시도. 종료 실패 취소는 미정리 종료가 아니라 창 유지·owner 보존이며 출력 자동 재개 없음. |
| `connection_recovery.py` | 통합 전용 조정 | QA의 `RecoveryResult`, 현재 슬롯 부재 구분, deadline, 같은 핸들 정리 후 reset, 오류 종류별 보존을 반영. 통합의 audio-only 정리 gate·refresh barrier·좁은 명시적 복구 gate 보존. |
| `connection_recovery.py` 닫기 latch | 동등한 수정 존재 | 기존 통합도 종료 취소 후 늦은 worker 재개를 차단. QA `cancel_for_close()`와 기존 `_close_requested`/`_close_cancelled`를 같은 일방향 취소 의미로 연결. 살아 있는 worker를 계속 소유. |
| `studio_ui.py` | 반영 | 현재 설정과 저장 슬롯의 표시상 일치를 구분. 기존 임시 리맵 원복 순서, 다른 장치 채택 금지, retained shortcut의 명시적 재조회 정리, 실제 정리 근거 없는 rumble/device 오류 보존. |
| `studio_slots.py` | 반영 | 기존 serialized IO 경로의 읽기 전용 `match_slot` 분기. 슬롯 활성화/저장 성공으로 취급하지 않음. |
| `studio_slot_match.py` | 반영 | QA 제공 읽기 전용 matcher 신규 파일. 지원 schema·고유 후보·전후 상태 확인. 단순 일치를 활성 슬롯 identity로 주장하지 않음. |
| `common_remap.py` | 반영 | 기존 effect 조회식을 재사용 가능한 메서드로 분리. packet/데이터 의미 동일. |
| `device_settings_ui.py` | 반영 | 현재 설정/슬롯 미확인 상태의 공통 설명 재사용. |
| `remap_ui.py` | 통합 전용 조정 | QA 편집 상태/확인 대화상자 전후 대상 검사, 단절 구분, recovery_path, 슬롯 설명, 변경 시에만 UI 갱신. 기존 Xbox observer의 통합 출력 gate 유지. |
| `xbox_input.py` | 반영 | 실제 입력 단절과 정지 구분, 실행 event 귀속, 실패 close 핸들 보존 및 명시적 재시도, 같은 장치 journal 검사. |
| `xbox_settings_job.py` | 반영 | submit/cancel 잠금 및 실행별 stop event를 큐 제출/실행 전에 검증하여 이전 세션 작업 폐기. |
| `xbox_remap_session.py` | 반영 | 이미 확인한 연결 경로를 복구에 전달. 다른 장치 재열거/채택 없이 원복. |
| `xbox_rumble.py` | 반영 | 실제 비영/전송 실패 뒤만 `needs_stop` 유지. 성공한 0은 해제, 전송 미확인은 보존. XInputLight의 native 게임 입력 구현과 별개. |
| `xbox_source_remap.py` | 반영 | 인계본의 기존 Studio PS/Mute source 처리 및 충돌 방지. 신규 Bridge/Flydigi 트리거 구현 아님. |
| `xbox_preview.py` | 반영 | 기존 observer 상태 갱신·종료에 lock. 새 장치 worker/입력 획득 경로 없음. |
| `xbox_turbo.py` | 반영 | 기존 Studio PS/Mute source의 터보/토글 가능 여부와 표시. |
| `xbox_ui.py` | 통합 전용 조정 | QA retained HID 복구 안내/단절 처리/깨끗한 종료 후 observer 복원을 반영. 기존 늦은 probe·설치 응답 gate와 재부팅 결과 보존. observer 후속 작업은 통합 `intent_generation`에 귀속하여 전체 정지·출력 전환으로 무효화. |
| `hidhide.py` | 반영 | 반전 모드와 숨김/접근 목록의 외부 변경을 쓰기 직전에 다시 확인. 실제 드라이버 조작은 검증하지 않음. |
| `watchdog_service.py` | 반영 | Manual 전환 직전 상태 재확인, 이미 Manual이면 변경 없음. Xbox에 자동 연동하지 않음. |

이 파일군에서 의도적으로 미적용한 QA 제품 기능은 없다. Studio Xbox·리맵·단축키 기능은 보존하며 통합의 다른 출력 활성/전체 정지 경계를 우회하지 않는다. DS5 DSP·캡처 분석식을 이 파일군에서 변경하지 않았다.

## 회귀 연결

- `test_qa134_lifecycle.py`, `test_qa134_final_adversarial.py`를 QA 수정본에서 반영했다. 새 통합 close/refresh 경계를 사용하는 lifecycle fake에 `closing=False`/root를 명시한 fixture 조정만 있다.
- `test_disconnect_recovery.py`, `test_final_flow_fixes.py`, `test_flow_cleanup.py`, `test_review_state.py`의 QA 계약 변경을 반영했다. 실제 정리 근거 없는 오류 삭제·취소 후 미정리 종료를 통과 기대값으로 남기지 않는다.
- 기존 `test_unified_desktop.RecoveryRefreshTests`는 성공 결과를 QA의 명시적 `refresh(RecoveryResult(...))`로 전달한다. 비동기 discover fixture의 `busy=True`는 실제 worker 시작 상태를 나타낸다. gate/barrier/닫기 취소에 대한 검증은 유지한다.
- `test_ds5_qa_lifecycle_integration.py`는 실제 `ShortcutMonitor`/`XboxInput` 상태와 가짜 HID를 `DesktopResources`에 연결한다. 정리 실패 owner 유지·자동 재시도 차단·명시적 재시도·다른 출력 gate·슬롯 부재 복구·종료 취소 및 늦은 Xbox followup의 intent 무효화를 확인한다.

초기 부분 실행은 테스트 모듈 오기, sandbox Tcl 접근 실패, 병합 이전 fixture 차이를 별도 기록했다(`lifecycle-initial.log/json`). Windows Tcl 접근이 가능한 격리 실행 227개에서는 회귀 1개를 찾았다: discover가 작업을 시작하지 못했는데 refresh lock이 남았다. QA의 즉시 미완료 결과 처리를 통합 barrier 통과 후에 복원했다(`lifecycle-regression.log/json`). 변경 경계·QA adversarial을 포함한 후속 **137개, 9.846초, skip 없이 모두 통과**했다(`lifecycle-final.log/json`). 최종 전체 회귀는 상위 통합 보고서를 따른다. 부분 실행 수를 더해 전체 고유 검사 수로 주장하지 않는다.

모든 검사는 임시 APPDATA/LOCALAPPDATA와 모의 장치다. 실제 HID close·키 해제·진동0·드라이버/UAC·컨트롤러 호환성 확인을 뜻하지 않는다.
