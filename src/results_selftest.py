"""
results_selftest.py — `src/check_results.py` 의 역방향 시험.

실행:  python src/results_selftest.py      (프로젝트 루트에서. DB·네트워크 불필요)

검증 도구가 "전부 일치"를 출력한다는 사실만으로는 그 도구가 무엇을 실제로 막고 있는지
알 수 없습니다. 이 스크립트는 저장소 파일을 임시 폴더로 복사해 한 곳씩 일부러 어긋나게
바꾸고, `check_results.py` 를 그대로 돌려 어긋남이 보고되는지 확인합니다.

보고되지 않는 변경은 검증이 덮지 못하는 범위이므로 근거와 함께 표에 남깁니다.
원본 파일은 바꾸지 않습니다. 각 사례는 임시 폴더에서만 적용됩니다.
"""
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


# ── 바꾸는 방법 ──────────────────────────────────────────────────────

def patch(tmp, rel, old, new):
    path = Path(tmp) / rel
    src = path.read_text(encoding="utf-8")
    assert src.count(old) == 1, f"{rel}: 바꿀 대상이 1개가 아닙니다 ({src.count(old)}개)"
    path.write_text(src.replace(old, new), encoding="utf-8", newline="")


def patch_csv(tmp, rel, old, new):
    """CSV 는 BOM 을 그대로 두고 바꿉니다."""
    path = Path(tmp) / rel
    src = path.read_text(encoding="utf-8-sig")
    assert src.count(old) == 1, f"{rel}: 바꿀 대상이 1개가 아닙니다 ({src.count(old)}개)"
    path.write_text("﻿" + src.replace(old, new), encoding="utf-8", newline="")


def m_readme_incidence(tmp):
    """README 핵심 결과의 누적 발생률을 19.7% 에서 20.7% 로 바꿉니다."""
    patch(tmp, "README.md", "celecoxib 19.7% 대 diclofenac 14.9%",
          "celecoxib 20.7% 대 diclofenac 14.9%")


def m_readme_stratified_rr(tmp):
    """README 층화 표의 위험도비 0.68 을 0.78 로 바꿉니다."""
    patch(tmp, "README.md", "| 0.68 (0.53–0.87) |", "| 0.78 (0.53–0.87) |")


def m_readme_smd(tmp):
    """README 기저 특성표의 소화성 궤양 SMD 를 0.48 에서 0.58 로 바꿉니다."""
    patch(tmp, "README.md", "| 658 (36.6%) | 132 (15.9%) | **0.48** |",
          "| 658 (36.6%) | 132 (15.9%) | **0.58** |")


def m_readme_cohort_size(tmp):
    """README 의 최종 코호트 인원을 2,630명 에서 2,600명 으로 바꿉니다."""
    patch(tmp, "README.md", "신규 사용자 코호트 2,630명", "신규 사용자 코호트 2,600명")


def m_events_count(tmp):
    """발생률 표(c07)의 사건 수 355 를 350 으로 바꿉니다."""
    patch_csv(tmp, "results/tables/c07_incidence_summary.csv",
              "celecoxib,1800,355.0", "celecoxib,1800,350.0")


def m_person_years(tmp):
    """발생률 표(c07)의 추적 인년을 바꿉니다(1,000인년당 값과 어긋나게)."""
    patch_csv(tmp, "results/tables/c07_incidence_summary.csv", ",1475.7,", ",1375.7,")


def m_stratum_size(tmp):
    """층화 표의 '궤양 과거력 없음' celecoxib 환자 수를 1142 에서 1100 으로 바꿉니다."""
    patch_csv(tmp, "results/tables/stratified_incidence.csv",
              "궤양 과거력 없음,celecoxib,1142,112", "궤양 과거력 없음,celecoxib,1100,112")


def m_attrition_step(tmp):
    """탈락 흐름표의 1단계 탈락 인원을 64 에서 60 으로 바꿉니다."""
    patch_csv(tmp, "results/tables/c02_cohort_attrition.csv", ",2630.0,64.0,", ",2630.0,60.0,")


def m_crude_rr(tmp):
    """위험도비 요약 CSV 의 보정 전 위험도비를 1.32 에서 1.40 으로 바꿉니다."""
    patch_csv(tmp, "results/tables/risk_ratio_summary.csv",
              "crude_risk_ratio,1.32", "crude_risk_ratio,1.40")


def m_table1_count(tmp):
    """특성표의 궤양 과거력 환자 수를 658 에서 600 으로 바꿉니다."""
    patch_csv(tmp, "results/tables/table1_baseline.csv", "658 (36.6%)", "600 (36.6%)")


def m_basic_query_result(tmp):
    """문서가 수치를 인용하지 않는 기초 쿼리 결과(b03) 를 한 값 바꿉니다."""
    path = Path(tmp) / "results/tables/b03_top_conditions.csv"
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    cells = lines[1].split(",")
    for i, cell in enumerate(cells):
        if cell.strip().isdigit():
            cells[i] = str(int(cell) + 7)
            break
    lines[1] = ",".join(cells)
    path.write_text("﻿" + "\n".join(lines) + "\n", encoding="utf-8", newline="")


def m_time_to_event_median(tmp):
    """발생률 표의 사건까지 걸린 일수 중앙값을 바꿉니다."""
    patch_csv(tmp, "results/tables/c07_incidence_summary.csv", ",48.0,5,89", ",60.0,5,89")


# (ID, 바꾼 내용, 적용 함수, 기대)
def m_viz_stratified(tmp):
    """시각화 보고서의 층화 발생률을 9.8 -> 10.8 로 바꿉니다."""
    patch(tmp, "docs/시각화보고서.md", "낮음(9.8% 대 14.5%)", "낮음(10.8% 대 14.5%)")


def m_viz_mh(tmp):
    """시각화 보고서의 Mantel-Haenszel 값을 1.02 -> 1.22 로 바꿉니다."""
    patch(tmp, "docs/시각화보고서.md", "Mantel-Haenszel 1.02", "Mantel-Haenszel 1.22")


def m_viz_figure_dropped(tmp):
    """그림 한 장을 보고서에서 뺍니다. 장수 대조가 잡아야 합니다."""
    patch(tmp, "docs/시각화보고서.md", "![그림 1](../results/figures/fig1_attrition.png)", "")


def _shift(tmp, rel, pattern, delta):
    """문서에서 pattern 이 잡은 수에 delta 를 더합니다. 숫자를 적어 두지 않으므로
    시험 수가 늘어도 이 사례가 낡지 않습니다."""
    path = Path(tmp) / rel
    text = path.read_text(encoding="utf-8")
    # 잡은 자리에서 바꿉니다. text.replace(숫자) 로 하면 문서 앞쪽의 같은 숫자를
    # 바꿔 버려 정작 시험 수는 그대로 남습니다(실제로 그랬습니다).
    hits = list(re.finditer(pattern, text))
    assert len(hits) == 1, f"{rel}: {pattern} 이 {len(hits)}군데 걸립니다"
    s, e = hits[0].span(1)
    path.write_text(text[:s] + str(int(hits[0].group(1)) + delta) + text[e:],
                    encoding="utf-8", newline="")


def m_doc_case_total(tmp):
    """문서가 적은 역방향 시험 수를 늘립니다. 사례를 더하고 문서를 안 고치는 상황입니다."""
    _shift(tmp, "README.md", r"(\d+)가지로 일부러", 7)


def m_doc_case_caught(tmp):
    """문서가 적은 탐지 수를 줄입니다."""
    _shift(tmp, "README.md", r"(\d+)가지가 보고", -5)


def m_doc_case_sentence_gone(tmp):
    """시험 수를 적는 문장에서 숫자를 지웁니다. 대조가 아무것도 보지 못한 채
    통과하면 안 됩니다 - 검사가 0개 돌고 통과하는 구멍입니다."""
    for rel in ["README.md"]:
        path = Path(tmp) / rel
        text = path.read_text(encoding="utf-8")
        path.write_text(re.sub(r"\d+가지", "여러 가지", text),
                        encoding="utf-8", newline="")


CASES = [
    ("O01", "README 핵심 결과의 발생률", m_readme_incidence, "잡힘"),
    ("O02", "README 층화 표의 위험도비", m_readme_stratified_rr, "잡힘"),
    ("O03", "README 특성표의 SMD", m_readme_smd, "잡힘"),
    ("O04", "README 의 최종 코호트 인원", m_readme_cohort_size, "잡힘"),
    ("O05", "발생률 표의 사건 수", m_events_count, "잡힘"),
    ("O06", "발생률 표의 추적 인년", m_person_years, "잡힘"),
    ("O07", "층화 표의 층 환자 수", m_stratum_size, "잡힘"),
    ("O08", "흐름표의 탈락 인원", m_attrition_step, "잡힘"),
    ("O09", "위험도비 요약 CSV", m_crude_rr, "잡힘"),
    ("O10", "특성표의 과거력 환자 수", m_table1_count, "잡힘"),
    ("O11", "기초 쿼리 결과(b03) 한 값", m_basic_query_result, "덮이지 않음"),
    ("O12", "사건까지 걸린 일수 중앙값", m_time_to_event_median, "덮이지 않음"),
    ("O13", "시각화 보고서의 층화 발생률", m_viz_stratified, "잡힘"),
    ("O14", "시각화 보고서의 Mantel-Haenszel 값", m_viz_mh, "잡힘"),
    ("O15", "시각화 보고서에서 그림 한 장 삭제", m_viz_figure_dropped, "잡힘"),
    ("O16", "문서가 적은 역방향 시험 수", m_doc_case_total, "잡힘"),
    ("O17", "문서가 적은 탐지 수", m_doc_case_caught, "잡힘"),
    ("O18", "시험 수를 적는 문장이 사라짐", m_doc_case_sentence_gone, "잡힘"),
]

# 기대를 "덮이지 않음" 으로 둔 두 사례의 근거.
#
# O11 (기초·패턴 쿼리 결과) - 검증이 덮지 못하는 범위.
#   `check_results.py` 는 코호트 결과(c02·c07·stratified·table1·risk_ratio)만 대조합니다.
#   b01~b04·i01~i03·p01~p07 의 결과는 README 가 수치를 인용하지 않고, CSV 끼리 서로
#   맞춰 볼 근거도 없습니다. 다시 계산하려면 Eunomia DB 가 필요합니다(`src/run_sql.py`).
#   DB 를 받아 둔 환경에서는 `python src/run_sql.py` 의 assert 가 이쪽을 덮고,
#   2026-12-06 부터 `src/repro_check.py --db <DB>` 가 커밋된 CSV 전부(22개)를 다시 만든
#   결과와 바이트 단위로 대조해 어긋나면 미달로 판정합니다. 즉 이 도구가 못 덮을 뿐
#   저장소 전체로 보면 b03 변조는 DB 가 있는 환경에서 잡힙니다.
#
# O12 (사건까지 걸린 일수) - 문서가 인용하지 않는 값.
#   중앙값·최소·최대 일수는 README 에 숫자로 적혀 있지 않고, 사건 수·발생률과 산술적으로
#   엮이지도 않습니다. 대조할 상대가 없어 이 도구로는 잡히지 않습니다. 덮으려면 README 에
#   값을 싣거나 환자 단위 결과(c06)와 맞춰 봐야 합니다.


# ── 실행 ────────────────────────────────────────────────────────────

def repo_files():
    """추적 파일 + 아직 커밋하지 않은 파일(이 스크립트 자신 포함)."""
    # core.quotepath=off 가 없으면 git 이 한글 파일 이름을 따옴표로 감싸 돌려주고,
    # 그 이름은 실제 파일과 맞지 않아 복사에서 조용히 빠집니다.
    r = subprocess.run(["git", "-C", str(ROOT), "-c", "core.quotepath=off",
                        "ls-files", "--cached", "--others",
                        "--exclude-standard"], capture_output=True, text=True, encoding="utf-8")
    if r.returncode == 0 and r.stdout.strip():
        return [f for f in r.stdout.splitlines() if f.strip()]
    skip = {".git", "__pycache__", "data", ".venv"}
    out = []
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in skip]
        for f in files:
            out.append(os.path.relpath(os.path.join(base, f), ROOT).replace("\\", "/"))
    return out


def make_copy(files):
    tmp = tempfile.mkdtemp(prefix="omop_selftest_")
    for rel in files:
        src = ROOT / rel
        if not src.is_file():
            continue
        dst = Path(tmp) / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    return tmp


def run_check(tmp):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    r = subprocess.run([sys.executable, str(Path(tmp) / "src" / "check_results.py")],
                       cwd=tmp, env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=600)
    return r.returncode, r.stdout + r.stderr


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    files = repo_files()
    base = make_copy(files)
    try:
        rc, out = run_check(base)
        if rc != 0:
            print("바꾸지 않은 상태에서 이미 어긋남이 보고됩니다:")
            print(out[-1500:])
            return 1
    finally:
        shutil.rmtree(base, ignore_errors=True)

    rows = []
    for cid, desc, mutate, expect in CASES:
        tmp = make_copy(files)
        try:
            mutate(tmp)
            rc, out = run_check(tmp)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        first = next((ln.strip(" -") for ln in out.splitlines() if ln.startswith("  - ")), "")
        rows.append((cid, desc, expect, "잡힘" if rc else "덮이지 않음", first[:58] or "-"))

    width = max(len(d) for _, d, *_ in rows)
    print("검증 도구 역방향 시험: 일부러 어긋나게 바꿨을 때의 결과\n")
    print(f"{'ID':4s} {'바꾼 내용':{width}s} {'기대':10s} {'관측':10s} 첫 보고 내용")
    for cid, desc, expect, got, first in rows:
        print(f"{cid:4s} {desc:{width}s} {expect:10s} {got:10s} {first}")

    wrong = [r for r in rows if r[2] != r[3]]
    caught = sum(1 for r in rows if r[3] == "잡힘")
    print(f"\n{len(rows)}개 중 {caught}개를 검증이 잡아냈습니다. 기대와 다른 사례 {len(wrong)}개.")
    for cid, desc, expect, got, _ in wrong:
        print(f"  - {cid} {desc}: 기대 {expect}, 관측 {got}")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
