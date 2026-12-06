"""`model.json` 的形状规则——**规则只有一份**，在 `rules/model-schema.json`。

**为什么要有这一组**：`model.json` 的形状版本号是**契约的版本**——
本仓涨了，下游（v-people 平台）那份读取器不跟着涨，
下游读到的就是「比它认识的旧」→ 报错退出（那是对的），
但**根因在上游这一头**，报错却落在下游。

版本号写成代码里的一个数，两边就各记一个号：谁都不觉得自己该改。
所以它是**数据**（`rules/model-schema.json`）——
本仓的读取器与下游的读取器读**同一份**。

这一组盯三件事：
- **规则文件在**，且 `version` 是一个正整数；
- **代码读的是文件**：常量等于文件里的值；
- **读的是文件、不是写死的数**：换一份规则文件，读出来的版本就跟着换
  （这一条是「反向验红」——版本号写死在代码里的话，它会红）。
"""
from __future__ import annotations

import json

import pytest

from aimkit import model as model_mod
from aimkit import paths


def test_the_shape_rule_file_is_ours() -> None:
    """规则文件在仓里，格式对。"""
    路径 = paths.MODEL_SCHEMA_FILE
    assert 路径.is_file(), f"缺规则文件：{路径}"
    数据 = json.loads(路径.read_text(encoding="utf-8"))
    assert isinstance(数据, dict), "规则文件不是一个对象"
    版本 = 数据.get("version")
    assert isinstance(版本, int) and not isinstance(版本, bool), (
        f"version 不是整数：{版本!r}")
    assert 版本 >= 1, f"version 不是正整数：{版本}"


def test_the_constant_comes_from_the_rule_file() -> None:
    """`SCHEMA_VERSION` 等于规则文件里的 `version`——不是另写一个数。"""
    数据 = json.loads(paths.MODEL_SCHEMA_FILE.read_text(encoding="utf-8"))
    assert model_mod.SCHEMA_VERSION == 数据["version"], (
        "代码里的版本号与规则文件对不上——"
        "规则只有一份，代码不许另记一个号")


def test_the_reader_reads_the_file_not_a_hardcoded_number(tmp_path) -> None:
    """**反向验红**：换一份规则文件，读出来的版本就跟着换。

    版本号写死在代码里的话，这一条会红——
    那正是「两边各写死一个号」的样子。
    """
    假 = tmp_path / "model-schema.json"
    假.write_text(json.dumps({"version": 99}), encoding="utf-8")
    assert model_mod.读形状版本(假) == 99, "读的不是文件里的那个数"


def test_a_broken_rule_file_is_an_error(tmp_path) -> None:
    """规则坏了要立刻知道——不拿默认值顶上（默认值就是第二份形状）。"""
    坏 = tmp_path / "model-schema.json"
    坏.write_text("{不是 JSON", encoding="utf-8")
    with pytest.raises(model_mod.ModelError):
        model_mod.读形状版本(坏)

    坏.write_text(json.dumps({"version": 0}), encoding="utf-8")
    with pytest.raises(model_mod.ModelError):
        model_mod.读形状版本(坏)

    坏.write_text(json.dumps({}), encoding="utf-8")
    with pytest.raises(model_mod.ModelError):
        model_mod.读形状版本(坏)


def test_a_missing_rule_file_is_an_error(tmp_path) -> None:
    """读不到规则文件也是硬错误——不拿写死的号顶上。"""
    with pytest.raises(model_mod.ModelError):
        model_mod.读形状版本(tmp_path / "不存在的.json")
