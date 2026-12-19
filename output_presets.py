"""Game-slot snapshots for Pad5Light. These functions perform no device I/O.

The combined snapshot is part of the named slot and its game-link fingerprint.
The last-used session and the unified settings migration history are separate.
"""
from copy import deepcopy


def validate_outputs(value):
    """Reject incomplete projections before panel restore or legacy migration.

    The live settings reader deliberately supplies missing legacy defaults.
    A newly written game preset must instead contain every represented field.
    """
    from unified_settings import default_document, validate_document, validate_bridge_output
    from unified_routes import HID_MODES
    template = default_document(new_profile=False)
    keys = {'version', 'selected_output', 'motor_curve_revision',
            'ds5light', 'bridge', 'xinput', *HID_MODES}
    if not isinstance(value, dict) or set(value) != keys or value['version'] != template['version']:
        raise ValueError('지원하지 않는 프리셋 출력 설정 형식입니다.')
    # An absent mix flag means off. Do not add it to a linked legacy slot.
    if isinstance(value['apex6pro'], dict) and 'game_rumble_mix' in value['apex6pro']:
        template['apex6pro']['game_rumble_mix'] = False
    for route in ('xinput', 'bridge', *HID_MODES):
        document = value[route]
        expected = template[route]
        if not isinstance(document, dict) or set(document) != set(expected):
            raise ValueError(f'{route} 출력 설정 항목을 확인하세요.')
        for key in ('studio', 'motors'):
            if key in expected and (not isinstance(document[key], dict)
                                    or set(document[key]) != set(expected[key])):
                raise ValueError(f'{route} {key} 설정 항목을 확인하세요.')
    checked = validate_document(value)
    if value['apex6pro'].get('game_rumble_mix') is False:
        # Live settings omit false. Preserve an explicit false in hashed slot data.
        checked['apex6pro']['game_rumble_mix'] = False
    if (any(checked[mode] != value[mode] for mode in HID_MODES)
            or validate_bridge_output(value['bridge']['output_device']) != value['bridge']['output_device']):
        raise ValueError('저장된 출력 장치 정보가 올바르지 않습니다.')
    if value['ds5light'] is not None:
        from studio_ui import validate_studio_preset
        validate_studio_preset(value['ds5light'])


def _snapshot(app):
    from unified_settings import MOTOR_CURVE_REVISION
    return {
        'version': 2,
        'motor_curve_revision': MOTOR_CURVE_REVISION,
        'selected_output': app.coordinator.snapshot().selected,
        'ds5light': deepcopy(app.studio_window.preset_snapshot()),
        'xinput': app.xinput_panel.document(),
        'bridge': app.bridge_panel.document(),
        **{mode: panel.document() for mode, panel in app.hid_panels.items()},
    }


def attach(app, item):
    """Capture current widgets, including changes before debounced autosave."""
    if getattr(app, '_integrated_ready', False) is not True:
        return item
    if app.hid_discovery_pending() or app.studio_window.busy:
        raise ValueError('장치 조회나 설정 작업이 끝난 뒤 프리셋을 저장하세요.')
    outputs = _snapshot(app)
    # A linked slot can encode "off" explicitly. Reuse its spelling when
    # overwriting that slot, without adding a 1.4.6-incompatible key elsewhere.
    index = app.slot.current()
    previous = app.store.slots[index] if index >= 0 else None
    if previous and previous.get('outputs', {}).get('apex6pro', {}).get('game_rumble_mix') is False:
        outputs['apex6pro'].setdefault('game_rumble_mix', False)
    return dict(item, outputs=outputs)


def _apply(app, value):
    from unified_app import LABELS
    app.xinput_panel.restore(value['xinput'])
    # Also clears the one-use raw-output acknowledgement, even on same route.
    app.bridge_panel.restore(value['bridge'])
    for mode, panel in app.hid_panels.items():
        panel.restore(value[mode])
    app.output_choice.set(LABELS[value['selected_output']])
    app.select_output()
    app.studio_window.stage_preset(deepcopy(value['ds5light']))


def restore(app, item):
    """Gate manual and linked loads before the caller applies common controls."""
    if getattr(app, '_integrated_ready', False) is not True:
        return True
    from task_exclusion import recovery_busy
    state = app.coordinator.snapshot()
    if (state.owner_mode is not None or state.phase not in ('stopped', 'error')
            or state.cleanup_pending or app._quick_locked(state)
            or app.studio_window.busy or app.remap_panel.busy or app.remap_panel.preview_timer is not None
            or app.xbox.busy or app.xbox.worker.alive or recovery_busy(app)
            or app._curve_press_target is not None):
        app.status.set('출력과 장치 작업을 정지하고 정리가 끝난 뒤 프리셋을 불러오세요.')
        return False
    if 'outputs' not in item:
        return True  # Legacy slots change only their original common settings.
    try:
        from presets import validate
        validate(item)
        previous = _snapshot(app)
        # Restore prior staging only. An ordinary live device read is not
        # itself a pending request to copy that profile to another device.
        previous['ds5light'] = deepcopy(app.studio_window.preset_pending)
        try:
            _apply(app, item['outputs'])
        except Exception:
            _apply(app, previous)
            raise
    except Exception as exc:
        app.status.set('프리셋 출력 설정을 불러올 수 없습니다. ' + str(exc))
        return False
    return True
