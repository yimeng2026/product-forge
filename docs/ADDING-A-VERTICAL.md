# 新增一个行业垂直

平台负责契约校验、规则评估、证据、门禁、报告和打包。行业垂直只负责本行业的计算：把输入变成产物，把规则变成可执行的检查。

本文以 `verticals/furniture` 为参照，说明一个垂直要提供什么。

## 目录

```
verticals/<name>/
  __init__.py            导出 get_vertical()
  vertical.py            实现 Vertical 接口，编排阶段
  contracts/<契约名>/<版本>.json
  rules/<规则包>.yaml
  samples/<样例输入>.json
  ...                    本行业的模型、工艺引擎、评估器、产物渲染
```

在 `verticals/__init__.py` 的 `VERTICALS` 里登记名字，并让 `verticals.<name>.get_vertical()` 返回实例。

## 契约

每个契约是一个 JSON Schema 文件，路径为 `contracts/<契约名>/<版本>.json`，引用写作 `<契约名>@<版本>`。

- 输入契约：声明输入的结构。输入 JSON 必须带 `contract` 字段，写明它符合哪个版本。
- 阶段产物契约：声明每个阶段输出的结构。

建议用 `additionalProperties: false`，让 AI 生成的输入里多出来的字段被直接拒绝。引用完整性（某个 id 是否存在）JSON Schema 查不了，由垂直自己的代码检查。

## Vertical 接口

```python
from pathlib import Path

from core.pipeline import RunContext, Stage
from core.reporting import ReportSection
from core.rules import Evaluator


class MyVertical:
    name = "my-industry"          # 输入 JSON 的 vertical 字段
    version = "1.0.0"
    title = "我的行业"
    input_contract = "design.my-industry@1.0.0"
    contract_directory = Path(__file__).parent / "contracts"
    default_rule_pack = Path(__file__).parent / "rules" / "my-rules.yaml"

    def stages(self) -> list[Stage]: ...

    def rule_evaluators(self) -> dict[str, Evaluator]: ...

    def report_sections(self, ctx: RunContext) -> list[ReportSection]: ...


def get_vertical() -> MyVertical:
    return MyVertical()
```

## 阶段

```python
from core.evidence import KIND_INVARIANT, passed
from core.pipeline import RunContext, Stage, StageOutput


def stage_process(ctx: RunContext) -> StageOutput:
    items = my_engine.process(ctx.design, ctx.design["process"])
    checks = [passed("INV_MY_ACCOUNTING", KIND_INVARIANT, "件数与输入一致", measured={"items": len(items)})]
    artifact = ctx.write_artifact("items.csv", "items", "text/csv", render_csv(items))
    return StageOutput(
        data=items,                                   # 供后续阶段和规则使用
        checks=checks,                                # 本阶段的不变量
        artifacts=[artifact],
        contract_data={"items": [item.to_dict() for item in items]},  # 用于契约校验的可序列化视图
    )


STAGES = [
    Stage("process", "工艺处理", "items", stage_process, "items.my-industry@1.0.0"),
]
```

- `produces` 是产物写入 `ctx.data` 的键名，后续阶段用 `ctx.require("items")` 取用。
- `contract_data` 缺省时直接用 `data`。
- 阶段里自己写的检查用 `passed`、`failed`、`not_verified` 构造，类型填 `KIND_INVARIANT`。
- 前一个阶段出现 error 级 FAIL 或产物不符合契约时，后续阶段不会执行，它们的检查记为 NOT_VERIFIED。

## 工艺、几何与成本引擎

`core.geometry` 定义了三个结构化接口，实现类不需要继承：

| 接口 | 方法 | 职责 |
|---|---|---|
| `ProcessEngine` | `process(design, params)` | 把设计分解为可制造件，并附上加工特征 |
| `Nester` | `nest(parts, sheets, options)` | 把可制造件排到板材上 |
| `CostModel` | `cost(design, panels, nesting)` | 计算用料与报价 |

平台自带 `GuillotineNester`（两段式断头锯排版）和 `check_no_overlap`、`check_inside_sheet`、`check_sheet_area_balance` 三个排版校验。行业如果不涉及板材排版，可以不用。

尺寸只在一个地方计算，其余阶段从它的结果派生，校验也读同一份数据。

### 复用 `core.fab`

三个输出能力放在 `core/fab`，新垂直直接调用，不必重写：

| 模块 | 用途 |
|---|---|
| `core.fab.dxf` | AutoCAD R12 ASCII DXF 写出器（POLYLINE / LINE / CIRCLE / TEXT），毫米单位，图层可自定义 |
| `core.fab.word` | A4 的 `WordDocument`：标题、段落、表格（可指定列宽）、图片、分节 |
| `core.fab.images` | 中文字体解析、PNG 编码、板材排版图、目录缩略图、图片网格拼接 |
| `core.fab.nesting` | 把矩形件的排版输入交给 `GuillotineNester`，并把结果转成报告/图片共用的字典 |
| `core.fab.svg` | 排版的 SVG 总览 |

`core.fab.nesting.to_dict` 需要传入本垂直的契约 id（会写进 `contract` 字段）。钣金、石材、标识、包装四个垂直把排版间距叫 `spacing_mm`，转换后要把 `kerf_mm` 改名。

家具垂直早于 `core.fab` 实现，自带一套渲染代码；新垂直请复用 `core.fab`，不要再复制一份。

### 可参考的垂直

| 垂直 | 适合参考的部分 |
|---|---|
| `verticals/furniture` | 板件分解、开孔、封边、板材排版与 HTML 报告 |
| `verticals/sheetmetal` | 折弯展开、孔位平移到展开坐标、CUT/BEND/HOLES 分层 |
| `verticals/stone` | 面积与边缘米数计价、开孔边距、CUT/EDGE/HOLE 分层 |
| `verticals/signage` | 折弯余量与扣除、雕刻/UV/LED 槽、CUT/ENGRAVE/HOLES/LABEL 分层 |
| `verticals/packaging` | 多品类展开（RSC/盘式/平面/展架/信封）、压痕线、CUT/CREASE/PRINT/LABEL 分层 |
| `verticals/wooddoor` | 多部件单件（门套三根型材）、封边边、五金孔、玻璃洞/百叶槽、CUT/EDGE/HOLES/GROOVE/LABEL 分层 |
| `verticals/metalceiling` | 四面折边展开、冲孔阵列、涂层面积、龙骨/吊件、CUT/BEND/HOLES/LABEL 分层 |
| `verticals/switchgear` | 柜体多面板下料、元件目录与排布、门板开孔、铜排载流量/温升、电气间隙、接地与母线支撑、CUT/BEND/HOLES/LABEL 分层 |
| `verticals/labfurniture` | 台面与柜体双材料、水电孔、水槽、通风柜面风速与管道风速、层板承重、CUT/EDGE/HOLES/LABEL 分层 |
| `verticals/flooring` | 片数与损耗反算、企口/锁扣与板厚比例、含水率与耐磨层、拼花长宽比、CUT/GROOVE/EDGE/LABEL 分层 |
| `verticals/exhibition` | 多材料用量（板材/型材/亚克力/喷绘/LED）、拆装模块、连接件与防火等级、灯箱功率/温升、地台挠度、CUT/HOLES/LABEL 分层 |
| `verticals/officefurniture` | 板材+钢件+布艺+型材混合拆件、桌下净空、32 mm 系统孔、层板承载、防倾倒、CUT/EDGE/HOLES/LABEL 分层 |
| `verticals/hospitalityfurniture` | 板件/饰面/人造石/不锈钢多材料部件、贴面面积、盆孔防水、行李架简支梁挠度、阻燃与耐磨、CUT/EDGE/HOLES/LABEL 分层 |
| `verticals/aluminum` | 型材切割清单（长度/角度/数量/用途）、玻璃配置、抗风压挠度、开启扇与五金、排水孔、CUT/HOLES/LABEL 分层 |
| `verticals/solarmount` | 截面表与荷载组合、弯矩/应力/挠度、立柱稳定、基础抗倾覆、镀锌面积、切割清单、CUT/HOLES/LABEL 分层 |
| `verticals/medicalfurniture` | 板件/不锈钢/人造石/型材多材料部件、承重查表、人机高度、洁净缝、水电孔与池孔、圆角、CUT/EDGE/HOLES/LABEL 分层 |
| `verticals/seniorfurniture` | 环保板/防潮板/人造石/铝型材部件、圆角、扶手规格与简支梁挠度、台面高度、防夹间隙、开门力、CUT/EDGE/HOLES/LABEL 分层 |

标识、包装、木门、金属吊顶、电气成套、实验室家具、地板、展陈、办公家具、酒店家具、铝型材门窗、光伏支架、医疗家具与养老家具都是“输入尺寸 → 展开图 → 排版 → 按面积/米数/工时报价”的闭环，新增类似行业时可以直接照这几个垂直的结构写：`model.py` 放材料与单件，`process.py` 只做一次展开计算，`nesting.py`、`costing.py`、`rules.py`、`checks.py`、`dxf.py`、`document.py`、`generator.py` 各自复用同一份展开结果。如果一个单件由多块下料部件组成（例如门套的两根立梃加一根上槛，或配电柜的前门/侧板/顶底板/安装板），在 `model.py` 里用 `Part` 表示，并让排版、DXF 与校验都遍历 `parts`；如果一个单件用多种材料（例如实验室家具的台面与柜体、展台的木板/型材/亚克力/喷绘/LED、办公家具的板材/钢件/布艺、医疗家具的板材/不锈钢/人造石），让 `Part` 记住 `material_id` 或按材料建 `Usage`，排版按材料分板、报价按材料分行。型材类行业（门窗、支架）不进排版，改为在 `model.py` 里记录切割长度、角度、数量与用途，由 `artifacts.py` 输出切割清单 CSV。

## 规则包

规则包是 YAML 或 JSON，必须符合 `rulepack@1.0.0` 契约：

```yaml
contract: rulepack@1.0.0
id: my-rules
version: 1.0.0
vertical: my-industry
title: 我的行业规则
rules:
  - id: MAX_WEIGHT
    title: 单件重量上限
    severity: error        # error 阻断交付；warning、info 只记录
    enabled: true          # false 时该规则记为 SKIPPED
    threshold: 25
    unit: kg
    applies_to: item
    explain: >-
      单件超过 25 kg 时人工搬运困难，需要改用机械搬运或拆分。
```

| 字段 | 必填 | 说明 |
|---|---|---|
| `id` | 是 | 大写字母、数字、下划线；包内唯一 |
| `title` | 是 | 一句话标题 |
| `severity` | 是 | `error`、`warning` 或 `info` |
| `enabled` | 是 | 是否启用 |
| `threshold` | 是 | 阈值，可以是数、布尔、字符串、数组或对象 |
| `explain` | 是 | 解释：这条规则为什么存在 |
| `unit`、`applies_to` | 否 | 单位和适用对象 |

规则包是数据，随仓库版本化。改动后请提升 `version`：证据同时记录版本和文件内容的 sha256。

## 规则评估器

规则包决定查什么、阈值多少、多严重；评估器决定怎么查。评估器以规则 id 为键注册：

```python
from core.evidence import FAIL, PASS
from core.rules import Rule, RuleContext, RuleOutcome


def max_weight(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    (items,) = ctx.require("items")
    limit = float(rule.threshold)
    offenders = [item.id for item in items if item.weight > limit]
    measured = {"max_weight_kg": max(item.weight for item in items)}
    if offenders:
        return RuleOutcome(FAIL, f"{len(offenders)} 件超过 {limit:g} kg", measured, {"offenders": offenders})
    return RuleOutcome(PASS, f"最重 {measured['max_weight_kg']:g} kg，不超过 {limit:g} kg", measured)


RULE_EVALUATORS = {"MAX_WEIGHT": max_weight}
```

评估器只能返回 PASS、FAIL 或 NOT_VERIFIED。下列情况由引擎统一记为 NOT_VERIFIED，不会冒充通过：

- 规则包里有规则，但垂直没有注册对应的评估器；
- 评估器抛出异常；
- `ctx.require` 的前置产物缺失。

## 报告章节

平台自动渲染标题、运行信息、证据明细和产物清单。垂直补充本行业的章节：

```python
from core.reporting import ReportSection, table


def report_sections(ctx: RunContext) -> list[ReportSection]:
    if "items" not in ctx.data:
        return [ReportSection("items", "清单", '<p class="note">未生成：前置阶段未通过。</p>')]
    rows = [[item.id, item.name, item.weight] for item in ctx.data["items"]]
    return [ReportSection("items", "清单", table(["编号", "名称", "重量 kg"], rows))]
```

`table` 会转义单元格内容；需要嵌入已转义的 HTML 时用 `core.reporting.RawHTML`。

## 交付文档（可选）

垂直可以实现 `document(ctx, evidence)`，在判定之后、报告之前生成一份随包交付的文档，例如 Word：

```python
from core.pipeline import Document, RunContext


def document(ctx: RunContext, evidence: Mapping[str, Any]) -> Document | None:
    return Document(name="product.docx", role="document", media_type="application/…", content=build_docx(ctx, evidence))
```

`evidence` 是判定后的证据快照，包含全部检查项和各阶段产物的摘要。返回的文档与其他产物一样登记进证据、清单和交付包。生成失败时门禁记 `gate:document` 未通过，整次运行判为 FAIL 且不打包；返回 `None` 表示不生成文档。

## 规格生成器与总目录（可选）

垂直可以实现下面三个方法，平台据此提供 `forge generate`、`forge catalog`，以及批量索引和总目录里的品类、尺寸、缩略图：

```python
def generate(self, count: int, seed: int) -> list[tuple[str, dict]]: ...
    # 返回（文件名, 设计）；同一个种子必须逐字节可复现

def summarize(self, design: Mapping[str, Any], name: str) -> Mapping[str, str]: ...
    # 返回 {"category": 品类, "size": 尺寸}，name 是规格文件名

def thumbnail(self, design: Mapping[str, Any], *, width: int = 420) -> bytes: ...
    # 返回 PNG 字节，用作总目录的缩略图
```

- `generate` 要保证生成的每个规格都能通过本垂直的规则校验。推荐在生成器里直接调用真实规则包自检，只有无 error 级失败才接受候选：

```python
def design_passes(design) -> tuple[bool, str]:
    try:
        parts = MyProcessEngine().process(design)
    except DesignError as exc:
        return False, str(exc)
    checks = RuleEngine(RULE_EVALUATORS).evaluate(
        load_rule_pack(_HERE / "rules" / "my-dfm.yaml", registry),
        RuleContext(design=design, data={"parts": parts}),
    )
    bad = [c for c in checks if c.status == FAIL and c.severity == ERROR]
    return (False, bad[0].message) if bad else (True, "")
```

  这样生成器、批量运行和测试用的是同一套判据，不会出现“生成通过、批量失败”。
- `summarize` 在批量运行和生成总目录时各调用一次，`thumbnail` 在生成总目录时调用；垂直没有实现时，目录里用“—”占位。
- `thumbnail` 生成失败（例如缺中文字体）时总目录直接报错，不会输出方框。

## 平台自动做的事

- 校验输入契约和每个阶段的产物契约，记录为 `contract` 类检查。
- 执行规则包里的每条规则，记录为 `rule` 类检查，并核对每条规则恰好有一条结果。
- 生成 `evidence.json` 和 `report.html`。
- 判定为 PASS 时生成 `manifest.json` 和 `delivery.zip`；否则不打包。
- 重新运行时把旧证据标记为 STALE 并撤下旧产物。

## 检查清单

- [ ] 输入契约和每个阶段的产物契约已编写，并通过 `ContractRegistry` 加载。
- [ ] `pyproject.toml` 的 `packages` 与 `package-data` 已加入新垂直（`contracts/`、`rules/`、`samples/`）。
- [ ] `verticals/__init__.py` 的 `VERTICALS` 已加入新垂直名，`forge` 才能通过 `--vertical` 找到它。
- [ ] 阶段只从一个地方计算尺寸，后续阶段和校验复用同一份数据。
- [ ] 规则包里的每条规则都有评估器，或明确预期为 NOT_VERIFIED。
- [ ] 每条规则的 `explain` 写清了理由。
- [ ] 不变量覆盖：账目一致、几何不重叠、用料与金额守恒。
- [ ] 样例输入能用一条 `forge run` 命令生成全部产物。
- [ ] （可选）交付文档在判定后生成，生成失败时运行不会冒充通过。
- [ ] （可选）规格生成器对同一个种子可复现，生成的规格全部通过规则校验。
- [ ] 测试覆盖规则、分解、几何、守恒和证据时效性。
