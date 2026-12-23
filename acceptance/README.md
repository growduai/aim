# 验收 —— 本仓自己验自己（aim / 人物形象仓）

> **原则**：**一条命令**——本仓小，模块之间又共用同一份 `model.json`，
> 拆开跑没有意义。
> 本仓只验自己，不验别的仓。

> **这份「验收」就是测试，没有第二条独立判定路径。**
> `acceptance/` 下只有这份 README，§一 那 29 行里，第 1 行是全套，**后面 28 行就是 28 个 pytest 文件**
> ——没有另一套脚本、另一份清单或另一个人写的判据在独立地判同一件事。
> 这是**设计事实**，不是缺口：本仓的判据都写在 `tests/` 里，
> 验收矩阵的作用是**把「哪条命令验什么、期望多少条」写下来**，
> 好让数字漂了有人看得见。它**不提供**「测试自己写错了」这层保护——
> 那要靠另一条独立路径，本仓没有。
>
> **「有人看得见」现在是真的有人看着**：
> `tests/test_acceptance_numbers.py` 断言这张表里的**条数**跟仓里
> 实际**收集**到的条数一致（`pytest --collect-only`，只收集、不执行）。
> 加了一条用例没改表，回归就红。

---

## 一、命令与 Expected

**两套数字都是实测的**（2026-12-23，素材齐的那一列在本机真跑过一遍）：

- **CI·无素材**：把 `models/<slug>/assets/` 挪走再跑一遍，量出真的 skip 数
  ——`320 passed / 19 skipped`；
- **本机·素材齐**：素材在位时真跑——`339 passed / 0 skipped`。

**两套数字**：**本机**跑 `./aim assets build` 把素材生成到本地之后，
素材相关的用例**真跑**；**CI** 上没有素材（素材不入库），那些用例**跳过**。
两套都绿——skip 不是错，是「这个文件在不在」那几问。

| # | 命令 | 跑的是什么 | Expected（本机·素材齐） | Expected（CI·无素材） |
| --- | --- | --- | --- | --- |
| 1 | `python3 -m pytest tests/ -q` | **全套**：模型形状、字体、形象、人格、品牌片、素材入库、**通用性**、**体检逐项结果**、**能力目录**、**运行信封**、**路径只有一处出处** | **339 passed / 0 skipped** | **320 passed / 19 skipped** |
| 2 | `python3 -m pytest tests/test_model.py -q` | 模型契约：形状校验、相对路径基准、`schema` 涨版、**不猜用哪个人**、底板配色、**音色参数的区间** | 26 passed | 26 passed |
| 3 | `python3 -m pytest tests/test_build_model.py -q` | 收拢确认结论：保留原值、不编身份、坏形状不写、**核心流程（草稿 → model）走通**、**仓里那份实例是工具产出的** | 11 passed | 11 passed |
| 4 | `python3 -m pytest tests/test_fonts.py -q` | 字体解析：族名解析、缺字探针、hinting 关掉 | 7 passed | 7 passed |
| 5 | `python3 -m pytest tests/test_voice.py -q` | 音色：替换表、多音字规则、参数取自模型 | 8 passed | 8 passed |
| 6 | `python3 -m pytest tests/test_character.py -q` | 形象：眼镜规格 ↔ 规范 ↔ prompt、素材位置跟模型一致 | 10 passed | 10 passed |
| 7 | `python3 -m pytest tests/test_persona.py -q` | 人格：一整段文字、关键词列表已退休、规范 ↔ 模型一致 | 7 passed | 7 passed |
| 8 | `python3 -m pytest tests/test_brand.py -q` | 品牌片：字体出处与缺字守卫、文案与**底板配色**取自模型、**音轨一定有**（成品混音 → 旁白 → 等长静音） | 19 passed | 19 passed |
| 9 | `python3 -m pytest tests/test_assets_are_tracked.py -q` | 素材入库：用户素材不入库、内置字体与授权台账要入库 | 11 passed | 11 passed |
| 10 | `python3 -m pytest tests/test_brand_scripts.py -q` | 品牌片脚本：脚本只引用模型里声明的素材 | 10 passed | 10 passed |
| 11 | `python3 -m pytest tests/test_character_assets.py -q` | 形象素材：立绘 / 头像在不在、是不是模型说的那份 | 7 passed | 2 passed / 5 skipped |
| 12 | `python3 -m pytest tests/test_clear_badge.py -q` | 「无标牌」徽章：素材在不在、规格对不对 | 8 passed | 2 passed / 6 skipped |
| 13 | `python3 -m pytest tests/test_glasses_assets.py -q` | 眼镜素材：**脸上真有那副眼镜**（色度判据）、是不是模型说的那份 | 4 passed | 4 skipped |
| 14 | `python3 -m pytest tests/test_stamp_badge.py -q` | 印章徽章：素材在不在、规格对不对、**盖不上要报错** | 17 passed | 14 passed / 3 skipped |
| 15 | `python3 -m pytest tests/test_no_hardcoded_person.py -q` | **通用性**：代码里不许写死任何一个人（从模型反推） | 2 passed | 2 passed |
| 16 | `python3 -m pytest tests/test_person_swap.py -q` | **通用性**：换一个完全不同的人，整套流程必须跑得通 | 7 passed | 7 passed |
| 17 | `python3 -m pytest tests/test_cli.py -q` | **入口**：每条脚本都要会答 `--help`；**每条入口脚本都得进命令表**；**`./aim` 得有可执行位**（git 记 100755）。条数跟**带 `__main__` 的脚本数**与**命令表条数**一起变（2026-12-07 摘掉 `brand fix-plates` 那条死命令后是 37，2026-12-11 加上体检的 JSON 形态与版本号两批用例后是 41，2026-12-23 加上「生成原型图」与「裁头像」两条命令后是 45） | 45 passed | 45 passed |
| 18 | `python3 -m pytest tests/test_docs.py -q` | **文档**：仓内相对链接不许断；教程不许没了 | 10 passed | 10 passed |
| 19 | `python3 -m pytest tests/test_assets_build.py -q` | **素材回路**：步序、链跟 CLI 同一套实现、**缺东西别花钱**、**路径只有一个出处**、**没品牌词就不算做完** | 16 passed | 15 passed / 1 skipped |
| 20 | `python3 -m pytest tests/test_model_shape_rules.py -q` | **形状规则**：`rules/model-schema.json` 在且 `version` 是正整数；`SCHEMA_VERSION` 等于文件里的值；**读的是文件不是写死的数**（换一份规则文件读出来的版本就跟着换）；规则坏了/不在要报错 | 5 passed | 5 passed |
| 21 | `python3 -m pytest tests/test_doctor_json.py -q` | **体检·机器读**：每条结果带 `rule_id` / `severity` / `status` / `evidence` / `remediation`；**默认文本那份字节不变**；契约读不了 exit 2 | 11 passed | 11 passed |
| 22 | `python3 -m pytest tests/test_doctor_contract_fields.py -q` | **体检·契约段**：软缺项（空 = 还没定）**只报不挡**；空字段在 JSON 里报出来，**文本那份不出现** | 42 passed | 42 passed |
| 23 | `python3 -m pytest tests/test_model_path_safety.py -q` | **路径安全**：路径不许越出 `model.json` 所在目录；**`person` 跟目录名一样** | 11 passed | 11 passed |
| 24 | `python3 -m pytest tests/test_paths.py -q` | **路径只有一处出处**：素材路径全从 `aimkit/paths.py` 出；没有悬着的 helper | 8 passed | 8 passed |
| 25 | `python3 -m pytest tests/test_acceptance_numbers.py -q` | **验收数字不许漂**：这张表的条数 == 仓里实际收集到的条数 | 7 passed | 7 passed |
| 26 | `python3 -m pytest tests/test_capabilities.py -q` | **能力目录**：`capabilities --json` 是命令表的视图不是手抄（往表里塞假的，目录跟着变）；每条能力带全契约字段、`command` 指到的脚本真在；门面答 `--json` **不依赖模型**（目录是只读视图，要指着模型才能看目录，体检就变成了先装这个人）；**契约四格的词汇是闭集、信封只收 `approval: none`、耗额度的如实标 `once` + `quota`** | 10 passed | 10 passed |
| 27 | `python3 -m pytest tests/test_run.py -q` | **运行信封**：`aim run --request/--result`——请求坏了也交 `usage` 结果；**aim 的码是它自己那份**（doctor 的 `1` 是体检结论，信封说 ok、码原样、结论在 `report`；`2` 契约读不了才是 precondition）；严进（schema/engine/键/参数）；**生成类不收信封**（耗额度的动作不给一键入口）；目录的 `run` 标志与适配表一致；**信封的输入名读命令表**（改表反向验） | 12 passed | 12 passed |
| 28 | `python3 -m pytest tests/test_generate_source.py -q` | **原型图生成**：prompt 全部来自模型（外观 / 人格 / 眼镜规格），**没声明眼镜一个字都不提**；铭牌要求留白（章是后面用真实字体盖的）；`--print-prompt` **不联网不耗额度**；产出落到 model.json 声明的位置 | 5 passed | 5 passed |
| 29 | `python3 -m pytest tests/test_make_avatar.py -q` | **落版头像**：从立绘裁出**正方形**头像；裁的是**头**不是身体；产出**不是全透明的** | 3 passed | 3 passed |

**每条命令都在仓根跑。**

**CI 上那 19 条 skip 全是同一件事：素材不在本机。**
立绘、姿态图、徽章这些**生成素材**要联网、要消耗额度（见 §三），
所以 CI 里没有。跳过的只是「这个文件在不在」那几问——**被测的代码都跑了**。
每条 skip 都带一句原因，不静默跳过。

**本机跑 `./aim assets build` 把素材生成出来，那 19 条就全变真跑**
（320 + 19 = 339 passed / 0 skipped）。见 [`docs/本地素材回路.md`](../docs/本地素材回路.md)。

**守卫看的是「条数」，不是「passed / skipped 的拆分」。**
拆分是**机器状态**：素材生成出来了，那 19 条 skip 就变成 pass——
把机器状态写进守卫，守卫就会在别人机器上假红。
**条数**（一个文件一共收集到几条）跟机器状态无关，所以拿它当口径；
两列之间的换算（素材齐 = CI 的 passed + skipped）另有一条用例盯着。

### 跑之前：内置字体要在

```bash
python3 scripts/install_font.py
python3 scripts/install_font.py --check
```

CI 里是同一条。**字体不在，缺字探针就没有判据**——
那几条守卫要么跳过、要么红成「系统里根本没有这个族」。

---

## 二、实测数字

| 项 | 实测 |
| --- | --- |
| `model.json` 大小 | 4860 字节 |
| 模型分段 | `schema` `person` `identity` `voice` `look` `persona` `brand` `assets` `look_spec`（9 段） |
| `brand` 段键数 | 18（含 `backgrounds` 与 `colors`） |
| `assets` 段键数 | 5（`source` `mascot` `mascot_plain` `avatar` `pose_sheet`） |
| 内置字体 cmap | 7546 个码位（GB 2312-80 全集 7445 + 可打印 ASCII 95 + 6 个标准外字符） |
| GB 2312-80 全集 | 7445 个字符，**缺 0 个** |
| 字体子集三面 | 3.35 / 3.44 / 3.32 MiB（上限 5 MiB） |

**契约那四行是 2026-12-11 复核的，字体那三行是 2026-12-07 复核的。**
前四行**有守卫盯着**（`tests/test_acceptance_numbers.py`）：
改了 `model.json` 而数字没改，回归就红。
**字体那三行守不了**——它们得**重建字体子集**才量得出来，
重建会改仓里的产物（那不是「看一眼」的代价）；那三行靠人盯。

---

## 三、明确不做的验收

- ❌ **素材生成流程的端到端**（`generate_character.py` / `render_brand.py`）——
  它们要 mcode-tools CLI、消耗生成额度、还要真素材在场。
  CI 里**跑不了**，也不该跑。
- ❌ **样例视频的时长/画面验收**——样例视频不入库（使用者的东西）。
- ❌ **「全套测试合跑一遍」之外的重复收集**——本仓只有一条命令。

---

## 四、CI

| 工作流 | 跑什么 |
| --- | --- |
| `.github/workflows/aim.yml` | 装内置字体 → 跑 `python3 -m pytest tests/ -q` |

**本仓不 checkout 别的仓**——它不依赖任何别的仓。

**CI 用 runner 自带的系统 Python**（ubuntu-24.04 上是 3.12），
**不装 `actions/setup-python`**——那会把 `python3` 换成 toolcache 里的另一个
Python，而 apt 的 `python3-cairo` 进的是系统 Python，两个不是一个：
`import cairo` 失败 → 退到 pip 源码编译 pycairo → runner 上没有 cairo 的
开发头文件 → 编译失败 → 整条工作流红。
（2026-11-25 实测踩过；工作流里那条注释写着同样的事。）
