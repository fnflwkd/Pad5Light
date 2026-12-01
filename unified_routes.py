"""Display metadata for output routes; device mode and DSP mode are separate.

All transition ownership and ordering stays in UnifiedSession. This registry
contains no device commands, transport factories or automatic fallback.
"""
from dataclasses import dataclass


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
        '출력 장치를 직접 선택하고 매 시작의 수동 raw 설정을 확인하세요.\n'
        '현재 장치·연결·형식 확인 실패 시 시작을 차단합니다.\n\n'
        'PC 스트림 종료 확인과 동글/BT 잔류 종료는 별개입니다.\n'
        '동글 queue flush 확인은 미구현이며 실기 호환성·체감은 미검증입니다.\n'
        '출력 선택은 장치 firmware/host mode 변경이 아닙니다.'),
    'xinputlight': OutputRoute(
        'XInputLight · XInput / Flydigi',
        'PC 억제 → PC Studio 유래 DSP·파형 → 모터 변환 → XInput',
        'XInputLight: PC에서 Studio 유래 처리를 실행합니다.\n'
        '모터 변환은 실험 정책 · Studio와 체감 동등성 미검증입니다.\n'
        '세부 조정은 「XInput 출력 설정」 탭에서 변경하세요.\n\n'
        'Studio 동글 설정·리매핑·Xbox 호환 모드는\nDS5Light 출력에서 사용할 수 있습니다.\n\n'
        '게임 진동 입력·혼합 / Flydigi 트리거 전송:\n실제 장치 연결 미구현 · 모의 계약만 보존됩니다.'),
}


def external_owner(state):
    return state.owner_mode is not None and not ROUTES[state.owner_mode].studio_device


def stop_auxiliary_for_transition(state):
    return not ROUTES[state.selected].studio_device or external_owner(state)
