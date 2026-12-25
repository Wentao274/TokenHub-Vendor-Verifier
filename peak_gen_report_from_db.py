#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""512k 峰值测试专用 XLSX 汇总（根目录扩展，不修改原生仓库文件）。

复用原生 gen_report_from_db.py 的 DB 聚合和失败明细函数，但峰值报告不包含
SLA 判定列、SLA sheet 或准入标红。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

ROOT = Path(__file__).resolve().parent
NATIVE_SCRIPTS = ROOT / "thvv" / "perf" / "scripts"
sys.path.insert(0, str(NATIVE_SCRIPTS))
import gen_report_from_db as native  # noqa: E402

HEADERS = [h for h in native.HEADERS
           if h not in (native.SLA_PASS_HEADER, native.SLA_DETAIL_HEADER)]


def main():
    ap = argparse.ArgumentParser(description="512k 峰值测试专用 XLSX 汇总（无 SLA）")
    ap.add_argument("--results-dir", default="thvv/perf/results", help="results 目录")
    ap.add_argument("--filter", nargs="+", default=[], help="只匹配指定 run-tag，可传多个")
    ap.add_argument("--out", required=True, help="输出 xlsx 路径")
    ap.add_argument("--client", default="", help="客户端位置")
    ap.add_argument("--network", default="", help="后端网络链接说明")
    ap.add_argument("--api-url", default="", help="被测接口地址（用于失败明细，自动脱敏）")
    ap.add_argument("--model", default="", help="模型名（仅保留命令兼容，不参与 SLA）")
    ap.add_argument("--tpm-window-sec", type=float, default=60.0, help="TPM/QPM 聚合窗口秒数")
    ap.add_argument("--no-tpm-html", action="store_true",
                    help="兼容参数；峰值 XLSX 不伴随生成趋势 HTML")
    ap.add_argument("--no-sla", action="store_true",
                    help="兼容参数；峰值 XLSX 始终不包含 SLA")
    args = ap.parse_args()

    root = Path(args.results_dir)
    runs = native.find_run_dirs(root)
    if args.filter:
        runs = [r for r in runs if any(f in r[0] for f in args.filter)]
    if not runs:
        raise SystemExit(f"{root} 下未找到匹配的 benchmark_data.db")

    rows = []
    for run_tag, db, vendor, bucket, parallel, model_name in runs:
        stats = native.calc_stats(db, bucket, parallel, args.tpm_window_sec)
        if not stats:
            print(f"[skip] {run_tag} 无成功样本", file=sys.stderr)
            continue
        stats["客户端"] = args.client
        stats["后端网路链接"] = args.network or vendor
        stats["数据集"] = f"{bucket} ({run_tag})"
        rows.append(stats)
        print(f"[{run_tag}] success={stats['成功数']}/{stats['总请求数']} | "
              f"TTFT={stats['Avg TTFT(s)']:.3f}s | TTLT={stats['Avg TTLT(s)']:.3f}s | "
              f"OutTPS={stats['Output TPS']:.2f}")
    if not rows:
        raise SystemExit("没有可用的 row")

    wb = Workbook()
    ws = wb.active
    ws.title = "性能指标"
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="4472C4")
    header_align = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for c, h in enumerate(HEADERS, start=1):
        cell = ws.cell(row=1, column=c, value=h)
        cell.font, cell.fill, cell.alignment = header_font, header_fill, header_align

    for ridx, row in enumerate(rows, start=2):
        for c, h in enumerate(HEADERS, start=1):
            value = row.get(h)
            cell = ws.cell(row=ridx, column=c, value=value)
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

    widths = {"数据集": 30, "并发数": 8, "总请求数": 10,
              "成功数": 8, "失败数": 8, "成功率": 9}
    for c, h in enumerate(HEADERS, start=1):
        ws.column_dimensions[ws.cell(row=1, column=c).column_letter].width = widths.get(h, 14)
    ws.freeze_panes = "B2"

    failures = native.collect_failures(runs, args.api_url)
    native.write_failure_sheet(wb, failures)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    print(f"\n[OK] Saved: {out}")
    print(f"     性能指标: {len(rows)} rows x {len(HEADERS)} cols（无 SLA）")
    print(f"     失败请求详情: {len(failures)} rows x {len(native.FAIL_HEADERS)} cols")


if __name__ == "__main__":
    main()
