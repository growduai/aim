"""`doctor --format json`——机器读的逐项结果。

**为什么要有机器读的那份**：文本那份是给人看的，**逐字不能动**（下游在
解析它）。但「缺了什么」得能**被程序判**：哪一条缺、缺在哪个文件、
该怎么补——这些不该从中文文本里猜。

**判据**（`status` 只有三种，没有第四种）：
- `pass`：齐了
- `fail`：缺了
- `unknown`：判不了（那条约定套不上这份契约，比如契约不在
  `models/<slug>/` 布局里，「person = 目录名」那条就判不了）

`severity` 只有两种：`error` = 挡着「齐了」（退出码 1），
`warning` = 只报，不影响退出码。
"""
from __future__ import annotations

import json
import re

import pytest

from aimkit import model as model_mod
from aimkit import paths

from _scripts import load_script

#: 规则 id 的形状：`aim.doctor.<域>.<项>`——**英文点分**，不许中文。
RULE_ID = re.compile(r"^aim\.doctor\.[a-z0-9_]+(\.[a-z0-9_]+)*$")

VALID_SEVERITIES = {"error", "warning"}
VALID_STATUSES = {"pass", "fail", "unknown"}


@pytest.fixture(scope="module")
def doctor():
    return load_script("doctor.py", name="aim_script_doctor_json")


def _model(tmp_path, **overrides) -> str:
    """写一份能读的契约，返回它的路径。"""
    data = {
        "schema": model_mod.SCHEMA_VERSION,
        "person": "someone",
        "voice": {"voice_id": "v"},
        "identity": {"name": "n"},
        "assets": {"mascot": "assets/character/mascot.png"},
    }
    data.update(overrides)
    target = tmp_path / "model.json"
    target.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return str(target)


def _run(doctor, capsys, argv) -> tuple[int, str]:
    """跑一次 doctor，返回（退出码, stdout）。"""
    code = doctor.main(argv)
    return code, capsys.readouterr().out


def _json(doctor, capsys, argv) -> tuple[int, dict]:
    code, out = _run(doctor, capsys, argv)
    return code, json.loads(out)


# ---- 结果的形状 ----------------------------------------------------------


def test_the_json_carries_one_result_per_check(doctor, capsys, tmp_path):
    """每条检查一条结果——不是一段文本，是一个结构。"""
    _, payload = _json(doctor, capsys, [_model(tmp_path), "--format", "json"])
    assert payload["results"], "没有结果"
    for result in payload["results"]:
        assert set(result) == {"rule_id", "severity", "status",
                               "evidence", "remediation"}, result


def test_the_rule_ids_are_english_and_namespaced(doctor, capsys, tmp_path):
    """规则 id 是**稳定的英文点分命名空间**——中文标签不能当 id。"""
    _, payload = _json(doctor, capsys, [_model(tmp_path), "--format", "json"])
    for result in payload["results"]:
        assert RULE_ID.match(result["rule_id"]), result["rule_id"]


def test_severity_has_two_values_and_status_has_three(doctor, capsys, tmp_path):
    """**没有第四种 status**，severity 也只有两种。"""
    _, payload = _json(doctor, capsys, [_model(tmp_path), "--format", "json"])
    for result in payload["results"]:
        assert result["severity"] in VALID_SEVERITIES, result
        assert result["status"] in VALID_STATUSES, result


def test_a_failure_says_where_and_how_to_fix(doctor, capsys, tmp_path):
    """缺了要说得清**缺在哪**（哪个键、哪个文件）与**怎么补**。"""
    _, payload = _json(doctor, capsys, [_model(tmp_path), "--format", "json"])
    failures = [r for r in payload["results"] if r["status"] == "fail"]
    assert failures, "这份契约总该缺点什么（素材文件不在本机）"
    for failure in failures:
        assert failure["evidence"].strip(), failure
        assert failure["remediation"].strip(), failure


def test_the_json_names_the_person_and_the_shape(doctor, capsys, tmp_path):
    """报告得说清**这是谁**、**哪一份契约**、**哪个形状**。"""
    _, payload = _json(doctor, capsys, [_model(tmp_path), "--format", "json"])
    assert payload["person"] == "someone"
    assert payload["schema"] == model_mod.SCHEMA_VERSION
    assert payload["model"].endswith("model.json")
    assert payload["tool"] == "aim doctor"


# ---- 两种格式，一套口径 --------------------------------------------------


def test_the_two_formats_agree_on_the_exit_code(doctor, capsys, tmp_path):
    """文本与 JSON 的退出码**必须一样**——退出码语义不动（0/1/2）。"""
    path = _model(tmp_path)
    text_code, text_out = _run(doctor, capsys, [path])
    json_code, payload = _json(doctor, capsys, [path, "--format", "json"])
    assert text_code == json_code == payload["exit_code"]


def test_the_blocking_count_is_the_number_the_text_reports(doctor, capsys, tmp_path):
    """文本里的「缺 N 处」= JSON 里的 `blocking`——**一个口径**。"""
    path = _model(tmp_path)
    text_code, text_out = _run(doctor, capsys, [path])
    _, payload = _json(doctor, capsys, [path, "--format", "json"])
    blocking = sum(1 for r in payload["results"]
                   if r["severity"] == "error" and r["status"] == "fail")
    assert payload["summary"]["blocking"] == blocking
    assert f"缺 {blocking} 处" in text_out
    assert (text_code == 1) == (blocking > 0)


def test_the_text_output_is_still_plain_text(doctor, capsys, tmp_path):
    """文本那份**逐字不变**——下游在解析它，不能变成 JSON。"""
    _, out = _run(doctor, capsys, [_model(tmp_path)])
    assert "{" not in out and "}" not in out
    assert out.startswith("人：")


# ---- 契约读不了 ----------------------------------------------------------


def test_a_broken_contract_reports_json_and_exits_two(doctor, capsys, tmp_path):
    """契约坏了是硬错误（退出码 2）——**JSON 模式也得给机器一条结果**，
    而不是打一屏中文。"""
    broken = tmp_path / "model.json"
    broken.write_text("{ 这不是 JSON", encoding="utf-8")
    code, payload = _json(doctor, capsys, [str(broken), "--format", "json"])
    assert code == 2
    assert payload["exit_code"] == 2
    assert payload["results"][0]["severity"] == "error"
    assert payload["results"][0]["status"] == "fail"
    assert payload["results"][0]["rule_id"].startswith("aim.doctor.")


def test_a_broken_contract_still_says_it_in_text(doctor, capsys, tmp_path):
    """文本模式的老样子：读不了就在 stderr 说读不了。"""
    broken = tmp_path / "model.json"
    broken.write_text("{ 这不是 JSON", encoding="utf-8")
    code = doctor.main([str(broken)])
    err = capsys.readouterr().err
    assert code == 2
    assert "契约读不了" in err


# ---- 判不了 --------------------------------------------------------------


def test_a_contract_outside_this_repo_layout_is_unknown(doctor, capsys, tmp_path):
    """契约**不在本仓布局**里时，「person = 目录名」那条**判不了**——
    报 `unknown`，不猜。

    下游（v-people 平台）把契约导到 `data/works/model.json`，目录名
    不是人的标识——那条约定套不上它，但那份契约好好的。
    """
    works = tmp_path / "works"
    works.mkdir()
    target = works / "model.json"
    target.write_text(json.dumps({
        "schema": model_mod.SCHEMA_VERSION,
        "person": "someone",
        "voice": {"voice_id": "v"},
    }, ensure_ascii=False), encoding="utf-8")

    _, payload = _json(doctor, capsys, [str(target), "--format", "json"])
    matches = [r for r in payload["results"]
               if r["rule_id"] == "aim.doctor.contract.person"]
    assert matches, "没有 person 那条结果"
    assert matches[0]["status"] == "unknown", matches[0]
