# 강도 설정 곡선과 출력 제한의 이식 경계

2026-12-01. 이번 작업은 소스 조사와 경계 정리다. 기능 코드·설정·GUI·모터 출력은 변경하지 않았다. 아래 PC 경계는 다음 구현을 위한 제안이며 전체 Studio DSP 재현 완료를 뜻하지 않는다.

## 확인한 기준과 실행 순서

Studio 지정 커밋 `76b2e0a762a6b0d73a9d512a68e2282fb29207cb`의 `src/audio.cpp`를 사용했다. 로컬 원문은 `tests/reference/studio/audio.cpp.upstream`, Git blob은 `6cba951fe0949bf7b75ec274b4b01a5fc1d77b8e`이며 이번에도 대조했다. `config.h`와 `config.cpp`를 같은 커밋으로 다시 조회했다(각 blob `3dee46577e8c6380f7e03069ae121321336dbbd1`, `10b544503f4edc9b04a1381ead377d3c1f319489`). 공개 HEAD는 재조회하지 않았다. 원격 근거: [audio.cpp](https://github.com/artzox/DS5Dongle-Studio/blob/76b2e0a762a6b0d73a9d512a68e2282fb29207cb/src/audio.cpp), [config.cpp](https://github.com/artzox/DS5Dongle-Studio/blob/76b2e0a762a6b0d73a9d512a68e2282fb29207cb/src/config.cpp), [config.h](https://github.com/artzox/DS5Dongle-Studio/blob/76b2e0a762a6b0d73a9d512a68e2282fb29207cb/src/config.h).

1. audio.cpp L238–248: `I = auto_haptics_gain`, `H = haptics_gain`에서 `n=I/200`, `c=n*sqrt(n)`, `G=(mode>0)?c*9*H:0`을 계산한다.
2. L459–532: 활성화된 분석 경로의 LPF→split/Envelope→Gate를 거쳐 비음수 stereo `genv`를 얻는다. 현재 PC 후보의 검증 범위다.
3. L533–561: 90Hz 위상을 갱신하고 `al = tanh((genv_l * sin(phase)) * G)`를 계산한다. 오른쪽도 동일하다. 원본 float32 곱셈 순서는 `genv * carrier * G`다.
4. L567–610: Replace는 al/ar를 사용한다. Mix는 native PCM·derived 파형·별도 rumble 파형을 합치면서 추가 제한을 적용한다.
5. L612–656, L709–713: 선택 AA 필터→최종 -1~1 clamp→설정상 48kHz→3kHz 리샘플링→127배 후 정수 변환/[-128,127] clamp가 이어진다. 이후 패킷/BT 출력이다. 전체 리샘플러의 내부 동작을 새로 검증한 것은 아니다.

## 설정 곡선과 데이터의 의미

**1.5승은 Intensity 설정값에 적용되며 Envelope 자체를 1.5승하는 식이 아니다.** `G`는 설정으로 결정되는 무차원 배율이다. `genv*G`는 의미상 제한 전 진폭 후보로 분리할 수 있지만 PCM 파형도, 0~1로 보장된 모터 강도도 아니다. 이를 다시 carrier와 곱하면 float32 연산 재배치로 원본과 비트 차이가 생길 수 있으므로 원본 파형 참조에서는 곱셈 순서를 보존해야 한다.

| 설정/경계 | 실제 코드 의미 | PC 이식 시 취급 |
|---|---|---|
| Intensity `I` | 유효 0~200, 200 초과 config 값은100으로 복원; 0은 유효 | 기존 의미를 보존할 독립 설정 곡선 후보 |
| `H` | config에서 NaN 또는[1,2] 밖이면1로 복원 | 유효 입력 정책을 명시; 새 XInput 사용자 gain과 혼동하지 않음 |
| 곡선 `n*sqrt(n)` | 설정0~1을0~1로 변환 | 장치 없는 수치 검증 가능; sqrtf/math 반올림을 별도 확인 |
| 배율9 | 원본 DualSense 반송파 경로에 맞춘 scale | Studio 참조값으로 보존하되 Flydigi 최종 보정값으로 확정하지 않음 |
| `genv` / `genv*G` | Gate 이후 분석 강도 / 제한 전 진폭 후보 | L/R은 오디오 채널 의미; XInput 저/고주파 모터와 동일시하지 않음 |

H=1일 때 I=0/50/100/200의 G는 대략0/1.125/3.18198/9다. 이는 수식 설명용 Python double 계산이며 float32 이식 동등성 테스트가 아니다. 원문 상단의 예전 주석(0~100, 약2.5배)보다 실제0~200 및9배 수식을 기준으로 삼는다.

`H`는 derived gain뿐 아니라 native ch2/3를 읽을 때도 곱해진다(L452–453). converted rumble에는 이 위치에서 H를 곱하지 않는다. I=0이면 derived 성분이0이지만 Mix의 native/rumble까지 음소거되는 것은 아니다. mode=0은 분석 정지이며 native 입력 경로와 같지 않은 설정이다.

## 출력 제한을 공통 분석에 그대로 넣으면 안 되는 이유

Replace의 derived 제한은 `tanh(A*sin(phase))` 형태다. `tanh(A)*sin(phase)` 또는 Envelope에 대한 clamp로 교체하면 파형이 달라진다. 설명용 A=1, sin(phase)=0.5에서 전자는0.462117…, 후자는0.380797…이다. 이 차이를 없애는 단일 Envelope 변환을 이번에 결정하지 않았다. RMS·peak·평균절댓값 중 하나를 고르는 것도 별도 설계 결정이다.

Mix는 다음 순서다(L576–609):

```text
native = (선택적 1-pole LPF 또는 raw native PCM) * native_level
derived = tanh(genv * carrier90 * G)
m = native + derived
s = m / (1 + abs(m)) + converted_rumble
h = clamp(s, -1, 1)
```

- native LPF 상태는 Mix에서 갱신되며 raw passthrough를 선택해도 해당 갱신식은 실행된다.
- converted rumble은 별도 입력 g_rumble_l/r를255로 나누고 강도와60/160Hz carrier를 곱한 파형이다. 인접 주석의90Hz 표현보다 실제 코드를 따른다. 이 입력을 PC에서 원래 게임 진동을 이미 취득한 것으로 해석하지 않는다.
- `rumble_haptic_strength`는 config.h 주석의0~100과 달리 config.cpp에서200까지 허용하고, 초과 시50으로 복원한다. native_level은100 초과 시100으로 clamp한다.
- **native=0, rumble=0이어도 Mix는 derived/(1+abs(derived))** 이므로 Replace와 다르다. 위 설명용 derived=0.462117…의 Mix 값은0.316060…이다.
- 출력 meter는 tanh 이후/Mix 이전의 derived peak다(L562–566). 이를 최종 모터 출력이나 Mix 이후 결과로 취급하지 않는다.
- AA·클램프·다운샘플링·int8화도 파형 출력 경로의 책임이다. 이를 XInput 갱신 주기나 WORD 변환으로 직접 치환하지 않는다.

동봉 `studio-presets/Audio-Haptics.profile.json`은 Mix, Intensity100, H≈1.3, native_level0, rumble strength50, AA2다. 사용자 설정이라는 가정은 하지 않는다. native_level0이라는 사실만으로 Replace와 같다고 설명하지 않는다.

## 제안하는 작은 경계

| 구분 | 책임과 다음 검증 범위 |
|---|---|
| 공통 분석/참조 설정 처리 | 이미 검증한 Gate까지의 비음수 stereo 분석값 + 독립적인 I/H→G 계산. mode·유효 입력 정책을 명시한다. |
| Studio 파형 참조/기존 출력 | 90Hz 합성, tanh, native/rumble Mix, AA·최종 clamp·다운샘플·패킷. 기존 출력 의미를 보존한다. |
| 향후 XInput 변환 | 분석값을 두 모터에 배분, gain/곡선/포화, 주기·모델 보정·종료 책임. 원본 배율이나 파형 sample을 최종 모터 값으로 고정하지 않는다. |

다음 추천은 **I/H→G 설정 곡선만 별도 함수와 C++ 참조로 수치 검증**하는 것이다. 유효 Intensity201개, H 경계/참고값, mode0/1/2, 설정 변경을 포함하고, sqrt와 곱셈 순서·입력 거부 정책을 확인할 수 있다. `genv*G`나 tanh·모터 매핑까지 자동 확장하지 않는다. 이는 아직 구현 허가가 아닌 다음 후보다.

## 이번 실제 검증과 한계

소스/설정 정의 대조, 원본 blob 확인, 수식 설명용 double 산술을 수행했다. `reports/studio-gain-boundary/review.json`에 산술 결과와 기존 지문 대조 수를 기록했다. 기존 Gate 보고서7개 및 PC 회귀52개 소스 지문이 현재 파일과 같았다. 기능 코드가 바뀌지 않아 수치 테스트·84개 회귀·빌드는 재실행하지 않았다. 문서 변경의 `git diff --check`를 확인했다.

전체 펌웨어·sqrtf 파형 경로의 수치 동등성·실시간 성능·실제 패드 체감은 미검증이다. 이번 문서는 출처를 인용해 책임을 정리한 것이며 새 외부 코드 이식은 하지 않았다. 향후 이식 시 기존 MPL/MIT 파일 고지 및 출처 보존 원칙을 유지한다.

후속 세션에서 설정 배율 함수와 참조 검증을 구현했다. 현재 구현·결과·한계는 [studio-gain-comparison.md](studio-gain-comparison.md) 참조. 위 내용은 경계 조사 당시 기록이다.
