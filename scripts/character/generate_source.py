#!/usr/bin/env python3
"""生成**形象原型参考图**（`model.json` 的 `assets.source`）。

**为什么要有这一步**：形象生成链（`generate_character.py`）以原型参考图
「图1」为唯一原型——没有它，整条链**硬停**（`docs/本地素材回路.md` §3.5）：
跑下去只是白花钱。

原型图原本是**使用者的素材**（自己的原画/照片）。那份东西丢了、
换机器了、没入库——**链就断在这儿**。

所以这一步把「原型图」变成**可再生的**：按 `model.json` 里已经写着的
外观事实（`look` / `persona` / `look_spec`）**从文字生成一张原型图**，
放到 `assets.source` 声明的位置，链就能接着跑。

**它不是「重新画一个人」**：外观全部来自模型——
- `look`：这个人的外观散文（皮肤、配色、马甲、胸口图标）；
- `look_spec`：结构化的那几样（眼镜款式与颜色、耳麦）；
- `persona`：气质（冷静克制、工程师、秩序感……）。

**代价要说清楚**：这一步**消耗生成额度**，而且**生成出来的原型与使用者的
原画不是同一个东西**——它是从文字复原的近似，不是原稿。用它跑出来的形象
要**目视验收**才算数。

用法：
  python3 scripts/character/generate_source.py            # 生成（消耗额度）
  python3 scripts/character/generate_source.py --print-prompt   # 只看 prompt
  python3 scripts/character/generate_source.py --out <路径>     # 写到别处
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _mcode import call, download  # noqa: E402  同目录脚本
from _persona import persona_prompt  # noqa: E402  人格气质唯一来源

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))          # aim 仓根
from aimkit import look as look_spec  # noqa: E402  形象规格唯一来源
from aimkit import model as model_mod  # noqa: E402

_MODEL = model_mod.load()
SLUG = _MODEL.person
LOOK = _MODEL.look or "3D 卡通风格的拟人化角色"
BRAND_NAME = _MODEL.brand.get("name", "")

#: 原型图默认落到 `assets.source` 声明的位置——**路径的出处只有一处**。
SOURCE_IMAGE = _MODEL.asset("source")

GLASSES_COLOR = look_spec.glasses_color(_MODEL)
GLASSES_STYLE = look_spec.glasses_style(_MODEL)
HAS_GLASSES = look_spec.has_glasses(_MODEL)


def _identity_sentence() -> str:
    """身份那一句——**只写模型里有的**。"""
    bits: list[str] = []
    role = (_MODEL.identity.get("role") or "").strip()
    positioning = (_MODEL.identity.get("positioning") or "").strip()
    if role:
        bits.append(f"定位是「{role}」")
    if positioning:
        bits.append(f"人设是「{positioning}」")
    tail = ("，" + "、".join(bits)) if bits else ""
    return f"角色设定：一位拟人化角色「{BRAND_NAME}」{tail}。"


def _glasses_block() -> str:
    """眼镜那一段。没声明眼镜 = 不戴，**一个字都不提**。"""
    if not HAS_GLASSES:
        return ""
    return f"""眼镜（必须戴）：
- 戴一副{GLASSES_STYLE}眼镜，镜框颜色 {GLASSES_COLOR}，框条纤细规整，镜片带极小圆角
- 镜片完全透明，能清楚看到眼睛，不要镜片反光、不要镜片变色、不要墨镜遮眼
- 眼镜架在两只眼睛上，佩戴位置与角度自然"""


def build_prompt() -> str:
    """原型图的 prompt。**逐条来自 model.json**。"""
    return f"""生成一张专业的产品级角色原型图（character reference sheet）。

{_identity_sentence()}

{persona_prompt()}

角色外观（严格照此执行，不要自由发挥）：
{look_spec.appearance_prompt(_MODEL)}
- 胸前别一块横向长方形的**白色小铭牌**（保持空白纯白，绝对不要任何文字或类似文字的图案）

{_glasses_block()}

画面要求：
- 整体为**正面坐姿**、**白色纯净背景** (#FFFFFF)，无投影或极淡的接触阴影
- 柔和均匀的棚拍打光，无强反光
- 主体居中，留出充足白边，适合后续做二次合成与局部抠图
- 右侧留一小块空白区域用于后续叠加文字
- 造型干净、克制，不要拟人化过度（不要人类表情、不要多余肢体）
- **不要任何文字标签、边框、说明文字、字母或数字**——除胸口那块空白白铭牌外，画面上一个字都不许有

风格：干净的 3D 卡通渲染，产品级质感，类似现代科技品牌的吉祥物设计。"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=("按 model.json 的外观事实生成形象原型参考图。"
                     "**会消耗生成额度**——prompt 全部从 model.json 读。"))
    parser.add_argument("--print-prompt", action="store_true",
                        help="只打印 prompt，不生成（不消耗额度）")
    parser.add_argument("--out", default=None,
                        help="写到别处（默认写 assets.source 声明的位置）")
    args = parser.parse_args(argv)

    prompt = build_prompt()
    if args.print_prompt:
        print(prompt)
        return 0

    target = Path(args.out).expanduser() if args.out else SOURCE_IMAGE
    if target is None:
        print("model.json 的 assets.source 没写——不知道原型图该放哪",
              file=sys.stderr)
        return 1

    print(f"生成形象原型（{SLUG}）…")
    res = call("connector__matrix__generate_image", {"requests": [{
        "prompt": prompt,
        "aspect_ratio": "1:1", "area": "2K", "output_format": "png",
        "output_file": target.name, "n": 1,
    }]})
    items = res.get("success_items") or []
    if not items:
        print(f"生成失败：{res}", file=sys.stderr)
        return 1
    target.parent.mkdir(parents=True, exist_ok=True)
    download(items[0]["node_id"], target)
    print(f"  → {target}")
    print("下一步：./aim assets build --from \"character generate\"")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
