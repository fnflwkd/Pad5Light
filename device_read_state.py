"""UI-thread target selection and shared device-read retry state."""
def selected_path(app):
    panel=getattr(app,'studio_window',None)
    if panel is None:return None
    try:
        index=panel.device.current()
        return panel.paths[index] if 0<=index<len(panel.paths) else None
    except (AttributeError,TypeError,ValueError):return None

def retry(app):
    if not getattr(app,'closing',False):app.device_read_retry_pending=True

def complete(app):
    app.device_read_retry_pending=False
    app.unsupported_remap=None
    paths=getattr(app,'disconnected_paths',None)
    path=selected_path(app)
    if isinstance(paths,set):paths.discard(path)
    if getattr(app,'reconnect_path',None)==path:app.reconnect_path=None

def disconnected(app,path=None):
    """UI-thread notification from an existing observer, never a new poller."""
    path=selected_path(app) if path is None else path
    if path is None:return
    paths=getattr(app,'disconnected_paths',None)
    if not isinstance(paths,set):paths=app.disconnected_paths=set()
    paths.add(path)
    if path!=selected_path(app):return
    app.reconnect_path=path
    app.recovery_retry_at=0
    retry(app)
    panel=getattr(app,'remap_panel',None)
    if panel is not None:panel.invalidate_snapshot()
    app.studio_window.invalidate()


def unsupported(app,error):
    app.device_read_retry_pending=False
    app.shared_read_pending=False
    app.unsupported_remap=(selected_path(app),str(error))

def blocked(app):
    record=getattr(app,'unsupported_remap',None)
    return isinstance(record,tuple) and len(record)==2 and record[0]==selected_path(app)

def observe_firmware(app,version):
    from firmware_compat import SUPPORTED
    if version in SUPPORTED:app.unsupported_remap=None
