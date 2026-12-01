"""UI-thread task exclusion; no device polling or background worker."""
DRIVER_MUTATIONS=frozenset(('install','driver_install','hide_install','hide_driver_install','uninstall','hide_uninstall','updater_check'))

def device_work_active(app):
    if getattr(getattr(app,'studio_window',None),'busy',False) is True or getattr(getattr(app,'remap_panel',None),'busy',False) is True:return True
    if getattr(getattr(app,'battery',None),'busy',False) is True:return True
    if getattr(getattr(app,'remap_panel',None),'preview_timer',None) is not None:return True
    preview=getattr(getattr(getattr(app,'remap_panel',None),'device_preview',None),'thread',None)
    if preview is not None and preview.is_alive() is True:return True
    engine=getattr(app,'engine',None)
    return bool(engine and getattr(engine,'thread',None) and engine.thread.is_alive() is True)

def recovery_busy(app):
    return getattr(app,'recovery_active',False) is True or getattr(getattr(app,'recovery_controller',None),'phase',None) in ('refresh','refresh_wait')

def management_busy(app,*,readonly=False):
    return bool(management_reason(app,readonly=readonly))

def management_reason(app,*,readonly=False):
    output_gate=getattr(app,'output_management_reason',None)
    if callable(output_gate):
        reason=output_gate(readonly=readonly)
        if reason:return reason
    errors=getattr(app,'shutdown_stop_errors',None)
    if isinstance(errors,dict) and errors:return '종료 준비 실패 · 종료를 다시 시도해 남은 작업을 정리하세요.'
    if getattr(getattr(app,'shortcut',None),'device_cleanup_pending',False) is True:
        return '음소거 단축키 장치 정리가 미확인입니다. 연결 복구 후 다시 시도하세요.'
    if not readonly:
        from audio import pending_cleanup
        if pending_cleanup():return '오디오 출력 정리가 미확인입니다. 연결 복구 후 다시 시도하세요.'
        worker=getattr(getattr(app,'xbox',None),'worker',None)
        if getattr(worker,'device_cleanup_pending',False) is True:return 'Xbox 장치 연결 정리가 미확인입니다. 연결 복구 후 다시 시도하세요.'
    if getattr(app,'recovery_active',False) is True or not readonly and recovery_busy(app):
        return getattr(app,'recovery_detail','연결 복구 완료 후 다시 시도하세요.')
    xbox=getattr(app,'xbox',None)
    if xbox is None:return ''
    worker=getattr(xbox,'worker',None)
    if getattr(xbox,'busy',False) is True:return 'Xbox 관리 작업이 끝난 뒤 진행하세요.'
    if getattr(worker,'alive',False) is True and getattr(worker,'phase',None) in ('starting','stopping'):
        return 'Xbox 시작·종료가 끝난 뒤 진행하세요.'
    return ''

def recovery_blockers(app):
    """Explain the existing exclusion without releasing live owners."""
    result=[]
    for name,label in (('studio_window','Studio 설정'),('remap_panel','리맵 작업'),('battery','배터리 조회')):
        if getattr(getattr(app,name,None),'busy',False) is True:result.append(label)
    engine=getattr(app,'engine',None);thread=getattr(engine,'thread',None)
    if thread is not None and thread.is_alive() is True:result.append('오디오 종료')
    else:
        pending=getattr(app,'audio_cleanup_pending',None)
        if callable(pending) and pending():result.append('오디오 자원 정리 확인')
    xbox=getattr(app,'xbox',None)
    if getattr(xbox,'busy',False) is True:result.append('Xbox 관리 작업')
    if getattr(getattr(xbox,'worker',None),'alive',False) is True:result.append('Xbox 종료')
    shortcut=getattr(app,'shortcut',None)
    thread=getattr(shortcut,'thread',None)
    if (thread is not None and thread.is_alive() is True or getattr(getattr(shortcut,'injector',None),'held',None) or getattr(shortcut,'device_cleanup_pending',False) is True):result.append('음소거 단축키 정리')
    return ' · '.join(result) or '입력 테스트 정리'

def source_settings_blocked(app):
    worker=getattr(getattr(app,'xbox',None),'worker',None)
    from xbox_settings_job import supported
    if getattr(worker,'alive',False) is True and getattr(worker,'phase',None)=='running' and supported(worker):return False
    if getattr(worker,'source_active',False) is True:return True
    from xbox_remap_session import pending
    from device_read_state import selected_path
    return pending(selected_path(app))
