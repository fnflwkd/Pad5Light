# Switch Bluetooth 오디오 진동

Windows에 Switch 모드로 페어링한 패드를 선택하면 Pad5Light가 1세대 Switch Pro 형식의 몸체 진동을 보낸다. 진동의 강도는 게임 소리에서 얻는다. 시작 시 패드를 확인하는 단계와 실제 패드에서 느껴지는 세기·주파수 응답은 각각 검증해야 한다.

## 어떤 패드가 목록에 나타나는가

- HIDAPI가 Bluetooth, Generic Desktop, Game Pad로 열거한 장치가 대상이다. `057E:2009`는 정품과 여러 호환품이 공유할 수 있는 1세대 Pro 식별값이다. 이 값만으로 제조사나 모델명을 판정하지 않는다.
- 다른 VID/PID를 쓰는 패드는 Windows에서 읽은 HID 보고서 설명자가 실제 HAC-013 Bluetooth 설명자의 고유 보고서 구성을 충족할 때 후보가 된다. 새로 고침은 장치 메타데이터만 읽는다. 호환 후보에 들지 않은 게임패드에 진동·장치 정보 조회 명령을 보내지 않는다. [HAC-013 실기 SDP 캡처 및 Windows HidP 측정](https://github.com/hifihedgehog/HIDMaestro/issues/37), [고정 리비전](https://github.com/hifihedgehog/HIDMaestro/commit/e98891bcdd167a1799bf96e484b389552a801cc8)
- 다른 ID에서 확인하는 항목은 `3F`의 11바이트 게임패드 입력, 제조사 사용 페이지 `FF01`의 `21/30` 각 48바이트와 `31/32/33` 각 361바이트 입력, `01/10/11/12` 각 48바이트 출력이다. 각 vendor 필드의 usage가 보고서 ID와 일치해야 한다. 길이는 보고서 ID를 제외한 값이다. Windows가 재구성한 설명자에서 항목 순서와 정수 너비가 달라질 수 있어 필드를 비교한다. 식별값과 설명자가 모두 기준에서 벗어나는 패드는 목록에 나타나지 않는다. [원저자 실측](https://github.com/hifihedgehog/HIDMaestro/issues/37)
- 시작할 때 선택된 경로와 메타데이터를 다시 대조한다. 일련번호가 있으면 열린 핸들에서 다시 확인하고, 다른 VID/PID의 설명자도 재검사한다. 이후 같은 핸들이 Pro 타입 `03`을 반환하고 진동 활성화에 응답해야 소리에 따른 출력을 시작한다. 연결이 바뀌면 새로 고침 후 다시 선택한다. [프로토콜 장치 정보·진동 설정](https://github.com/dekuNukem/Nintendo_Switch_Reverse_Engineering/blob/b354f21ae81f7b0d1d060b2b61e66ad0d9bc1756/bluetooth_hid_subcommands_notes.md)

8BitDo Ultimate Bluetooth 초대 제품의 제조사 FAQ는 콘솔의 Bluetooth 연결, PC의 동글·USB XInput 연결, HD rumble 미지원을 명시한다. 세대와 모드에 따라 차이가 있다. VADER 5 Pro와 TT Max를 포함해, 모델별 Windows Switch 모드 노출 여부와 일반 진동·HD 진동·켜짐/꺼짐 반응은 실기 확인이 필요하다. SDL 드라이버에도 일부 호환품이 진폭을 단순 켜짐/꺼짐으로 처리한다는 관찰이 있다. [8BitDo FAQ](https://support.8bitdo.com/faq/ultimate-bluetooth-controller.html), [SDL Switch 드라이버](https://github.com/libsdl-org/SDL/blob/f5e5f6588921eed3d7d048ce43d9eb1ff0da0ffc/src/joystick/hidapi/SDL_hidapi_switch.c#L1658-L1677)

## 소리를 진동으로 변환하는 방법

`switch_haptics.encode_waveform`은 공통 Studio 처리부가 만든 48 kHz 부호 있는 스테레오 파형을 받는다. 좌우 각각 40 ms(1920 프레임)의 모든 샘플에 같은 가중치를 주고, 225 Hz를 경계로 두 대역의 RMS 강도를 계산한다. 프레임 양 끝에 들어온 짧은 타격음의 에너지도 온전히 반영한다. 40 ms 안에 주기가 딱 맞지 않는 음은 인접 주파수 구간에도 일부 에너지가 나타나므로, 특히 225 Hz 부근에서 두 대역이 함께 반응할 수 있다. 저대역 강도로 160 Hz, 고대역 강도로 320 Hz의 진폭을 조절한다. 양쪽 강도가 다르면 두 손에 서로 다른 진동값이 전달된다.

두 대역의 합산 강도에는 손잡이별 0.5 상한을 적용한다. 각 진폭을 문헌의 측정점과 지수 간격으로 근사한 뒤 아래 단계로 양자화한다. 수백 Hz 성분에 대한 실제 패드 응답, 40 ms 창·세기 상한·체감 지연은 이 프로젝트의 실험 설정이다. [진폭·주파수 실측표](https://github.com/dekuNukem/Nintendo_Switch_Reverse_Engineering/blob/b354f21ae81f7b0d1d060b2b61e66ad0d9bc1756/rumble_data_table.md), [Linux 기본 160/320 Hz](https://linux.googlesource.com/linux/kernel/git/torvalds/linux/+/5ed2c28c56b1c4d5f88f4abf3dfd596f643b1af8/drivers/hid/hid-nintendo.c)

## 전송과 정지 확인 범위

1. HID 출력 `01`에 중립 값과 서브커맨드 `02`를 실어 보내고, 입력 `21`의 ACK `82`와 일치하는 서브커맨드 번호 및 Pro 타입을 확인한다. 이어서 중립 상태의 `48 01` 활성화를 두 번 요청한다. 각 ACK `80`의 장치 타이머가 직전 응답에서 전진해야 출력을 시작한다. 8비트 타이머의 순환은 허용하며 같은 응답의 재전달과 역행은 건너뛴다. 타이머가 고정된 호환 패드에서는 활성화를 확인할 수 없다. [보고서 구조](https://github.com/dekuNukem/Nintendo_Switch_Reverse_Engineering/blob/b354f21ae81f7b0d1d060b2b61e66ad0d9bc1756/bluetooth_hid_notes.md)
2. 출력 `10`은 순환 카운터(`0`~`15`)와 두 손잡이 각 4바이트를 담는다. Bluetooth 출력은 ID 포함 49바이트다. SDL이 보고한 Bluetooth 간격 제약에 따라 모든 쓰기 사이에 최소 30 ms를 두고, 재생 중에는 같은 비영 값도 40 ms 프레임 단위로 갱신한다. [SDL 쓰기 및 갱신 간격](https://github.com/libsdl-org/SDL/blob/f5e5f6588921eed3d7d048ce43d9eb1ff0da0ffc/src/joystick/hidapi/SDL_hidapi_switch.c#L47-L56), [SDL 전송 크기](https://github.com/libsdl-org/SDL/blob/f5e5f6588921eed3d7d048ce43d9eb1ff0da0ffc/src/joystick/hidapi/SDL_hidapi_switch.c#L114-L117)
3. 마지막 비영 쓰기가 실패해도 같은 핸들에 중립 값 `00 01 40 40`을 좌우 각각 전송할 책임을 보존한다. 중립 쓰기 실패 시 정리를 다시 시도한다. `10`에는 모터 정지를 확인하는 전용 ACK가 없어 정상 반환은 호스트가 보고서를 전달했다는 근거다. 같은 장치에 다른 프로그램이 동시에 쓰면 표준 응답만으로 작성자를 식별할 수 없다. [Bluetooth HID 원저자 기록](https://github.com/dekuNukem/Nintendo_Switch_Reverse_Engineering/blob/b354f21ae81f7b0d1d060b2b61e66ad0d9bc1756/bluetooth_hid_notes.md)

기존 `hidapi==0.15.0`을 사용한다. 이 Python 바인딩은 읽기 제한 시간이 `0`이면 blocking read를 호출한다. 따라서 입력 큐를 비울 때에도 양수 제한 시간을 쓴다. Windows는 짧은 출력을 패딩한 실제 바이트 수를 반환할 수 있다. SDL의 공개 진동 API는 두 강도·지속 시간과 이벤트 갱신을 제공한다. 이 구현은 이미 사용하는 HIDAPI로 손잡이별 두 대역을 인코딩한다. [Python 바인딩](https://github.com/trezor/cython-hidapi/blob/0b5671548f20d4e2cb4bbb95b7821839da5de146/hid.pyx), [HIDAPI Windows](https://github.com/libusb/hidapi/blob/d6b2a974608dec3b76fb1e36c189f22b9cf3650c/windows/hid.c), [SDL_RumbleGamepad](https://wiki.libsdl.org/SDL3/SDL_RumbleGamepad)

오프라인 확인 명령은 `.\.venv\Scripts\python.exe -m unittest test_switch_haptics -v`다. 합성 파형·가짜 HID·가짜 시계로 보고서와 정리 동작을 검사한다. 실기 페어링, 물리 정지와 체감·지연 측정은 별도다. 원저자, 리비전과 라이선스는 [Switch 참고 자료 고지](../licenses/switch-haptics-references.txt)에 있다.
