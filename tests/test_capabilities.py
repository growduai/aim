"""**能力目录**要站得住：它是命令表的视图，不是另一份清单。

**为什么这是条守卫**：`aim capabilities --json` 是给**下游**（v-people 平台）
读的——它按这份 JSON 发现本仓的能力、拼探针的 argv。字段名与形状是
**跨仓契约**：这边改一个键名，那边解析就红；反过来，那边要的键这边
忘了给，能力就从目录里"消失"了。

守三件事：

1. **目录跟命令表一模一样**——它是表的视图，不是手抄的另一份：
   往表里塞一条假的，目录里就得出现；把表清空，目录就得跟着空。
   手抄一份的话，加命令忘了同步，下游永远看不见新能力。
2. **每条能力都带全契约字段**，且 `command` 指到的脚本真的存在——
   指着空气的声明比没有声明更糟（下游照着它拼探针，探一个空）。
3. **门面自己答得动 `--json`**，而且**不依赖模型**——目录是只读视图，
   要指着模型才能看目录，等于把「体检」变成了「先装这个人」。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from aimkit import cli as cli_mod
from aimkit import model as model_mod
from aimkit import paths

AIM_ROOT = paths.AIM_ROOT
AIM_CMD = AIM_ROOT / "aim"

#: 与 v-people 平台约好的字段：一条能力缺一个，下游就少拼一块探针。
#: `run` 是接不接受运行信封（`aim run`）——下游的体检按它决定
#: 「这条缝跑在不在信封上」，少了它下游只能说「不知道」。
#: 契约四格（inputs / outputs / idempotency / approval）是能力的完整契约：
#: 下游的体检按它核对缝、恢复流程按它定重跑、治理闸按它定审批，
#: 不再读本仓的注释或硬编码顶替。
CONTRACT_FIELDS = {
    "id", "name", "summary", "command", "cwd", "path", "run",
    "inputs", "outputs", "idempotency", "approval",
}


def _run_facade(*args: str) -> subprocess.CompletedProcess:
    """跑门面，**刻意把模型环境变量摘掉**——目录必须不依赖它。"""
    env = {k: v for k, v in os.environ.items() if k != model_mod.MODEL_ENV}
    return subprocess.run(
        [sys.executable, str(AIM_CMD), *args],
        cwd=str(AIM_ROOT), env=env, capture_output=True, text=True,
    )


def _catalog_from_facade() -> list[dict]:
    proc = _run_facade("capabilities", "--json")
    assert proc.returncode == 0, (
        f"capabilities --json 退了 {proc.returncode}：\n{proc.stderr}"
    )
    parsed = json.loads(proc.stdout)
    # 信封是 `{"capabilities": [...]}`——下游按这个键取数组。
    assert set(parsed) == {"capabilities"}, f"信封键不对：{sorted(parsed)}"
    return parsed["capabilities"]


def test_the_facade_answers_json_without_a_model():
    catalog = _catalog_from_facade()
    assert len(catalog) == len(cli_mod.COMMANDS), (
        f"目录 {len(catalog)} 条，命令表 {len(cli_mod.COMMANDS)} 条——两边对不上"
    )


def test_the_catalog_mirrors_the_command_table_exactly():
    """**目录是表的视图**：顺序与 id 都跟命令表一致，不许手抄。"""
    catalog = _catalog_from_facade()
    assert [entry["id"] for entry in catalog] == [
        command.path for command in cli_mod.COMMANDS
    ]


def test_the_catalog_follows_the_table_not_a_hardcoded_copy(
    monkeypatch: pytest.MonkeyPatch,
):
    """往表里**塞一条假的**，目录里就得出现——证明它真是从表里算出来的。

    **这是反向验证**：把发射器改成手抄清单，加命令时目录不跟，
    这条就红。目录与表各写各的，漂移只是时间问题。
    """
    fake = cli_mod.Command(
        "test fake", "scripts/_不存在的脚本.py", "假能力", "只为这条用例塞进去的"
    )
    monkeypatch.setattr(cli_mod, "COMMANDS", (*cli_mod.COMMANDS, fake))
    listed = [entry["id"] for entry in cli_mod._capabilities()]
    assert "test fake" in listed, "表里加了命令，目录没跟着变——它是手抄的"

    monkeypatch.setattr(cli_mod, "COMMANDS", ())
    assert cli_mod._capabilities() == [], "表空了目录还剩东西——它不是视图"


def test_every_entry_carries_the_contract_fields():
    for entry in _catalog_from_facade():
        missing = CONTRACT_FIELDS - set(entry)
        assert not missing, f"{entry.get('id', '?')} 缺契约字段：{sorted(missing)}"
        assert entry["id"].strip(), "id 是空的"
        assert entry["name"].strip(), f"{entry['id']} 的 name（中文短名）是空的"
        assert entry["summary"].strip(), f"{entry['id']} 的 summary 是空的"
        # argv 模板：解释器占位在头一位，脚本相对路径在后。
        assert entry["command"][0] == "python3", (
            f"{entry['id']} 的 command 第一位要解释器占位 python3：{entry['command']}"
        )
        script = AIM_ROOT / entry["command"][1]
        assert script.is_file(), f"{entry['id']} 的脚本不在：{script}"
        assert entry["cwd"] == ".", (
            f"{entry['id']} 的 cwd 要是仓根（.）：{entry['cwd']}"
        )
        # path 是证据：指回脚本自己的绝对位置。
        assert Path(entry["path"]).is_absolute(), f"{entry['id']} 的 path 要是绝对路径"
        assert Path(entry["path"]) == script.resolve(), (
            f"{entry['id']} 的 path 与 command 指的不是同一个文件"
        )


def test_contract_fields_use_the_agreed_vocabularies():
    """契约四格的词汇是**闭集**：下游按词对缝，冒出没约过的词就是缝坏了。

    幂等与审批的词表在 `cli.py`（有注释的那份是唯一出处）；
    产物的形态词表与信封结果 `artifacts` 的 `kind` 同一份。
    """
    for entry in _catalog_from_facade():
        哪里 = entry["id"]
        assert entry["idempotency"] in cli_mod.幂等词表, (
            f"{哪里} 的 idempotency 不在词表里：{entry['idempotency']!r}"
        )
        assert entry["approval"] in cli_mod.审批词表, (
            f"{哪里} 的 approval 不在词表里：{entry['approval']!r}"
        )
        for 一条 in entry["inputs"]:
            assert set(一条) == {"name"} and 一条["name"].strip(), (
                f"{哪里} 的 inputs 每条只要一个非空 name：{一条}"
            )
        for 一条 in entry["outputs"]:
            assert set(一条) == {"name", "kind"}, (
                f"{哪里} 的 outputs 每条要 name 与 kind：{一条}"
            )
            assert 一条["kind"] in cli_mod.产物形态词表, (
                f"{哪里} 的产物形态不在词表里：{一条['kind']!r}"
            )


def test_the_envelope_only_takes_approval_none():
    """**信封只收 `approval == "none"` 的能力**——治理规则长在数据上。

    耗生成额度与对外写的动作要人批准，引擎不给「一条请求就跑」的
    机器入口；这条话今天写在注释里，目录收了 approval 之后它就是
    **可核的**：哪天有人给耗额度的能力标了 `run: true`，这条当场红。
    """
    for entry in _catalog_from_facade():
        if entry["run"]:
            assert entry["approval"] == "none", (
                f"{entry['id']} 接受信封但审批声明是 {entry['approval']!r}——"
                "信封只收不要人批准的能力"
            )


def test_quota_capabilities_declare_once_and_quota():
    """耗生成额度的能力如实标 `once` + `quota`：重跑等于再花一次钱。

    下游的恢复流程按 `once` 拦自动重试（重跑一次额度双倍），
    治理闸按 `quota` 要人批准。标轻了（`overwrite` / `none`），
    下游就会替用户把钱花了。
    """
    for 标识 in ("character generate", "character glasses",
                 "brand poses", "brand backgrounds"):
        entry = next(e for e in _catalog_from_facade() if e["id"] == 标识)
        assert entry["approval"] == "quota", f"{标识} 消耗生成额度，审批该是 quota"
        assert entry["idempotency"] == "once", f"{标识} 重跑要再花额度，幂等该是 once"
        assert entry["run"] is False, f"{标识} 不接受信封"


def test_the_text_mode_lists_every_command():
    proc = _run_facade("capabilities")
    assert proc.returncode == 0, f"capabilities 退了 {proc.returncode}：\n{proc.stderr}"
    for command in cli_mod.COMMANDS:
        assert command.path in proc.stdout, f"文本目录里少了命令：{command.path}"


def test_the_usage_mentions_the_catalog():
    proc = _run_facade("--help")
    assert proc.returncode == 0
    assert "capabilities" in proc.stdout, "--help 里没提 capabilities——机器找不到入口"


def test_an_unknown_flag_is_a_usage_error():
    proc = _run_facade("capabilities", "--不认")
    assert proc.returncode == 2, f"不认的参数该退 2（用法错），实际 {proc.returncode}"
    assert "不认这个参数" in proc.stderr
