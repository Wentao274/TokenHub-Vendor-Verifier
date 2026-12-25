#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""512k 峰值测试专用 HTML 汇总（根目录扩展，不修改原生仓库文件）。

原仓库 thvv/perf/scripts/gen_perf_dashboard.py 仅以只读方式复用 DB 扫描、
请求统计和失败分类函数。本文件实现峰值场景特有的逐档汇总与峰值判定，
报告不包含 SLA / 准入基准。
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import List, Tuple

ROOT = Path(__file__).resolve().parent
NATIVE_SCRIPTS = ROOT / "thvv" / "perf" / "scripts"
sys.path.insert(0, str(NATIVE_SCRIPTS))
import gen_perf_dashboard as native  # noqa: E402

find_dbs = native.find_dbs
load_rows = native.load_rows
compute_stats = native.compute_stats
failure_reasons = native.failure_reasons


def render_peak(dbs: List[Tuple[str, str, int, int, str]], title: str,
                model_hint: str = "", plateau_pct: float = 5.0) -> str:
    """逐档爬升汇总：同一并发取最新 db，首个过载档及其后续档不计入峰值。"""
    from html import escape

    measurements = []
    for db, bucket, parallel, number, vendor in dbs:
        rows = load_rows(db)
        if not rows:
            continue
        st = compute_stats(rows)
        run = next((p for p in Path(db).parts if p.startswith("perf-")), Path(db).parent.name)
        st.update({
            "bucket": bucket, "parallel": parallel, "number": number,
            "vendor": vendor, "run": run, "db": db,
            "_mtime": os.path.getmtime(db), "_failure_reasons": failure_reasons(rows),
        })
        st["rpm"] = (st["success"] / st["wall_clock"] * 60) if st["wall_clock"] > 0 else None
        measurements.append(st)
    if not measurements:
        raise SystemExit("峰值汇总没有可读取的请求样本")
    buckets = {s["bucket"] for s in measurements}
    if len(buckets) != 1:
        raise SystemExit(f"峰值汇总每次只支持一个档位，当前为: {sorted(buckets)}")

    latest = {}
    for st in sorted(measurements, key=lambda s: s["_mtime"]):
        latest[st["parallel"]] = st
    stats = sorted(latest.values(), key=lambda s: s["parallel"])
    for i, st in enumerate(stats):
        prev = stats[i - 1] if i else None
        st["_growth"] = (
            st["tpm"] / prev["tpm"] - 1
            if prev and prev.get("tpm") and st.get("tpm") is not None else None
        )

    first_overload = next((i for i, s in enumerate(stats)
                           if s["success_rate"] + 1e-9 < 1.0), None)
    eligible = stats[:first_overload] if first_overload is not None else stats
    candidates = [s for s in eligible if s.get("tpm") is not None]
    peak = max(candidates, key=lambda s: s["tpm"], default=None)
    plateau = next(((prev, cur) for prev, cur in zip(candidates, candidates[1:])
                    if cur.get("_growth") is not None
                    and cur["_growth"] < plateau_pct / 100), None)
    overload = stats[first_overload] if first_overload is not None else None
    rate_limit_ratio = 0.0
    if overload and overload["failed"]:
        rate_limit_ratio = overload["_failure_reasons"].get("限流", 0) / overload["failed"]
    quota_limited = rate_limit_ratio >= 0.8

    if peak is None:
        peak_label = "峰值 TPM"
        status = "未形成有效峰值：没有成功率 100% 且可计算 TPM 的档位。"
        status_class = "warn"
    elif quota_limited:
        peak_label = "当前有效 TPM 上限（疑似配额受限）"
        status = (f"更高并发档已失败，且 {rate_limit_ratio:.0%} 失败为限流；"
                  "这更可能是网关配额上限，不能认定为模型服务真实峰值。")
        status_class = "warn"
    elif overload is not None:
        peak_label = "峰值 TPM（实测）"
        status = (f"已测得有效峰值：并发 {overload['parallel']} 档成功率 "
                  f"{overload['success_rate']:.2%}，过载档及其后续档未计入峰值。")
        status_class = "ok"
    elif plateau is not None:
        peak_label = "峰值 TPM（实测）"
        status = (f"已测得峰值：并发 {plateau[0]['parallel']} → {plateau[1]['parallel']} "
                  f"的 TPM 增幅为 {plateau[1]['_growth']:.2%}，低于 {plateau_pct:g}%，出现吞吐平台。")
        status_class = "ok"
    else:
        peak_label = "当前最高有效 TPM（峰值下限）"
        status = ("尚未确认峰值：已测档均未出现过载，且相邻档 TPM 增幅仍不低于 "
                  f"{plateau_pct:g}%。当前值只能作为峰值下限，需继续爬升并发。")
        status_class = "warn"

    max_valid = max(candidates, key=lambda s: s["parallel"], default=None)
    if max_valid is None:
        max_parallel_text = "-"
    elif overload is not None:
        max_parallel_text = f"P={max_valid['parallel']}"
    else:
        max_parallel_text = f"P={max_valid['parallel']}（未测到上限）"

    def num(v, digits=0):
        return f"{v:,.{digits}f}" if v is not None else "-"

    def growth(v):
        return f"{v:+.2%}" if v is not None else "-"

    def reasons(st):
        return "、".join(f"{name} {count} 条"
                         for name, count in st["_failure_reasons"].most_common()) or "-"

    measured_peak = peak is not None and not quota_limited and (overload is not None or plateau is not None)
    point_label = "峰值" if measured_peak else "当前最高点"
    max_parallel_label = ("当前配额下最大有效并发" if quota_limited else
                          "最大有效并发" if overload is not None else "当前已验证最大并发")
    cards = [
        (peak_label, num(peak["tpm"]) if peak else "-"),
        (f"{point_label}所在并发", f"P={peak['parallel']}" if peak else "-"),
        (f"{point_label}档 Input TPM", num(peak["input_tpm"]) if peak else "-"),
        (f"{point_label}档 Output TPM", num(peak["output_tpm"]) if peak else "-"),
        (f"{point_label}档 RPM", num(peak["rpm"], 2) if peak else "-"),
        (max_parallel_label, max_parallel_text),
    ]
    P = [f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)}</title><style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;
background:#f8fafc;color:#0f172a;font-size:14px;line-height:1.6;padding:24px 32px 60px}}
h1{{font-size:24px;margin-bottom:6px}} h2{{font-size:18px;margin:28px 0 12px;padding-bottom:6px;border-bottom:2px solid #e2e8f0}}
.meta{{color:#64748b;font-size:13px;margin-bottom:14px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;margin:14px 0}}
.card{{background:#fff;border:1px solid #e2e8f0;border-radius:8px;padding:14px 16px}}
.lbl{{color:#64748b;font-size:12px}} .val{{font-size:21px;font-weight:650;margin-top:4px}}
.note{{background:#fff;border-left:4px solid #2563eb;border-radius:0 8px 8px 0;padding:12px 16px;margin:12px 0 20px}}
.note.ok{{border-left-color:#16a34a}} .note.warn{{border-left-color:#d97706}}
.table-wrap{{overflow-x:auto}} table{{width:100%;border-collapse:collapse;background:#fff;border:1px solid #e2e8f0;font-size:13px}}
th{{background:#f1f5f9;padding:10px;text-align:right;white-space:nowrap}} td{{padding:9px 10px;border-top:1px solid #f1f5f9;text-align:right;white-space:nowrap}}
th:first-child,td:first-child{{text-align:left}} tr.peak-row td{{background:#ecfdf5;font-weight:600}}
tr.overload-row td{{background:#fff1f2}} tr.ignored-row td{{color:#94a3b8;background:#f8fafc}}
.run{{font-size:11px;color:#64748b;font-weight:400}} ul{{margin-left:20px}} li{{margin:5px 0}}
.footer{{color:#94a3b8;font-size:12px;margin-top:36px;padding-top:16px;border-top:1px solid #e2e8f0;text-align:center}}
</style></head><body>
<h1>{escape(title)}</h1>
<p class="meta">模型 <strong>{escape(model_hint or stats[0]["vendor"])}</strong> ｜ 档位
<strong>{escape(str(stats[0]["bucket"]))}</strong> ｜ 原始 run {len(measurements)} 个 ｜ 判定并发档 {len(stats)} 个</p>
<h2>一、模型服务峰值结论</h2>
<div class="grid">"""]
    for label, value in cards:
        P.append(f'<div class="card"><div class="lbl">{escape(label)}</div>'
                 f'<div class="val">{escape(str(value))}</div></div>')
    P.append(f'</div><div class="note {status_class}"><strong>{escape(status)}</strong></div>')

    P.append("""<h2>二、逐档吞吐变化</h2><div class="table-wrap"><table><thead><tr>
<th>并发 / run</th><th>N</th><th>成功率</th><th>墙钟(s)</th><th>Input TPM</th>
<th>Output TPM</th><th>Total TPM</th><th>TPM 环比</th><th>RPM</th><th>判定</th>
</tr></thead><tbody>""")
    for i, st in enumerate(stats):
        if first_overload is not None and i > first_overload:
            row_class, verdict = "ignored-row", "位于首个过载档之后，不纳入"
        elif i == first_overload:
            row_class = "overload-row"
            verdict = f"过载，不计入峰值（{reasons(st)}）"
        elif st is peak:
            row_class = "peak-row"
            verdict = ("峰值所在档" if measured_peak else
                       "当前最高点（疑似配额受限）" if quota_limited else "当前最高点（峰值下限）")
        elif plateau and st is plateau[1]:
            row_class, verdict = "", "TPM 进入平台"
        else:
            row_class, verdict = "", "有效"
        P.append(
            f'<tr class="{row_class}"><td>P={st["parallel"]}<div class="run">{escape(st["run"])}</div></td>'
            f'<td>{st["number"]}</td><td>{st["success_rate"]:.2%}</td>'
            f'<td>{num(st["wall_clock"], 2)}</td><td>{num(st["input_tpm"])}</td>'
            f'<td>{num(st["output_tpm"])}</td><td><strong>{num(st["tpm"])}</strong></td>'
            f'<td>{growth(st["_growth"])}</td><td>{num(st["rpm"], 2)}</td>'
            f'<td>{escape(verdict)}</td></tr>'
        )
    P.append("""</tbody></table></div>
<h2>三、判定口径与后续动作</h2><div class="note"><ul>
<li>TPM = Input TPM + Output TPM，按 db 成功请求的最早开始到最晚完成墙钟计算；仅成功率 100% 的档位参与峰值判定。</li>
<li>出现相邻档 TPM 增幅低于设定阈值，或更高并发档失败，才标记“已测得峰值”；否则只报告当前峰值下限。</li>
<li>确认峰值后，建议对峰值档将 N 扩大为 2 倍复测，以更长墙钟窗口复核最终值；同并发重复测量时，本报告自动采用最新一次。</li>
<li>若过载失败以 429 为主，应先提高网关配额再复测；512k 结果代表本数据集共享前缀的热缓存场景。</li>
</ul></div>""")
    if len(measurements) > len(stats):
        P.append(f'<p class="meta">检测到同并发重复测量：{len(measurements) - len(stats)} 个旧 db 仅保留作原始记录，未参与峰值判定。</p>')
    P.append('<div class="footer">由 THVV · TokenHub Vendor Verifier 生成</div></body></html>')
    return "\n".join(P)


def main():
    ap = argparse.ArgumentParser(description="512k 峰值测试专用 HTML 汇总（无 SLA）")
    ap.add_argument("--run-dir", default="", help="单个 run 目录（用于重生成该档峰值报告）")
    ap.add_argument("--peak-run-dir", action="append", default=[],
                    help="汇总一个 run 目录；多个目录时重复传本参数")
    ap.add_argument("--plateau-pct", type=float, default=5.0,
                    help="峰值平台判定：相邻档 TPM 增幅低于该百分比（默认 5）")
    ap.add_argument("--no-sla", action="store_true",
                    help="兼容参数；峰值报告始终不包含 SLA")
    ap.add_argument("--out", default="", help="输出 HTML 路径")
    ap.add_argument("--title", default="512k 模型服务峰值测试汇总")
    ap.add_argument("--model", default="", help="模型名（展示用）")
    args = ap.parse_args()

    roots = list(args.peak_run_dir)
    if args.run_dir:
        roots.append(args.run_dir)
    if not roots:
        ap.error("至少指定一个 --run-dir 或 --peak-run-dir")

    dbs = []
    seen = set()
    for root in roots:
        if not os.path.isdir(root):
            raise SystemExit(f"目录不存在: {root}")
        for item in find_dbs(root):
            key = os.path.realpath(item[0])
            if key not in seen:
                seen.add(key)
                dbs.append(item)
    if not dbs:
        raise SystemExit("未在指定 run 目录下找到 benchmark_data.db")

    html = render_peak(dbs, args.title, args.model, args.plateau_pct)
    out = args.out or (os.path.join(args.run_dir, "性能测试报告.html")
                       if args.run_dir and len(roots) == 1 else "性能测试报告_512k峰值.html")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"✅ 峰值报告已生成: {os.path.abspath(out)}")
    print(f"   扫描到 {len(dbs)} 个并发组，大小 {os.path.getsize(out) / 1024:.1f} KB")


if __name__ == "__main__":
    main()
