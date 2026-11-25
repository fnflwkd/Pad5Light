"""Reuse engine metadata; refresh controls once after reconnection or slot change."""
def sync(panel,guard):
    with guard.lock:
        connection=guard.connection;profile=dict(guard.profile) if guard.profile else None
        identity=dict(guard.identity) if guard.identity else None;ah=guard.ah
        observed_at=getattr(guard,'observed_at',None)
    # A background read begun before a completed UI read is not newer evidence.
    displayed_at=getattr(panel,'profile_observed_at',None)
    if isinstance(observed_at,(int,float)) and isinstance(displayed_at,(int,float)) and observed_at<displayed_at:return
    index=panel.device.current()
    matched=connection=='confirmed' and identity and 0<=index<len(panel.paths) and panel.paths[index]==identity.get('path')
    if not matched or profile is None:
        if connection=='absent' and getattr(getattr(panel,'app',None),'studio_window',None) is panel:
            from device_read_state import disconnected
            disconnected(panel.app,identity.get('path') if identity else None)
        else:panel.invalidate()
        return
    # An edited flag is metadata, not a disconnected device. show_profile
    # revokes stale strengths only when the actual slot identity changes.
    previous=panel.profile
    needs_read=not panel.connected or previous is None or (previous.get('index'),previous.get('name'))!=(profile.get('index'),profile.get('name'))
    panel.show_profile(profile);panel.ah=ah;panel.connected=True
    panel.strength_state()
    if needs_read:panel.read()
