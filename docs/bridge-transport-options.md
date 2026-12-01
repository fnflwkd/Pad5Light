# Bridge transport의 미구현 원인과 해결 선택지

이 문서는 실제 전송 추가 이전의 제안 기록이다. 후속 사용자 요청으로 **기존 Studio 방식의
PyAudio WASAPI 전송을 재사용한 조건부 구현**을 추가했다. 새 endpoint-ID renderer나
firmware flush ACK는 기본 PCM 전송의 필수조건으로 적용하지 않는다. 현재 구현·PC 정리
보장·수동 설정/실기 미검증 한계는 [실제 Bridge 전송](bridge-live-transport.md)을 따른다.

2026-12-01 (Asia/Seoul). 이번 통합 배포 재검토에서 정리한 **구현 제안**이다. 실제 transport나 firmware를 추가하지 않았고, 현재 제품의 Bridge 시작 차단을 해제하지 않았다. 기존 DSP 수치 조사는 반복하지 않았다. 로컬 고정 소스는 Bridge `ba839b5104ffb775a4f20a3f5426be98b387c1a8`이며, 확인 시점의 공식 latest release도 v2.0.1로 연결됐다. [공식 릴리스](https://github.com/SundayMoments/DS5_Bridge/releases/tag/v2.0.1)

## 결론

**Bridge로 PCM을 보낼 방법이 없는 것은 아니다. Windows의 USB Audio/WASAPI 경로는 이미 존재한다. 현재 빠진 것은 이 앱의 실제 Windows renderer와, 그 renderer가 장치 상태·출력 소유권·종료 결과를 정직하게 확인하는 연결이다.**

권장 순서는 좁은 WASAPI renderer와 장치 대응 확인을 먼저 구현하고, 최초 실기 범위를 한 보드·한 firmware·DS host mode·단일 rear 오디오 공급자로 제한하는 것이다. 그 뒤 관련 상태 확인과 햅틱 buffer 정리 완료를 제공하는 **단일 control owner의 협력 API와 firmware 보완**을 결합하면 현재 통합 앱의 엄격한 종료·전환 계약에 가장 잘 맞는다. 이는 별도 선택할 후속 범위이며 이번 재검토가 펌웨어 수정·장치 설정 변경을 승인하거나 수행한 것은 아니다.

## 지금 있는 것과 없는 것

| 경계 | 확인된 상태 | 필요한 구현 |
|---|---|---|
| PCM 생성 | 기존 BridgePipeline이 48kHz signed PCM16 4채널 `[0,0,hL,hR]`를 생성 | DSP 재작성 불필요 |
| Windows 출력 | Bridge UAC render endpoint가 있고 공식 companion도 WASAPI shared 출력을 사용 | 이 앱의 정확한 endpoint-ID 기반 open/write/Stop/Reset/close와 오류·취소 연결 |
| 장치 대응 | protocol1.24/schema2·board/controller identity·USB topology 관찰 근거 있음 | 선택한 control interface와 render endpoint의 대응, 재연결 세대·host mode 변경 검사. 이름이나 VID/PID만으로 선택하지 않음 |
| 중립 상태 | reactive OFF / session ON / suppress OFF 조합은 고정 소스에 존재 | 관련 상태를 확인하는 수단과 다른 설정 writer와의 경합 정책. 알려진 기본값을 현재값으로 간주하지 않음 |
| 종료 | PC worker 취소·실패 owner 보존 구현 | Windows 정지 결과와 Bridge 내부 queue·BT 전송 종료 결과를 구별할 실제 transport 계약 |

4채널 USB 형식은 firmware descriptor의 계약이며 Windows shared mix의 실제 변환·session volume·APO까지 무변환이라는 뜻은 아니다. 공식 companion의 render 구현과 고정 소스의 descriptor를 근거로 삼되 그 코드를 그대로 복사한 renderer로 확정하지 않는다. [공식 AudioHelper](https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/companion/native/AudioHelper/Program.cs#L321-L341), [USB descriptor](https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/src/usb_descriptors.c)

`bridge_output.py`의 `exclusive_rear_lease`, `full_neutral_readback`, `conditional_restore`, `owned_firmware_flush`는 **이 프로젝트가 요구한 모의 계약 이름**이다. 공식 Bridge가 이 capability를 제공한다는 뜻이 아니다. `OfflineBridgeTransport`를 상속해 성공 값을 반환하거나 `source_commit`에 상수를 넣는 것으로 실제 capability가 생기지 않는다. 실전송은 별도 계약으로 분리하고 실제 관측·지원 범위에 따라 판정해야 한다.

## 반드시 유지할 조건과 줄일 수 있는 조건

| 항목 | 판단 |
|---|---|
| 정확한 출력 장치·형식·연결 세대 | 유지. 다른 endpoint로 자동 전환하거나 다시 연결된 장치에 이전 요청을 보내면 안 됨 |
| 정지 후 새로운 PCM 제출 차단·worker 회수·오류 보존 | 유지. 이미 제출한 데이터의 잔류와 새 요청 수락을 구별 |
| reactive/gain/session 등 관련 처리 상태 | 확인 필요. 확인 방법은 firmware의 완전한 raw readback 하나만 가능한 것은 아니며 협력 owner의 신뢰할 수 있는 인계도 후보 |
| 임시 설정 원상복구 | **앱이 설정을 바꾸지 않는 지원 모드라면 복구 의무 자체가 없음.** 이 경우 conditional_restore capability를 무조건 요구할 필요는 없음. 설정을 바꾸면 snapshot/변경revision/동일 연결 확인 후 조건부 복원이 필요 |
| 전체 물리 패드 무진동 ACK | 앱의 소유 출력 정리와 구별. 다른 게임의 rumble까지 정지시키면 안 됨. firmware가 제공할 수 있는 ACK는 정해진 generation의 수신/queue 폐기/마지막 neutral 제출 등이며 실제 actuator의 기계적 정지를 증명하는 ACK라고 부르지 않음 |
| firmware/BT 잔류 처리 | 현재 전환 계약에서는 확인 가능한 종료 조건이 필요. Windows close 성공이나 고정 sleep을 firmware flush 성공으로 바꿔 적을 수 없음 |

WASAPI `Reset`은 **정지한 Windows audio stream**의 pending data와 clock을 초기화한다. 그 API 설명에서 Bridge firmware queue나 컨트롤러 소비 완료까지 보장하지 않는다. 따라서 `Stop → Reset → close`의 성공은 PC 측 완료로 기록해야 한다. [Microsoft IAudioClient::Reset](https://learn.microsoft.com/en-us/windows/win32/api/audioclient/nf-audioclient-iaudioclient-reset)

고정 Bridge 소스의 USB alt0 callback은 streaming flag를 바꾸며 partial haptic batch를 정리하지 않는다. 기존 원문 host 검사는 닫기/다시 열기 뒤 이전 half-batch가 새 zero와 함께 나오는 경계를 재현했다. 내부 disconnect 정리 함수를 호출하면 speaker·trigger 등 다른 상태에도 영향이 있으므로 이 함수를 음향 출력 하나의 종료 대용으로 노출하면 안 된다. [USB callback](https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/src/usb.cpp#L541-L561), [내부 정리](https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/src/audio.cpp#L1011-L1048), [이전 검증 근거](../reports/bridge-feasibility/lifecycle-notes.md)

## 구현 선택지

| 선택지 | 변경 범위와 장점 | 남는 제약 / 현재 판단 |
|---|---|---|
| A. 기존 firmware + PC renderer만 | endpoint-ID 선택·형식 검사·PCM 전송·PC 정리를 구현. 새 driver나 DSP가 기본 전제는 아님 | 중립 상태·companion 경쟁·잔류 queue를 해결하지 못함. 별도 명시적 실험에는 쓸 수 있으나 **현재의 정리 확인을 요구하는 제품 지원으로 곧바로 활성화할 수 없음** |
| B. 단일 control owner의 협력 broker | companion 또는 별도 한 프로세스가 control을 소유하고 설정/후속 재적용/생산자 인계를 직렬화. 앱이 타 앱을 종료할 필요를 줄임 | 공개된 외부 broker API는 확인되지 않음. 새 협력 API가 필요하며 broker만으로 firmware partial/BT queue가 자동 해결되지는 않음 |
| C. B + 좁은 firmware capability/정리 보완 | 관련 상태/revision·연결 generation·haptics producer 세대·stop/flush 완료를 실제로 확인. 엄격한 전환 계약과 가장 잘 맞음 | 보드별 firmware 빌드·배포 대응과 실기 시험 필요. firmware fork 또는 upstream 협력이 별도 범위 |

**권장안은 A의 renderer를 재사용 가능한 작은 경계로 먼저 만들고, 제품 활성 조건은 C로 준비하는 것이다.** 기존 firmware를 반드시 유지해야 한다면 A의 범위를 제한하고 별도의 검증 가능한 drain/settle 조건을 정의하는 대안은 있다. 다만 실측 몇 번의 최대값이나 임의 zero tail 시간은 보편적 종료 보장이 아니다. 현재 알려진 partial-batch 경계와 앱 crash·BT 정체·재연결까지 해결한 근거 없이 종료 성공을 선언할 수 없다.

WinUSB control은 여러 앱의 동시 접근을 기본 지원으로 취급할 수 없다. Microsoft의 지원표에서도 WinUSB의 동시 다중 앱 지원은 No다. read/write sharing 플래그나 companion 내부 Promise queue는 별도 앱 간 owner 협정을 대신하지 못한다. 자동 companion 종료·driver 교체·host mode 변경 대신 busy/인계 미확인으로 시작을 막는 것이 현재 정책과 맞는다. [Microsoft WinUSB 지원표](https://learn.microsoft.com/en-us/windows-hardware/drivers/usbcon/winusb-considerations), [공식 WinUSB transport](https://github.com/SundayMoments/DS5_Bridge/blob/ba839b5104ffb775a4f20a3f5426be98b387c1a8/companion/native/AudioHelper/WinUsbBridgeTransport.cs)

## 권장안의 구체적 작업 경계

1. **Windows renderer:** 선택한 IMMDevice endpoint ID로만 열고, rate/channels/channel mask/subformat을 검사한다. shared format의 `S_OK`와 closest-match `S_FALSE`를 구별하고 미지원 형식·장치 무효화는 오류로 종료한다. 가짜 Windows adapter로 먼저 open 중 취소·부분 write·Stop/Reset/close 실패를 검증한다. [Microsoft IsFormatSupported](https://learn.microsoft.com/en-us/windows/win32/api/audioclient/nf-audioclient-iaudioclient-isformatsupported)
2. **최초 지원 프로필:** Pico2 W + 실제 DualSense + DS host mode + 확인된 firmware build 하나를 후보로 제한한다. 현재 조사에서 Xbox persona는 descriptor allocation 문제를 별도로 기록했으므로 포함하지 않는다. 사용자가 mode를 바꾸면 정지·명시적 재확인하며 앱이 자동 변경하지 않는다.
3. **단일 생산자·설정 인계:** 최초 범위는 Bridge rear에 대한 다른 게임 native PCM·companion mirror/test와 동시 쓰기를 제외한다. shared UAC의 혼합 PCM에는 원래 앱 식별자가 없으므로 firmware에서 뒤늦게 내 sample만 골라 폐기할 수 있다고 설계하지 않는다. 게임 trigger·speaker·classic rumble은 별도 owner/정책으로 둔다.
4. **협력 상태 API 제안:** 관련 중립 설정과 revision, controller/connection generation, 현재 producer owner, capability를 명시적으로 제공한다. 임시 설정을 사용할 때만 변경 전 snapshot과 조건부 복원을 추가한다. 이 항목은 새 API 설계이며 현재 공식 command 번호나 구현이 아니다.
5. **firmware 정리 API 제안:** producer 종료 시 이전 generation의 새 PCM을 거부하고, haptics partial/resampler/pending batch/전송 대기 상태를 정리한다. speaker가 결합된 BT packet은 통째 폐기하면 speaker도 손상되므로 의미별 분리·재구성 정책이 필요하다. 정리 완료 ACK는 어떤 계층까지 확인했는지를 반환하며 trigger·타 앱 rumble을 임의 reset하지 않는다. UAC를 유지할 경우 producer 세대 전환 동안 이전 USB FIFO 데이터와 새 세션을 분리하는 admission 경계도 필요하다.
6. **실기 활성 조건:** 정확한 endpoint/board/controller 대응, 실제 raw rear 전달, Windows mixer/APO 영향, 취소/오류/앱 crash/BT 정체/분리·재연결 후 이전 PCM 누출 없음, companion 설정 경합, speaker/trigger 미소유 상태 보존을 확인한다. controller 소비 ACK가 없으면 firmware 확인 범위와 물리 관측을 별도로 기록한다.

신규 wire 명령·capability 번호·firmware 변경을 추측해서 구현하지 않는다. 기존 Bridge 코드를 복사하거나 수정하는 방식이면 원문 파일별 라이선스·수정 고지와 대응 소스 범위를 함께 유지한다. 기존 고정 source 조사와 원문은 [Bridge 가능성 검토](bridge-feasibility.md), Windows 경계는 [Windows 조사 기록](../reports/bridge-feasibility/windows-integration-notes.md)에 있다.

이번 재검토의 결론은 **실제 지원 차단을 유지하면서 해결 경로를 구체화했다**는 것이다. renderer 구현, 협력 API/firmware 보완, 물리 출력 시험 중 어떤 범위를 다음에 수행할지는 별도로 선택해야 한다.
