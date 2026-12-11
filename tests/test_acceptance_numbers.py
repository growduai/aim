"""**验收文档里的实测条数不许漂。**

**为什么这是条守卫**：**数字是没人盯就会烂掉的东西。**
文档里写着「282 条」，过两个月代码里加了用例、数字没改，
照着数字核对的人会以为回归**少了**（或者多了）——
**比压根没有数字更糟**，因为它看着还像真的。

**口径（本守卫只查条数，不查拆分）**：
查的是 **`passed + skipped`**，也就是**这个文件一共收集到几条用例**。
`passed` 与 `skipped` 的**拆分**是**机器状态**：素材生成出来的机器上，
「素材不在本机」那几条 skip 会变成 pass——拆分写进守卫，守卫就会在
别人机器上假红。**条数跟机器状态无关**（本机有没有素材、有没有装字体，
都不改变收集到几条），所以拿条数当口径。

拆分的一致性改用**文档自己的换算规则**来查：
「本机·素材齐」那一列 = 「CI·无素材」那一列的 passed + skipped
（素材齐了，skip 的那几条全变真跑——见 `acceptance/README.md` §一）。

**怎么数**：跑 `pytest --collect-only -q`——**只收集，不执行**（0.2 秒），
数出每个文件收集到几条。**不跑整套**：整套 20 秒、CI 还要先装字体；
这里要的是条数，收集就够了。

**哪些数字查不到**：§二 里**字体子集**那几行（码位数、子集三面的大小）
查不了——它们得**重建字体子集**才量得出来，重建会改仓里的产物。
那几行靠人盯；本守卫管的是**用例条数**与**契约的结构数字**。
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

from aimkit import paths

AIM_ROOT = paths.AIM_ROOT
ACCEPTANCE = AIM_ROOT / "acceptance" / "README.md"
TESTS_DIR = AIM_ROOT / "tests"
MODEL_JSON = AIM_ROOT / "models" / "growdu" / "model.json"

#: 表里那条命令跑的是哪个：`tests/`（全套）或某个测试文件。
COMMAND = re.compile(r"pytest\s+(tests/[A-Za-z0-9_./]*)")
#: 一格里的条数：`282 passed / 19 skipped`，或者只有 `20 passed`。
PASSED = re.compile(r"(\d+)\s+passed")
SKIPPED = re.compile(r"(\d+)\s+skipped")
#: 开头那句「§一 那 25 行里……后面 24 行**就是 24 个 pytest 文件**」。
INTRO = re.compile(r"那\s*(\d+)\s*行.*?(\d+)\s*个 pytest 文件")
#: 全文里的「N 条」——本仓里这个说法**只指 skip 的那几条**。
CLAUSE = re.compile(r"(\d+)\s*条")


def _text() -> str:
    return ACCEPTANCE.read_text(encoding="utf-8")


def _rows(text: str) -> list[tuple[str, str, str]]:
    """把 §一 那张表拆成（跑的是谁, 本机·素材齐那格, CI·无素材那格）。"""
    rows: list[tuple[str, str, str]] = []
    for line in text.splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 5:
            continue
        found = COMMAND.search(cells[1])
        if not found:
            continue
        # 末两格是「本机」与「CI」两列——取末两格，前面那几格（# / 命令 /
        # 跑的是什么）会随表格加列而挪位置。
        rows.append((found.group(1), cells[-2], cells[-1]))
    return rows


def _counts(cell: str) -> tuple[int, int]:
    """一格里的（passed, skipped）。没写 skipped 就是 0。"""
    passed = PASSED.search(cell)
    skipped = SKIPPED.search(cell)
    return (int(passed.group(1)) if passed else 0,
            int(skipped.group(1)) if skipped else 0)


@lru_cache(maxsize=1)
def _collected() -> dict[str, int]:
    """每个测试文件收集到几条用例（**只收集，不执行**）。"""
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/", "-q", "--collect-only",
         "-p", "no:cacheprovider"],
        cwd=str(AIM_ROOT), capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise AssertionError(
            "收集用例失败了，条数无从数起——先修好收集错误再谈数字：\n"
            + proc.stdout[-2000:] + proc.stderr[-2000:]
        )
    per_file: dict[str, int] = {}
    for line in proc.stdout.splitlines():
        if "::" not in line:
            continue
        path = line.split("::", 1)[0].strip()
        if not path.startswith("tests/"):
            continue
        per_file[path] = per_file.get(path, 0) + 1
    if not per_file:
        # 收集输出不是「一行一个 id」了（pytest 换了版本、换了输出格式）：
        # 那就**明说**，别把「0 条」当成真话——空数字比红更坏。
        raise AssertionError(
            "从 pytest 的收集输出里没读出任何用例 id——"
            "输出格式多半变了（这守卫按「一行一个 id」解析）。\n"
            "改法：照现在的输出改这里的解析，别把条数当 0。\n"
            + proc.stdout[-2000:]
        )
    return per_file


def test_the_table_lists_every_test_file():
    """**表里列的文件 == 仓里有的测试文件。**

    少了：新加的测试文件没人知道它有多重要、跑不跑得起来。
    多了：文件已经改名或删了，表还指着它——照着表跑会「没有那个文件」。
    """
    listed = {target for target, _, _ in _rows(_text()) if target != "tests/"}
    actual = {f"tests/{p.name}" for p in TESTS_DIR.glob("test_*.py")}
    missing = sorted(actual - listed)
    extra = sorted(listed - actual)
    assert not missing and not extra, (
        f"验收表跟仓里的测试文件对不上：\n"
        f"  表里没有的：{missing}\n"
        f"  表里有、仓里没有的：{extra}\n"
        f"改法：给每个缺的补一行（命令 + 两列条数），删掉多的；"
        f"条数用 `pytest tests/<文件> --collect-only -q` 数。"
    )


def test_the_whole_suite_row_matches_the_collected_count():
    """**全套那一行的条数 == 实际收集到几条。**"""
    suite = [row for row in _rows(_text()) if row[0] == "tests/"]
    assert len(suite) == 1, f"「全套」那一行应当有且只有一行，现在有 {len(suite)} 行"
    total = sum(_collected().values())
    local = _counts(suite[0][1])
    ci = _counts(suite[0][2])
    assert local[0] + local[1] == total, (
        f"「本机·素材齐」那一列写的是 {local[0]} passed / {local[1]} skipped，"
        f"合起来 {local[0] + local[1]} 条；仓里实际收集到 {total} 条。"
    )
    assert ci[0] + ci[1] == total, (
        f"「CI·无素材」那一列写的是 {ci[0]} passed / {ci[1]} skipped，"
        f"合起来 {ci[0] + ci[1]} 条；仓里实际收集到 {total} 条。"
    )


def test_every_row_matches_the_collected_count():
    """**每一行的条数 == 那个文件实际收集到几条。**"""
    per_file = _collected()
    wrong = []
    for target, local_cell, ci_cell in _rows(_text()):
        if target == "tests/":
            continue
        have = per_file.get(target)
        if have is None:
            wrong.append(f"{target}：仓里没有这个文件")
            continue
        for name, cell in (("本机·素材齐", local_cell), ("CI·无素材", ci_cell)):
            passed, skipped = _counts(cell)
            if passed + skipped != have:
                wrong.append(
                    f"{target}（{name}）：写着 {passed} passed / {skipped} skipped"
                    f"（合 {passed + skipped} 条），实际 {have} 条"
                )
    assert not wrong, "验收表里的条数跟仓里实际收集到的对不上：\n  " + "\n  ".join(wrong)


def test_the_two_columns_follow_the_documented_rule():
    """**两列之间按文档自己写的规则换算。**

    规则（§一）：素材齐了，CI 下 skip 的那几条全变真跑——
    所以「本机·素材齐」的 passed = 「CI·无素材」的 passed + skipped，
    而且「本机·素材齐」那列没有 skip。
    """
    wrong = []
    for target, local_cell, ci_cell in _rows(_text()):
        local = _counts(local_cell)
        ci = _counts(ci_cell)
        if local[1] != 0:
            wrong.append(f"{target}：「本机·素材齐」那列不该有 skip（写着 {local[1]} 条）")
        if local[0] != ci[0] + ci[1]:
            wrong.append(
                f"{target}：「本机·素材齐」写着 {local[0]} 条，"
                f"「CI·无素材」是 {ci[0]} passed + {ci[1]} skipped = {ci[0] + ci[1]} 条，"
                f"两列对不上"
            )
    assert not wrong, "验收表的两列换算对不上：\n  " + "\n  ".join(wrong)


def test_the_prose_skip_count_matches_the_table():
    """**正文里说的「N 条」== 表里 CI 那一列的 skip 条数。**

    正文里那个数字是读者真正会念的那一个——它跟表里对不上，
    就有一处在骗人。
    """
    text = _text()
    suite = [row for row in _rows(text) if row[0] == "tests/"]
    assert suite, "验收表里没有「全套」那一行"
    ci_passed, ci_skipped = _counts(suite[0][2])
    said = sorted({int(m.group(1)) for m in CLAUSE.finditer(text)})
    assert said == [ci_skipped], (
        f"正文里说的条数 {said}，跟表里「CI·无素材」那列的 {ci_skipped} 条 skip 对不上。"
        f"（正文里「N 条」只指 skip 的那几条——改数字时两处一起改。）"
    )
    # 正文里那句「即 `282 + 19 = 301`」也得跟着表走——
    # 那是读者照着念的那句算式，错了就是骗人。
    formula = f"{ci_passed} + {ci_skipped} = {ci_passed + ci_skipped}"
    assert formula in text, (
        f"正文里那句算式不见了（或写错了）：应当是 `{formula}`。"
        f"（本机·素材齐那列 = CI 的 passed + skipped）"
    )


def test_the_intro_line_matches_the_table():
    """**开头那句「那 N 行……M 个 pytest 文件」== 实际。**

    第一行是**全套**，其余每行一个测试文件——所以行数比文件数多一，
    这两个数都得跟实际一样。
    """
    text = _text()
    found = INTRO.search(text)
    assert found, "开头那句「§一 那 N 行……M 个 pytest 文件」不见了"
    rows = int(found.group(1))
    files = int(found.group(2))
    actual_files = len(list(TESTS_DIR.glob("test_*.py")))
    actual_rows = len(_rows(text))
    assert rows == actual_rows, (
        f"开头写着「{rows} 行」，表里实际 {actual_rows} 行。"
    )
    assert files == actual_files, (
        f"开头写着「{files} 个 pytest 文件」，仓里实际 {actual_files} 个测试文件。"
    )


def test_the_measured_contract_numbers_match_the_contract():
    """**§二 里契约那几个实测数字 == 现在的 `model.json`。**

    大小、分段数、键数——改契约就会改这些数，数字不跟着改，
    那一栏就成了摆设。
    """
    text = _text()
    raw = MODEL_JSON.read_bytes()
    contract = json.loads(raw.decode("utf-8"))

    def _cell(prefix: str) -> str:
        for line in text.splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 2 and cells[0].startswith(prefix):
                return cells[1]
        raise AssertionError(f"§二 里找不到「{prefix}」那一行")

    size = int(re.match(r"(\d+)", _cell("`model.json` 大小")).group(1))
    assert size == len(raw), (
        f"§二 写着 model.json {size} 字节，实际 {len(raw)} 字节。"
    )
    sections = int(re.search(r"（(\d+)\s*段）", _cell("模型分段")).group(1))
    assert sections == len(contract), (
        f"§二 写着 {sections} 段，实际 {len(contract)} 段。"
    )
    brand = int(re.match(r"(\d+)", _cell("`brand` 段键数")).group(1))
    assert brand == len(contract.get("brand", {})), (
        f"§二 写着 brand 段 {brand} 个键，实际 {len(contract.get('brand', {}))} 个。"
    )
    assets = int(re.match(r"(\d+)", _cell("`assets` 段键数")).group(1))
    assert assets == len(contract.get("assets", {})), (
        f"§二 写着 assets 段 {assets} 个键，实际 {len(contract.get('assets', {}))} 个。"
    )
