#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""词元工厂三场景统一报告（根目录扩展，不修改原生源码）。

只读复用原生 DB 聚合与失败明细函数，直接计算 TTFT(ms)、TPOT(ms)、
Input TPS、Output TPS、Total TPS 和 RPM；HTML 与 XLSX 使用同一份结果，不包含 SLA 判定。
"""
from __future__ import annotations

import argparse
import json
import sys
from html import escape
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

ROOT = Path(__file__).resolve().parent
NATIVE_SCRIPTS = ROOT / "thvv" / "perf" / "scripts"
sys.path.insert(0, str(NATIVE_SCRIPTS))
import gen_report_from_db as native  # noqa: E402

COLUMNS = [
    "场景", "run目录", "并发数", "成功数/请求数",
    "TTFT(ms)", "TPOT(ms)", "Input TPS", "Output TPS", "Total TPS", "RPM",
]
FULL_HEADERS = [h for h in native.HEADERS
                if h not in (native.SLA_PASS_HEADER, native.SLA_DETAIL_HEADER)]
FULL_HTML_COLUMNS = [
    "并发", "总请求", "成功", "失败", "成功率",
    "Avg TTFT(s)", "Min TTFT(s)", "Max TTFT(s)",
    "P50 TTFT(s)", "P90 TTFT(s)", "P95 TTFT(s)", "P99 TTFT(s)",
    "Avg TTLT(s)", "P50 TTLT(s)", "P90 TTLT(s)", "P95 TTLT(s)", "P99 TTLT(s)",
    "Avg Rate(t/s)", "P5 Rate(t/s)", "P50 Rate(t/s)", "P90 Rate(t/s)", "P95 Rate(t/s)", "P99 Rate(t/s)",
    "Avg ITL(s)", "P50 ITL(s)", "P90 ITL(s)", "P95 ITL(s)", "P99 ITL(s)",
    "Avg Prompt Tokens", "Avg Completion Tokens", "Total Tokens",
    "Avg Cached Tokens", "Avg Cache Hit Ratio", "Avg Total Time(ms)",
    "Output TPM", "Output TPS", "Input TPM", "TPM",
]


def collect_results(results_dir: str, filters: list[str], tpm_window_sec: float):
    root = Path(results_dir)
    runs = native.find_run_dirs(root)
    if filters:
        runs = [r for r in runs if any(f in r[0] for f in filters)]
    if not runs:
        raise SystemExit(f"{root} 下未找到匹配的 benchmark_data.db")

    rows = []
    for run_tag, db, vendor, bucket, parallel, model_name in runs:
        stats = native.calc_stats(db, bucket, parallel, tpm_window_sec)
        if not stats:
            print(f"[skip] {run_tag} 无成功样本", file=sys.stderr)
            continue
        stats["客户端"] = ""
        stats["后端网路链接"] = vendor
        stats["数据集"] = f"{bucket} ({run_tag})"
        avg_completion = stats.get("Avg Completion Tokens") or 0
        rpm = (stats["Output TPM"] / avg_completion) if avg_completion > 0 else None
        if rpm is None:
            # 输出 token 全为 0 的边界场景，使用 evalscope 原生请求速率兜底。
            try:
                summary = json.loads((db.parent / "benchmark_summary.json").read_text(encoding="utf-8"))
                rpm = float(summary.get("Req Throughput (req/s)") or 0) * 60
            except Exception:
                rpm = None
        rows.append({
            "场景": bucket.upper(),
            "run目录": run_tag,
            "并发数": parallel,
            "总请求数": stats["总请求数"],
            "成功数": stats["成功数"],
            "失败数": stats["失败数"],
            "成功率": stats["成功率"],
            "TTFT(ms)": (stats["Avg TTFT(s)"] * 1000) if stats.get("Avg TTFT(s)") is not None else None,
            "TPOT(ms)": (stats["Avg TPOT(s)"] * 1000) if stats.get("Avg TPOT(s)") is not None else None,
            "Input TPS": (stats["Input TPM"] / 60) if stats.get("Input TPM") is not None else None,
            "Output TPS": stats.get("Output TPS"),
            "Total TPS": (stats["TPM"] / 60) if stats.get("TPM") is not None else None,
            "RPM": rpm,
            "_model": model_name,
            "_stats": stats,
        })
    if not rows:
        raise SystemExit("没有可用于计算指标的成功样本")
    return runs, rows


def full_cell(stats, header):
    """原始逐档表的字段与格式化，保留完整指标但不带 SLA 判定。"""
    aliases = {
        "并发": "并发数", "总请求": "总请求数", "成功": "成功数", "失败": "失败数",
    }
    value = stats.get(aliases.get(header, header))
    if value is None:
        return "-"
    if header in ("并发", "总请求", "成功", "失败"):
        return str(int(value))
    if header == "成功率":
        return f"{value:.2%}"
    if header == "Avg Cache Hit Ratio":
        return f"{value:.1%}"
    if header == "Total Tokens":
        return f"{value:,}"
    if header.startswith(("Avg TTFT", "Min TTFT", "Max TTFT", "P50 TTFT", "P90 TTFT", "P95 TTFT", "P99 TTFT",
                         "Avg TTLT", "P50 TTLT", "P90 TTLT", "P95 TTLT", "P99 TTLT",
                         "Avg Rate", "P5 Rate", "P50 Rate", "P90 Rate", "P95 Rate", "P99 Rate",
                         "Avg ITL", "P50 ITL", "P90 ITL", "P95 ITL", "P99 ITL")):
        return f"{value:.3f}"
    if header in ("Avg Prompt Tokens", "Avg Completion Tokens", "Avg Cached Tokens"):
        return f"{value:.1f}"
    try:
        return f"{value:.2f}"
    except (TypeError, ValueError):
        return str(value)


def render_html(rows, title: str, model: str, include_notes: bool = True) -> str:
    total = sum(r["总请求数"] for r in rows)
    success = sum(r["成功数"] for r in rows)
    failed = sum(r["失败数"] for r in rows)
    rate = success / total if total else 0

    def num(v):
        return f"{v:,.2f}" if v is not None else "-"

    body = [f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)}</title><style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;
background:#f8fafc;color:#0f172a;font-size:14px;line-height:1.6;padding:24px 32px 56px}}
h1{{font-size:24px;margin-bottom:6px}} h2{{font-size:18px;margin:26px 0 12px;padding-bottom:6px;border-bottom:2px solid #e2e8f0}}
.meta{{color:#64748b;font-size:13px;margin-bottom:14px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:14px 0}}
.card{{background:#fff;border:1px solid #e2e8f0;border-radius:8px;padding:14px 16px}}
.lbl{{color:#64748b;font-size:12px}} .val{{font-size:21px;font-weight:650;margin-top:4px}}
.table-wrap{{overflow-x:auto}} table{{width:100%;border-collapse:collapse;background:#fff;border:1px solid #e2e8f0;font-size:13px}}
th{{background:#f1f5f9;padding:10px;text-align:right;white-space:nowrap}} td{{padding:9px 10px;border-top:1px solid #f1f5f9;text-align:right;white-space:nowrap}}
th:first-child,td:first-child{{text-align:left}} .run{{font-size:11px;color:#64748b}}
.ratio-ok{{color:#16a34a;font-weight:650}} .ratio-bad{{color:#dc2626;font-weight:650}}
.note{{background:#fff;border-left:4px solid #2563eb;border-radius:0 8px 8px 0;padding:12px 16px;margin:12px 0 20px}}
.note ul{{margin:5px 0 0 18px}} .footer{{color:#94a3b8;font-size:12px;margin-top:34px;padding-top:16px;border-top:1px solid #e2e8f0;text-align:center}}
</style></head><body>
<h1>{escape(title)}</h1>
<p class="meta">模型 <strong>{escape(model)}</strong> ｜ 场景 {len(rows)} 个</p>
<div class="grid">
<div class="card"><div class="lbl">总请求数</div><div class="val">{total}</div></div>
<div class="card"><div class="lbl">成功</div><div class="val">{success}</div></div>
<div class="card"><div class="lbl">失败</div><div class="val">{failed}</div></div>
<div class="card"><div class="lbl">总成功率</div><div class="val">{rate:.1%}</div></div>
</div>
<h2>词元工厂评定指标</h2>
<div class="table-wrap"><table><thead><tr>"""]
    for col in COLUMNS:
        body.append(f"<th>{escape(col)}</th>")
    body.append("</tr></thead><tbody>")
    for row in rows:
        ratio_ok = row["总请求数"] > 0 and row["成功数"] == row["总请求数"]
        ratio_class = "ratio-ok" if ratio_ok else "ratio-bad"
        ratio_text = f'{row["成功数"]}/{row["总请求数"]}'
        body.append(
            f'<tr><td>{escape(row["场景"])}</td><td class="run">{escape(row["run目录"])}</td>'
            f'<td>{row["并发数"]}</td><td><span class="{ratio_class}">{ratio_text}</span></td>'
            f'<td>{num(row["TTFT(ms)"])}</td><td>{num(row["TPOT(ms)"])}</td>'
            f'<td>{num(row["Input TPS"])}</td><td>{num(row["Output TPS"])}</td>'
            f'<td>{num(row["Total TPS"])}</td><td>{num(row["RPM"])}</td></tr>'
        )
    body.append("""</tbody></table></div>
<h2>原始汇总结果</h2>""")
    for row in rows:
        stats = row["_stats"]
        body.append(f'<h3>档位 {escape(row["场景"].lower())}</h3>')
        body.append('<div class="table-wrap"><table><thead><tr>')
        for header in FULL_HTML_COLUMNS:
            body.append(f"<th>{escape(header)}</th>")
        body.append("</tr></thead><tbody><tr>")
        for header in FULL_HTML_COLUMNS:
            body.append(f"<td>{full_cell(stats, header)}</td>")
        body.append("</tr></tbody></table></div>")
    if include_notes:
        body.append("""<div class="note"><strong>计算口径</strong><ul>
<li>TTFT / TPOT：取成功请求的平均值，并由秒换算为毫秒。</li>
<li>Input TPS = Input TPM ÷ 60；Output TPS = 成功请求输出 token 总和 ÷ 墙钟秒数；Total TPS = TPM ÷ 60 = Input TPS + Output TPS。</li>
<li>RPM = Output TPM ÷ Avg Completion Tokens = 成功请求数 ÷ 墙钟分钟数。</li>
<li>墙钟窗口 = 成功请求中最晚 completed_time − 最早 start_time；各场景独立计算，不对不同档位指标做加权平均。</li>
</ul></div>""")
    body.append('<div class="footer">由 THVV · TokenHub Vendor Verifier 生成</div></body></html>')
    return "\n".join(body)


def write_xlsx(rows, failures, out_path: Path):
    wb = Workbook()
    ws = wb.active
    ws.title = "词元工厂指标"
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="4472C4")
    header_align = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for c, h in enumerate(COLUMNS, start=1):
        cell = ws.cell(row=1, column=c, value=h)
        cell.font, cell.fill, cell.alignment = header_font, header_fill, header_align

    for ridx, row in enumerate(rows, start=2):
        ratio_ok = row["总请求数"] > 0 and row["成功数"] == row["总请求数"]
        for c, h in enumerate(COLUMNS, start=1):
            if h == "成功数/请求数":
                value = f'{row["成功数"]}/{row["总请求数"]}'
            else:
                value = row[h]
            cell = ws.cell(row=ridx, column=c, value=value)
            if h == "成功数/请求数":
                cell.font = Font(color="16A34A" if ratio_ok else "DC2626", bold=True)
                cell.alignment = Alignment(horizontal="center")
            elif h in ("TTFT(ms)", "TPOT(ms)", "Input TPS", "Output TPS", "Total TPS", "RPM"):
                cell.number_format = "0.00"
            elif h == "并发数":
                cell.number_format = "0"
    widths = {"场景": 10, "run目录": 30, "并发数": 9, "成功数/请求数": 16,
              "TTFT(ms)": 14, "TPOT(ms)": 14, "Input TPS": 15, "Output TPS": 15,
              "Total TPS": 15, "RPM": 13}
    for c, h in enumerate(COLUMNS, start=1):
        ws.column_dimensions[ws.cell(row=1, column=c).column_letter].width = widths.get(h, 14)
    ws.freeze_panes = "C2"

    # 原始完整性能表：保留全部非 SLA 指标列。
    full_ws = wb.create_sheet("性能指标")
    for c, h in enumerate(FULL_HEADERS, start=1):
        cell = full_ws.cell(row=1, column=c, value=h)
        cell.font, cell.fill, cell.alignment = header_font, header_fill, header_align
    for ridx, row in enumerate(rows, start=2):
        stats = row["_stats"]
        for c, h in enumerate(FULL_HEADERS, start=1):
            value = stats.get(h)
            cell = full_ws.cell(row=ridx, column=c, value=value)
            if h.startswith(("Avg ", "Min ", "Max ", "P5 ", "P50 ", "P90 ", "P95 ", "P99 ")):
                if "(s)" in h or "(t/s)" in h:
                    cell.number_format = "0.000"
                elif "(ms)" in h:
                    cell.number_format = "0.00"
                elif "Tokens" in h:
                    cell.number_format = "0.0"
            elif h in ("成功率", "Avg Cache Hit Ratio") and isinstance(value, (int, float)):
                cell.number_format = "0.00%" if 0 <= value <= 1 else "0.00"
            elif h == "Total Tokens":
                cell.number_format = "0"
            elif h in ("Output TPM", "Output TPS", "Input TPM", "TPM"):
                cell.number_format = "0.00"
            elif h in ("总请求数", "成功数", "失败数", "并发数"):
                cell.number_format = "0"
    full_widths = {"数据集": 30, "并发数": 8, "总请求数": 10, "成功数": 8, "失败数": 8, "成功率": 9}
    for c, h in enumerate(FULL_HEADERS, start=1):
        full_ws.column_dimensions[full_ws.cell(row=1, column=c).column_letter].width = full_widths.get(h, 14)
    full_ws.freeze_panes = "B2"

    native.write_failure_sheet(wb, failures)
    wb.save(out_path)


def main():
    ap = argparse.ArgumentParser(description="词元工厂三场景统一报告（直接计算指标，无 SLA）")
    ap.add_argument("--results-dir", default="thvv/perf/results", help="results 目录")
    ap.add_argument("--filter", nargs="+", default=[], help="只匹配指定 run-tag，可传多个")
    ap.add_argument("--out-dir", required=True, help="汇总输出目录")
    ap.add_argument("--title", default="词元工厂三场景性能压测汇总")
    ap.add_argument("--model", default="", help="模型名（展示用）")
    ap.add_argument("--api-url", default="", help="被测接口地址（用于失败明细，自动脱敏）")
    ap.add_argument("--tpm-window-sec", type=float, default=60.0, help="原生聚合窗口秒数")
    args = ap.parse_args()

    runs, rows = collect_results(args.results_dir, args.filter, args.tpm_window_sec)
    failures = native.collect_failures(runs, args.api_url)
    model = args.model or next((r["_model"] for r in rows if r["_model"]), "-")
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    html = render_html(rows, args.title, model)
    (out_dir / "性能测试报告.html").write_text(html, encoding="utf-8")
    write_xlsx(rows, failures, out_dir / "性能测试报告.xlsx")

    for row in rows:
        print(f"[{row['场景']}] TTFT={row['TTFT(ms)']:.2f}ms | TPOT={row['TPOT(ms)']:.2f}ms | "
              f"Output TPS={row['Output TPS']:.2f} | RPM={row['RPM']:.2f}")
    print(f"[OK] HTML: {out_dir / '性能测试报告.html'}")
    print(f"[OK] XLSX: {out_dir / '性能测试报告.xlsx'}（{len(rows)} 行指标，无 SLA）")


if __name__ == "__main__":
    main()
