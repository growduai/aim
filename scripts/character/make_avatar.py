#!/usr/bin/env python3
"""从立绘裁出**落版头像**（`model.json` 的 `assets.avatar`）。

**为什么要这一步**：落版（片尾那一块）要有一枚圆形头像。
以前头像只有两条来路：使用者自己放一张，或者没有——**没有生成路径**。
而落版那一块是「这个人是谁」的落点，空着不像话。

**它不联网、不消耗额度**：立绘（`assets.mascot`）已经有了，
头像就是**从立绘上裁下来的一块**——同一个角色，同一套配色。

**裁的是脸**：按**主体的包围盒**算，不写死坐标——
换人、换姿势都不用改这里。规则是「取主体上半身里居中的一块正方形」，
侧边留一点余量（耳朵那一圈要留住），上下留到胸口那块铭牌。

用法：
    python3 scripts/character/make_avatar.py              # 产出默认头像
    python3 scripts/character/make_avatar.py --size 512   # 换个边长
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))          # aim 仓根
from aimkit import model as model_mod  # noqa: E402
from aimkit import paths as aim_paths  # noqa: E402

_MODEL = model_mod.load()
SLUG = _MODEL.person
CHAR_DIR = aim_paths.character_dir(SLUG)

#: 头像的默认边长（落版上是个直径一百多像素的圆，512 足够）。
DEFAULT_SIZE = 512

#: 取景规则：**主体宽度**的这么多（耳朵那一圈要留住，别切太紧）。
WIDTH_RATIO = 0.80

#: 取景规则：**主体高度**的这么多（取到胸口那块铭牌那一带）。
HEIGHT_RATIO = 0.68


def crop_head(source: Path, size: int = DEFAULT_SIZE) -> Image.Image:
    """从立绘里裁出一张正方形的头像。"""
    image = Image.open(source).convert("RGBA")
    bbox = image.getbbox()
    if bbox is None:
        raise ValueError(f"立绘是空的：{source}")

    left, top, right, bottom = bbox
    subject_w = right - left
    subject_h = bottom - top

    # 正方形的边长：取两个比例里的**小者**——宁可窄一点，
    # 也不要切到主体之外（切出去的部分是透明，落版上是个缺口）。
    side = int(min(subject_w * WIDTH_RATIO, subject_h * HEIGHT_RATIO))
    centre_x = (left + right) // 2
    x0 = max(left, centre_x - side // 2)
    y0 = top

    crop = image.crop((x0, y0, x0 + side, y0 + side))
    return crop.resize((size, size), Image.LANCZOS)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="从立绘裁出落版头像（本地裁剪，不联网、不耗额度）。")
    parser.add_argument("--size", type=int, default=DEFAULT_SIZE,
                        help=f"头像边长（默认 {DEFAULT_SIZE}）")
    parser.add_argument("--source", default=None,
                        help="从哪张立绘裁（默认取 model.json 的 assets.mascot）")
    parser.add_argument("--out", default=None,
                        help="写到哪（默认取 model.json 的 assets.avatar）")
    args = parser.parse_args(argv)

    source = Path(args.source) if args.source else _MODEL.asset("mascot")
    target = Path(args.out) if args.out else _MODEL.asset("avatar")
    if source is None or not source.is_file():
        print(f"立绘不在：{source}——先生成立绘再裁头像", file=sys.stderr)
        return 1
    if target is None:
        print("model.json 的 assets.avatar 没写——不知道头像该放哪",
              file=sys.stderr)
        return 1

    crop_head(source, args.size).save(target)
    print(f"  → {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
