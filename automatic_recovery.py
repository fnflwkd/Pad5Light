"""Retry discovery only while recovery is pending and all device owners are idle."""
import time

def _tick(app,now=None):
    if getattr(app,'closing',False):return
    from task_exclusion import device_work_active,management_busy,recovery_busy
    if recovery_busy(app):return
    from device_read_state import blocked,selected_path
    path=selected_path(app) or getattr(app,'reconnect_path',None)
    disconnected=path is not None and path in getattr(app,'disconnected_paths',set())
    xbox=getattr(app,'xbox',None)
    worker=getattr(xbox,'worker',None)
    xbox_running=getattr(worker,'alive',False) is True
    if disconnected and xbox_running and worker.path==path and not worker.stop_event.is_set():
        xbox.disable()
    engine=getattr(app,'engine',None)
    if disconnected and engine is not None and getattr(app,'recovery_stopped_engine',None) is not engine:
        if getattr(getattr(app,'remap_panel',None),'busy',False) is True or getattr(getattr(app,'studio_window',None),'busy',False) is True:return
        app.stop()
        app.recovery_stopped_engine=engine
        app.recovery_retry_at=0
    elif engine is None:
        app.recovery_stopped_engine=None
    # An unsupported protocol stops queries, not cleanup of a failed session.
    if blocked(app):return
    if device_work_active(app) or management_busy(app):return
    now=time.monotonic() if now is None else now
    if now<getattr(app,'recovery_retry_at',0):return
    app.recovery_retry_at=now+15
    needs_read=getattr(app,'device_read_retry_pending',False) is True
    if xbox_running and (disconnected or not needs_read):return
    from remap_state import has_pending_edits
    from xbox_remap_session import pending
    from temporary_remap import previous_pending as temporary_pending
    from xbox_backend import pending_cleanup
    import hidhide
    remap_restore=not xbox_running and (disconnected or pending(path) or temporary_pending(path))
    driver_restore=not xbox_running and (pending_cleanup() or hidhide.pending(hidhide.journal_path()) or hidhide.pending(hidhide.access_path()))
    if not (needs_read or remap_restore or driver_restore):return
    # The existing serialized discovery path performs verified restoration.
    # Recovery takes priority over unapplied edits, with explicit user consent
    # for this policy. Saved PC presets and device settings are untouched here.
    if has_pending_edits(app.remap_panel):
        # Metadata retries must not discard edits or open a periodic modal dialog.
        # The retry stays pending until the user applies/reverts or explicitly reads.
        if not remap_restore:return
        app.remap_panel.revert()
        message='자동 복구를 위해 적용하지 않은 버튼 편집을 취소하고 장치 설정을 다시 읽습니다.'
        app.remap_panel.status.set(message)
        from remap_diagnostics import log
        log(message)
    app.shared_read_pending=True
    panel=app.studio_window
    if not (remap_restore or driver_restore) and path is not None and getattr(panel,'connected',False) is True:
        # Same-device metadata retries do not invalidate the device list.
        panel.read()
    else:
        if disconnected:panel.discover(preferred_path=path)
        else:panel.discover()

def tick(app,now=None):
    try:_tick(app,now)
    except Exception as exc:
        # This runs inside the main UI timer: a filesystem/USB discovery
        # failure must not prevent the next UI tick from being scheduled.
        from remap_diagnostics import log
        try:log('자동 복구 재시도 보류: '+str(exc))
        except Exception:pass
