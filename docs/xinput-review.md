# 실행기 전체 재검토

2026-12-01. 기존 실행 파일을 기준으로 전체 흐름, 실제 코드, 단위 테스트의 빠진 경로, 원문 DSP, 빌드/패키징과 검증 기록을 대조했다. 대상은 xinputlight 실행기의 모든 계층과 재사용하는 선정 DS5Light 경로다. 원본 DS5Light의 별도 리매핑·가상패드·Studio 관리 기능 전체를 실행 검증한 것은 아니다.

## 발견한 결함과 수정

| 문제 | 영향 | 수정과 확인 |
|---|---|---|
| 프로세스 캡처의 매 읽기마다 다른 clock offset | 같은 helper packet을 나눠 읽을 때 시각이 미세하게 역행하여 정상 입력을 오래된 순서로 거부 | 세션별 offset 고정. 반복 helper timestamp와 읽기 지연 회귀 추가. |
| engine close/start 경쟁 | close가 설정한 취소를 동시에 시작한 세션이 지울 수 있음 | 종료 직렬화, 종료 중 시작 거부, startup·close 경합 테스트. |
| 연결 해제 후 종료를 계속 차단 | 마지막 성공 출력이 nonzero이면 패드를 다시 연결하기 전 창을 닫지 못함 | 명확한 XInput1167을 별도 상태로 보존. 닫힘·disarmed·연결 없음 확인 시 종료 허용. 0 전달 성공으로 위장하지 않으며 일반 오류는 정리 재시도. |
| 장치 선택이 인덱스/이름 변화나 재실행으로 소실 | 원하지 않은 기본 입력이 선택될 수 있음 | endpoint identity 저장·복원, 소실/모호함은 명시적 선택 요구. PID identity도 시작 버튼 시 확보. |
| 최소 창에서 정지 버튼이 사라짐 | 780×650에서 하단 버튼 unmapped, 상태 높이2px | 하단 제어를 별도 grid로 고정, 탭 내용 스크롤. 실제 Tk에서3탭×2크기 확인. |
| 첫 패킷 전 정지·종료 callback 상태 | UI가 대기 상태로 남거나 종료 중 시작 호출 가능, poll 중복 | 상태 전환·busy/closing guard와 대기 하나 유지. 예외적인 mainloop 종료도 정리. |
| source 실행이 native/의 오래된 DLL 우선 | 새 DLL을 빌드해도 테스트가 이전 DLL을 사용할 수 있음 | source는 build/native 우선, frozen은 packaged native만 사용. 경로 회귀와 ABI 공통 loader. |
| 이전 EXE를 현재 소스로 재포장 가능 | source zip/manifest가 실행 파일의 실제 코드를 설명하지 않을 수 있음 | 빌드 전 코드/바이너리 snapshot, frozen 입력·모든 파일 receipt, 재포장 전 현재 코드·DLL·의존성·동결 파일 비교. 변경 시 재빌드 요구. |
| 컴파일러가 사용자 전역 캐시 필요 | 제한된 환경의 기존 네이티브 비교4개가 AccessDenied로 실행되지 않음 | 공통 workspace cache 환경과 Zig0.13.0 확인. 검사 실패를 알려진 계수 차이로 오인하지 않음. |
| 캡처 검증 실패의 증거 누락 | 조회/close 오류에서 오래된 성공 JSON이 남거나 원래 오류를 잃음 | 조회 전 새 running 기록, 오류/정리 실패 분리, 최종 status/시각, 패킷0개는 inconclusive. |
| frozen self-test 범위/대기 | vendor AST 경로를 실행하지 않으며 오류 창에서 무기한 기다릴 수 있음 | 재샘플러 자산 실행·helper 존재 확인, 빌드 검사60초 제한. |

## DSP·중복·성능 판단

PC 억제와 int16 경계 → Studio LPF/split/Envelope/Gate → 설정 곡선/carrier/tanh/Mix/Replace/Native/AA → 에너지/모터 변환 순서는 원문 기준과 일치한다. 이번 수정에서 DSP 식·계수·모터 배분 정책을 바꾸지 않았다. Python/C++ 원문 비교 구현의 중복은 독립 기준이므로 합치지 않는다. DLL 로드/ABI 확인과 참조 컴파일 환경의 실제 중복은 공통 함수로 줄였다.

33열 진단 trace가 제품 경로에서 과다한 것은 맞지만, 480프레임4000쌍 교차 측정에서 모든 기록을 없앤 절감 상한은 중앙값 약3.7µs였다(20.9→17.2µs). 필요한 gated 출력까지 생략한 실험이므로 실제 최적화 이득은 이보다 작을 수 있다. 수ms의 전체 체인에 비해 작아 제품 경로를 늘리지 않았다. 실험 증거는 reports/xinput-build/trace-cost-audit.json, 임시 실험물은 work/dsp-review/다. 측정에는 OS 스케줄링 지연이 포함된다.

## 증거와 한계

실제 재검증 결과:

- 기존 PC84개(24.944초) + Studio/계약17개(7.827초) + 수정 실행기114개(9.993초) = **215개 통과**. 실행기114개는 캡처16/출력14/엔진19/파이프라인14/GUI25/native8/build10/smoke8이다.
- 전체 오프라인 비교 reports/offline-review/20261130T172424253814Z/:1,211사례 strict는 기존 계수2^-24 차이만 남아 exit1/known_raw_host_difference. 계수111사례·Gate102직접/73연결·gain7,481설정·블록 경계·프로토콜16개 통과. 처음의 캐시 AccessDenied 실패 기록은 20261130T171943497711Z/에 남겼다.
- 최종 DLL 전체 체인12설정/84패킷/35,256프레임에서 분석·파형 비트 일치, 독립 모터 변환 오차0: reports/xinput-build/chain-20261130T173148723979Z.json.
- 수정본 빌드·receipt 검증·frozen 합성 PCM/GUI/vendor AST resampler 검사 통과: review-build.log, frozen-selftest.json. 100개480프레임 전체 계산 중앙1.207ms/p95 2.644ms/최대3.317ms는 캡처·전송을 포함하지 않는 단일 실행 수치다.
- 실제 GUI 크기 gui-layout-review.json:3탭×2크기에서 하단 시작/정지 표시 확인. 실제 WASAPI capture-smoke.json:2초199패킷/95,520프레임·최대 age10ms·정상 종료. PCM 저장·패드 출력 없음, 연결 슬롯0개.

현재 산출물은 status.md에 기록한다. 소스/DLL/패키지 지문을 함께 대조한다. 실제 GUI 크기 검사, 캡처, frozen 자체 검사, 오프라인 수치 비교를 구분한다.

raw host expf와 canonical 계수의 기존2^-24 차이를 그대로 별도 진단으로 유지한다. 동일 계수 처리식/호스트 파형 일치를 Pico·DualSense·Flydigi의 실제 동일 체감으로 확대하지 않는다. 게임별 캡처20348 이상 실기, 두 대상 패드·Space Station 병용, 장시간 경합/전체 지연은 남는다. 빌드 receipt는 실수로 섞인 오래된 산출물을 검출하는 장치이며 서명/악의적 변조 방지를 뜻하지 않는다.
