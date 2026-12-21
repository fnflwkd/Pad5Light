# Studio-derived files / Studio 유래 파일

Pad5Light includes components adapted from [DS5Dongle-Studio](https://github.com/artzox/DS5Dongle-Studio/tree/76b2e0a762a6b0d73a9d512a68e2282fb29207cb). The PC ports and the native runtime wrapper preserve the original notices for awalol and the MIT-licensed auto-haptics modifications by artzox, with acknowledgment of loteran’s earlier work.

The following files, including their modifications, are governed by [MPL 2.0](MPL-2.0.txt). Keep the [MIT notice](LICENSE-MIT.txt) as well. The Pad5Light license does not restrict the rights granted in these files.

| File / 파일 | Role / 용도 |
|---|---|
| `studio_analysis.py` | Signal analysis / 신호 분석 |
| `studio_gain.py` | Gain calculation / 강도 계산 |
| `studio_runtime.py` | Python binding / 파이썬 연결부 |
| `native/studio_runtime.cpp` | Native audio processing / 네이티브 오디오 처리 |

In packages carrying the Pad5Light 1.1 license, the matching source is under `THIRD_PARTY/Studio-derived/source/` in the Windows ZIP. In the 1.4.7 Windows ZIP, use the same relative filenames in `Pad5Light-source.zip`. References to `tests/reference/studio/` in file headers point to the two license texts supplied beside this notice.

위 네 파일과 그 수정분에는 MPL 2.0이 적용됩니다. MIT 고지도 함께 보존하세요. Pad5Light 자체 라이선스는 이 파일에 대한 권리를 제한하지 않습니다. 라이선스 1.1이 동봉된 Windows ZIP은 `THIRD_PARTY/Studio-derived/source/`에, 기존 1.4.7 Windows ZIP은 내부의 `Pad5Light-source.zip`에 해당 버전의 소스를 제공합니다. 파일 머리말에 적힌 라이선스 원문은 이 안내와 같은 폴더에 있습니다.
