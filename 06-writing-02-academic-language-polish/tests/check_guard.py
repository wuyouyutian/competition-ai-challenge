# -*- coding: utf-8 -*-
"""语义守卫的红线测试：该拦住的必须拦住，不该拦的不能拦。

这组用例证明的不是"guard 能跑"，而是**它真的能抓住那几类会改坏结论的编辑**：
数值、单位、引文、图表指向、限定词、否定范围、程度强度。

    python tests/check_guard.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import guard_edits as G  # noqa: E402


def check(old: str, new: str) -> dict:
    return G.check_edit({"id": "t", "old": old, "new": new})


def fails(report: dict) -> list[str]:
    return [f.get("class") for f in (report.get("findings") or []) if f.get("severity") == "FAIL"]


def main() -> int:
    checks: list[tuple[str, bool, str]] = []

    def expect(name: str, old: str, new: str, want: str | None, forbid: tuple[str, ...] = ()):
        """want=None 表示应当完全通过；否则要求该类别出现在 FAIL 里。"""
        cls = fails(check(old, new))
        if want is None:
            ok = not cls and not forbid
        else:
            ok = want in cls
        checks.append((name, ok, f"FAIL 类别={cls}"))

    # ---- 必须拦住的 ----
    expect("改数值：53% -> 35%",
           "Nb micro-alloying reduced the corrosion current density by 53%.",
           "Nb micro-alloying reduced the corrosion current density by 35%.", "num")
    expect("改单位：0.28 V -> 0.28 mV",
           "The pitting potential rose to 0.28 V.", "The pitting potential rose to 0.28 mV.", "num")
    expect("删数值：去掉 1050 °C",
           "Samples were solution treated at 1050 °C for 1 h.",
           "Samples were solution treated for 1 h.", "num")
    expect("删引文标记：[12] 消失",
           "This mechanism was reported previously [12].",
           "This mechanism was reported previously.", "cite")
    expect("改图表指向：Fig. 3 -> Fig. 5",
           "As shown in Fig. 3, the lamellae refined.", "As shown in Fig. 5, the lamellae refined.", "xref")
    expect("强度词降档：significantly -> slightly",
           "Nb addition significantly reduced the current density.",
           "Nb addition slightly reduced the current density.", "degree")
    expect("强度词升档：slightly -> markedly",
           "The hardness slightly increased.", "The hardness markedly increased.", "degree")
    expect("删限定词：may 消失",
           "This may explain the improved resistance.", "This explains the improved resistance.", "hedge")
    expect("反转否定：not observed -> observed",
           "No pitting was not observed on the surface.", "Pitting was observed on the surface.", "neg")

    # ---- 不该拦的 ----
    expect("正常润色：名词化拆解",
           "This paper carried out a study of the corrosion behaviour.",
           "This paper studied the corrosion behaviour.", None)
    expect("同档强度替换：非常有效地 -> 显著",
           "Nb 微合金化是非常有效地降低了腐蚀电流密度。",
           "Nb 微合金化显著降低了腐蚀电流强度。".replace("强度", "密度"), None)
    expect("删空引导语：可以看出，",
           "可以看出，Nb 微合金化降低了腐蚀电流密度。",
           "Nb 微合金化降低了腐蚀电流密度。", None)
    expect("同义动词：was carried out -> was performed",
           "The test was carried out at room temperature.", "The test was performed at room temperature.", None)

    # ---- allow_change 白名单：显式声明后降级为 WARN，不再 FAIL ----
    allowed = G.check_edit({"id": "t2", "old": "yielded 53% improvement",
                            "new": "yielded 35% improvement",
                            "allow_change": ["num"], "allow_reason": "原文笔误，已与作者核对"})
    allowed_fail = [f for f in allowed.get("findings") or [] if f.get("severity") == "FAIL"]
    checks.append(("显式 allow_change 后数值改动不再 FAIL",
                   not allowed_fail and bool(allowed.get("findings")), str(allowed.get("findings"))))

    # ---- 整体流程：把上面的负例打包成 edits.json 跑一遍 ----
    import json, subprocess, tempfile
    tmp = Path(tempfile.mkdtemp(prefix="w02-guard-"))
    try:
        draft = tmp / "draft.txt"
        draft.write_text("Nb addition significantly reduced the current density by 53% [12] "
                         "as shown in Fig. 3.\n", encoding="utf-8")
        bad = tmp / "edits.json"
        bad.write_text(json.dumps([
            {"id": "b1", "type": "润色", "old": "by 53%", "new": "by 35%", "reason": "x"},
            {"id": "b2", "type": "润色", "old": "significantly", "new": "slightly", "reason": "x"},
        ], ensure_ascii=False), encoding="utf-8")
        out = tmp / "guard.json"
        proc = subprocess.run([sys.executable, str(ROOT / "scripts" / "guard_edits.py"),
                               "--original", str(draft), "--edits", str(bad), "-o", str(out), "--strict"],
                              capture_output=True, text=True, encoding="utf-8")
        rep = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
        summary = rep.get("summary") or {}
        classes = set(summary.get("by_class") or {})
        checks.append(("整体流程：数值与强度同时被改，报 FAIL 且 --strict 返回非零",
                       proc.returncode != 0 and int(summary.get("FAIL", 0) or 0) >= 2
                       and {"num", "degree"} <= classes,
                       f"rc={proc.returncode} summary={summary}"))
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)

    ok = sum(1 for _, p, _ in checks if p)
    for name, passed, detail in checks:
        print(("[PASS] " if passed else "[FAIL] ") + name + ("" if passed else f"  <- {detail}"))
    print(f"\n{ok}/{len(checks)} 项通过")
    return 0 if ok == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
