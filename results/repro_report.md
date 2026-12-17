# 재실행 일치 확인 결과

확인 날짜 2026-12-06. 생성 도구 `src/repro_check.py`.

같은 DB 로 두 번 실행해 결과 표를 비교한 기록. 두 번째 실행은 조건을 하나 바꿈 - `PYTHONHASHSEED` 를 다른 값으로 두고, 코드와 DB 를 복사한 임시 폴더 경로도 다르게 둡니다.

## 환경

| 항목 | 값 |
| --- | --- |
| python | 3.14.5 |
| duckdb | 2.0.0 |
| pandas | 3.0.3 |
| numpy | 2.5.0 |
| matplotlib | 3.11.1 |
| scipy | 1.18.0 |

## 비교 결과

- check_results.py 를 두 조건(PYTHONHASHSEED 0/12345, 서로 다른 작업 폴더)으로 돌려 종료 코드 0 와 출력 일치
- DB `eunomia_gibleed.duckdb` sha256 `67bbdd9b657bdd5688446796a0b161e73d58194384134930a9db598ffaa9afa2`
- run_sql.py + analyze_cohort.py 2회 실행 - 결과 CSV 22개가 바이트 단위로 일치
- 커밋된 results/tables 의 CSV 22개와 바이트 단위로 일치
- 커밋본에만 있는 CSV 1개는 이 비교 범위 밖: ['mimic_vs_eunomia_profile.csv']

## 덮지 못한 범위

- 데이터 준비(`R/01_setup_eunomia.R`)는 Eunomia 가 외부에서 내려받는 단계라 비교 대상이 아닙니다. 대신 DB 파일의 sha256 을 위에 적어 둡니다.
- ACHILLES(`R/02_achilles.R`)는 Java 17 과 R 환경이 필요해 넣지 않습니다.
- MIMIC-IV demo 비교(`compare_mimic_demo.py`)는 외부 다운로드가 필요해 제외.
- 그림(PNG)은 생성 시각이 바이트에 섞여 재실행마다 달라지므로 비교하지 않습니다.
