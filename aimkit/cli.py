"""`aim` —— **命令行入口**。

**为什么要有它。** 交付形式是「一个仓 + 一组命令行脚本」——
但**散着的脚本不是 CLI**：别的工具、别的 agent 没法稳定地调它们
（路径要自己拼、参数要自己查、退出码得自己认）。
一个入口给**一个名字**：`aim <阶段> <动作> [参数…]`。

## 实现只有一份

命令表指向**现有的脚本**，参数**原样转交**——
不重写逻辑、不重写 argparse、不重写退出码。
脚本是实现，这个入口是**门面**。

## 为什么用子进程而不是 import

脚本在 **import 时就把模型读进模块里**（`model_mod.load()`），
一个进程里 import 几个脚本会撞上 `sys.modules` 里缓存的旧模块——
测出来的是上一个人，而那正是要抓的错。
子进程一劳永逸：每个脚本一个干净的进程，退出码原样传回来。
"""
from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass

from . import paths

AIM_ROOT = paths.AIM_ROOT


#: 幂等词表——「重跑一次会怎样」。下游的恢复流程按它决定能不能自动重试：
#: - `read-only`：只读不写，重跑不改任何东西；
#: - `overwrite`：重写**自己声明的那份产物**（本地确定性），重跑安全；
#: - `once`：有外部代价（耗额度、对外写），重跑等于再来一次，
#:   恢复流程不许自动重试。
幂等词表 = ("read-only", "overwrite", "once")

#: 审批词表——「跑它要不要人批准」。信封只收 `none` 的：
#: 耗生成额度（`quota`）与对外写（`external`）的动作要人批准，
#: 引擎不给「一条请求就发出去」的机器入口（`run: false` 就是它的影子）。
审批词表 = ("none", "quota", "external")

#: 产物的形态词表——与运行信封结果 `artifacts` 的 `kind` 同一份词汇，
#: 这里不另造第三个词。
产物形态词表 = ("file", "directory")


@dataclass(frozen=True)
class Command:
    """一条命令：叫什么、跑哪个脚本、叫什么名、干什么，
    以及契约的后四格——**吃什么、交什么、重跑会怎样、要不要人批准**。

    后四格是能力目录的**完整契约**：
    引擎是这些事实的**权威出处**，下游不再用注释或硬编码顶替。
    """

    path: str          # CLI 上的名字，如 "character badge"
    script: str        # 相对仓根的脚本路径
    label: str         # 中文短名（能力目录的 `name` 字段用它）
    summary: str       # 一句话：它是干什么的
    run: bool = False  # 接不接受运行信封（`aim run`，§engine.run/1）
    # 信封请求里**必给**的输入名（按名字认输入，位置无关）。留空表是给
    # 不接受信封的能力——它们的输入是 argv 与 `--help`，不冒充信封的
    # 名字（没接信封还写输入名，等于替一个不存在的请求说话）。
    inputs: tuple[str, ...] = ()
    # 成功时交出的产物（名字与形态）。doctor 只出报告（结果里的
    # `report`），没有产物可声明；生成类跑完写素材文件，声明等信封
    # 收它那天再加——现在写是替不存在的请求说话。
    outputs: tuple[tuple[str, str], ...] = ()
    idempotency: str = "read-only"  # 幂等词表里的一个
    approval: str = "none"          # 审批词表里的一个


#: 命令表。**每个带 `__main__` 的脚本都要在这儿**（`tests/test_cli.py` 盯着）。
#:
#: `run: True` 的只有 `doctor`：只读、不耗额度，敢让机器一条请求就跑。
#: 生成类（消耗生成额度）、素材类（写文件）一律 False——
#: 「不接受」要说在明面上，别让下游对着目录猜。
#: 契约四格与信封是同一份事实：`inputs` 的名字就是 `aim run` 按名字认的
#: 那个（`run.py` 不另抄）；审批与幂等按各脚本**真实的行为**标——
#: 耗额度的是 `quota` 加 `once`，本地写文件的是 `overwrite`，只读的 `read-only`。
COMMANDS: tuple[Command, ...] = (
    Command("doctor", "scripts/doctor.py",
            "体检",
            "体检：这个人的契约与素材齐不齐（只报告，不改）",
            run=True,
            inputs=("契约",)),
    Command("model build", "scripts/build_model.py",
            "建模",
            "把确认结论归一化成 model.json（校验通过才写）",
            idempotency="overwrite"),
    Command("font install", "scripts/install_font.py",
            "装字体",
            "装内置字体子集（跨机版式一致靠它）",
            idempotency="overwrite"),
    Command("assets build", "scripts/build_assets.py",
            "素材回路",
            "按依赖顺序把这个人的素材在本地生成出来（素材不入库）",
            idempotency="overwrite",
            approval="quota"),
    Command("character generate", "scripts/character/generate_character.py",
            "生成主形象",
            "从形象原型生成主形象与 6 姿态表（消耗生成额度）",
            idempotency="once",
            approval="quota"),
    Command("character source", "scripts/character/generate_source.py",
            "生成原型图",
            "按 model.json 的外观事实生成形象原型参考图（消耗生成额度）",
            idempotency="once",
            approval="quota"),
    Command("character glasses", "scripts/character/add_glasses.py",
            "戴眼镜",
            "给形象戴眼镜（没声明眼镜就整体跳过）",
            idempotency="once",
            approval="quota"),
    Command("character badge", "scripts/character/stamp_badge.py",
            "盖铭牌",
            "盖铭牌：刷白那块白矩形，再用真实字体写上品牌词",
            idempotency="overwrite"),
    Command("character clear-badge", "scripts/character/clear_badge.py",
            "抹铭牌",
            "抹掉铭牌，产出「无标牌」素材",
            idempotency="overwrite"),
    Command("character white", "scripts/character/make_white.py",
            "铺白底",
            "把透明底素材铺成白底（合成，不重新生成）",
            idempotency="overwrite"),
    Command("character avatar", "scripts/character/make_avatar.py",
            "裁头像",
            "从立绘裁出落版头像（本地裁剪，不耗额度）",
            idempotency="overwrite"),
    Command("brand poses", "scripts/brand/generate_poses.py",
            "品牌姿态",
            "生成品牌片用的点赞 / 挥手姿态素材",
            idempotency="once",
            approval="quota"),
    Command("brand backgrounds", "scripts/brand/generate_backgrounds.py",
            "品牌背景",
            "生成品牌片用的两张 AI 背景（含语义验收）",
            idempotency="once",
            approval="quota"),
    Command("brand render", "scripts/brand/render_brand.py",
            "渲染品牌片",
            "渲染品牌片头 / 片尾（2.833s，1920×1080）",
            idempotency="overwrite"),
    Command("brand audio", "scripts/brand/make_audio_brand.py",
            "品牌音轨",
            "按配乐窗口切曲混音，产出成品音轨",
            idempotency="overwrite"),
    Command("voice measure", "scripts/voice/measure_voice.py",
            "量音色",
            "量测参照录音的音色特征"),
    Command("voice check", "scripts/voice/check_pronunciation.py",
            "查读音",
            "查多音字读音对不对"),
)

#: 分组（`character` / `brand` / …）——**只算两段以上的命令**。
#:
#: `doctor` 是**单段命令**，不是一组：它没有「动作」可列。
GROUPS = tuple(dict.fromkeys(
    c.path.split()[0] for c in COMMANDS if len(c.path.split()) > 1
))


def 找能力(name: str) -> Command | None:
    """按 CLI 名取一条命令声明（门面派发与运行信封共用这一个入口）。"""
    for command in COMMANDS:
        if command.path == name:
            return command
    return None


def _usage() -> str:
    lines = ["用法：aim <命令> [参数…]", "", "命令："]
    width = max(len(c.path) for c in COMMANDS)
    for command in COMMANDS:
        lines.append(f"  {command.path.ljust(width)}  {command.summary}")
    lines += [
        "",
        "每个命令的完整参数：aim <命令> --help",
        "（参数原样转交给脚本，退出码也是脚本的）",
        "机器可读的能力目录：aim capabilities --json",
        "机器可读的运行信封：aim run --request R --result X",
    ]
    return "\n".join(lines)


def _group_usage(group: str) -> str:
    items = [c for c in COMMANDS if c.path.split()[0] == group]
    lines = [f"用法：aim {group} <动作> [参数…]", "", f"{group} 的动作："]
    width = max(len(c.path.split(maxsplit=1)[1]) for c in items)
    for command in items:
        action = command.path.split(maxsplit=1)[1]
        lines.append(f"  {action.ljust(width)}  {command.summary}")
    lines += ["", f"完整参数：aim {group} <动作> --help"]
    return "\n".join(lines)


# ── capabilities：命令表的机器可读视图 ─────────────────────────────────


def _capabilities() -> list[dict]:
    """命令表的目录视图（`capabilities --json` 的 `capabilities` 数组）。

    **它是这张表的视图，不是另一份清单**——加命令改表，目录自动跟着变；
    这里一个命令名都不写死（`tests/test_capabilities.py` 用「往表里塞一条假的」
    反向验这一点）。字段名是与下游约好的那几个：

    - `id` / `name` / `summary`：CLI 名、中文短名、一句话说明；
    - `command`：argv 模板，第一个元素是 `python3` **占位**——调用方换成
      它自己解析的解释器（与 aiv `adapter.command` 同一个约定）；
    - `cwd`：相对**仓根**的运行目录（脚本的路径参数都以仓根为基准）；
    - `path`：脚本的绝对位置（证据：这条能力指回哪个文件）；
    - `run`：接不接受运行信封（`aim run`，engine.run/1）——`True` 的
      只读、不耗额度；`False` 的不在适配表里，信封当场拒绝。
      **缺省 False**：新命令先说「不收」，敢收的逐条放开；
    - `inputs`：信封请求里**必给**的输入名——`aim run` 按名字认输入，
      名单就是从这张表取的（`run.py` 不另抄一份）；
    - `outputs`：成功时交出的产物（名字与形态）——doctor 只出报告
      （结果里的 `report`），没有产物可声明；
    - `idempotency` / `approval`：重跑会怎样、跑它要不要人批准——
      下游的恢复流程与治理闸按它决定，不用读本仓的注释。

    **目录列全表，探针挑着探**：生成类脚本在 import 时就读模型，
    没指着模型时连 `--help` 都答不了——那是调用方没给输入，不是缝坏了。
    调用方按自己要用的能力逐条探，不拿全表立靶子。
    """
    return [
        {
            "id": c.path,
            "name": c.label,
            "summary": c.summary,
            "command": ["python3", c.script],
            "cwd": ".",
            "path": str((AIM_ROOT / c.script).resolve()),
            "run": c.run,
            "inputs": [{"name": 名字} for 名字 in c.inputs],
            "outputs": [
                {"name": 名字, "kind": 形态}
                for 名字, 形态 in c.outputs
            ],
            "idempotency": c.idempotency,
            "approval": c.approval,
        }
        for c in COMMANDS
    ]


def _capabilities_usage() -> str:
    return (
        "用法：aim capabilities [--json]\n"
        "\n"
        "能力目录：命令表里每条命令的机器可读声明\n"
        "（id / 名称 / 说明 / 命令 / 运行目录 / 脚本位置，\n"
        "以及契约四格：输入名 / 产物 / 幂等 / 审批）。\n"
        "--json 给 JSON，缺省给人看。"
    )


def capabilities(args: list[str]) -> int:
    """`aim capabilities`：把命令表交给机器。只读表，不跑任何脚本。"""
    if "--help" in args:
        print(_capabilities_usage())
        return 0
    as_json = "--json" in args
    rest = [a for a in args if a != "--json"]
    if rest:
        print(f"不认这个参数：{' '.join(rest)}", file=sys.stderr)
        print(_capabilities_usage(), file=sys.stderr)
        return 2

    if not as_json:
        print("aim —— 能力目录（事实源：aimkit/cli.py 的命令表）")
        width = max(len(c.path) for c in COMMANDS)
        for command in COMMANDS:
            # 审批不是 none 的当场标出来：人看目录时该一眼看到
            # 「这条要人批准」，不能只有机器读的 JSON 里才有。
            批 = "" if command.approval == "none" else f"（要人批准：{command.approval}）"
            print(f"  {command.path.ljust(width)}  {command.label}  {command.summary}{批}")
        return 0

    print(json.dumps({"capabilities": _capabilities()}, ensure_ascii=False))
    return 0


# ── run：统一运行信封 ──────────────────────────────────────────────────


def run_command(args: list[str]) -> int:
    """`aim run`：统一运行信封（实现与形状在 `aimkit/run.py`）。"""
    from . import run as run_mod  # 门面按需加载：不跑 run 不 import 它

    if "--help" in args:
        print(run_mod.用法())
        return 0
    请求 = None
    结果 = None
    rest = list(args)
    while rest:
        参数 = rest.pop(0)
        if 参数 == "--request" and rest:
            请求 = rest.pop(0)
        elif 参数 == "--result" and rest:
            结果 = rest.pop(0)
        else:
            print(f"不认这个参数：{参数}", file=sys.stderr)
            print(run_mod.用法(), file=sys.stderr)
            return 2
    if not 请求 or not 结果:
        print("run 要 --request 与 --result 各一份", file=sys.stderr)
        print(run_mod.用法(), file=sys.stderr)
        return 2
    return run_mod.execute(请求, 结果)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)

    if not argv or argv[0] in ("-h", "--help", "help"):
        print(_usage())
        return 0

    if argv[0] in ("-V", "--version"):
        from . import model as model_mod
        from . import version as version_mod
        # 程序版本 + 形状版本。**两段都留着**：形状版本号下游在解析
        # （`schema N` 那截不能动），程序版本从仓根的 VERSION 文件读
        # （**唯一出处**——版本号写在两处，涨版本时必有一头忘了改）。
        print(f"aim {version_mod.version()} (schema {model_mod.SCHEMA_VERSION})")
        return 0

    # `capabilities` 与 `run` 是门面自己的事，不派发给脚本——
    # 前者读的就是上面的命令表；后者按引擎的适配表跑（aimkit/run.py），
    # 都进子进程反而绕一圈。
    if argv[0] == "capabilities":
        return capabilities(argv[1:])
    if argv[0] == "run":
        return run_command(argv[1:])

    # `aim <组>` —— 列出这一组的动作
    if len(argv) == 1 and argv[0] in GROUPS:
        print(_group_usage(argv[0]))
        return 0

    # `aim <组> <动作>` —— 找到一个命令
    if len(argv) >= 2 and argv[0] in GROUPS:
        command = 找能力(f"{argv[0]} {argv[1]}")
        if command is None:
            print(f"没有这个命令：aim {argv[0]} {argv[1]}", file=sys.stderr)
            print(_group_usage(argv[0]), file=sys.stderr)
            return 2
        rest = argv[2:]
    else:
        command = 找能力(argv[0])
        if command is None:
            print(f"没有这个命令：{argv[0]}", file=sys.stderr)
            print(_usage(), file=sys.stderr)
            return 2
        rest = argv[1:]

    script = AIM_ROOT / command.script
    if not script.is_file():
        print(f"脚本不在：{script}", file=sys.stderr)
        return 2

    # 参数原样转交；退出码原样传回。
    proc = subprocess.run([sys.executable, str(script), *rest], cwd=str(AIM_ROOT))
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
