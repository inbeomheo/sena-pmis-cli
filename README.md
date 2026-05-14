# Sena PMIS CLI

`sena.doallpmis.com` PMIS 일일 출역현황에서 지정 현장의 출입 로그를 수집해 CSV/XLSX로 저장하는 실무용 CLI입니다.

> ⚠️ 이 저장소에는 PMIS 계정/비밀번호가 포함되어 있지 않습니다. 자격증명은 로컬 `.env` 파일이나 `--secrets` 옵션으로만 주입하세요.

## 지원 현장

기본 프로필:

- `green`: P4 그린동 PH.4, `pjt_cd=SECLP00001`
- `cho`: P4 초순수 PH.4, `pjt_cd=SECLP00002`

프로젝트 코드/라벨은 secret env 파일에서 오버라이드할 수 있습니다.

## 자격증명 파일

기본 경로:

```bash
~/.hermes/secrets/sena_pmis.env
```

예시:

```bash
SENA_PMIS_P4_GREEN_ID=your-green-id
SENA_PMIS_P4_GREEN_PASSWORD=your-green-password
SENA_PMIS_P4_GREEN_PROJECT=SECLP00001
SENA_PMIS_P4_GREEN_LABEL="P4 그린동 PH.4"

SENA_PMIS_P4_CHO_ID=your-cho-id
SENA_PMIS_P4_CHO_PASSWORD=your-cho-password
SENA_PMIS_P4_CHO_PROJECT=SECLP00002
SENA_PMIS_P4_CHO_LABEL="P4 초순수 PH.4"
```

권장 권한:

```bash
chmod 600 ~/.hermes/secrets/sena_pmis.env
```

비밀번호 원문은 CLI 출력에 노출하지 않습니다.

## 설치

```bash
git clone https://github.com/inbeomheo/sena-pmis-cli.git
cd sena-pmis-cli
./scripts/install.sh
```

설치 후 엔트리포인트:

```bash
pmis sites
sena-pmis sites
```

설치를 안 해도 개발 모드로 실행할 수 있습니다.

```bash
PYTHONPATH=src python -m sena_pmis.cli sites
```

## 가장 많이 쓰는 명령

### 오늘 그린동 출역로그 XLSX

```bash
pmis browser-inout --site green --date today --xlsx
```

### 오늘 초순수 출역로그 XLSX

```bash
pmis browser-inout --site cho --date today --xlsx
```

### 특정 날짜

```bash
pmis browser-inout --site green --date 2026-05-14 --xlsx
```

### 날짜 범위

```bash
pmis browser-inout --site cho --from 2026-05-11 --to 2026-05-14 --xlsx
```

결과는 기본적으로 여기에 저장됩니다.

```bash
~/outputs/sena-pmis/
```

예:

```bash
~/outputs/sena-pmis/inout_green_2026-05-14.pipe.csv
~/outputs/sena-pmis/inout_green_2026-05-14.xlsx
~/outputs/sena-pmis/inout_cho_2026-05-11_2026-05-14.pipe.csv
~/outputs/sena-pmis/inout_cho_2026-05-11_2026-05-14.xlsx
```

## 브라우저 표시 모드

headless가 불안하거나 화면을 보며 확인하고 싶으면:

```bash
pmis browser-inout --site green --date today --xlsx --show
```

Chrome 경로가 다르면:

```bash
pmis browser-inout --site green --date today --xlsx --chrome /path/to/chrome
```

## 고급: worker JSON 기반 수집

이미 PMIS 목록 HTML이나 worker token JSON이 있을 때 쓰는 저수준 명령입니다.

```bash
pmis workers-from-html list.html -o workers_green_2026-05-14.json
pmis inout --site green --date 2026-05-14 --workers workers_green_2026-05-14.json --xlsx
```

`browser-inout`이 로그인/메뉴/날짜/worker 수집까지 한 번에 하므로 일반적으로는 이 명령을 쓰면 됩니다.

## XLSX 시트

- `출역로그`: raw IN/OUT 이벤트
- `사람별 정리`: 날짜+사람 기준 첫 IN/마지막 OUT/중간출입
- `날짜별 요약`: 날짜 범위 수집 시 생성
- `요약`: 전체 요약

## 검증

```bash
python -m pytest tests -q
python -m compileall -q src
```

실제 smoke test:

```bash
pmis browser-inout --site green --date today --xlsx
pmis browser-inout --site cho --date today --xlsx
```

## 주의사항

- `browser-inout`은 Chrome/Chromium이 필요합니다.
- PMIS 사이트 구조가 바뀌면 메뉴/그리드 selector가 깨질 수 있습니다.
- `mpw_idx`, `mpw_chk_idx`는 이미 URL 인코딩된 값이라 다시 encode하면 안 됩니다.
- 날짜 범위는 내부적으로 날짜별로 분리 수집합니다. PMIS WebDatePicker와 grid timeout 문제를 피하기 위해서입니다.
- 공개 저장소에 실제 `.env`, 쿠키 파일, 수집 결과 XLSX/CSV를 커밋하지 마세요.
