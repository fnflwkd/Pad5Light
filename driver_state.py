"""Small durable state files; no background tasks."""
import json,os,tempfile,subprocess,time
from pathlib import Path

_UNCHECKED = object()


def check_settings_source(path, expected):
    """Check the original bytes, including the case of a previously absent file."""
    try:
        current = path.read_bytes()
    except FileNotFoundError:
        current = None
    if current != expected:
        raise ValueError(f'{path.name} 파일이 변경되었습니다. 앱을 다시 열어 설정을 확인하세요.')


def replace_settings_file(temp, path, expected):
    """Retry short Windows access conflicts without accepting an external edit."""
    delays = (0.0, 0.01, 0.02)
    for attempt, wait in enumerate(delays, 1):
        if wait:
            time.sleep(wait)
        check_settings_source(path, expected)
        try:
            os.replace(temp, path)
            return
        except PermissionError as exc:
            if getattr(exc, 'winerror', None) != 5 or attempt == len(delays):
                raise


def atomic_json(path, data, *, allow_nan=True, staging_path=None, expected_source=_UNCHECKED):
    """Replace after flush/fsync. A fixed staging path requires caller-owned exclusion.

    Settings stores can request a last-moment comparison and receive the
    committed bytes for their next save. This is not a cross-process lock.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if staging_path is None:
        stream = tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False)
    else:
        # Exclusive creation avoids following an unexpected existing staging file.
        stream = Path(staging_path).open('x', encoding='utf-8')
    temp = Path(stream.name)
    written = None
    try:
        with stream:
            if expected_source is _UNCHECKED:
                json.dump(data, stream, ensure_ascii=False, allow_nan=allow_nan)
            else:
                # Single-line JSON has no literal newlines for text I/O to translate.
                payload = json.dumps(data, ensure_ascii=False, allow_nan=allow_nan)
                written = payload.encode('utf-8')
                stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        if expected_source is _UNCHECKED:
            os.replace(temp, path)
        else:
            replace_settings_file(temp, path, expected_source)
        temp = None
        return written
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)

def powershell():
    return str(Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe')

def ps_read(script):
    r=subprocess.run([powershell(),'-NoProfile','-NonInteractive','-Command',
        "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); $ErrorActionPreference='Stop'; "+script],
        capture_output=True,encoding='utf-8',errors='replace',timeout=12,creationflags=0x08000000)
    if r.returncode:raise RuntimeError(r.stderr.strip() or 'Windows 상태 조회 실패')
    return r.stdout.strip()

def boot_id():
    value=ps_read("(Get-CimInstance Win32_OperatingSystem).LastBootUpTime.ToUniversalTime().Ticks")
    if not value.isdigit():raise RuntimeError('Windows 재부팅 상태를 확인하지 못했습니다.')
    return value

class RebootGate:
    def __init__(self,path=None):
        self.path=Path(path) if path else Path(os.environ['LOCALAPPDATA'])/'DS5Light'/'driver-reboot.json'
        self.cached_boot=None
    def current(self):
        if self.cached_boot is None:self.cached_boot=boot_id()
        return self.cached_boot
    def ensure(self):
        if not self.path.exists():return
        try:data=json.loads(self.path.read_text(encoding='utf8'));old=data['boot']
        except Exception as exc:raise RuntimeError('재부팅 기록 확인 실패 · 진단 로그를 확인하세요.') from exc
        if not isinstance(old,str) or not old.isdigit():raise RuntimeError('재부팅 기록 형식 오류')
        if self.current()==old:raise RuntimeError('드라이버 변경 후 Windows 재부팅이 필요합니다. 앱만 다시 켜서는 해제되지 않습니다.')
        self.path.unlink()
    def mark(self):atomic_json(self.path,dict(boot=self.current()))


def prune_xbox_logs(directory,current,keep=30):
    """Bound only our UUID logs; never touch user-selected or installer logs."""
    import re
    import stat
    current = Path(current)
    others = []
    for path in Path(directory).iterdir():
        if path == current or not re.fullmatch(r'xbox-[0-9a-f]{32}(?:\.previous)?\.log', path.name):
            continue
        try:
            info = path.stat()
        except FileNotFoundError:
            continue
        if stat.S_ISREG(info.st_mode):
            others.append((info.st_mtime, path))
    others.sort(key=lambda item: item[0], reverse=True)
    for _, path in others[max(0, keep - 1):]:
        path.unlink(missing_ok=True)
