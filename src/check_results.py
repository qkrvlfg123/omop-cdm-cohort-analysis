"""
check_results.py — README 에 적힌 숫자가 저장된 결과 CSV 와 맞는지, 결과 CSV 끼리
앞뒤가 맞는지 대조합니다.

실행:  python src/check_results.py      (프로젝트 루트에서. DB·네트워크 불필요)

`src/run_sql.py` 의 assert 는 DB 를 읽으며 돌 때만 작동합니다(Eunomia 내려받기 필요).
이 스크립트는 저장소에 들어 있는 CSV 만으로 돌아가므로, 데이터를 받지 않은 사람도
문서 숫자가 결과와 어긋났는지 바로 확인할 수 있습니다.

검사 묶음
1. 문서 대조    README 본문·표의 숫자를 results/tables 의 CSV 와 비교
2. 내부 재계산  누적 발생률 = 사건/환자, 위험도비, 95% 신뢰구간, SMD(이진 변수)
3. 표 간 정합   층화 표의 합 = 전체, 탈락 흐름표의 감소분, 특성표 N = 발생률표 N

종료 코드 0 이면 전부 일치, 1 이면 어긋난 항목을 출력합니다.
"""
from pathlib import Path
import csv
import math
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "results" / "tables"
README = ROOT / "README.md"

bad = []
checks = 0


def ok(cond, msg):
    """조건을 검사하고 실패하면 기록합니다."""
    global checks
    checks += 1
    if not cond:
        bad.append(msg)


def near(a, b, tol):
    return abs(num(a) - num(b)) <= tol


def read_table(name):
    with open(TABLES / name, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def num(text):
    """'1,800' '19.7%' '36.6%)' 같은 표기에서 숫자만 꺼냅니다.

    README 는 음수에 유니코드 마이너스(U+2212 '−')를 쓰고 CSV 는 ASCII '-' 를 씁니다.
    먼저 ASCII 로 맞춥니다. 이 변환이 없으면 '−0.04' 가 +0.04 로 읽혀 부호가 사라집니다.
    """
    t = str(text).replace("−", "-").replace("–", "-").replace(",", "")
    return float(re.sub(r"[^0-9.\-]", "", t))


def smd_binary(p1, p2):
    """이진 변수의 표준화 평균차."""
    return (p1 - p2) / math.sqrt((p1 * (1 - p1) + p2 * (1 - p2)) / 2)


def rr_ci(e1, n1, e2, n2):
    """위험도비와 로그 정규근사 95% 신뢰구간."""
    r1, r2 = e1 / n1, e2 / n2
    rr = r1 / r2
    se = math.sqrt((1 - r1) / e1 + (1 - r2) / e2)
    return rr, rr * math.exp(-1.96 * se), rr * math.exp(1.96 * se)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    readme = README.read_text(encoding="utf-8")

    inc = {r["cohort_name"]: r for r in read_table("c07_incidence_summary.csv")}
    att = read_table("c02_cohort_attrition.csv")
    strat = read_table("stratified_incidence.csv")
    t1 = read_table("table1_baseline.csv")
    rr_sum = {r["measure"]: r["value"] for r in read_table("risk_ratio_summary.csv")}

    # ── 2. 내부 재계산 ────────────────────────────────────────────────
    for name, row in inc.items():
        n, e = int(row["n_persons"]), int(float(row["n_events"]))
        ok(near(row["cumulative_incidence_pct"], e / n * 100, 0.02),
           f"{name}: 누적 발생률 {row['cumulative_incidence_pct']} != 사건/환자 {e}/{n}")
        ok(near(row["rate_per_1000_py"], e / float(row["person_years"]) * 1000, 0.2),
           f"{name}: 1,000인년당 {row['rate_per_1000_py']} != 사건/인년 재계산")

    c, d = inc["celecoxib"], inc["diclofenac"]
    rr, lo, hi = rr_ci(int(float(c["n_events"])), int(c["n_persons"]),
                       int(float(d["n_events"])), int(d["n_persons"]))
    ok(near(rr_sum["crude_risk_ratio"], rr, 0.01),
       f"보정 전 위험도비: 저장값 {rr_sum['crude_risk_ratio']} != 재계산 {rr:.3f}")

    # 층화 표: 층별 위험도·위험도비·신뢰구간 재계산
    by_stratum = {}
    for r in strat:
        by_stratum.setdefault(r["stratum"], {})[r["cohort_name"]] = r
    for stratum, pair in by_stratum.items():
        cc, dd = pair["celecoxib"], pair["diclofenac"]
        for row in (cc, dd):
            n, e = int(row["n_persons"]), int(row["n_events"])
            ok(near(row["risk_pct"], e / n * 100, 0.06),
               f"{stratum}/{row['cohort_name']}: 위험 {row['risk_pct']} != {e}/{n}")
        rr2, lo2, hi2 = rr_ci(int(cc["n_events"]), int(cc["n_persons"]),
                              int(dd["n_events"]), int(dd["n_persons"]))
        ok(near(cc["risk_ratio_cele_vs_diclo"], rr2, 0.01),
           f"{stratum}: 위험도비 {cc['risk_ratio_cele_vs_diclo']} != 재계산 {rr2:.3f}")
        ok(near(cc["rr_ci95_low"], lo2, 0.02) and near(cc["rr_ci95_high"], hi2, 0.02),
           f"{stratum}: 신뢰구간 {cc['rr_ci95_low']}~{cc['rr_ci95_high']} "
           f"!= 재계산 {lo2:.2f}~{hi2:.2f}")

    # 특성표의 이진 변수 SMD 재계산
    n_c, n_d = int(c["n_persons"]), int(d["n_persons"])
    smd_rows = 0
    for row in t1:
        if not row["SMD"] or "n (%)" not in row["특성"]:
            continue
        k_c, k_d = num(row["celecoxib"].split("(")[0]), num(row["diclofenac"].split("(")[0])
        want = smd_binary(k_c / n_c, k_d / n_d)
        ok(near(row["SMD"], want, 0.01),
           f"{row['특성']}: SMD {row['SMD']} != 재계산 {want:.3f}")
        smd_rows += 1
    ok(smd_rows >= 8, f"특성표에서 SMD 재계산 대상 행이 너무 적습니다 ({smd_rows}행)")

    # ── 3. 표 간 정합 ────────────────────────────────────────────────
    start = num(att[0]["n_remaining"])
    for i, row in enumerate(att):
        ok(near(row["pct_of_start"], num(row["n_remaining"]) / start * 100, 0.06),
           f"흐름표 {i}단계: 비율 {row['pct_of_start']} 가 시작 모집단과 맞지 않습니다")
        if i:
            drop = num(att[i - 1]["n_remaining"]) - num(row["n_remaining"])
            ok(near(row["n_excluded_at_step"], drop, 0.001),
               f"흐름표 {i}단계: 탈락 {row['n_excluded_at_step']} != 감소분 {drop}")
    ok(near(att[-1]["n_remaining"], n_c + n_d, 0.001),
       f"흐름표 마지막 {att[-1]['n_remaining']} != 코호트 합 {n_c + n_d}")

    for name, total in (("celecoxib", n_c), ("diclofenac", n_d)):
        parts = [int(r["n_persons"]) for r in strat
                 if r["cohort_name"] == name and r["stratum"] != "전체 (보정 전)"]
        ok(sum(parts) == total, f"{name}: 층별 환자 수 합 {sum(parts)} != 전체 {total}")
        ev = [int(r["n_events"]) for r in strat
              if r["cohort_name"] == name and r["stratum"] != "전체 (보정 전)"]
        ok(sum(ev) == int(float(inc[name]["n_events"])),
           f"{name}: 층별 사건 수 합 {sum(ev)} != 전체 {inc[name]['n_events']}")

    n_row = next(r for r in t1 if r["특성"].startswith("환자 수"))
    ok(num(n_row["celecoxib"]) == n_c and num(n_row["diclofenac"]) == n_d,
       "특성표의 환자 수가 발생률표와 다릅니다")
    ulcer = next(r for r in t1 if "소화성 궤양" in r["특성"])
    have = {r["cohort_name"]: r for r in strat if r["stratum"] == "궤양 과거력 있음"}
    ok(num(ulcer["celecoxib"].split("(")[0]) == int(have["celecoxib"]["n_persons"]),
       "특성표의 궤양 과거력 환자 수가 층화 표와 다릅니다 (celecoxib)")
    ok(num(ulcer["diclofenac"].split("(")[0]) == int(have["diclofenac"]["n_persons"]),
       "특성표의 궤양 과거력 환자 수가 층화 표와 다릅니다 (diclofenac)")

    # ── 1. 문서 대조 ────────────────────────────────────────────────
    # 숫자가 "어딘가에 있는지" 가 아니라 "그 문장이 걸리는 모든 자리에서 같은지" 를 봅니다.
    # 같은 수치가 README 여러 곳에 적혀 있어 한 곳만 틀려도 통과하는 일을 막기 위함이다
    # (역방향 시험 O04 에서 드러난 빈틈).
    def every(pattern, wants, tol, label):
        hits = re.findall(pattern, readme)
        ok(bool(hits), f"README 에서 {label} 문장을 찾지 못했습니다")
        for hit in hits:
            got = hit if isinstance(hit, tuple) else (hit,)
            for g, w in zip(got, wants):
                ok(near(g, w, tol), f"README {label}: {g} != 결과 {w}")

    cohort_n = n_c + n_d
    excluded = num(att[1]["n_excluded_at_step"])
    pct_c = float(c["cumulative_incidence_pct"])
    pct_d = float(d["cumulative_incidence_pct"])
    whole = by_stratum["전체 (보정 전)"]["celecoxib"]

    every(r"환자 ([\d,]+)명에서 SQL", [start], 0.001, "시작 모집단(핵심 결과)")
    every(r"합성 환자 ([\d,]+)명", [start], 0.001, "시작 모집단(데이터 표)")
    every(r"첫 처방 환자 ([\d,]+)명", [start], 0.001, "시작 모집단(코호트 구축)")
    every(r"\| ([\d,]+)명 중 \d+명 \|", [start], 0.001, "시작 모집단(품질 점검 표)")
    every(r"코호트 ([\d,]+)명을 정의", [cohort_n], 0.001, "최종 코호트(핵심 결과)")
    every(r"\*\*([\d,]+)명\*\*\(celecoxib ([\d,]+) / diclofenac ([\d,]+)\)",
          [cohort_n, n_c, n_d], 0.001, "최종 코호트 구성")
    every(r"celecoxib ([\d,]+)명, diclofenac ([\d,]+)명", [n_c, n_d], 0.001, "코호트 인원(본문)")
    every(r"탈락한 (\d+)명", [excluded], 0.001, "1단계 탈락 인원")
    every(r"celecoxib ([\d.]+)% 대 diclofenac ([\d.]+)%", [pct_c, pct_d], 0.05,
          "발생률(핵심 결과)")
    every(r"celecoxib ([\d.]+)%, diclofenac ([\d.]+)%로", [pct_c, pct_d], 0.05,
          "발생률(본문)")
    every(r"RR ([\d.]+), 95% CI ([\d.]+)\\~([\d.]+)",
          [rr_sum["crude_risk_ratio"], whole["rr_ci95_low"], whole["rr_ci95_high"]], 0.005,
          "위험도비·신뢰구간(핵심 결과)")
    every(r"위험도비 RR ([\d.]+), 95% 신뢰구간 ([\d.]+)[–-]([\d.]+)",
          [rr_sum["crude_risk_ratio"], whole["rr_ci95_low"], whole["rr_ci95_high"]], 0.005,
          "위험도비·신뢰구간(본문)")

    # README 의 발생률 표와 층화 표를 줄 단위로 대조
    inc_row = re.compile(r"^\| (celecoxib|diclofenac) \| ([\d,]+) \| (\d+) \| ([\d.]+)% \| "
                         r"([\d,.]+) \| ([\d.]+) \|", re.M)
    rows = inc_row.findall(readme)
    ok(len(rows) == 2, f"README 발생률 표에서 2줄을 찾지 못했습니다 ({len(rows)}줄)")
    for name, n, e, pct, py, rate in rows:
        src = inc[name]
        ok(num(n) == int(src["n_persons"]) and num(e) == int(float(src["n_events"])),
           f"README 발생률 표 {name}: 환자·사건 수가 CSV 와 다릅니다")
        ok(near(pct, float(src["cumulative_incidence_pct"]), 0.05)
           and near(py, src["person_years"], 0.05) and near(rate, src["rate_per_1000_py"], 0.05),
           f"README 발생률 표 {name}: 발생률·인년·1,000인년당 값이 CSV 와 다릅니다")

    strat_row = re.compile(r"^\| (전체 \(보정 전\)|궤양 과거력 없음|궤양 과거력 있음) \| "
                           r"([\d.]+)% \((\d+)/([\d,]+)\) \| ([\d.]+)% \((\d+)/([\d,]+)\) \| "
                           r"([\d.]+) \(([\d.]+)[–-]([\d.]+)\)", re.M)
    srows = strat_row.findall(readme)
    ok(len(srows) == 3, f"README 층화 표에서 3줄을 찾지 못했습니다 ({len(srows)}줄)")
    for (stratum, cp, ce, cn, dp, de, dn, r, lo3, hi3) in srows:
        pair = by_stratum[stratum]
        ok(near(cp, pair["celecoxib"]["risk_pct"], 0.05) and num(ce) == int(pair["celecoxib"]["n_events"])
           and num(cn) == int(pair["celecoxib"]["n_persons"]),
           f"README 층화 표 {stratum}: celecoxib 값이 CSV 와 다릅니다")
        ok(near(dp, pair["diclofenac"]["risk_pct"], 0.05) and num(de) == int(pair["diclofenac"]["n_events"])
           and num(dn) == int(pair["diclofenac"]["n_persons"]),
           f"README 층화 표 {stratum}: diclofenac 값이 CSV 와 다릅니다")
        ok(near(r, pair["celecoxib"]["risk_ratio_cele_vs_diclo"], 0.005)
           and near(lo3, pair["celecoxib"]["rr_ci95_low"], 0.005)
           and near(hi3, pair["celecoxib"]["rr_ci95_high"], 0.005),
           f"README 층화 표 {stratum}: 위험도비·신뢰구간이 CSV 와 다릅니다")

    # README 기저 특성표와 특성표 CSV 대조(SMD 가 있는 줄만)
    t1_row = re.compile(r"^\| 과거력: ([^|]+?) \| ([\d,]+) \(([\d.]+)%\) \| "
                        r"([\d,]+) \(([\d.]+)%\) \| \*{0,2}(−?-?[\d.]+)\*{0,2} \|", re.M)
    trows = t1_row.findall(readme)
    ok(len(trows) >= 5, f"README 기저 특성표에서 과거력 줄을 5줄 이상 찾지 못했습니다 ({len(trows)}줄)")
    for (label, kc, pc, kd, pd_, smd) in trows:
        src = next((r for r in t1 if r["특성"].startswith(f"과거력: {label.strip()}")), None)
        ok(src is not None, f"README 특성표의 '과거력: {label}' 가 CSV 에 없습니다")
        if src is None:
            continue
        ok(num(kc) == num(src["celecoxib"].split("(")[0])
           and num(kd) == num(src["diclofenac"].split("(")[0]),
           f"README 특성표 {label}: 환자 수가 CSV 와 다릅니다")
        ok(near(pc, num(src["celecoxib"].split("(")[1]), 0.06)
           and near(pd_, num(src["diclofenac"].split("(")[1]), 0.06),
           f"README 특성표 {label}: 비율이 CSV 와 다릅니다")
        ok(near(num(smd), num(src["SMD"]), 0.006),
           f"README 특성표 {label}: SMD {smd} 가 CSV 값 {src['SMD']} 과 다릅니다")

    # 과거력 이외의 줄(여성·365일 내 병용약)과 평균±SD 줄, 그리고 4.4 결과 발생 표.
    # 위의 대조는 "과거력:" 으로 시작하는 줄만 봤습니다. 그래서 '365일 내 아세트아미노펜
    # 125' 같은 값을 README 에서 바꿔도 아무 검사가 잡지 못했습니다. 2026-12-06 에 넣었습니다.
    def t1_find(label):
        """CSV 의 특성 이름이 README 쪽보다 길다(', n (%)' · ' (세)'). 그 차이를 지웁니다."""
        def norm(x):
            return (x.replace(", n (%)", "").replace(" (세)", "")
                     .replace("(N)", "").strip())
        want = norm(label)
        for r in t1:
            if norm(r["특성"]) == want:
                return r
        return None

    np_row = re.compile(r"^\| (여성|365일 내 [^|]+?) \| ([\d,]+) \(([\d.]+)%\) \| "
                        r"([\d,]+) \(([\d.]+)%\) \| \*{0,2}(−?-?[\d.]+)\*{0,2} \|", re.M)
    nrows = np_row.findall(readme)
    ok(len(nrows) >= 4, f"README 특성표에서 여성·병용약 줄을 4줄 이상 찾지 못했습니다 ({len(nrows)}줄)")
    for (label, kc, pc, kd, pd_, smd) in nrows:
        src = t1_find(label)
        ok(src is not None, f"README 특성표의 '{label}' 가 CSV 에 없습니다")
        if src is None:
            continue
        ok(num(kc) == num(src["celecoxib"].split("(")[0])
           and num(kd) == num(src["diclofenac"].split("(")[0]),
           f"README 특성표 {label}: 환자 수가 CSV 와 다릅니다")
        ok(near(pc, num(src["celecoxib"].split("(")[1]), 0.06)
           and near(pd_, num(src["diclofenac"].split("(")[1]), 0.06),
           f"README 특성표 {label}: 비율이 CSV 와 다릅니다")
        ok(near(num(smd), num(src["SMD"]), 0.006),
           f"README 특성표 {label}: SMD {smd} 가 CSV 값 {src['SMD']} 과 다릅니다")

    sd_row = re.compile(r"^\| ([^|]*평균 ± SD) \| ([\d.]+) ± ([\d.]+) \| "
                        r"([\d.]+) ± ([\d.]+) \| \*{0,2}(−?-?[\d.]+)\*{0,2} \|", re.M)
    srows = sd_row.findall(readme)
    ok(len(srows) >= 2, f"README 특성표에서 평균±SD 줄을 2줄 이상 찾지 못했습니다 ({len(srows)}줄)")
    for (label, mc, sc, md, sdd, smd) in srows:
        src = t1_find(label)
        ok(src is not None, f"README 특성표의 '{label}' 가 CSV 에 없습니다")
        if src is None:
            continue
        for col, m, sdv in (("celecoxib", mc, sc), ("diclofenac", md, sdd)):
            cm, cs = [x.strip() for x in src[col].split("±")]
            ok(near(m, cm, 0.06) and near(sdv, cs, 0.06),
               f"README 특성표 {label} {col}: {m} ± {sdv} != CSV {cm} ± {cs}")
        ok(near(num(smd), num(src["SMD"]), 0.006),
           f"README 특성표 {label}: SMD {smd} 가 CSV 값 {src['SMD']} 과 다릅니다")

    # 4.4 결과 발생 표
    inc_row = re.compile(r"^\| (celecoxib|diclofenac) \| ([\d,]+) \| ([\d,]+) \| "
                         r"([\d.]+)% \| ([\d,.]+) \| ([\d,.]+) \|", re.M)
    irows = inc_row.findall(readme)
    ok(len(irows) == 2, f"README 결과 발생 표를 2줄로 찾지 못했습니다 ({len(irows)}줄)")
    for (coh, npers, nev, cum, py, rate) in irows:
        r = inc[coh]
        ok(num(npers) == int(r["n_persons"]),
           f"README 결과 발생 {coh}: 환자 수 {npers} != CSV {r['n_persons']}")
        ok(num(nev) == int(float(r["n_events"])),
           f"README 결과 발생 {coh}: 사건 수 {nev} != CSV {r['n_events']}")
        ok(near(cum, r["cumulative_incidence_pct"], 0.06),
           f"README 결과 발생 {coh}: 누적 발생률 {cum} != CSV {r['cumulative_incidence_pct']}")
        ok(near(num(py), num(r["person_years"]), 0.06),
           f"README 결과 발생 {coh}: 인년 {py} != CSV {r['person_years']}")
        ok(near(num(rate), num(r["rate_per_1000_py"]), 0.06),
           f"README 결과 발생 {coh}: 1,000인년당 {rate} != CSV {r['rate_per_1000_py']}")

    # ── 4. 시각화 보고서 (docs/시각화보고서.md) ────────────────────
    # 그림 설명은 수치를 사람이 옮겨 적는 자리라 가장 쉽게 어긋납니다. README 와 같은 값을
    # 쓰기로 했으므로 결과 CSV 로 바로 대조합니다.
    viz = (ROOT / "docs" / "시각화보고서.md").read_text(encoding="utf-8")

    def every_viz(pattern, wants, tol, label):
        hits = re.findall(pattern, viz)
        ok(bool(hits), f"시각화보고서에서 {label} 문장을 찾지 못했습니다")
        for hit in hits:
            got = hit if isinstance(hit, tuple) else (hit,)
            for g, w in zip(got, wants):
                ok(near(g, w, tol), f"시각화보고서 {label}: {g} != 결과 {w}")

    no_ulcer = by_stratum["궤양 과거력 없음"]
    every_viz(r"celecoxib (\d+,\d+)명 대 diclofenac (\d+)명",
              [n_c, n_d], 0.001, "집단 크기")
    every_viz(r"전체에서는 celecoxib 가 높고\((\d+\.\d)% 대 (\d+\.\d)%\)",
              [pct_c, pct_d], 0.06, "보정 전 발생률")
    every_viz(r"과거력 없는 층에서는 낮음\((\d+\.\d)% 대 (\d+\.\d)%\)",
              [no_ulcer["celecoxib"]["risk_pct"], no_ulcer["diclofenac"]["risk_pct"]], 0.06,
              "층화 발생률(과거력 없음)")
    every_viz(r"보정 전 위험도비 (\d+\.\d+) 가 층을 고정하면 Mantel-Haenszel (\d+\.\d+)",
              [rr_sum["crude_risk_ratio"], rr_sum["mantel_haenszel_risk_ratio_by_prior_peptic_ulcer"]], 0.01,
              "보정 전·후 위험도비")
    every_viz(r"방향이 반대\((\d+\.\d+) 과 (\d+\.\d+)\)",
              [by_stratum["궤양 과거력 없음"]["celecoxib"]["risk_ratio_cele_vs_diclo"],
               by_stratum["궤양 과거력 있음"]["celecoxib"]["risk_ratio_cele_vs_diclo"]], 0.01,
              "층별 위험도비")
    every_viz(r"탈락 (\d+)명", [excluded], 0.001, "탈락 환자 수")

    # 그림을 빠뜨리지 않았는지 - 저장소의 PNG 수와 문서가 넣은 수를 셉니다
    n_png = len(list((ROOT / "results" / "figures").glob("*.png")))
    ok(viz.count("![") == n_png,
       f"보고서가 넣은 그림 {viz.count(chr(33) + chr(91))}장이 저장소의 {n_png}장과 다릅니다")

    # ── 시험 수가 문서와 맞는지 ──────────────────────────────────────
    # 사례를 더하면서 문서의 숫자를 같이 고치지 않으면 문서가 조용히 낡습니다.
    # 줄 모양으로 세면 들여쓰기가 다른 파일에서 빗나가므로 구문으로 셉니다.
    #
    # 숫자가 문서 어딘가에 있기만 하면 통과하게 두지 않습니다 - 다른 문장의 "3가지"
    # 같은 수에 우연히 걸려 넘어갑니다. 시험 수를 적는 문장만 골라 그 자리의 수를 봅니다.
    import ast as _ast
    _src = (ROOT / "src/results_selftest.py").read_text(encoding="utf-8")
    _cases = None
    for _node in _ast.parse(_src).body:
        if (isinstance(_node, _ast.Assign)
                and any(getattr(t, "id", "") == "CASES" for t in _node.targets)
                and isinstance(_node.value, (_ast.List, _ast.Tuple))):
            _cases = _node.value.elts
    ok(_cases is not None, "src/results_selftest.py 에서 CASES 를 찾지 못했습니다")
    _n_all = len(_cases or [])
    # 네 번째 칸이 기대값("잡힘" / "덮이지 않음")입니다
    _n_caught = sum(1 for _c in (_cases or [])
                    if len(getattr(_c, "elts", [])) >= 4
                    and getattr(_c.elts[3], "value", None) == "잡힘")
    _TOTAL_PAT = [r"역방향 시험 \((\d+)가지\)", r"(\d+)가지로 일부러",
                  r"`\s*\((\d+)가지\)"]
    _CAUGHT_PAT = [r"(\d+)가지가 보고", r"(\d+)가지 탐지"]
    _seen = 0
    for _rel in ["README.md"]:
        _doc = (ROOT / _rel).read_text(encoding="utf-8")
        for _pats, _want, _what in ((_TOTAL_PAT, _n_all, "시험 수"),
                                    (_CAUGHT_PAT, _n_caught, "탐지 수")):
            for _p in _pats:
                for _hit in re.findall(_p, _doc):
                    _seen += 1
                    ok(int(_hit) == _want,
                       f"{_rel} 의 {_what} {_hit} != 실제 {_want}")
    # 한 자리도 못 찾았다면 문장이 바뀐 것입니다. 그때는 이 검사가 아무것도 보지 않은
    # 셈이므로, 통과시키지 않고 멈춥니다.
    ok(_seen >= 2, f"문서에서 역방향 시험 수를 적은 문장을 {_seen}군데밖에 찾지 못했습니다")

    if bad:
        print(f"어긋난 항목 {len(bad)}건 (검사 {checks}개)")
        for b in bad:
            print("  -", b)
        return 1
    print(f"검사 {checks}개 전부 일치 "
          f"(문서 대조, 발생률·위험도비·신뢰구간·SMD 재계산, 표 간 정합)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
