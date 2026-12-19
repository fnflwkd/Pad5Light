"""Display metadata for output routes; device mode and DSP mode are separate.

All transition ownership and ordering stays in UnifiedSession. This registry
contains no device commands, transport factories or automatic fallback.
"""
from dataclasses import dataclass


XINPUT_BT_GUIDE = 'Xbox 호환 패드는 Bluetooth 연결 후 Windows에서 XInput 진동을 지원하면 사용할 수 있습니다.'
SWITCH_BT_GUIDE = ('Bluetooth로 연결하고 Switch Pro 호환 진동 명령을 받는 패드를 선택하세요.\n'
                   '두 모드는 게임 소리로 진동을 만듭니다. 게임 기본 진동 혼합은 지원하지 않습니다.')
SWITCH_MOTORS = {'switch_haptics': 'linear', 'switch_rotary': 'rotary'}


@dataclass(frozen=True)
class OutputRoute:
    label: str
    flow: str
    note: str
    studio_device: bool = False


ROUTES = {
    'ds5light': OutputRoute(
        'DS5Light · Studio / DualSense',
        'PC 억제 → Studio 동글 PCM → 동글 DSP', '', True),
    'ds5bridgelight': OutputRoute(
        'DS5BridgeLight · Bridge',
        'PC 억제 → PC Studio 유래 DSP·파형 → Bridge 4채널 PCM (조건부 · 실기 미검증)',
        'DS5BridgeLight: 검증된 Bridge PCM 경로를 재사용합니다.\n'
        '「Bridge 출력 설정」은 독립적으로 보존됩니다.\n\n'
        '단독은 동글 제어 연결을 확인합니다. Companion 병용은 오디오만 보냅니다.\n'
        '병용 시 같은 동글의 패드와 설정은 Companion에서 직접 확인하세요.\n\n'
        'PC 스트림 종료 확인과 동글/BT 잔류 종료는 별개입니다.\n'
        '동글 queue flush 확인은 미구현이며 실기 호환성·체감은 미검증입니다.\n'
        '출력 선택은 장치 firmware/host mode 변경이 아닙니다.'),
    'xinputlight': OutputRoute(
        'XInputLight · XInput / Flydigi',
        'PC 억제 → PC Studio 유래 DSP·파형 → 모터 변환 → XInput',
        XINPUT_BT_GUIDE + '\n'
        '모터 변환은 실험 정책 · Studio와 체감 동등성 미검증입니다.\n'
        '세부 조정은 「XInput 출력 설정」 탭에서 변경하세요.\n\n'
        'Studio 동글 설정·리매핑·Xbox 호환 모드는\nDS5Light 출력에서 사용할 수 있습니다.\n\n'
        '게임 진동 입력·혼합 / Flydigi 트리거 전송:\n실제 장치 연결 미구현 · 모의 계약만 보존됩니다.'),
    'switch_haptics': OutputRoute(
        'SwitchLight · 리니어 모터 (Bluetooth)',
        'PC 억제 → PC Studio 유래 DSP → 좌우 대역별 Switch 진동',
        '리니어 모터 패드용입니다. 좌우 손잡이의 저음·고음 강도를 각각 보냅니다.\n' + SWITCH_BT_GUIDE),
    'switch_rotary': OutputRoute(
        'SwitchLight · 로터리 모터 (Bluetooth)',
        'PC 억제 → PC Studio 유래 DSP → 모터 강도 변환 → Switch 진동',
        '로터리 모터 패드용입니다. 소리에서 추출한 하나의 진동 강도를 양쪽 손잡이에 보냅니다.\n' + SWITCH_BT_GUIDE),
    'apex6pro': OutputRoute(
        'APEX 6 Pro · 전용 수신기',
        'PC 억제 → PC Studio 유래 DSP → APEX 6 Pro 그립 파형',
        'APEX 6 Pro(표준·PBZ·ZZZ·EVA Rei)의 전용 수신기를 연결하고 장치를 선택하세요.\n'
        'Space Station의 실시간 진동 출력을 끈 뒤 시작하세요. 그립 선형 모터 출력은 실기 미검증입니다.'),
}

HID_MODES = (*SWITCH_MOTORS, 'apex6pro')


def external_owner(state):
    return state.owner_mode is not None and not ROUTES[state.owner_mode].studio_device


def stop_auxiliary_for_transition(state):
    return not ROUTES[state.selected].studio_device or external_owner(state)
