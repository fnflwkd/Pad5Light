"""Audited Studio protocol capabilities; unknown firmware is never write-enabled."""
SUPPORTED=('1.42.0','1.43.0','1.44.0','1.44.1')
MARKER='[STUDIO_UNSUPPORTED]'
class UnsupportedFirmware(ValueError):pass

def require(version):
    if version not in SUPPORTED:
        raise UnsupportedFirmware(f'{MARKER} Studio {version}: 지원 범위는 1.42.0, 1.43.0, 1.44.0, 1.44.1입니다. 오디오 설정 조회는 유지하며 리맵 자동 재시도는 중지합니다.')
    return version

def terminal(error):return MARKER in str(error)

def schemas(version):
    require(version)
    # 1.44.0 release/tag source disagreement: inspect the actual RAM format.
    return (19,20) if version in ('1.44.0','1.44.1') else (19,)

def require_schema(version,schema):
    if schema not in schemas(version):
        raise UnsupportedFirmware(f'{MARKER} Studio {version}의 설정 형식 {schema}은 지원하지 않습니다. 기존 설정을 보존했습니다.')

def macro_compatible(a,b):return a==b or a in SUPPORTED and b in SUPPORTED

def saved_info(info,body,version):
    schema=bytes.fromhex(body['fields']['0'])[0]
    require_schema(version,schema)
    return dict(info,version=schema)


def gyro_supported(version):return version in SUPPORTED[1:]

def require_gyro(version):
    if not gyro_supported(version):
        raise UnsupportedFirmware(f'{MARKER} 자이로 켜기·끄기·토글은 Studio 1.43.0 이상에서 지원합니다. 현재: {version}')
