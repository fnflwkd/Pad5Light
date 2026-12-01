# 현재 상태 — Pad5Light 1.4.0 Beta / 2026-12-02

## 목표

기존 fnflwkd/DS5Light 저장소를 Pad5Light로 변경하고 v1.4.0-beta 사전 릴리스로 게시한다. 사용자용 한영 문서는 설치/사용/제한 위주로 간결화하고 기존 Studio 설정표·프로필·슬롯 설정법을 보존한다. 원격 인증·게시 대기 중이다.

## 변경

- 창 제목 및 PE 문자열1.4.0-beta, prerelease 플래그 적용. 기능/DSP/기본 설정은 그대로 유지.
- README/CHANGELOG/사용설명서 한영 정리. SETUP.md/SETUP_KO.md의 기존 Studio 설정값·설정 절차를 유지하고 새 실행명에 맞춤. 설명서와 기존 Xbox/리맵/장치 설정 안내를 소스 ZIP에 포함.
- 기존 Xbox 추가 드라이버 설치 안내와 설치 파일 유지.
- 공개 저장소 이력은 work/pad5-publish에 별도 복제. 아직 원격 저장소 변경이나 릴리스 게시를 하지 않음.

## 검증

기존1.4 기능 검증 완료 상태를 기반으로 한다. 빌드 스크립트가 전체 QA를 다시 실행하여 1942개 통과했고 동결 합성/Tk 검사도 완료됐다. 사용자 지적 후 추가 전체 검사는 하지 않는다. 이 변경의 필요 범위는 버전/문서/배포 일치 확인이다.

- 근거: reports/pad5-beta/full-suite.json, frozen-selftest.json, final-build-verification.json.
- EXE SHA256: 4a98f19f3e4f951ded9e5e8aea00cfe0ed61be444311dfb3b9cf22bf55b11a9e.
- 실제 장치 검증 완료를 의미하지 않으므로 베타로 표시. Bridge/Flydigi 실기 품질은 미검증이며 XInput 게임 진동 혼합·Flydigi 트리거는 미구현.

## 배포

Pad5Light-1.4.0-beta-Windows-x64.zip 및 대응 Pad5Light-source.zip. GitHub 원격 게시/임시 인증 해제 결과는 게시 후 갱신한다.

## 다음 후보 — 실행 허가 아님

1. 베타 실기 호환성·진동 품질 확인.
2. Windows19045 실제 게임 음원 분리 확인.
