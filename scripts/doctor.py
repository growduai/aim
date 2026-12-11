#!/usr/bin/env python3
"""体检：这个人的契约与素材齐不齐。

**为什么要有这个。** 契约坏了是硬错误（脚本直接报错退出）；
**素材缺失不是错误**——降级照做，画面照样出得来，但没人知道少了什么。
`doctor` 就是把「缺了什么」单独报出来的那条路。

它**只报告，不改**：体检不是修复，`--fix` 不该存在——
「素材不见了」的原因是多样的（没生成 / 路径写错 / 素材在别的机器上），
自作主张地补一个空文件，只会把问题盖住。

用法：
  python3 scripts/doctor.py                # 体检当前这个人
  python3 scripts/doctor.py <model.json>   # 体检指定的人
  python3 scripts/doctor.py --format json  # 机器读的逐项结果

退出码：齐了是 0，缺东西是 1（坏契约是 2）。

## 两种输出，一种口径

`--format text`（缺省）是给人看的，**逐字不变**——下游（v-people 平台）
在解析这份文本，改一个字就是跨仓炸。

`--format json` 是给机器看的：每条检查一条结果
（`rule_id` / `severity` / `status` / `evidence` / `remediation`）。
**同一套判据，两种呈现**——文本里的一行，JSON 里就是一条结果。

## severity 与 status 怎么读

- `severity`：**这条挡不挡**。`error` = 挡住「齐了」（退出码 1）；
  `warning` = 只报，不影响退出码。
  注意这跟「契约坏了没有」不是一回事——契约坏了是**退出码 2**。
- `status`：`pass`（齐了）/ `fail`（缺了）/ `unknown`（判不了，
  比如这条契约不在本仓布局里，那个约定套不上）。

**没有第四种 status**：要么齐了，要么缺了，要么判不了。

## 契约段的软缺项为什么只在 JSON 里

`identity` / `look` / `persona` / `brand` 的文字字段**空 = 还没定**，
不是错误。它们**只报不挡**（`severity: warning`）。

文本输出里没有它们——**逐字不变**是硬要求（下游在解析文本）。
要看得加 `--format json`。
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

AIM_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AIM_ROOT))

from aimkit import fonts  # noqa: E402
from aimkit import look as look_spec  # noqa: E402
from aimkit import model as model_mod  # noqa: E402
from aimkit import paths as aim_paths  # noqa: E402
from aimkit import version as version_mod  # noqa: E402

OK = "  ok  "
MISS = "  --  "

#: 契约段的软缺项：**空 = 还没定，不是错误**。
#:
#: 下游（v-people 平台）判的是**同一套**——**跨仓零 import**，两边各判
#: 各的，所以判据得写成一样的：**字符串去空白后为空即缺**。
#:
#: **只报不挡**：`severity=warning`，不影响退出码。
#:
#: `look_spec.vest_color` 与 `look_spec.headset` **不在这张表里**——
#: 它们归「形象规格」那组判（判据一样：空即缺），而那两条本来就挡着
#: 退出码（既有口径，本轮不动）。一处事实只报一次。
SOFT_FIELDS: tuple[tuple[str, tuple[str, ...], str], ...] = (
    ("aim.doctor.identity.name", ("identity", "name"), "站名"),
    ("aim.doctor.identity.role", ("identity", "role"), "角色"),
    ("aim.doctor.identity.positioning", ("identity", "positioning"), "定位"),
    ("aim.doctor.identity.audience", ("identity", "audience"), "受众"),
    ("aim.doctor.look.description", ("look",), "外观描述"),
    ("aim.doctor.persona.text", ("persona",), "人格"),
    ("aim.doctor.brand.token", ("brand", "token"), "品牌词"),
    ("aim.doctor.brand.tagline", ("brand", "tagline"), "标语"),
    ("aim.doctor.brand.site", ("brand", "site"), "落版"),
)


@dataclass(frozen=True)
class Result:
    """一条检查的结果。

    `line` 是**文本模式打印的那一行**（JSON 里不带它——JSON 带的
    是 `evidence` 与 `remediation`，机器读那两个）。
    """

    rule_id: str
    severity: str
    status: str
    evidence: str
    remediation: str
    line: str = ""

    def as_json(self) -> dict:
        """JSON 里的样子——**只有约定的五个键**。"""
        return {
            "rule_id": self.rule_id,
            "severity": self.severity,
            "status": self.status,
            "evidence": self.evidence,
            "remediation": self.remediation,
        }


@dataclass
class Report:
    """一次体检的全部结果。

    `sections` 是**文本模式逐段渲染**的（标题 + 行）。
    `soft` 是契约段的软缺项——**只在 JSON 里**（文本要逐字不变）。
    """

    person: str
    model_path: str
    schema: object
    sections: list[tuple[str, list[Result]]] = field(default_factory=list)
    soft: list[Result] = field(default_factory=list)

    def results(self) -> list[Result]:
        """全部结果（段里的 + 软缺项的），顺序 = 报的顺序。"""
        out: list[Result] = []
        for _, items in self.sections:
            out.extend(items)
        out.extend(self.soft)
        return out

    def blocking(self) -> int:
        """挡着「齐了」的几处——退出码 1 的依据。

        **只看 severity=error 且 status=fail 的**：软缺项（warning）
        只报，不挡。
        """
        return sum(
            1 for r in self.results()
            if r.severity == "error" and r.status == "fail"
        )


def _check_assets(model: model_mod.Model) -> list[Result]:
    """素材段声明的文件——在不在。"""
    results: list[Result] = []
    if not model.assets:
        results.append(Result(
            rule_id="aim.doctor.assets.declared",
            severity="error",
            status="fail",
            evidence=f"assets 段一个素材都没声明（{model.base}）",
            remediation=("在 model.json 的 assets 段写上素材的相对路径，"
                         "或先跑 ./aim assets build 生成出来再体检"),
            line=f"{MISS}一个都没声明",
        ))
        return results
    for key in sorted(model.assets):
        path = model.asset(key)
        if path is None:
            results.append(Result(
                rule_id=f"aim.doctor.assets.{key}",
                severity="error",
                status="fail",
                evidence=f"assets.{key} 没写路径",
                remediation=f"把 assets.{key} 的路径补上（相对 model.json 所在目录）",
                line=f"{MISS}{key}：没声明路径",
            ))
        elif path.exists():
            results.append(Result(
                rule_id=f"aim.doctor.assets.{key}",
                severity="error",
                status="pass",
                evidence=f"assets.{key} → {path}（在）",
                remediation="",
                line=f"{OK}{key}：{path.name}",
            ))
        else:
            results.append(Result(
                rule_id=f"aim.doctor.assets.{key}",
                severity="error",
                status="fail",
                evidence=f"assets.{key} → {path}（不在）",
                remediation=f"跑 ./aim assets build 生成它，或把 assets.{key} 改成实际路径",
                line=f"{MISS}{key}：{path} 不在",
            ))
    return results


def _check_brand(model: model_mod.Model) -> list[Result]:
    """品牌片要用的那些文件——在不在。"""
    results: list[Result] = []
    for kind, name in (("clips", "intro"), ("clips", "outro"),
                        ("audio", "intro"), ("audio", "outro")):
        path = model.brand_file(kind, name)
        label = f"{kind}.{name}"
        if path is None:
            results.append(Result(
                rule_id=f"aim.doctor.brand.{kind}.{name}",
                severity="error",
                status="fail",
                evidence=f"brand.{label} 没声明",
                remediation=f"把 brand.{label} 的路径补上（相对 model.json 所在目录）",
                line=f"{MISS}{label}：没声明",
            ))
        elif path.exists():
            results.append(Result(
                rule_id=f"aim.doctor.brand.{kind}.{name}",
                severity="error",
                status="pass",
                evidence=f"brand.{label} → {path}（在）",
                remediation="",
                line=f"{OK}{label}：{path.name}",
            ))
        else:
            results.append(Result(
                rule_id=f"aim.doctor.brand.{kind}.{name}",
                severity="error",
                status="fail",
                evidence=f"brand.{label} → {path}（不在）",
                remediation=f"跑 ./aim brand render 生成它，或把 brand.{label} 改成实际路径",
                line=f"{MISS}{label}：{path} 不在",
            ))
    windows = model.brand_file("windows")
    if windows is None:
        results.append(Result(
            rule_id="aim.doctor.brand.windows",
            severity="error",
            status="fail",
            evidence="brand.windows 没声明",
            remediation="把 brand.windows 补上（配乐窗口文件，相对 model.json 所在目录）",
            line=f"{MISS}windows：没声明",
        ))
    elif windows.exists():
        results.append(Result(
            rule_id="aim.doctor.brand.windows",
            severity="error",
            status="pass",
            evidence=f"brand.windows → {windows}（在）",
            remediation="",
            line=f"{OK}windows：{windows.name}",
        ))
    else:
        results.append(Result(
            rule_id="aim.doctor.brand.windows",
            severity="error",
            status="fail",
            evidence=f"brand.windows → {windows}（不在）",
            remediation="把 brand.windows 指到实际存在的配乐窗口文件上",
            line=f"{MISS}windows：{windows} 不在",
        ))
    return results


def _check_look(model: model_mod.Model) -> list[Result]:
    """形象规格——**定了没有**。空 = 还没定，不是错误。"""
    results: list[Result] = []
    style = look_spec.glasses_style(model)
    color = look_spec.glasses_color(model)
    if style or color:
        results.append(Result(
            rule_id="aim.doctor.look.glasses",
            severity="warning",
            status="pass",
            evidence=f"look_spec.glasses：{style or '（没写款式）'} / "
                     f"{color or '（没写颜色）'}",
            remediation="",
            line=f"{OK}眼镜：{style or '（没写款式）'} / {color or '（没写颜色）'}",
        ))
    else:
        results.append(Result(
            rule_id="aim.doctor.look.glasses",
            severity="warning",
            status="pass",
            evidence="look_spec.glasses 没声明 → 这个人不戴眼镜（加眼镜流程会跳过）",
            remediation="",
            line=f"{MISS}眼镜：没声明 → 这个人不戴眼镜（加眼镜流程会跳过）",
        ))
    for label, value, key in (
            ("衣服主色", look_spec.vest_color(model), "vest_color"),
            ("胸口图标色", model.look_spec.get("badge_icon_color", ""),
             "badge_icon_color"),
            ("铭牌字色", model.look_spec.get("badge_text_color", ""),
             "badge_text_color"),
            ("耳麦", look_spec.headset(model), "headset")):
        if value:
            results.append(Result(
                rule_id=f"aim.doctor.look.{key}",
                severity="error",
                status="pass",
                evidence=f"look_spec.{key}：{value}",
                remediation="",
                line=f"{OK}{label}：{value}",
            ))
        else:
            results.append(Result(
                rule_id=f"aim.doctor.look.{key}",
                severity="error",
                status="fail",
                evidence=f"look_spec.{key} 还没定",
                remediation=f"在 model.json 的 look_spec.{key} 里定下来（空 = 还没定）",
                line=f"{MISS}{label}：还没定",
            ))
    return results


def _check_backgrounds(model: model_mod.Model) -> list[Result]:
    """品牌片两张背景的生成 prompt——定了没有。"""
    results: list[Result] = []
    for which in ("intro", "outro"):
        prompt = model.background_prompt(which)
        if prompt:
            results.append(Result(
                rule_id=f"aim.doctor.brand.backgrounds.{which}",
                severity="error",
                status="pass",
                evidence=f"brand.backgrounds.{which}：prompt 已定（{len(prompt)} 字）",
                remediation="",
                line=f"{OK}{which}：prompt 已定（{len(prompt)} 字）",
            ))
        else:
            results.append(Result(
                rule_id=f"aim.doctor.brand.backgrounds.{which}",
                severity="error",
                status="fail",
                evidence=f"brand.backgrounds.{which} 没写 prompt",
                remediation=f"在 model.json 的 brand.backgrounds.{which} 里写下生成 prompt",
                line=f"{MISS}{which}：prompt 还没定（生成脚本会拒绝出货）",
            ))
    return results


def _check_colours(model: model_mod.Model) -> list[Result]:
    """品牌片底板的配色——定了没有。空 = 还没定（渲染退回中性色）。"""
    results: list[Result] = []
    for which, label in (("deep", "深色"), ("light", "浅色")):
        value = model.brand_colour(which)
        if value:
            results.append(Result(
                rule_id=f"aim.doctor.brand.colors.{which}",
                severity="error",
                status="pass",
                evidence=f"brand.colors.{which}：{value}",
                remediation="",
                line=f"{OK}{label}：{value}",
            ))
        else:
            results.append(Result(
                rule_id=f"aim.doctor.brand.colors.{which}",
                severity="error",
                status="fail",
                evidence=f"brand.colors.{which} 还没定",
                remediation=f"在 model.json 的 brand.colors.{which} 里写下 #RRGGBB 颜色",
                line=f"{MISS}{label}：还没定（渲染退回中性色）",
            ))
    return results


def _check_fonts() -> list[Result]:
    """内置字体——装没装。缺了文字就是乱码。"""
    family = fonts.font_family()
    if fonts.family_resolves(family):
        return [Result(
            rule_id="aim.doctor.font.family",
            severity="error",
            status="pass",
            evidence=f"字体族：{family}（装了）",
            remediation="",
            line=f"{OK}字体族：{family}",
        )]
    return [Result(
        rule_id="aim.doctor.font.family",
        severity="error",
        status="fail",
        evidence=f"字体族 {family} 没装",
        remediation="装它：python3 scripts/install_font.py",
        line=f"{MISS}字体族 {family} 没装 —— 装它：python3 scripts/install_font.py",
    )]


def _check_voice(model: model_mod.Model) -> list[Result]:
    """音色参数——**在不在区间里**。

    越界的值在**载入时**就已经是硬错误（退出码 2，契约读不了），
    所以这里只可能是 `pass`——但把它列出来，JSON 里的读者能看见
    这个人的音高与语速是多少、落在哪个区间里。
    """
    voice = model.voice or {}
    pitch = voice.get("pitch")
    speed = voice.get("speed")
    low, high = model_mod.PITCH_RANGE
    slow, fast = model_mod.SPEED_RANGE
    return [
        Result(
            rule_id="aim.doctor.voice.voice_id",
            severity="warning",
            status="pass" if str(voice.get("voice_id", "")).strip() else "fail",
            evidence=f"voice.voice_id：{voice.get('voice_id') or '（空）'}",
            remediation="" if str(voice.get("voice_id", "")).strip()
            else "在 model.json 的 voice.voice_id 里写下音色 id",
        ),
        Result(
            rule_id="aim.doctor.voice.pitch",
            severity="warning",
            status="pass" if pitch is not None else "unknown",
            evidence=f"voice.pitch：{pitch if pitch is not None else '（还没定）'}"
                     f"（区间 [{low:g}, {high:g}] 半音）",
            remediation="" if pitch is not None
            else "在 model.json 的 voice.pitch 里写下音高（半音）",
        ),
        Result(
            rule_id="aim.doctor.voice.speed",
            severity="warning",
            status="pass" if speed is not None else "unknown",
            evidence=f"voice.speed：{speed if speed is not None else '（还没定）'}"
                     f"（区间 [{slow:g}, {fast:g}] 倍率）",
            remediation="" if speed is not None
            else "在 model.json 的 voice.speed 里写下语速（倍率）",
        ),
    ]


def _check_person(model: model_mod.Model) -> Result:
    """`person` 与目录名一致吗。

    **本仓布局**（`models/<slug>/model.json`）里 `person` 就是目录名；
    别处导出的契约（平台导出到 `data/works/model.json`）套不上这个
    约定——**判不了**，报 `unknown`，不猜。
    """
    base = model.base
    try:
        in_layout = base.resolve().parent == aim_paths.MODELS_DIR.resolve()
    except OSError:
        in_layout = False
    if not in_layout:
        return Result(
            rule_id="aim.doctor.contract.person",
            severity="warning",
            status="unknown",
            evidence=f"契约不在本仓布局里（{base}）——「person = 目录名」"
                     f"这条约定套不上，判不了",
            remediation="若这份契约该在本仓的 models/<slug>/ 下，把目录名改成 person",
        )
    if model.person == base.name:
        return Result(
            rule_id="aim.doctor.contract.person",
            severity="warning",
            status="pass",
            evidence=f"person={model.person}，目录名也是 {base.name}——一致",
            remediation="",
        )
    return Result(
        rule_id="aim.doctor.contract.person",
        severity="warning",
        status="fail",
        evidence=f"person={model.person}，目录名是 {base.name}——不一致",
        remediation=f"把目录改名成 {model.person}/，或把契约里的 person 改成 {base.name}",
    )


def _soft_results(model: model_mod.Model) -> list[Result]:
    """契约段的软缺项——**只报不挡**。

    判据：字符串去空白后为空即缺（与下游判的是同一套）。
    """
    results: list[Result] = []
    for rule_id, path, label in SOFT_FIELDS:
        value: object = model.raw
        for key in path:
            value = value.get(key) if isinstance(value, dict) else None
        text = value.strip() if isinstance(value, str) else ""
        dotted = ".".join(path)
        if text:
            results.append(Result(
                rule_id=rule_id,
                severity="warning",
                status="pass",
                evidence=f"{dotted}：{text[:40]}{'…' if len(text) > 40 else ''}",
                remediation="",
            ))
        else:
            results.append(Result(
                rule_id=rule_id,
                severity="warning",
                status="fail",
                evidence=f"{dotted} 是空的——{label}还没定",
                remediation=f"在 model.json 的 {dotted} 里写下{label}"
                            f"（空 = 还没定，不是错误；但成片会缺东西）",
            ))
    return results


def _build_report(model: model_mod.Model) -> Report:
    """把这个人跑一遍所有检查。"""
    return Report(
        person=model.person,
        model_path=str(model.path),
        schema=model.raw.get("schema"),
        sections=[
            ("素材", _check_assets(model)),
            ("品牌片", _check_brand(model)),
            ("形象规格", _check_look(model)),
            ("背景", _check_backgrounds(model)),
            ("底板配色", _check_colours(model)),
            ("字体", _check_fonts()),
        ],
        soft=[_check_person(model)] + _check_voice(model) + _soft_results(model),
    )


def _render_text(report: Report) -> str:
    """文本模式的输出——**逐字不变**（下游在解析它）。"""
    lines = [f"人：{report.person}（{report.model_path}）",
             f"schema：{report.schema}", ""]
    for title, results in report.sections:
        lines.append(title)
        for result in results:
            lines.append(result.line)
        lines.append("")
    missing = report.blocking()
    if missing:
        lines.append(f"缺 {missing} 处。缺素材不是错误（渲染会降级），但成片会缺东西。")
    else:
        lines.append("齐了。")
    return "\n".join(lines)


def _render_json(report: Report, exit_code: int) -> str:
    """机器读的输出——逐项结果。

    **退出码只表达「有没有挡着」**，逐项结果全在这儿，谁也不许丢。
    """
    results = report.results()
    statuses = {"pass": 0, "fail": 0, "unknown": 0}
    for result in results:
        statuses[result.status] = statuses.get(result.status, 0) + 1
    payload = {
        "tool": "aim doctor",
        "aim_version": version_mod.version(),
        "person": report.person,
        "model": report.model_path,
        "schema": report.schema,
        "exit_code": exit_code,
        "summary": {
            "total": len(results),
            "status": statuses,
            # 挡着「齐了」的几处——退出码 1 的依据（软缺项不挡）。
            "blocking": report.blocking(),
        },
        "results": [r.as_json() for r in results],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=("体检：这个人的契约与素材齐不齐。\n"
                     "**只报告，不改**——素材不见了的原因是多样的，"
                     "自作主张补一个空文件只会把问题盖住。"))
    parser.add_argument("model", nargs="?",
                        help="体检哪一份 model.json（缺省 = 仓里那唯一的一个）")
    parser.add_argument("--format", choices=("text", "json"), default="text",
                        help=("输出的格式。text（缺省）给人看，逐字不变；"
                              "json 给机器看：每条检查一条结果"
                              "（rule_id / severity / status / evidence / remediation）"))
    args = parser.parse_args(argv)

    try:
        model = model_mod.load(args.model or None)
    except model_mod.ModelError as exc:
        if args.format == "json":
            payload = {
                "tool": "aim doctor",
                "aim_version": version_mod.version(),
                "person": None,
                "model": args.model,
                "schema": None,
                "exit_code": 2,
                "summary": {"total": 1, "status": {"pass": 0, "fail": 1,
                                                   "unknown": 0},
                            "blocking": 1},
                "results": [{
                    "rule_id": "aim.doctor.contract.unreadable",
                    "severity": "error",
                    "status": "fail",
                    "evidence": str(exc),
                    "remediation": ("照着上面的提示改 model.json；"
                                    "契约坏了不降级，改好再体检"),
                }],
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(f"契约读不了：{exc}", file=sys.stderr)
        return 2

    report = _build_report(model)
    missing = report.blocking()
    exit_code = 1 if missing else 0

    if args.format == "json":
        print(_render_json(report, exit_code))
    else:
        print(_render_text(report))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
