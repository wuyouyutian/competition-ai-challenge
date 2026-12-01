#!/usr/bin/env python3
"""Align the numbers written in a methods section against the run's own materials.

The methods section is graded on whether every value can be traced back to the
configuration file, the run log or the code — and on whether anything was
smoothed over for readability. Checking the prose against itself cannot catch
that; this module reads the *other* materials a case ships with and compares
them value by value.

Supported material kinds (detected by extension):

    config  .json .yaml .yml .toml .ini .cfg     key/value, flattened to a.b.c
    log     .log .out .txt with "key=value"      epoch/loss/seed/lr style lines
    code    .py .ipynb .sh .m                    assignments + argparse defaults
    data    .csv .tsv                            header + first rows (shape/columns)

Output per parameter: consistent / conflict / text_missing, plus a reproduction
checklist (code version, environment, command, seed, data version). Nothing is
inferred beyond what the files say: a value that is absent is reported absent.

Usage (as a library):
    from material_align import collect_materials, align, repro_checklist
"""

from __future__ import annotations

import json
import os
import re

KIND_BY_EXT = {
    ".json": "config", ".yaml": "config", ".yml": "config",
    ".toml": "config", ".ini": "config", ".cfg": "config",
    ".log": "log", ".out": "log",
    ".py": "code", ".ipynb": "code", ".sh": "code", ".m": "code",
    ".csv": "data", ".tsv": "data",
}

# 素材 key -> 正文类目（正文的类目词由 methods_extract.PARAM_PATTERNS 产出）
CATEGORY_OF_KEY = [
    (re.compile(r"temp", re.I), "温度"),
    (re.compile(r"time|dur|hold|minute|hour|sec", re.I), "时间"),
    (re.compile(r"press|vacuum|pascal|torr|bar|\batm\b", re.I), "压力"),
    (re.compile(r"rate|speed|velocit|feed", re.I), "速率"),
    (re.compile(r"mass|weight|charge|load|gram", re.I), "质量"),
    (re.compile(r"purity|grade|pct_pure", re.I), "纯度"),
    (re.compile(r"power|watt|kw", re.I), "功率"),
    (re.compile(r"freq|hz", re.I), "频率"),
    (re.compile(r"volt|current|amp", re.I), "电压/电流"),
    (re.compile(r"epoch|step|iter|round", re.I), "轮次/步数"),
    (re.compile(r"length|distance|size|diameter|width|thick|gap", re.I), "尺寸"),
]

# 正文侧的类目名与材料侧不一定同名（正文里压力叫「压力/真空」），
# 不归一会出现「同一类参数被当成两类」——真冲突被误判成漏写。
TEXT_CATEGORY = {
    "压力/真空": "压力",
    "真空度": "压力",
    "真空": "压力",
    "电流": "电压/电流",
    "电压": "电压/电流",
    "尺寸/长度": "尺寸",
    "长度": "尺寸",
    "设备": "设备/表征",
    "表征": "设备/表征",
}


def norm_category(cat: str | None) -> str | None:
    """把正文类目名归一到材料侧口径。"""
    if not cat:
        return None
    return TEXT_CATEGORY.get(cat, cat)

# 复现清单关注的键
REPRO_KEYS = {
    "seed": re.compile(r"^(random_?)?seed$|^manual_?seed$|^set_seed$", re.I),
    "学习率/轮次": re.compile(r"^(lr|learning_?rate|epochs?|steps?|batch_?size)$", re.I),
    "代码版本": re.compile(r"^(commit|git_?sha|version|revision|tag)$", re.I),
    "环境": re.compile(r"^(python|cuda|torch|numpy|pymupdf).*$|^(env|environment|conda_?env|image)$", re.I),
    "数据版本": re.compile(r"^(dataset|data_?version|split|fold|subset)$", re.I),
}

KV_RE = re.compile(r"^\s*([A-Za-z_][\w.\-]{0,60})\s*[:=]\s*(.+?)\s*$")
NUM_RE = re.compile(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")


# 平台预检不收 `.log`（`unsupported Skill resource`），所以运行日志常以 `.txt` 交付。
# 这时靠文件名里的 run/log/trace 之类词判断它是日志，而不是论文正文。
LOG_NAME = re.compile(r"(?:^|[_.\-])(run|train|train(?:ing)?|log|trace|stdout|stderr|"
                      r"output|console|record)(?:[_.\-]|$)", re.I)


def kind_of(path: str) -> str | None:
    ext = os.path.splitext(path)[1].lower()
    kind = KIND_BY_EXT.get(ext)
    if kind:
        return kind
    if ext == ".txt" and LOG_NAME.search(os.path.basename(path)):
        return "log"
    return None


def _coerce(raw: str):
    """"0.001" -> 0.001；"1e-3" -> 0.001；PDF 里的 U+2212 负号先归一。"""
    text = str(raw).strip().strip("\"',;")
    text = text.replace("\u2212", "-").replace("\u2013", "-").replace("\uff0d", "-")
    m = re.fullmatch(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", text)
    if not m:
        return text
    try:
        value = float(text)
    except ValueError:
        return text
    return int(value) if value == int(value) and "." not in text and "e" not in text.lower() else value


def _flatten(obj, prefix="") -> dict:
    out = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            key = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, (dict, list)):
                out.update(_flatten(v, key))
            else:
                out[key] = _coerce(v)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            key = f"{prefix}[{i}]" if prefix else f"[{i}]"
            if isinstance(v, (dict, list)):
                out.update(_flatten(v, key))
            else:
                out[key] = _coerce(v)
    return out


def parse_config_text(text: str) -> dict:
    """JSON/YAML/TOML/INI 的宽松解析：先试 JSON，再按缩进拍平 k: v。"""
    out = {}
    stripped = text.lstrip()
    if stripped[:1] in "{[":
        try:
            return _flatten(json.loads(text))
        except Exception:
            pass
    stack: list[tuple[int, str]] = []
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith(("#", "//", ";")):
            continue
        m = KV_RE.match(line)
        if not m:
            continue
        key, value = m.group(1), m.group(2)
        indent = len(line) - len(line.lstrip())
        while stack and stack[-1][0] >= indent:
            stack.pop()
        full = ".".join([*[s[1] for s in stack], key])
        if value in ("", "|", ">", "-"):
            stack.append((indent, key))
            continue
        out[full] = _coerce(value)
    return out


METRIC_WORDS = re.compile(r"^(loss|acc|accuracy|precision|recall|f1|auc|val_|train_|test_|"
                          r"grad|time|elapsed|memory|gpu_util|lr_cur)", re.I)


def parse_log_text(text: str) -> dict:
    """从日志里取最后一次出现的 key=value；epoch/step 计数单独返回。"""
    out, epochs = {}, 0
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if re.search(r"\b(epoch|step|iter)\b", line, re.I):
            epochs += 1
        for m in re.finditer(r"([A-Za-z_][\w\-]{1,40})\s*[:=]\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?|"
                             r"[^\s,;]{1,40})", line):
            key = m.group(1)
            if key.lower() in ("epoch", "step", "iter") or METRIC_WORDS.match(key):
                continue
            out[key] = _coerce(m.group(2))
    if epochs:
        out["_epochs_logged"] = epochs
    return out


def parse_code_text(text: str) -> dict:
    """赋值语句与 argparse 默认值；函数调用、对象构造不算参数。"""
    out = {}
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        m = re.match(r"^\s*([A-Za-z_][\w]{1,40})\s*=\s*(.+?)\s*(?:#.*)?$", line)
        if m:
            value = m.group(2)
            # 跳过函数调用/构造/容器，把 ap = argparse.ArgumentParser() 这类噪声挡掉
            if not value.startswith(("lambda", "{", "[", "(")) and not re.search(
                    r"\w\s*\(", value):
                out.setdefault(m.group(1), _coerce(value))
        for d in re.finditer(r"--([\w\-]{1,40})[\"']?\s*,\s*(?:type=\w+\s*,\s*)?default\s*=\s*([^,)\s]+)", line):
            out.setdefault(d.group(1).replace("-", "_"), _coerce(d.group(2)))
    return out


def parse_data_text(text: str) -> dict:
    """CSV/TSV：列名与行数（数据规模是复现条件之一）。"""
    lines = [l for l in text.splitlines() if l.strip()]
    if not lines:
        return {}
    sep = "\t" if "\t" in lines[0] else ","
    cols = [c.strip() for c in lines[0].split(sep)]
    out = {"columns": "、".join(cols[:12]), "rows": max(0, len(lines) - 1)}
    return out


PARSERS = {"config": parse_config_text, "log": parse_log_text,
           "code": parse_code_text, "data": parse_data_text}


def collect_materials(paths) -> list[dict]:
    """读入并解析材料；读不了的文件如实记 error，不假装解析成功。"""
    items = []
    for path in paths or []:
        if not path or not os.path.isfile(path):
            continue
        kind = kind_of(path)
        if not kind:
            continue
        try:
            with open(path, encoding="utf-8-sig", errors="replace") as f:
                text = f.read()
        except Exception as exc:
            items.append({"path": path, "name": os.path.basename(path), "kind": kind,
                          "params": {}, "error": str(exc)})
            continue
        try:
            params = PARSERS[kind](text) or {}
            error = None
        except Exception as exc:
            params, error = {}, str(exc)
        items.append({"path": path, "name": os.path.basename(path), "kind": kind,
                      "params": params, "error": error})
    return items


SUP_RE = re.compile(r"^\s*([\d.]+)\s*[\u2212\-\u2013]\s*(\d+)\s*$")
MUL_RE = re.compile(r"^\s*([\d.]+)\s*[×xX*]\s*10\s*[\u2212\-\u2013]?\s*(\d+)\s*$")


def norm_num(value):
    """把 1e-3 / 0.001 / "10−3" / "2.5×10-3"（上标丢失）归一成可比较的 float。"""
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).replace("\u2212", "-").replace("\u2013", "-").replace("\uff0d", "-")
    m = MUL_RE.match(text)
    if m:
        try:
            return float(m.group(1)) * (10 ** (-int(m.group(2))))
        except (ValueError, ZeroDivisionError):
            return None
    m = SUP_RE.match(text)
    if m:
        try:
            return float(m.group(1)) ** (-int(m.group(2)))
        except (ValueError, ZeroDivisionError):
            return None
    m = re.fullmatch(r"\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s*([a-zA-Z%°μ/·\^-]*)\s*", text)
    if not m:
        return None
    try:
        return float(m.group(1))
    except ValueError:
        return None


def value_in_text(value, text_numbers: set[float], rel=0.02) -> bool:
    target = norm_num(value)
    if target is None:
        return str(value).lower() in text_numbers  # 非数值：直接查字符串集合
    for num in text_numbers:
        if isinstance(num, float) and (num == target or
                                       (target != 0 and abs(num - target) / abs(target) <= rel)):
            return True
    return False


def str_in_text(value, text: str) -> bool:
    """非数值材料值（材质、气氛、设备型号）按「词」在正文原文里找，
    避免 Te 命中 Tellurium 这种子串误判。"""
    token = str(value).strip().lower()
    if not token:
        return False
    return re.search(r"(?<![a-z0-9])" + re.escape(token) + r"(?![a-z0-9])", text) is not None


# 正文用文字表述的重复次数（three times / 三次 / 3 个样品），不体现在数字参数里
REPEAT_TEXT_RE = re.compile(r"(三次|3\s*次|triplicate|three\s+times|重复\s*3|repeat(?:ed)?\s+three|"
                            r"\d+\s*个样品)", re.I)
PASS_KEY = re.compile(r"^(passes?|cycles?|rounds?|repeats?|n_?times|repetitions?|replicates?)$", re.I)

# 物质名只能是字符串，全称/元素符号/中文名写法多样，只能提示人工确认
SUBSTANCE_KEY = re.compile(r"^(materials?|gas|gases|atmosphere|ambient|solvent|reagent|precursor|"
                           r"substrate|alloy|composition|element)$", re.I)


def text_values(value) -> list[float]:
    """把正文里的参数值拆成可比的数字集合。

    "50×590" 要拆成 50 与 590（材料里写 length=590 也算对上），
    但 "10−3" / "2.5×10-3" 这类上标丢失的写法不能拆，否则 10 和 3 会污染集合。
    """
    s = str(value).strip().replace("\u2212", "-").replace("\u2013", "-")
    if SUP_RE.match(s) or MUL_RE.match(s):
        n = norm_num(s)
        return [n] if n is not None else []
    return [float(x) for x in re.findall(r"[-+]?\d+(?:\.\d+)?", s)]


def leaf_key(key: str) -> str:
    """只取最后一段键名：`charge.material` 的类别由 `material` 决定，
    不能被父级 `charge` 里的 mass/charge 词根带偏。"""
    leaf = re.sub(r"\[\d+\]$", "", str(key)).split(".")[-1]
    return leaf


def categorize(key: str) -> str | None:
    name = leaf_key(key)
    for pattern, cat in CATEGORY_OF_KEY:
        if pattern.search(name):
            return cat
    return None


# 这些键属于复现环境信息，只在复现清单里体现，不进「正文参数对齐」
REPRO_ONLY = re.compile(r"^(commit|version|revision|tag|git_?sha|python|cuda|torch|numpy|pymupdf|"
                        r"os|platform|image|conda_?env|env|seed|random_?seed|manual_?seed|set_seed|"
                        r"lr|learning_?rate|batch_?size|dataset|split|fold|subset)$", re.I)


def align(rows: list[dict], materials: list[dict], full_text: str = "") -> dict:
    """正文参数 vs 材料参数。

    对每个材料参数：值在正文出现 -> consistent；值不在但正文同类目有别的值 ->
    conflict（正文数值与配置不符，最该报警）；两者都无 -> text_missing（正文漏写）。
    """
    if not materials:
        return {"available": False, "counts": {}, "items": [],
                "note": "案例未提供配置文件/日志/代码，只做了正文内部核对"}

    text_numbers: set[float] = set()
    text_strings: set[str] = set()
    by_cat: dict[str, list[str]] = {}
    for r in rows:
        val = r.get("value")
        nums = text_values(val) if val not in (None, "") else []
        if nums:
            text_numbers.update(nums)
        else:
            text_strings.add(str(val).lower())
        cat = r.get("category")
        if cat and val not in (None, ""):
            by_cat.setdefault(norm_category(cat), []).append(f"{val}{r.get('unit') or ''}")
    all_numbers = set(text_numbers) | text_strings
    # 字符串按词查正文时要用整段正文，不能只用抽到参数的那些句子
    # （"refined three times" 这句没有数值参数，不在 rows 里）
    text_blob = (full_text or " ".join(str(r.get("sentence") or "") for r in rows)).lower()
    repeat_words = bool(REPEAT_TEXT_RE.search(text_blob))

    items = []
    counts = {"consistent": 0, "conflict": 0, "text_missing": 0}
    seen_keys = set()
    for mat in materials:
        for key, value in (mat.get("params") or {}).items():
            if key.startswith("_"):
                continue  # 内部统计量，不是参数
            if REPRO_ONLY.match(leaf_key(key)):
                continue  # 环境/版本/种子信息，归复现清单
            norm = re.sub(r"[^a-z0-9]", "", key.lower())
            if norm in seen_keys:
                continue
            seen_keys.add(norm)
            cat = categorize(key)
            numeric = norm_num(value) is not None
            # 数值走数字比对；材质/气氛/型号这类字符串按词在正文原文里找
            hit = value_in_text(value, all_numbers) if numeric else str_in_text(value, text_blob)
            if not hit and PASS_KEY.match(leaf_key(key)) and repeat_words:
                # 正文写的是 three times / 三次，passes=3 不算漏写
                hit = True
            if hit:
                status = "consistent"
                detail = "正文与材料一致"
            elif cat and by_cat.get(cat) and numeric:
                # 只有数值参数才谈得上「冲突」：材质、气氛名这类字符串
                # 正文没提只是漏写，不能说正文写错了。
                status = "conflict"
                detail = "材料为 %s，正文该类别写的是 %s" % (value, "、".join(by_cat[cat][:4]))
            else:
                status = "text_missing"
                if not numeric and SUBSTANCE_KEY.match(leaf_key(key)):
                    detail = "正文没有同一写法，物质名用全称/元素符号时需人工确认"
                else:
                    detail = "正文未写这一项" + ("（%s）" % cat if cat else "")
            counts[status] += 1
            items.append({"key": key, "value": value, "category": cat, "source": mat.get("name"),
                          "status": status, "detail": detail})
    return {"available": True, "counts": counts, "items": items,
            "materials": [{"name": m.get("name"), "kind": m.get("kind"),
                           "params": len(m.get("params") or {}),
                           "error": m.get("error")} for m in materials]}


def repro_checklist(materials: list[dict], rows: list[dict]) -> list[dict]:
    """复现清单：代码版本、环境、命令、种子、数据版本，逐项给来源或标缺失。"""
    flat = {}
    for mat in materials:
        for k, v in (mat.get("params") or {}).items():
            flat.setdefault(k, (v, mat.get("name")))
    checks = []
    for label, pattern in REPRO_KEYS.items():
        hit = next(((k, v, src) for k, (v, src) in flat.items()
                    if pattern.match(leaf_key(k))), None)
        if hit:
            checks.append({"item": label, "status": "found", "value": hit[1], "source": hit[2]})
        else:
            checks.append({"item": label, "status": "missing", "value": None, "source": None})
    # 命令：从 shell 脚本或日志里找形如 python xxx.py --flag 的行
    cmd = None
    for mat in materials:
        for k, v in (mat.get("params") or {}).items():
            if re.search(r"^(cmd|command|run|launch)$", k, re.I):
                cmd = v
    checks.append({"item": "运行命令", "status": "found" if cmd else "missing",
                   "value": cmd, "source": None})
    if not any(r.get("category") == "轮次/步数" for r in rows):
        checks.append({"item": "重复次数", "status": "missing", "value": None, "source": "正文"})
    return checks


def render_alignment(result: dict) -> str:
    counts = result.get("counts") or {}
    lines = ["# 参数对齐（正文 vs 配置文件/日志/代码）", ""]
    if not result.get("available"):
        lines += ["案例没有提供配置文件、日志或代码，本项只做正文内部核对。", ""]
        return "\n".join(lines)
    lines += [f"结论：**{counts.get('consistent', 0)} 一致 / "
              f"{counts.get('conflict', 0)} 冲突 / {counts.get('text_missing', 0)} 正文漏写**", "",
              "| 参数 | 材料值 | 类别 | 来源 | 判定 | 说明 |", "|---|---|---|---|---|---|"]
    order = {"conflict": 0, "text_missing": 1, "consistent": 2}
    for item in sorted(result["items"], key=lambda x: order.get(x["status"], 9)):
        mark = {"consistent": "一致", "conflict": "**冲突**", "text_missing": "漏写"}[item["status"]]
        lines.append(f"| {item['key']} | {item['value']} | {item.get('category') or '—'} | "
                     f"{item['source']} | {mark} | {item['detail']} |")
    lines += ["", "口径：",
              "- 值在正文出现（相对误差 ≤2%）→ 一致；数值写法不同但等价（1e-3 与 0.001）视为一致；",
              "- 区间/乘积型数值（50×590、1500~2200）拆开比对，材料写其中一段也算一致；",
              "- 材料有这个值、正文同类目写的是别的值 → **冲突**，正文数值必须改回材料值或说明理由；",
              "- 只有数值参数才判冲突；材质、气氛、型号这类字符串只判「正文有没有同一写法」，"
              "全称/元素符号不同需人工确认；",
              "- 材料有、正文完全没提 → 漏写，应补进方法章节；",
              "- 材料没给的参数不做判定，不假装核对过。"]
    return "\n".join(lines)


def render_checklist(checks: list[dict]) -> str:
    lines = ["# 复现清单", "", "| 项目 | 状态 | 值 | 来源 |", "|---|---|---|---|"]
    for c in checks:
        mark = "已获取" if c["status"] == "found" else "**缺失**"
        lines.append(f"| {c['item']} | {mark} | {c['value'] if c['value'] is not None else '—'} | "
                     f"{c.get('source') or '—'} |")
    lines += ["", "缺失项不是失败：说明材料里确实没有，需作者补充或在正文注明未报告。",
              "复现清单只列材料中可核到的项，不推断未提供的软件状态。"]
    return "\n".join(lines)
