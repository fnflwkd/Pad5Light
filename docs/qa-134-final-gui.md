# GUI 성능·자원 검증 및 F02 메모리 결함 수정

기준은 `c8bd2fb0481b5f9cba7ad33fbd245b8bdb0cd7c7`의 격리 snapshot(`work/qa134-final/baseline-source`)이다. 현재 수정 중인 소스와 섞지 않았다. 각 JSON의 `source_root`, `product_fingerprints`가 실제 import 경로와 파일 지문이며 `benchmark_script`는 실행 계측기 지문이다. 실측으로 확인한 F02 `ui_viewport.work_area` 타입 잔류만 수정했다. 동일 채널 set 제거 후보는 적용하지 않았다.

## 방식과 재현

Windows10 build19045, Python3.12.14 x64, Tcl8.6.12, Tk scaling1.3333, 논리CPU8. 1040×900 실제 Tk 창을 표시했다. 프로세스별 새 APPDATA/LOCALAPPDATA를 **제품 import 전에** `source/work/qa134-final/gui-*`로 격리했고 종료 후 임시 설정을 제거했다. 실제 캡처·출력 대신 Event를 기다리는 모의 Engine thread를 사용했다. 배터리는 실제 worker/queue 경로로 빈 장치 목록을 처리하며 Studio 자동 조회와 실제 장치 I/O는 차단했다.

각 모드는 새 프로세스에서 2초 warmup 후 12초 측정, idle→active→cycles 순서를 3회 반복했다. 50ms Tk heartbeat, 1초 Win32 RSS/private/handles/Python threads/Tk timers/Queue sampler를 포함하므로 CPU 값은 계측 부담을 포함한다. 원코어100% 기준이며 작업 관리자 전체CPU(8논리CPU)와 다르다. heartbeat는 예약시각보다 늦어진 시간으로 오디오 종단지연이나 입력장치 반응시간이 아니다. p95는 정렬표본의 `floor(.95*(n-1))`번째 값(lower quantile)이며 3회 반복의 분산은 표본 표준편차로 별도 제시한다. callback 비용은 벽시계 시간이며 상위/하위 호출은 중첩되므로 합산하지 않는다.

```powershell
.\.venv\Scripts\python.exe scripts/benchmark_qa134_gui.py --seconds 12 --warmup 2 --repeats 3 --label baseline --source-root work/qa134-final/baseline-source
.\.venv\Scripts\python.exe scripts/benchmark_qa134_gui.py --scenario soak --seconds 120 --warmup 2 --source-root work/qa134-final/baseline-source --output reports/qa-134-final/gui-soak-120s.json
.\.venv\Scripts\python.exe scripts/benchmark_qa134_gui.py --scenario allocation --seconds 30 --warmup 2 --source-root work/qa134-final/baseline-source --output reports/qa-134-final/gui-allocation-30s.json
```

## 3회 반복 baseline

| 실제 GUI + 모의 상태 | 원코어CPU 평균 ± 표준편차 | 최소~최대 | heartbeat p95 범위 | heartbeat 최대 |
|---|---:|---:|---:|---:|
| 빈 설정 idle | 2.689 ± 0.642% | 1.951~3.122% | 10.940~11.053ms | 51.876ms |
| 6ch 모의 Engine 활성 | 3.470 ± 0.886% | 2.472~4.165% | 10.888~11.350ms | 50.465ms |
| 매100ms start→옵션/stop→poll 반복 | 53.865 ± 7.915% | 44.784~59.299% | 29.791~59.968ms | 161.694ms |

cycles는 약3회 시작/정지/초로 12초당35~36회 시작했다. 이 강한 조작 부하의 CPU를 일반 활성 오디오 상태 CPU로 해석하지 않는다. cycles render callback 최대9.281ms, tick 최대36.473ms였고, heartbeat 최대161.694ms에는 Tk 후속 layout/paint/OS 예약도 포함된다. 해당 3회 표본에서 200ms를 넘는 heartbeat 지연은 없었다. 렌더링 전체를 다시 설계할 근거로 사용하지 않는다.

idle timer2~4, active3~5, cycles6~8개 범위이며 계측 heartbeat/sampler/종료 watchdog과 상태별 autosave timer도 포함한다. 시작/종료 phase 때문에 순간 개수가 다르며 단순 전후차를 누수로 해석하지 않는다. 모든 trial의 실제 App.close 완료 후 fake Engine0·Python thread1이고 queue가 누적되지 않았다. 12초 private 변화는 idle0, active -28,672~0byte, cycles -28,672~233,472byte였다. 장기 판정은 아래 별도 시간창과 구분한다.

## 채택하지 않은 최적화 후보

`App.render`는 활성 장치의 동일 채널을 매 tick `StringVar.set`하여 session debounce를 다시 예약한다. 하지만 `SessionStore.save`는 검증 후 동일 dict면 반환한다. active 3회×12초에서 save36회·**실제 atomic write0회**였다. save callback 합계는 9.7377ms/36초(관찰 벽시계의0.0271%)이고, 실제 변경 후 최초 저장은 warmup에 끝났다. 매초 디스크 쓰기/저장 굶주림이라는 가설은 반증됐다. 동일 채널 set 제거는 절감 가능한 비용이 작으므로 이번에 적용하지 않았다. 전후 수치를 꾸며내지 않으며 GUI CPU 최적화 변경0건이며 아래 F02 메모리 결함 수정1건과 구분한다.

cycles는 옵션을 연속 변경하므로 debounce가 이어지는 동안 disk write0회가 정상이다. 반복 종료 뒤 1.1초 유휴와 실제 App.close를 거쳐 마지막 설정을 저장했고, 이 정리 시간은 CPU 측정창 밖이다.


## F02: 반복 모니터 작업영역 조회의 타입 잔류

120초 baseline에서352회 모의 시작/351회 측정창 내 정지 후 private가2,674,688byte 증가했다. 별도30초 tracemalloc에서GC 후 retained422,851byte 중 ui_viewport에334,253byte가 귀속됐다. `work_area`가 호출마다 `MonitorInfo(ctypes.Structure)`를 새로 만들고 `ctypes.POINTER(MonitorInfo)`를 Win32 함수 인수 타입으로 등록하여 CPython ctypes 전역 pointer type cache가 매번 새 클래스를 유지하는 원인이 확인됐다.

독립 회귀(`test_qa134_final_viewport.py`)는 가짜 Win32 함수와 창을 사용한다. c8에서250번 조회 후 cache entry가250개 늘어나 해당 테스트1개가 실패했다(`gui-viewport-before.log`,4개 중3통과1실패). 구조체/포인터 타입을 모듈에 한 번 선언하도록 바꾼 뒤4개 모두 통과했다(`gui-viewport-after.log`). 모니터 좌표 변경을 매번 다시 읽으며 WinAPI 실패·장치 창 handle 형식 오류의 기존 screen fallback과40byte Win32 구조체 크기도 유지했다. 작업영역 결과를 캐시하지 않는다.

후보는 c8 manifest287파일을 모두 대조·복제한 뒤 `ui_viewport.py`만 교체했다. 실제 차이1파일을 assert한 `gui-candidate-source.json`과 원본 `baseline-source.json`에 전체 입력 지문을 기록했다. 현재 작업본의 다른 동시 수정은 이 A/B에 포함하지 않았다.

| 모의 실제 Tk 측정 | c8 baseline | c8 + F02만 |
|---|---:|---:|
| 120초 시작/정지(측정창) | 352 / 351회 | 348 / 348회 |
| 120초 private 증가 | 2,674,688B | 421,888B |
| 120초 RSS 증가 | 2,801,664B | 790,528B |
| 마지막30초 private 범위 | 73,830,400~75,390,976B | 72,900,608B 일정 |
| 30초 traced retained / peak | 422,851 / 535,545B | 88,237 / 199,940B |
| 30초 ui_viewport retained 기여 | 334,253B | 608B |
| 120초 heartbeat p95 / 최대 | 61.461 / 143.051ms | 68.237 / 136.965ms |

각30초 allocation 측정의 완료 stop은71회/72회로 비슷하다. allocation 측정은 tracemalloc 오버헤드가 포함되어 CPU baseline과 섞지 않는다. 120초 private에는 계측 표본/콜백 목록 등도 포함되고 OS allocator가 메모리를 즉시 반환한다는 가정은 하지 않는다. 이 결과는 확인한 ctypes 타입 누수의 해소와 이 시간창의 증가 억제 근거이며 다시간 하드웨어 누수 부재의 증명이 아니다.

## F02 이후 CPU와 응답 비교

같은12초×3반복의 수정후 원코어CPU는 idle2.906±0.150%, active3.600±0.585%, cycles64.287±3.884%였다. cycles는 baseline53.865±7.915%보다 높게 관측되어 단순히 성능이 좋아졌다고 기록하지 않았다. 수정후9회 heartbeat 최대135.161ms, 두120초 시간창과 아래ABBA에서도200ms를 넘는 heartbeat는 없었다.

별도 동일 계측기 ABBA(원본→후보→후보→원본, 각2초 warmup+12초)로 재확인했다. 반복조작은 deadline 고정이 아니라 callback 완료 후100ms를 예약하므로 완료 cycle당 CPU도 제시한다.

| 순서 | 원코어CPU | 완료 cycle | CPU초/cycle | user초 / kernel초 | heartbeat 최대 |
|---|---:|---:|---:|---:|---:|
| A1 원본 | 57.641% | 35 | .19777 | 1.46875 / 5.453125 | 130.818ms |
| B1 후보 | 62.602% | 34 | .22105 | 1.703125 / 5.8125 | 140.140ms |
| B2 후보 | 54.376% | 35 | .18661 | 1.625 / 4.90625 | 116.129ms |
| A2 원본 | 54.682% | 35 | .18750 | 1.21875 / 5.34375 | 162.576ms |

첫 쌍은 후보 CPU/cycle이 높고 두 번째 쌍은 거의 같아 일정한 CPU 개선이나 회귀 효과로 확정할 수 없다. kernel 시간이 대부분이지만 정확한 Tk/Win32 paint 비용 원인까지 분리하지 않았다. 계측 구간의 모의 상태 전환 빈도와 Windows GUI 스케줄링 변동을 남기고, 이번 변경은 직접 재현한 메모리 결함 수정으로 채택한다. CPU 개선을 주장하거나 추가 GUI 재작성을 진행하지 않는다. raw `gui-abba-summary.json`에 순서·명령·수치·harness 지문을 남겼다.

## 정리 경계·timer와 handle 해석

120초 후 queue6개는 모두 최대0, 수정후 timer4~8개·Python thread1~2개였고 App.close 완료 후 모의 Engine0·Python thread1이었다. handles는 수정후 시간창311~316, 종료콜백 직전314였다. 전체 프로세스 handle/timer가0개라고 주장하지 않는다.

계측기는 App.close의 callback을 `root.quit`으로 받아 Tk 파괴 직전 상태를 관찰했다. 추가 baseline 관측(`gui-baseline-timers.json`)의 timer3개는 **App.tick1개, 종료 진행창 ttk progressbar Autoincrement1개, 계측기 watchdog1개**였다. 그 뒤 계측기에서 timers를 취소하고 root.destroy를 호출한다. 실제 앱은 정상 close callback에서 창을 폐기하므로 이 관측과 프로세스 종료 뒤 OS 회수를 구분한다. 종료 취소/늦은 작업의 제품 계약은 별도 기능 회귀 대상이다.

초기 baseline의 `after_destroy`는 `platform.processor()` 메타데이터 조회 뒤였다(Windows WMI/런타임 자원을 포함할 수 있음). 그 수치로 제품 handle 누수를 판단하지 않았다. 후속 관측은 root.destroy 직후를 먼저 저장하고 메타데이터를 나중에 조회한다. 추가 baseline에서는 close/destroy handles312→312, Python thread1→1이었다.

측정창 동작은 유지하면서 종료 후 callback 이름/스냅샷 위치를 보완했고 ABBA에서는 시작/끝 `os.times()`로 user/kernel도 기록했다. 변경 전 각각의 계측기를 기존 JSON SHA256과 일치하는 `gui-baseline-harness.py`, `gui-viewport-harness.py`로 보존했다. 원본 baseline harness SHA256은855d097a8aa6f0d4fd6a9bc46f76d69d75cab591d2b9e2f77bcef588bc483b1c이며 원본 지문과 대조하여 복원했다. 최종 실행 스크립트 지문은 ABBA JSON에 있다.

## 계측기 자체 문제와 한계

초기2초 pilot에서 Tcl 테마가 등록한 timer를 `root.after_cancel`로 일괄 취소할 때 tuple command TypeError가 발생했다. 이는 계측기 teardown 오류이며 제품 callback 오류가 아니다. Tcl `after cancel`로 변경 후 pilot 및9회 baseline 모두 error0이었다. pilot2초는 warmup이 짧아 초기 durable save를 포함하므로 12초 baseline과 비교하지 않는다.

실제 컨트롤러·오디오 endpoint·게임·Pico·드라이버는 열지 않았다. OS 절전/복귀·실제 장시간 하드웨어·physical DPI 전환도 미검증이다. real Tk 관측과 모의 Engine 안정성을 실제 장치 호환성/청감/지연 보장으로 설명하지 않는다.
