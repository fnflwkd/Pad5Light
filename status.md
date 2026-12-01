# 현재 상태 — Pad5Light 1.4.0 Beta / 2026-12-02

## 목표

기존 fnflwkd/DS5Light 저장소를 Pad5Light로 변경하고 v1.4.0-beta 사전 릴리스로 게시한다. 사용자용 한영 문서는 설치/사용/제한 위주로 간결화하고 기존 Studio 설정표·프로필·슬롯 설정법을 보존한다. 기존 저장소 이름 변경과 v1.4.0-beta 사전 릴리스 게시를 완료했다.

## 변경

- 창 제목 및 PE 문자열1.4.0-beta, prerelease 플래그 적용. 기능/DSP/기본 설정은 그대로 유지.
- README/CHANGELOG/사용설명서 한영 정리. SETUP.md/SETUP_KO.md의 기존 Studio 설정값·설정 절차를 유지하고 새 실행명에 맞춤. 설명서와 기존 Xbox/리맵/장치 설정 안내를 소스 ZIP에 포함.
- 기존 Xbox 추가 드라이버 설치 안내와 설치 파일 유지.
- 공개 저장소 이력은 work/pad5-publish에 별도 복제. 기존 main 이력을 유지하여 게시 커밋 a98b23b6f8d156b86289c3e41a351f1b3726fbd8을 fast-forward 반영했다.

## 검증

기존1.4 기능 검증 완료 상태를 기반으로 한다. 빌드 스크립트가 전체 QA를 다시 실행하여 1942개 통과했고 동결 합성/Tk 검사도 완료됐다. 사용자 지적 후 추가 전체 검사는 하지 않는다. 이 변경의 필요 범위는 버전/문서/배포 일치 확인이다.

- 근거: reports/pad5-beta/full-suite.json, frozen-selftest.json, final-build-verification.json.
- EXE SHA256: 4a98f19f3e4f951ded9e5e8aea00cfe0ed61be444311dfb3b9cf22bf55b11a9e.
- 실제 장치 검증 완료를 의미하지 않으므로 베타로 표시. Bridge/Flydigi 실기 품질은 미검증이며 XInput 게임 진동 혼합·Flydigi 트리거는 미구현.

## 배포

- 저장소: https://github.com/fnflwkd/Pad5Light
- 베타 릴리스: https://github.com/fnflwkd/Pad5Light/releases/tag/v1.4.0-beta
- 태그 v1.4.0-beta는 게시 커밋 a98b23b6f8d156b86289c3e41a351f1b3726fbd8을 가리킨다. draft=false, prerelease=true. 기존 안정판 latest v1.2 유지.
- Pad5Light-1.4.0-beta-Windows-x64.zip:76543397bytes, SHA256 8e9e032a7b58e4da1e9bdf7aa090ff14a9350f89fe6875823950470b9dc2ae8d.
- Pad5Light-source.zip:11797690bytes, SHA256 b98c5f797b949fc42c22b488c17aeefe4bba169ca6586bba5f971791fcd8aed2.
- 두 첨부 파일의 GitHub digest·크기·uploaded 상태를 로컬과 대조했다. 실행·전체 회귀 검사를 추가로 반복하지 않았다.
- 기존 Studio 설정표/슬롯 안내, Xbox 추가 드라이버 설치 안내, 한영 사용자 문서를 게시했다.
- 인증 정보는 소스나 배포에 포함하지 않는다. 이번 작업의 임시 인증 해제 결과는 로컬 reports/pad5-beta/auth-cleanup.json에 별도 기록한다.

## 다음 후보 — 실행 허가 아님

1. 베타 실기 호환성·진동 품질 확인.
2. Windows19045 실제 게임 음원 분리 확인.
