# APEX 6 Pro 전용 수신기의 그립 파형 출력

기준일은 2026-12-03이다. APEX 6 일반판의 기존 XInput 출력 동작은 이번 요청에서 사용자가 확인했다. 표준 Pro 모델은 좌우 그립에 보이스코일 액추에이터를 탑재하며 Flydigi의 전용 인터페이스로 두 그립에 서로 다른 파형을 보낼 수 있다. Windows용 ApexSenseBridge의 운영자와 Linux용 openflydigi 사용자가 각각 물리 장치에서 관찰한 결과가 있다. 이번 Pad5Light 구현의 실기 결과는 아직 없다. [Windows 프로젝트의 지원 표](https://github.com/ReynArts/ApexSenseBridge/blob/49d23b7061e37b8edfe88afe1a561fc62d55d865/README.md#supported-controllers) · [openflydigi 좌우 그립 실측](https://github.com/mkaliaha/openflydigi/blob/5e2ace80c1131255dac237854b6f60eee7196000/docs/findings-apex6.md#grip-feedback)

## 연결 경계

PC 게임은 수신기의 XInput 입력을 사용할 수 있다. Pad5Light는 별도의 GPA6 vendor HID collection을 열어 그립 샘플을 보낸다. Microsoft의 XInput 진동 구조에는 두 모터의 16비트 속도 필드만 있다. Bridge의 WASAPI 경로는 48 kHz 4채널 장치에 필요한 채널 배치와 장치 식별을 포함한다. 둘 모두 Pro의 그립 파형 전송 포맷과 다르다. Flydigi 도움말은 PC용 XInput 연결과 PC X-Haptics의 유선·2.4 GHz 조건을 설명하고 Switch와 Bluetooth 연결을 따로 안내한다. 이 구현은 사용자가 지정한 전용 수신기를 대상으로 한다. [Microsoft XINPUT_VIBRATION](https://learn.microsoft.com/en-us/windows/win32/api/xinput/ns-xinput-xinput_vibration) · [Flydigi 연결 안내](https://help.flydigi.com/docs/er-lian-jie-zhi-nan-CICi) · [Flydigi X-Haptics FAQ](https://help.flydigi.com/docs/qi-chang-jian-wen-ti-OsjL)

| 단계 | 조건과 동작 |
|---|---|
| 검색 | USB VID/PID `37d7:2502`의 그립 제어 경로를 조회한다. 열거 정보에서 버스나 용도가 누락되면 열린 핸들의 `FFA0:0001` Application collection, 번호 없는 32바이트 IN/OUT 및 아래 장치 확인을 모두 요구한다. 명시적으로 다른 버스나 용도의 경로는 제외한다. |
| 장치 확인 | 명령 `01`의 응답에서 모델 `96`(16진수), 연결 `01`(수신기), feature bit 7(선형 그립)을 확인한다. 명령 `04`에서 전체 16바이트 UUID를 읽는다. 시작 시 사용자 선택 경로와 UUID를 재확인한다. 일반판 `95`, 별도 에디션 `98`, 유선 연결 `00`은 이 경로의 대상에서 제외한다. |
| 시작 | `53`의 휘발성 area 1, 대상 `12`(두 그립)에 `02 40 00`을 지정한다. 장치의 성공 응답을 받은 뒤 재생한다. |
| 재생 | 기존 공통 필터와 `StudioPipeline.process()`의 부호 있는 좌우 `waveform`을 사용한다. `MotorAdapter` 앞에서 분기한다. 채널별 769탭 Blackman 저역통과 필터(350 Hz)와 48:1 데시메이션 뒤 8쌍씩 `57` 보고서에 담는다. 1 kHz 샘플, 명목상 8 ms 간격이다. 32바이트 본문 앞에는 Windows HIDAPI의 0 report ID가 붙는다. 그립 구동부만 활성화하고 트리거 열에는 중립값 128을 넣는다. |
| 정지 | 선택 장치의 신원을 다시 확인하고 중립 파형과 `53 01 12 00`(명령, area, 대상, disable)을 보낸다. 성공 ACK를 받아 호스트의 정리 완료를 판정한다. 중립·disable 또는 핸들 닫기 실패는 재시도할 수 있게 유지한다. |

기준 패킷과 그립 설정 바이트는 xHaptics Engine 5.0.1.4의 조사 기록과 공개 fixture에 대응한다. 수신기 실측 장치는 표준 Pro, 펌웨어 9.0.6.8이다. 같은 UUID가 유선에서도 반환되므로 수신기 모드까지 확인해야 한다. 장치가 같은 요청을 응답 뒤 약 100 ms 동안 생략한 실측이 있어 같은 경로의 중복 제어 요청에는 105 ms 간격을 둔다. 파형 보고서는 별도 주기로 보낸다. [하드웨어 관찰 및 펌웨어 자료](https://github.com/mkaliaha/openflydigi/blob/5e2ace80c1131255dac237854b6f60eee7196000/docs/findings-apex6.md) · [실측 descriptor와 식별 응답](https://github.com/mkaliaha/openflydigi/blob/5e2ace80c1131255dac237854b6f60eee7196000/tests/fixtures/apex6-hardware.json) · [native encoder fixture](https://github.com/mkaliaha/openflydigi/blob/5e2ace80c1131255dac237854b6f60eee7196000/tests/fixtures/apex6-encoder.json)

## 소유권과 검증 한계

**그립 약한 진동 보정**은 그립별 파형의 작은 진폭을 키우는 설정이다. 기본값은 150%다. 슬라이더 100~150%에서는 기존 배율을 사용한다. 150%를 넘으면 추가 배율이 1배부터 2배까지 연속해서 올라가며, 최고 설정 200%에서 아주 작은 신호의 기울기는 4다. 파형이 커질수록 증폭 효과가 완만해지며 무음과 최대 진폭의 끝점은 보존된다. 표시된 백분율은 패드의 물리적인 진동 세기를 나타내지 않는다.

장치 새로고침은 INFO나 UUID의 첫 응답이 시간 초과되면 같은 핸들에서 식별을 한 번 더 시도한다. 장치가 보이지 않으면 설정 화면에서 검색 결과를 확인하고 **진동 비교 기록·오류 로그…**에서 내보낼 수 있다. 검색 기록에는 열거 수, HID 용도, 식별 실패 단계가 남는다.

재생 중 식별 응답이 한 번 누락되면 그립 전송을 잠시 멈추고 같은 리시버 핸들에서 장치 정보와 UUID를 다시 조회한다. 아직 돌아오지 않은 응답이 있으면 새 응답이 포함되도록 확인 횟수를 늘린다. 선택했던 패드가 확인되고 입력 기한이 유지됐을 때 새 오디오 프레임부터 재개한다. 반복되는 통신 실패나 장치 교체, 입력 만료가 확인되면 출력을 정지한다.

Pad5Light는 수신기 경로와 UUID를 시작 시, 재생 중 약 250 ms마다, 정리 직전에 검사한다. 같은 프로세스에서는 해당 경로 검색과 재생을 겹치지 않게 한다. 수신기 응답에는 파형마다 연결 세대를 식별하는 토큰이 없다. 주기적 확인 사이의 순간적인 무선 재연결과 외부 프로그램의 동시 쓰기는 검출을 보장할 수 없다. 사용자는 Space Station의 실시간 햅틱 등 같은 그립을 구동하는 출력을 먼저 꺼야 한다. Pad5Light가 Space Station을 종료하거나 장치의 전역 모드·저장 프로필을 바꾸는 절차는 없다.

기준 엔진의 전체 수명주기에는 트리거 제어와 저장 설정 재적용이 포함된다. 표준 Pro에서 종료 시 그립 disable의 ACK 및 무음이 관찰됐지만 이전 그립 모드 재적용에는 오류가 보고됐다. 이번 구현은 트리거 설정·프로필 쓰기를 수행하지 않고 그립 disable의 ACK까지 확인한다. 이 ACK에서 물리 코일 정지 시점, 이전 휘발성 모드 복구, 타 프로그램과의 인계 결과를 알아낼 수는 없다. [복구 조사](https://github.com/mkaliaha/openflydigi/blob/5e2ace80c1131255dac237854b6f60eee7196000/docs/findings-apex6.md#native-engine-restoration-investigation)

769탭 필터의 군지연은 8 ms다. 로컬 계수로 계산한 진폭 응답은 90 Hz에서 약 +0.001 dB, 500 Hz에서 −55.1 dB, 950 Hz에서 −104.7 dB다. 전송 DSP 수치와 실제 무선 지연·소음·좌우 방향·체감 강도는 별도로 검증해야 한다.

## 출처와 라이선스

### 게임 기본 진동 혼합 조사 (Windows)

APEX 전용 HID 경로에서 Pad5Light가 가진 입력은 캡처 오디오뿐이다. XInputGetState의 반환값에는 게임이 보낸 모터 속도가 없다. ApexSenseBridge는 가상 DualSense가 받은 게임 피드백을 사용하고, Native XInput 모드에서는 브리지가 대기한다. 이 방식에서 가상 장치를 빼면 게임 피드백의 출처도 사라진다. [Microsoft XInput](https://learn.microsoft.com/en-us/windows/win32/xinput/getting-started-with-xinput) · [ApexSenseBridge](https://github.com/ReynArts/ApexSenseBridge/blob/stable/README.md)

Flydigi Space Station의 X-Haptics 설정과 별도 X-Haptics Guard의 엔진 호출도 확인했다. Guard의 Mix는 여러 앱의 소리를 합치는 캡처 선택이다. 확인한 엔진 제어 API와 공식 도움말에서 다른 프로세스가 실제 패드에 보낸 두 모터의 값을 구독하는 인터페이스를 찾지 못했다. [Guard 엔진 API](https://github.com/Emrise-r/flydigi-xhaptic-controller/blob/main/docs/HOW-IT-WORKS.md) · [Flydigi 도움말](https://help.flydigi.com/docs/qi-chang-jian-wen-ti-OsjL)

게임 수정·가상 패드·추가 드라이버 없이 조사하기 위해 Windows USB ETW의 UCX bulk/interrupt 완료 이벤트 28·29를 읽는 선택형 진단을 추가했다. 사용자가 비교 창에서 USB 관찰을 선택한 동안 실행한다. 이 PC에는 APEX 수신기가 없어 실제 게임 진동 요청, 출력 중 명시적 정지, 선택한 수신기와 명령의 관계는 실측이 필요하다. [Microsoft USB 추적](https://learn.microsoft.com/en-us/windows-hardware/drivers/usbcon/how-to-capture-a-usb-event-trace) · [실기 테스트 안내](rumble-field-test-ko.md)

- openflydigi 기준 커밋 `5e2ace80c1131255dac237854b6f60eee7196000`. GPA6 및 리샘플링 자료는 Mikalai Kaliaha의 MIT 파일이다. Pad5Light는 Windows HIDAPI 바인딩, 벡터화 FIR, 수신기 식별 및 그립 전용 ACK 정리를 구현했다. 참조 패킷과 실측 fixture는 CC0-1.0이다. [gpa6.py](https://github.com/mkaliaha/openflydigi/blob/5e2ace80c1131255dac237854b6f60eee7196000/flydigi/gpa6.py) · [waveform.py](https://github.com/mkaliaha/openflydigi/blob/5e2ace80c1131255dac237854b6f60eee7196000/flydigi/waveform.py) · [파일별 라이선스](https://github.com/mkaliaha/openflydigi/blob/5e2ace80c1131255dac237854b6f60eee7196000/REUSE.toml) · [배포 고지](../licenses/openflydigi-MIT.txt)
- ApexSenseBridge 커밋 `49d23b7061e37b8edfe88afe1a561fc62d55d865`의 Windows 실기 지원 표와 장치 식별 정의를 대조했다. 해당 프로젝트의 코드와 바이너리는 포함하지 않았다. [ApexSenseBridge 원본](https://github.com/ReynArts/ApexSenseBridge/tree/49d23b7061e37b8edfe88afe1a561fc62d55d865) · [GPL-3.0-or-later 고지](https://github.com/ReynArts/ApexSenseBridge/blob/49d23b7061e37b8edfe88afe1a561fc62d55d865/LICENSE)
