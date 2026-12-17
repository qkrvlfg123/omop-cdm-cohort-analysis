"""재실행 일치 확인 - 같은 DB 로 두 번 돌려 같은 결과 표가 나오는지 봅니다.

실행
    python src/repro_check.py                              # 데이터 없이 되는 범위만
    python src/repro_check.py --db data/eunomia_gibleed.duckdb
    python src/repro_check.py --db data/eunomia_gibleed.duckdb --write-report

왜 두 번 돌리는지
    seed 를 박는 것이 목적이 아니라 "같은 입력에 같은 결과"가 목적입니다. SQL 은 ORDER BY 가
    없으면 행 순서를 보장하지 않고, 동점 처리나 사전 순회 순서가 결과에 섞이면 재실행에서
    표가 흔들립니다. 그래서 두 번째 실행은 조건을 하나 바꿉니다 - PYTHONHASHSEED 를 다른 값으로
    두고, 코드와 DB 를 복사한 임시 폴더 경로도 다르게 합니다.

비교 범위
    --db 를 준 경우
      run_sql.py        SQL 21개를 실행해 results/tables/*.csv 를 다시 만듭니다
      analyze_cohort.py Table 1, SMD, 발생률, 층화 분석 CSV 를 다시 만듭니다
      두 실행의 CSV 를 바이트로 비교하고, 저장소에 커밋된 CSV 와도 대조합니다.
    --db 가 없는 경우
      check_results.py 를 두 조건으로 돌려 판정과 출력이 같은지 봅니다.

덮지 못하는 범위
    데이터 준비(R/01_setup_eunomia.R)는 Eunomia 가 외부에서 내려받는 단계라 비교 대상이
    아닙니다. 대신 DB 파일의 sha256 을 적어 둡니다. ACHILLES(R/02_achilles.R)는 Java 와 R 환경이
    필요해 넣지 않습니다. 그림(PNG)은 생성 시각이 바이트에 섞여 재실행마다 달라지므로
    비교하지 않습니다. MIMIC 비교(compare_mimic_demo.py)는 외부 다운로드가 필요해 제외합니다.
"""
import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "results" / "tables"


def run(args, cwd, hashseed):
    env = dict(os.environ)
    env["PYTHONHASHSEED"] = str(hashseed)
    env["PYTHONIOENCODING"] = "utf-8"
    env["MPLBACKEND"] = "Agg"
    p = subprocess.run([sys.executable, *[str(a) for a in args]], cwd=str(cwd), env=env,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout, p.stderr


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def csv_map(folder):
    """폴더의 CSV 를 {파일명: sha256} 으로. 바이트로 비교합니다."""
    return {p.name: sha(p) for p in sorted(Path(folder).glob("*.csv"))}


def stage(dst, db):
    """분석 코드와 DB 를 임시 폴더에 복사합니다."""
    for rel in ("src", "sql"):
        shutil.copytree(ROOT / rel, dst / rel,
                        ignore=shutil.ignore_patterns("__pycache__", "repro_check.py"))
    (dst / "data").mkdir(parents=True, exist_ok=True)
    shutil.copy2(db, dst / "data" / Path(db).name)
    (dst / "results" / "tables").mkdir(parents=True, exist_ok=True)
    (dst / "results" / "figures").mkdir(parents=True, exist_ok=True)
    return dst


def without_data(bad, report):
    outs = []
    for hashseed in ("0", "12345"):
        d = Path(tempfile.mkdtemp(prefix="repro_nodata_"))
        try:
            rc, so, se = run([ROOT / "src" / "check_results.py"], d, hashseed)
            outs.append((rc, so.strip()))
        finally:
            shutil.rmtree(d, ignore_errors=True)
    if outs[0] != outs[1]:
        bad.append("check_results.py 의 판정이나 출력이 조건에 따라 달라짐")
    elif outs[0][0] != 0:
        # 두 실행이 서로 같아도 검사 자체가 실패(0 아님)했다면 통과로 적으면 안 됩니다.
        bad.append(f"check_results.py 가 두 조건에서 똑같이 실패함(종료 코드 {outs[0][0]}) "
                   "- 문서 수치와 커밋된 결과가 어긋난 상태입니다")
    else:
        report.append("check_results.py 를 두 조건(PYTHONHASHSEED 0/12345, 서로 다른 작업 폴더)"
                      "으로 돌려 종료 코드 0 와 출력 일치")


def with_data(db, bad, report):
    db = Path(db).resolve()
    if not db.is_file():
        bad.append(f"DB 파일을 찾지 못함: {db}")
        return
    report.append(f"DB `{db.name}` sha256 `{sha(db)}`")

    tmp = Path(tempfile.mkdtemp(prefix="repro_"))
    runs = {}
    try:
        for name, hashseed in (("A", "0"), ("B", "12345")):
            d = stage(tmp / f"run{name}_{hashseed}", db)
            for script in ("run_sql.py", "analyze_cohort.py"):
                rc, so, se = run([d / "src" / script], d, hashseed)
                if rc != 0:
                    bad.append(f"run{name} {script} 실패(코드 {rc})\n{se[-1200:]}")
                    return
            runs[name] = csv_map(d / "results" / "tables")
            print(f"  run{name} 완료 (PYTHONHASHSEED={hashseed}, CSV {len(runs[name])}개)")

        a, b = runs["A"], runs["B"]
        off = [k for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)]
        if off:
            bad.append(f"두 실행의 결과 CSV 가 다름: {len(off)}개 {off[:8]}")
        else:
            report.append(f"run_sql.py + analyze_cohort.py 2회 실행 - 결과 CSV {len(a)}개가 "
                          "바이트 단위로 일치")

        want = csv_map(TABLES)
        only_committed = sorted(set(want) - set(a))
        diff = [k for k in sorted(set(want) & set(a)) if want[k] != a[k]]
        if diff:
            bad.append(f"커밋된 results/tables 와 {len(diff)}/{len(want)}개 CSV 가 다름: "
                       f"{diff[:8]} - 커밋된 결과가 지금 코드의 산출물과 어긋납니다")
        else:
            report.append(f"커밋된 results/tables 의 CSV {len(set(want) & set(a))}개와 "
                          "바이트 단위로 일치")
        if only_committed:
            report.append(f"커밋본에만 있는 CSV {len(only_committed)}개는 이 비교 범위 밖: "
                          f"{only_committed}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=None, help="CDM DuckDB 파일(저장소에 없음)")
    ap.add_argument("--write-report", action="store_true")
    ap.add_argument("--selftest", action="store_true",
                    help="이 검사 자체의 역방향 시험 - 일부러 고장 내고 미달이 뜨는지 봅니다")
    args = ap.parse_args()
    if args.selftest:
        return selftest()

    bad, report = [], []
    print("=== 재실행 일치 확인 ===")
    v = {"python": sys.version.split()[0]}
    for mod in ("duckdb", "pandas", "numpy", "matplotlib", "scipy"):
        try:
            v[mod] = __import__(mod).__version__
        except Exception:
            v[mod] = "(없음)"
    print("환경: " + " · ".join(f"{k} {x}" for k, x in v.items()))

    print("\n[데이터 없이 되는 범위]")
    without_data(bad, report)

    if args.db:
        print("\n[DB 로 SQL·분석 전체를 두 번]")
        with_data(args.db, bad, report)
    else:
        report.append("DB 를 주지 않아 SQL·분석 재실행은 건너뜀")

    print("\n=== 결과 ===")
    for line in report:
        print("  " + line)
    if bad:
        print("\n=== 어긋난 항목 ===")
        for line in bad:
            print("  " + line)
        print(f"\n재실행 일치 실패 - {len(bad)}건")
    else:
        print("\n재실행 일치 확인됨")

    if args.write_report:
        from datetime import date
        out = ROOT / "results" / "repro_report.md"
        lines = [
            "# 재실행 일치 확인 결과", "",
            f"확인 날짜 {date.today().isoformat()}. 생성 도구 `src/repro_check.py`.", "",
            "같은 DB 로 두 번 실행해 결과 표를 비교한 기록. 두 번째 실행은 조건을 하나 바꿈 - "
            "`PYTHONHASHSEED` 를 다른 값으로 두고, 코드와 DB 를 복사한 임시 폴더 경로도 다르게 둠.",
            "", "## 환경", "", "| 항목 | 값 |", "| --- | --- |",
            *[f"| {k} | {x} |" for k, x in v.items()], "",
            "## 비교 결과", "", *[f"- {line}" for line in report], "",
        ]
        if bad:
            lines += ["## 어긋난 항목", "", *[f"- {line}" for line in bad], ""]
        lines += [
            "## 덮지 못한 범위", "",
            "- 데이터 준비(`R/01_setup_eunomia.R`)는 Eunomia 가 외부에서 내려받는 단계라 비교 "
            "대상이 아님. 대신 DB 파일의 sha256 을 위에 적어 둡니다.",
            "- ACHILLES(`R/02_achilles.R`)는 Java 17 과 R 환경이 필요해 넣지 않습니다.",
            "- MIMIC-IV demo 비교(`compare_mimic_demo.py`)는 외부 다운로드가 필요해 제외.",
            "- 그림(PNG)은 생성 시각이 바이트에 섞여 재실행마다 달라지므로 비교하지 않습니다.",
            "", ]
        out.write_text("\n".join(lines), encoding="utf-8")
        print(f"\n기록: {out}")

    return 1 if bad else 0



# ---------------------------------------------------------------- 이 검사의 역방향 시험

SELFTEST_CHECKER = "src/check_results.py"   # without_data 가 두 조건으로 돌리는 대조 도구
SELFTEST_SELF = "src/repro_check.py"     # 이 파일의 저장소 안 경로


def _selftest_copy(dst):
    """git 이 추적하는 파일만 복사합니다. 데이터·가상환경·.git 은 빠집니다."""
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"],
                         capture_output=True, text=True, encoding="utf-8")
    if out.returncode != 0:
        raise RuntimeError("git ls-files 실패 - 저장소 안에서 실행해야 합니다")
    for rel in [r for r in out.stdout.split(chr(0)) if r]:
        src, tgt = ROOT / rel, dst / rel
        if not src.is_file():
            continue
        tgt.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, tgt)


def selftest():
    """일부러 고장 내고 이 검사가 미달을 내는지 봅니다.

    왜 필요한지
        재실행 일치 확인이 "통과" 라고 적는 것만 봐서는 그 판정이 실제로 작동하는지
        알 수 없습니다. 2026-12-06 에 대조 도구가 두 번 똑같이 실패해도 "종료 코드 1 과
        출력 일치" 가 통과 항목으로 적히고 전체 판정이 통과(0)로 끝나는 구멍이 있었습니다.
        실패를 두 번 똑같이 재현했다는 이유로 통과가 되는 셈이었습니다.

    대조(변조하지 않은 상태가 통과하는지)
        이 스크립트를 변조 없이 돌리는 것이 곧 대조이고, CI 가 그 실행을 이미 합니다.
        그래서 여기서는 변조한 쪽만 돌립니다. 둘을 같이 봐야 "변조를 잡는다" 가 성립합니다.
    """
    cases = [
        ("S01 대조 도구가 0 이 아닌 코드로 끝남",
         ["raise SystemExit(3)"],
         "두 조건에서 똑같이 실패함"),
        ("S02 대조 도구의 출력이 조건에 따라 달라짐",
         ["import os as _o",
          "print('HASHSEED', _o.environ.get('PYTHONHASHSEED'))",
          "raise SystemExit(0)"],
         "조건에 따라 달라짐"),
    ]
    results = []
    for name, inject, expect in cases:
        d = Path(tempfile.mkdtemp(prefix="repro_selftest_"))
        try:
            _selftest_copy(d)
            target = d / SELFTEST_CHECKER
            if not target.is_file():
                results.append((name, False, f"대조 도구를 찾지 못함: {SELFTEST_CHECKER}"))
                continue
            # 대조 도구를 짧은 대체본으로 통째로 바꿉니다. 앞에 끼우는 방식은 쓰지 않습니다 -
            # 대상 파일에 from __future__ 가 있으면 "맨 앞에 와야 한다" 는 SyntaxError 가
            # 나고, 그러면 의도한 분기가 아니라 '종료 코드 0 아님' 분기로 떨어진다
            # (marswalk/pipeline_selftest.py 20행에서 실제로 그렇게 됐습니다). 여기서 보는 것은
            # 대조 도구의 내용이 아니라 종료 코드와 출력이므로 대체본으로 충분합니다.
            target.write_text(chr(10).join(inject) + chr(10), encoding="utf-8")
            env = dict(os.environ)
            env["PYTHONHASHSEED"] = "0"
            p = subprocess.run([sys.executable, str(d / SELFTEST_SELF)], cwd=str(d), env=env,
                               capture_output=True, text=True, encoding="utf-8",
                               errors="replace")
            said = expect in (p.stdout + p.stderr)
            ok = p.returncode != 0 and said
            why = f"종료 코드 {p.returncode}"
            if not said:
                why += f', 기대 문구 "{expect}" 가 출력에 없음'
            results.append((name, ok, why))
        finally:
            shutil.rmtree(d, ignore_errors=True)

    print("=== 재실행 일치 검사의 역방향 시험 ===")
    print("변조한 사본에서 미달(종료 코드 0 아님)이 떠야 통과입니다.")
    print("")
    for name, ok, why in results:
        mark = "잡아냄" if ok else "놓침"
        print(f"  [{mark}] {name} - {why}")
    n = sum(1 for _, ok, _ in results if ok)
    print("")
    print(f"{n} / {len(results)} 통과")
    return 0 if n == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
