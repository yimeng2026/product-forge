# product-forge

[![CI](https://github.com/yimeng2026/product-forge/actions/workflows/ci.yml/badge.svg)](https://github.com/yimeng2026/product-forge/actions/workflows/ci.yml)

把 AI 产物变成可验证、可交付产品的通用平台。

AI 能快速生成设计、方案和代码，但生成物本身不可信：不知道它是否符合约束、能不能制造、算得对不对。product-forge 在 AI 产物和交付之间加了一层平台：

- **语义契约**：输入和每一步产物都用带版本的 JSON Schema 约束。
- **可版本化规则包**：每条规则有 id、阈值、严重度、解释，可以单独启停。
- **证据与门禁**：每次运行生成 `evidence.json`；没验证的记 NOT_VERIFIED，过期的记 STALE，只有判定通过才打包交付。
- **行业垂直**：把平台能力落到具体行业。目前有十七个：板式家具（`verticals/furniture`）、钣金（`verticals/sheetmetal`）、石材/玻璃（`verticals/stone`）、标识/亚克力（`verticals/signage`）、包装/纸箱（`verticals/packaging`）、木门/定制门（`verticals/wooddoor`）、金属吊顶/墙面（`verticals/metalceiling`）、电气成套/配电柜（`verticals/switchgear`）、实验室家具（`verticals/labfurniture`）、地板/木饰面（`verticals/flooring`）、展陈/展台（`verticals/exhibition`）、办公家具（`verticals/officefurniture`）、酒店家具（`verticals/hospitalityfurniture`）、铝型材/门窗（`verticals/aluminum`）、光伏支架（`verticals/solarmount`）、医疗家具（`verticals/medicalfurniture`）、养老家具（`verticals/seniorfurniture`），都跑通了端到端闭环。

仓库是 monorepo：`core/` 放平台能力，`verticals/<行业>/` 放行业垂直。设计思路借鉴了 ai-revit-refactored 的“单一几何真相”和“证据门禁”，代码为独立实现。

## 快速开始

需要 Python 3.10 及以上。

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# 一条命令：从样例设计生成全部产物、证据与交付包
forge run verticals/furniture/samples/wardrobe.json --out out/wardrobe

# 复核证据是否仍然有效
forge verify out/wardrobe

# 批量：处理目录下全部规格，每个产品一个子目录，并生成汇总索引
forge batch verticals/furniture/samples --out out/batch

# 生成 100 个规格 → 批量产出 → 总目录 → 打包全部 Word
forge generate --count 100 --seed 20261215 --out out/specs
forge batch out/specs --out out/batch100 --jobs 4
forge catalog out/batch100
forge pack-docs out/batch100 --out out/batch100/product-docs-100.zip

# 换行业：先指定垂直，再照常批量
forge generate --vertical sheetmetal --count 50 --seed 20261216 --out out/cross
forge generate --vertical stone --count 50 --seed 20261216 --out out/cross
forge batch out/cross --out out/cross-out --jobs 4
forge catalog out/cross-out
forge pack-docs out/cross-out --out out/cross-out/product-docs-100-crossindustry.zip

# 标识 50 + 包装 50：固定种子 20261218，一次批量 100 个全部 PASS
forge generate --vertical signage --count 50 --seed 20261218 --out out/sigpack-specs
forge generate --vertical packaging --count 50 --seed 20261218 --out out/sigpack-specs
forge batch out/sigpack-specs --out out/sigpack --jobs 4
forge catalog out/sigpack
forge pack-docs out/sigpack --out out/sigpack/product-docs-100-signage-packaging.zip

# 木门 50 + 金属吊顶 50：固定种子 20261219，一次批量 100 个全部 PASS
forge generate --vertical wooddoor --count 50 --seed 20261219 --out out/wm-specs
forge generate --vertical metalceiling --count 50 --seed 20261219 --out out/wm-specs
forge batch out/wm-specs --out out/wm --jobs 4
forge catalog out/wm
forge pack-docs out/wm --out out/wm/product-docs-100-woodmetal.zip

# 电气成套 50 + 实验室家具 50：固定种子 20261220，一次批量 100 个全部 PASS
forge generate --vertical switchgear --count 50 --seed 20261220 --out out/sl-specs
forge generate --vertical labfurniture --count 50 --seed 20261220 --out out/sl-specs
forge batch out/sl-specs --out out/sl --jobs 4
forge catalog out/sl
forge pack-docs out/sl --out out/sl/product-docs-100-switchgear-lab.zip

# 地板 50 + 展陈 50：固定种子 20261221，一次批量 100 个全部 PASS
forge generate --vertical flooring --count 50 --seed 20261221 --out out/fe-specs
forge generate --vertical exhibition --count 50 --seed 20261221 --out out/fe-specs
forge batch out/fe-specs --out out/fe --jobs 4
forge catalog out/fe
forge pack-docs out/fe --out out/fe/product-docs-100-flooring-exhibition.zip

# 办公家具 50 + 酒店家具 50：固定种子 20261222，一次批量 100 个全部 PASS
forge generate --vertical officefurniture --count 50 --seed 20261222 --out out/oh-specs
forge generate --vertical hospitalityfurniture --count 50 --seed 20261222 --out out/oh-specs
forge batch out/oh-specs --out out/oh --jobs 4
forge catalog out/oh
forge pack-docs out/oh --out out/oh/product-docs-100-office-hospitality.zip

# 铝型材门窗 50 + 光伏支架 50：固定种子 20261223，一次批量 100 个全部 PASS
forge generate --vertical aluminum --count 50 --seed 20261223 --out out/as-specs
forge generate --vertical solarmount --count 50 --seed 20261223 --out out/as-specs
forge batch out/as-specs --out out/as --jobs 4
forge catalog out/as
forge pack-docs out/as --out out/as/product-docs-100-aluminum-solar.zip

# 医疗家具 50 + 养老家具 50：固定种子 20261224，一次批量 100 个全部 PASS
forge generate --vertical medicalfurniture --count 50 --seed 20261224 --out out/ms-specs
forge generate --vertical seniorfurniture --count 50 --seed 20261224 --out out/ms-specs
forge batch out/ms-specs --out out/ms --jobs 4
forge catalog out/ms
forge pack-docs out/ms --out out/ms/product-docs-100-medical-senior.zip

# 测试
pytest
```

不安装也可以在仓库根目录直接运行 `python -m core.cli run ...`（需要已安装 `jsonschema`、`PyYAML`、`python-docx` 和 `Pillow`）。

样例运行的结果：判定 PASS（32 项 PASS、1 项 SKIPPED），分解出 34 种板件共 45 件、217 个孔，排版用 13 张大板，报价总额 4,301.86 CNY。样例目录里另有书柜和书桌两套规格，`forge batch` 可以一次产出三套完整包。

### 产物

| 文件 | 内容 |
|---|---|
| `cutlist.csv` | 板件清单：下料尺寸、数量、纹理、封边、孔数（UTF-8 带 BOM，Excel 直接打开） |
| `nesting.json`、`nesting.svg` | 排版数据与排版图 |
| `S1.dxf`、`S2.dxf` … | 每张大板一个 DXF：轮廓与孔位分层，毫米单位 |
| `quote.json`、`quote.md` | 用料汇总与报价单 |
| `product.docx` | Word 交付文档：封面、概览、示意图、板件清单、BOM、排版图、成本、证据、DXF 清单 |
| `report.html` | 自包含的 HTML 报告，浏览器直接打开 |
| `evidence.json` | 本次运行的证据 |
| `manifest.json`、`delivery.zip` | 交付清单与交付包，仅判定 PASS 时生成 |

### 命令与退出码

| 命令 | 作用 |
|---|---|
| `forge run INPUT --out DIR [--rules PACK] [--vertical NAME]` | 运行流水线并生成全部产物 |
| `forge verify OUT_DIR [--input PATH] [--rules PACK]` | 复核输出目录中的证据 |
| `forge batch SPECS_DIR --out DIR [--rules PACK] [--vertical NAME] [--jobs N]` | 批量处理目录下的全部 JSON 规格 |
| `forge generate --count N --seed S --out DIR [--vertical NAME]` | 按品类生成可通过规则校验的规格 |
| `forge catalog BATCH_DIR` | 为批量产出生成总目录 |
| `forge pack-docs BATCH_DIR --out ZIP` | 把全部 `product.docx` 与总目录打成一个 zip |

| 退出码 | 含义 |
|---|---|
| 0 | PASS |
| 1 | FAIL |
| 2 | NOT_VERIFIED |
| 3 | STALE（仅 `verify`） |
| 4 | 用法或输入错误 |

`batch` 的退出码：0 全部成功；1 有运行出错或 FAIL；2 没有 FAIL 但有 NOT_VERIFIED。

## 证据语义

### evidence.json 记录什么

| 字段 | 含义 |
|---|---|
| `input` | 输入路径、sha256、字节数、契约 |
| `rule_pack` | 规则包 id、版本、sha256、启用与停用的条数 |
| `code` | git commit、工作树是否有未提交改动、平台源码指纹 |
| `created_at`、`run_id` | 运行时间（UTC）与运行编号 |
| `checks` | 每项检查的 id、类型、状态、严重度、结论、实测值、阈值、解释 |
| `artifacts` | 每个产物的 sha256，包括 `product.docx` 和每个 DXF |
| `verdict` | 本次运行的判定 |
| `freshness`、`stale` | 证据是否仍对应当前状态 |

### 检查的状态

| 状态 | 含义 |
|---|---|
| PASS | 检查实际执行且通过 |
| FAIL | 检查实际执行且未通过 |
| NOT_VERIFIED | 没有执行，或无法确认。不计为通过 |
| SKIPPED | 规则在规则包中被停用 |
| STALE | 证据已过期 |

### 判定

- 存在 error 级的 FAIL → `FAIL`
- 否则存在 error 级的 NOT_VERIFIED → `NOT_VERIFIED`
- 否则 → `PASS`

warning 和 info 级的问题只记录，不阻断交付。

### 时效性

证据只在生成那一刻有效。`forge verify` 对照当前状态复核四个维度：产物、输入、规则包、代码。

- 任一维度与证据不符 → `STALE`。
- 找不到文件、无法复核 → `NOT_VERIFIED`，不是 PASS。
- 全部相符 → `FRESH`。

重新运行时，上一轮的 `evidence.json` 会改名为 `evidence.stale.json` 并标记 STALE，它产出的文件和交付包一并撤下。新一轮如果中途失败，目录里不会留下有效的 `evidence.json`。

判定和时效要一起看：只有 `verdict` 为 PASS 且 `freshness` 为 FRESH 的证据才算通过。

### 交付门禁

只有判定为 PASS 才生成 `manifest.json` 和 `delivery.zip`。FAIL 或 NOT_VERIFIED 时仍会写出 `evidence.json` 和 `report.html` 供排查，但不打包，命令以非零退出码结束。

## 仓库结构

```
core/                      平台能力
  contracts/               带版本的 JSON Schema 注册与校验
  rules/                   规则包加载与规则引擎
  geometry/                二维排版原语、断头锯排版器、工艺/几何引擎接口
  fab/                     跨行业复用的 DXF 写出、Word 文档、图片与排版 SVG
  evidence/                证据模型、时效性、门禁
  delivery/                交付打包接口与 zip 打包器
  reporting/               HTML 报告
  pipeline/                流水线运行器、批量运行、总目录与垂直接口
  cli.py                   命令行入口
verticals/
  furniture/               板式家具
    contracts/             设计、板件清单、排版、报价四个契约
    rules/                 规则包 furniture-dfm.yaml
    samples/               样例设计 wardrobe.json、bookcase.json、desk.json
    process.py             板件分解、开孔、封边
    nesting.py             排版
    costing.py             用料与报价
    dxf.py                 排版结果导出 DXF
    document.py、images.py Word 交付文档与示意图
    generator.py           10 个品类的规格生成器
    rules.py、checks.py    规则评估器与不变量
  sheetmetal/              钣金（激光切割 + 折弯 + 焊接 + 喷粉）
    contracts/             设计、切割清单、排版、报价四个契约
    rules/                 规则包 sheetmetal-dfm.yaml
    model.py、process.py   展开计算（折弯余量/扣除）、孔位与切割长度
    costing.py             材料按张计重、工艺按工时
    dxf.py                 CUT / BEND / HOLES / LABEL 四层
  stone/                   石材/玻璃（台面、墙面、地砖等）
    contracts/             设计、单件清单、排版、报价四个契约
    rules/                 规则包 stone-dfm.yaml
    model.py、process.py   面积、边缘米数、开孔、倒角
    costing.py             面积 + 边缘米数 + 开孔个数 + 切割工时
    dxf.py                 CUT / EDGE / HOLE / LABEL 四层
  signage/                 标识/亚克力（发光字、灯箱、导视牌等）
    contracts/             设计、单件清单、排版、报价四个契约
    rules/                 规则包 signage-dfm.yaml
    model.py、process.py   折弯展开（折弯余量/扣除）、孔位、雕刻、UV、LED 槽
    costing.py             材料面积 + 切割/雕刻工时 + UV 面积 + LED 数量 + 折弯/粘接工时
    dxf.py                 CUT / ENGRAVE / HOLES / LABEL 四层
  packaging/               包装/纸箱（纸箱、彩盒、手提袋等）
    contracts/             设计、展开清单、排版、报价四个契约
    rules/                 规则包 packaging-dfm.yaml
    model.py、process.py   RSC/盘式/平面/展架/信封展开、压痕线、刀线与承重
    costing.py             纸板张数 + 印刷面积与色数 + 模切/压痕工时 + 粘箱工时
    dxf.py                 CUT / CREASE / PRINT / LABEL 四层
  wooddoor/                木门/定制门（平开门、防火门、门套等）
    contracts/             设计、下料清单、排版、报价四个契约
    rules/                 规则包 wooddoor-dfm.yaml
    model.py、process.py   门板与门套三根型材、封边边、五金孔、玻璃洞、芯材、百叶槽
    costing.py             面积 + 封边米数 + 五金套数 + 油漆面积 + 开料/CNC/钻孔/组装工时
    dxf.py                 CUT / EDGE / HOLES / GROOVE / LABEL 五层
  metalceiling/            金属吊顶/墙面（铝扣板、铝方通、铝单板、检修口等）
    contracts/             设计、下料清单、排版、报价四个契约
    rules/                 规则包 metalceiling-dfm.yaml
    model.py、process.py   折弯展开、四面折边、冲孔阵列、涂层面积与龙骨用量
    costing.py             面积 + 折边米数 + 孔数 + 涂层面积 + 龙骨/吊件 + 工时
    dxf.py                 CUT / BEND / HOLES / LABEL 四层
  switchgear/              电气成套/配电柜（动力柜、控制柜、变频柜、母线槽等）
    contracts/             设计、下料与元件清单、排版、报价四个契约
    rules/                 规则包 switchgear-dfm.yaml
    model.py、process.py   柜体七块板件、元件目录与排布、门板开孔、铜排重量/电阻/损耗/温升
    costing.py             板材面积 + 元件清单 + 铜排重量 + 线缆 + 切割/折弯/焊接/喷涂/装配/接线工时
    dxf.py                 CUT / BEND / HOLES / LABEL 四层
  labfurniture/            实验室家具（实验台、通风柜、药品柜、试剂架等）
    contracts/             设计、下料与排风清单、排版、报价四个契约
    rules/                 规则包 labfurniture-dfm.yaml
    model.py、process.py   台面/柜体双材料、部件、水电孔、水槽、视窗、面风速与管道风速
    costing.py             台面面积 + 柜体面积 + 封边 + 五金 + 风机/管道 + 开料/封边/CNC/焊接/装配工时
    dxf.py                 CUT / EDGE / HOLES / LABEL 四层
  flooring/                地板/木饰面（实木、强化、SPC、人字拼、踢脚线、踏步等）
    contracts/             设计、下料清单、排版、报价四个契约
    rules/                 规则包 flooring-dfm.yaml
    model.py、process.py   片数与损耗、企口/锁扣尺寸、含水率、耐磨层、拼花长宽比、踏步与踢脚线
    costing.py             板材面积 + 辅料（防潮垫/胶/踢脚线/扣条）+ 开料/开槽/封边/UV/倒角/铺装工时
    dxf.py                 CUT / GROOVE / EDGE / LABEL 四层
  exhibition/              展陈/展台（标准展位、特装展台、展柜、灯箱、地台等）
    contracts/             设计、下料与物料清单、排版、报价四个契约
    rules/                 规则包 exhibition-dfm.yaml
    model.py、process.py   多材料用量、拆装模块、连接件、防火等级、灯箱功率/温升、地台挠度
    costing.py             板材面积 + 铝型材米数 + 亚克力面积 + 喷绘面积 + LED 颗数 + 五金 + 工时
    dxf.py                 CUT / HOLES / LABEL 三层
  officefurniture/         办公家具（办公桌、工作站、屏风、文件柜、升降桌等）
    contracts/             设计、下料清单、排版、报价四个契约
    rules/                 规则包 officefurniture-dfm.yaml
    model.py、process.py   多材质拆件、桌下净空、走线孔、屏风模块、层板承载、32 mm 系统孔
    costing.py             板材面积 + 钢件重量 + 五金 + 布艺 + 型材米数 + 开料/封边/CNC/折弯/喷涂/组装工时
    dxf.py                 CUT / EDGE / HOLES / LABEL 四层
  hospitalityfurniture/    酒店家具（客房衣柜、床头柜、行李架、洗手台、酒柜等）
    contracts/             设计、下料与饰面清单、排版、报价四个契约
    rules/                 规则包 hospitalityfurniture-dfm.yaml
    model.py、process.py   多材料板件、饰面面积、人造石台面与盆孔、行李架简支梁挠度与承重
    costing.py             板材面积 + 饰面面积 + 五金 + 人造石 + 不锈钢重量 + 开料/封边/CNC/贴面/油漆/组装工时
    dxf.py                 CUT / EDGE / HOLES / LABEL 四层
  aluminum/                铝型材/门窗（平开窗、推拉窗、内开内倒、幕墙窗等）
    contracts/             设计、型材与玻璃清单、排版、报价四个契约
    rules/                 规则包 aluminum-dfm.yaml
    model.py、process.py   型材切割（长度/角度/用途）、玻璃配置、抗风压挠度、开启扇、五金与排水
    costing.py             型材米数/重量 + 玻璃面积 + 五金套数 + 角码/结构胶 + 切割/铣孔/组角/装配/五金工时
    dxf.py                 CUT / HOLES / LABEL 三层（玻璃与窗台板）
  solarmount/              光伏支架（屋顶/地面/车棚/跟踪、立柱、横梁、基础等）
    contracts/             设计、构件与连接件清单、排版、报价四个契约
    rules/                 规则包 solarmount-dfm.yaml
    model.py、process.py   构件下料、截面与荷载、弯矩/应力/挠度、立柱稳定、基础与镀锌面积
    costing.py             钢/铝重量 + 镀锌面积 + 连接件 + 混凝土 + 切割/冲孔/折弯/焊接/镀锌/组装工时
    dxf.py                 CUT / HOLES / LABEL 三层（连接板与底板）
  medicalfurniture/        医疗家具（护士站、治疗柜、药品柜、检验台、污物柜等）
    contracts/             设计、下料清单、排版、报价四个契约
    rules/                 规则包 medicalfurniture-dfm.yaml
    model.py、process.py   多材料部件、承重查表、人机高度、洁净缝、水电孔与池孔、圆角
    costing.py             板材面积 + 不锈钢面积/重量 + 人造石面积 + 五金 + 型材 + 开料/封边/CNC/折弯/焊接/组装工时
    dxf.py                 CUT / EDGE / HOLES / LABEL 四层
  seniorfurniture/         养老家具（适老衣柜、餐桌、浴室柜、护理台、扶手柜等）
    contracts/             设计、下料清单、排版、报价四个契约
    rules/                 规则包 seniorfurniture-dfm.yaml
    model.py、process.py   多材料部件、圆角、扶手规格与简支梁挠度、台面高度、防夹间隙、开门力
    costing.py             板材面积 + 人造石面积 + 铝合金米数 + 五金 + 开料/封边/CNC/组装工时
    dxf.py                 CUT / EDGE / HOLES / LABEL 四层
docs/ADDING-A-VERTICAL.md  新增行业的接口与规则包写法
tests/                     测试
```

## 家具垂直

### 输入

AI 可生成的设计 JSON，尺寸单位为 mm：

| 字段 | 内容 |
|---|---|
| `room` | 房间宽、深、高 |
| `cabinets` | 柜体：位置、尺寸、板材、层板数、门、抽屉 |
| `materials` | 板材：厚度、大板尺寸、是否有纹理、单价、密度 |
| `hardware` | 五金：用途、单价；滑轨长度、拉手孔距 |
| `edge_banding` | 封边：厚度、每米单价、各类板件的默认封边、损耗率 |
| `grain` | 纹理方向：门板和柜体是否要求顺纹 |
| `process` | 锯缝与大板四边的修边余量 |
| `pricing` | 加工费率、管理费率、毛利率、税率 |

完整定义见 `verticals/furniture/contracts/design.furniture/1.0.0.json`。

### 阶段

1. **板件分解**：把柜体分解为侧板、顶底板、背板、层板、门板、抽屉板件，并算出开孔和封边。
2. **排版**：把板件排到大板上，互不重叠，留出锯缝和余量，顺纹板件不旋转。
3. **用料与报价**：按板材汇总用料，逐项计算板材、封边、五金、加工、组装费用。

板件的下料尺寸只在分解阶段计算一次，排版、用料、报价、报告和校验都从同一份板件数据派生。

### 规则包

`verticals/furniture/rules/furniture-dfm.yaml` 共 16 条规则，默认启用 15 条：

| 规则 | 严重度 | 查什么 |
|---|---|---|
| `ROOM_FIT` | error | 柜体是否放得进房间 |
| `PANEL_MAX_LENGTH`、`PANEL_MAX_WIDTH` | error | 板件长边、短边是否超过大板尺寸 |
| `PANEL_MIN_SIZE` | error | 板件短边是否过小 |
| `SAW_KERF_MIN`、`TRIM_MARGIN_MIN` | error | 锯缝、修边余量是否过小 |
| `DOOR_MIN_WIDTH` | error | 门宽是否过窄 |
| `DOOR_HINGE_COUNT` | error | 铰链数量是否满足门高要求 |
| `HOLE_MIN_EDGE_DISTANCE` | error | 孔边距是否过小 |
| `EDGE_BAND_REQUIRED` | error | 外露边是否封边 |
| `DRAWER_SLIDE_LENGTH` | error | 抽屉盒深是否超过滑轨长度 |
| `DOOR_MAX_WEIGHT`、`SHELF_MAX_SPAN`、`HOLE_MAX_DEPTH_RATIO`、`SHEET_UTILIZATION_MIN` | warning | 门重、层板跨度、盲孔深度、板材利用率 |
| `SIDE_PANEL_MIN_THICKNESS` | warning | 侧板厚度（默认停用） |

### 排版模型

两段式断头锯排版：先沿大板长度方向开条，再在条内横截出各件。

- 余量：大板四边各留一圈，可用区为大板减去两倍余量。
- 锯缝：条与条之间、件与件之间各留一道锯缝。
- 纹理：顺纹板件保持长度方向沿大板长度方向；其余板件取较短边作为条宽。
- 面积分解：板件面积 + 锯缝面积 + 余料面积 + 修边余量 = 大板面积。

### DXF 导出

每张大板导出为一个 DXF 文件，文件名是大板编号（`S1.dxf`、`S2.dxf` …）。

- 格式：AutoCAD R12（AC1009），只用 POLYLINE、CIRCLE、TEXT 三种图元，兼容性最好。
- 单位：坐标为毫米。R12 没有标准单位字段，文件头用注释和 `$INSUNITS=4` 声明；导入时请选毫米。
- 视图：板件正面朝上的俯视图，方向与排版图一致。

| 图层 | 内容 |
|---|---|
| `SHEET` | 大板外轮廓 |
| `CUT_OUTLINE` | 板件轮廓，贯穿切割 |
| `DRILL_THRU_D{孔径}` | 通孔 |
| `DRILL_TOP_D{孔径}_DEPTH{深度}` | 盲孔，从上钻 |
| `DRILL_BOTTOM_D{孔径}_DEPTH{深度}` | 盲孔，从下钻 |
| `LABEL` | 板件编号文字 |

孔位坐标按板件自身的 (u, v) 映射到板件矩形上。DXF 画的是正面朝上的视图，板件的 (u, v) 如果本来是背面视图，会翻成正面视图。板件放不下编号时不标文字。

### Word 交付文档

每个交付包带一份 `product.docx`，A4 版式，内容依次为：

1. 封面：项目名、生成时间、运行编号、判定、规则包、代码 commit。
2. 产品概览：房间、柜体、板材、总量。
3. 装配与板件示意图：全部柜体的正视图，标注“示意图，非渲染效果图”。
4. 板件清单。
5. BOM 表：板材、封边、五金。
6. 排版图：每张大板一张，与 DXF 一一对应。
7. 成本拆分：逐项明细与合计。
8. 质量与证据摘要：判定、溯源信息、全部检查项。
9. DXF 文件清单：文件名、大板、板材、尺寸、板件数、图层、sha256。

图片用 Pillow 生成，PNG 格式，按 16 cm 宽插入，200 DPI。中文用系统里的中文字体绘制；找不到中文字体时运行直接失败（`gate:document` 记为未通过），不会输出方框。Linux 上需要先装字体，Debian/Ubuntu 执行 `apt-get install fonts-noto-cjk`；Windows 与 macOS 自带。

`product.docx` 和其他产物一样登记在 `evidence.json` 的 `artifacts` 里并记录 sha256，也进入 `manifest.json` 和 `delivery.zip`。

## 钣金垂直

输入契约 `design.sheetmetal@1.0.0`：材料（牌号 SPCC / SGCC / SUS304 / AL5052、板厚、板材尺寸、单价）、零件（主面宽高、折弯翻边、圆孔与腰形孔、焊接长度、表面处理）、工艺参数（激光割缝、排版间距、边料、切割速度、折弯工时、焊接速度）与计价参数。

### 展开计算

按 90° 折弯的常规公式计算，内半径 R、板厚 T、折弯角 θ：

- 折弯余量 `BA = θ·(R + 0.44T)`（θ 用弧度）
- 外补偿 `OSSB = R + T`
- 折弯扣除 `BD = 2·OSSB − BA`
- 展开尺寸 = 主面尺寸 + Σ(翻边高 − BD)

折弯线画在距该侧展开边 `h − OSSB` 的位置；孔位按主面偏移量平移到展开图坐标。

### 阶段与产物

| 阶段 | 产物 |
|---|---|
| `decompose` 展开与清单 | `cutlist.csv`（材料、板厚、展开尺寸、折弯线、焊接长度、表面处理、单重）、每个零件一张 `P1.dxf`… |
| `nest` 排版 | `nesting.json`、`nesting.svg`（展开件排在 2500×1250 的板上，割缝间距来自输入） |
| `cost` 用料与报价 | `quote.json`、`quote.md`（材料按张计重、切割/折弯/焊接按工时、喷粉按面积） |

DXF 为 AutoCAD R12，毫米单位，四个图层：`CUT`（展开轮廓）、`BEND`（折弯线）、`HOLES`（圆孔与腰形孔）、`LABEL`（零件编号与规格）。

规则包 `sheetmetal-dfm.yaml` 共 12 条，全部是可算的判据：展开尺寸放得进板材、折弯半径不小于牌号倍数、孔到折弯线净距、翻边高度下限、孔到板边净距、孔最小尺寸、孔间距、牌号与板厚区间、表面处理与材料兼容、激光割缝范围、排版间距范围（以上 error），以及焊缝占比提示（warning）。

### 样例与生成器

`verticals/sheetmetal/samples/cabinet.json` 是一个电气柜样例。生成器覆盖 10 个品类（电气柜、控制箱、机箱、支架、层板、外壳、面板、门板、框架、散热件），每个候选规格生成后都用真实规则包自检，只有无 error 级失败才输出，因此 `forge generate --vertical sheetmetal` 的产出必然能被 `forge batch` 接受。

## 石材/玻璃垂直

输入契约 `design.stone@1.0.0`：材料（花岗岩 / 大理石 / 石英石 / 玻璃，厚度 15 / 20 / 30 mm，板材尺寸、每平方米单价）、单件（宽高、边缘造型、哪些边磨边、倒角、矩形开孔与圆孔）、工艺参数（刀缝、排版间距、边料、切割速度、磨边与倒角工时）与计价参数。

单件的计算都是面积与米数：面积 = 宽 × 高，重量 = 面积 × 厚度 × 密度；磨边米数按磨边边的实际长度累加；开孔按矩形周长与圆周长计入切割长度。

### 阶段与产物

| 阶段 | 产物 |
|---|---|
| `decompose` 拆图与清单 | `cutlist.csv`（材料、厚度、尺寸、面积、边缘造型、磨边米数、开孔、倒角、单重）、每个单件一张 `P1.dxf`… |
| `nest` 排版 | `nesting.json`、`nesting.svg`（单件排在 3200×1600 的板上） |
| `cost` 用料与报价 | `quote.json`、`quote.md`（面积、边缘米数、开孔个数、倒角米数、切割工时） |

DXF 同样为 R12、毫米单位，四个图层：`CUT`（外轮廓）、`EDGE`（磨边边，CAM 侧据此排磨边工序）、`HOLE`（矩形开孔与圆孔）、`LABEL`（单件编号、厚度、造型）。

规则包 `stone-dfm.yaml` 共 9 条：单件尺寸放得进板材、板厚必须是常备规格、开孔到板边净距（石材 60 / 玻璃 40 mm）、开孔之间净距（大孔之间 100 / 70 mm，小圆孔 25 / 15 mm）、圆孔直径下限、边缘造型与厚度/材质匹配（bullnose ≥ 20 mm、ogee ≥ 30 mm、玻璃只做平边/直边/斜边）、倒角尺寸范围（2 mm 到板厚的 1/4）、刀缝范围、开孔面积占比提示（warning）。

### 样例与生成器

`verticals/stone/samples/countertop.json` 是一个台面样例。生成器覆盖 10 个品类（台面、浴室台、桌面、墙面、楼梯踏步、窗台、吧台、地砖、柱面、标识板），同样在生成时用真实规则包自检，开孔位置用拒绝采样保证边距与间距。

## 标识/亚克力垂直

输入契约 `design.signage@1.0.0`：材料（亚克力 3/5/8/10 mm、PVC 5/10 mm、铝塑板 3 mm、不锈钢 1.0/1.2 mm，板材尺寸与每平方米单价）、单件（主面宽高、字高与笔画、雕刻深度与路径长度、UV 面积、粘接长度、折弯翻边、圆孔、LED 槽）、工艺参数（激光割缝、排版间距、边料、切割/雕刻速度、UV 效率、折弯/粘接/LED 工时）与计价参数。

### 展开计算

90° 折弯按中性层系数 K=0.5 计算：

- 折弯余量 `BA = θ·(R + 0.5T)`，θ 用弧度
- 外补偿 `OSSB = R + T`
- 折弯扣除 `BD = 2·OSSB − BA`
- 展开尺寸 = 主面尺寸 + Σ(翻边高 − BD)

折弯线画在距该侧展开边 `h − OSSB` 的位置；孔位按主面偏移平移到展开图坐标。折弯高度必须大于 `R + T`，否则折弯线会落到展开图外。

### 阶段与产物

| 阶段 | 产物 |
|---|---|
| `decompose` 拆图与清单 | `cutlist.csv`（材料、板厚、展开尺寸、字高/笔画、雕刻深度、UV 面积、LED、粘接、单重）、每个单件一张 `P1.dxf`… |
| `nest` 排版 | `nesting.json`、`nesting.svg`（展开件排在 2440×1220 或 2500×1250 的板材上） |
| `cost` 用料与报价 | `quote.json`、`quote.md`（材料面积、切割/雕刻工时、UV 面积、LED 数量、折弯与粘接工时） |

DXF 为 AutoCAD R12、毫米单位，四个图层：`CUT`（展开轮廓）、`ENGRAVE`（雕刻区与 LED 槽）、`HOLES`（挂孔）、`LABEL`（编号与规格）。

规则包 `signage-dfm.yaml` 共 12 条：展开尺寸放得进板材、板厚为常备规格、最小字高、最小笔画宽度、孔边距、挂孔直径下限、雕刻深度不切穿、折弯半径下限、材料与工艺兼容、LED 槽宽深、排版间距范围、激光割缝范围，全部是 error 级可算判据。

### 样例与生成器

`verticals/signage/samples/lightbox.json` 是一个灯箱样例。生成器覆盖 10 个品类（发光字、灯箱、导视牌、门牌、展板、亚克力展示架、标识牌、字牌、台卡、吊牌），每个候选规格都用真实规则包自检，只有无 error 级失败才输出。

## 包装/纸箱垂直

输入契约 `design.packaging@1.0.0`：纸板（瓦楞 B/C/E 楞、牛皮纸、白卡纸、双铜纸，克重、厚度、纸板尺寸、每张价格）、单件（成品宽深高、粘口、摇盖/封口边、出血、压痕宽度、印刷色数与面积、堆码载荷）、工艺参数（模切刀缝、排版间距、边料、模切/压痕速度、印刷效率、粘箱工时）与计价参数。

### 展开计算

按品类推导展开图与压痕线：

| 品类 | 展开尺寸 | 压痕 |
|---|---|---|
| 纸箱、彩盒、手提袋、卡盒 | `2(W+D)+粘口` × `H+2 摇盖` | 4 条竖压痕 + 2 条横压痕 |
| 展示盒、托盘 | `W+2D` × `H+2D` | 2 条竖压痕 + 2 条横压痕 |
| 标签、内衬 | `W` × `H` | 无 |
| 纸展架 | `W` × `H+封口边` | 1 条横压痕 |
| 信封 | `W+2 封口边` × `H+封口边` | 2 竖 + 1 横 |

刀线长度按展开图周长计；压痕长度按每条压痕的实际长度累加；单重 = 展开面积 × 克重。承重用边压强度估算：`ECT × 箱底周长 × 0.04`，换算为 kg。

### 阶段与产物

| 阶段 | 产物 |
|---|---|
| `decompose` 展开与清单 | `cutlist.csv`（纸种、楞型、克重、展开尺寸、压痕数、刀线长、粘口、印刷、单重、承重）、每个单件一张 `P1.dxf`… |
| `nest` 排版 | `nesting.json`、`nesting.svg`（展开件排在 2400×1200 瓦楞纸板或 1000×700 卡纸上） |
| `cost` 用料与报价 | `quote.json`、`quote.md`（纸板张数、印刷面积与色数、模切/压痕工时、粘箱工时、制版调机） |

DXF 为 AutoCAD R12、毫米单位，四个图层：`CUT`（展开轮廓）、`CREASE`（压痕线）、`PRINT`（印刷区域）、`LABEL`（编号与纸板规格）。

规则包 `packaging-dfm.yaml` 共 12 条：展开尺寸放得进纸板、纸厚范围、克重范围、压痕间距、压痕宽度与纸厚匹配、模切刀缝、印刷出血、粘口宽度、楞型与品类匹配、堆码载荷不超过楞型承重、印刷面积不超过展开面积、排版间距范围，全部是 error 级可算判据。

### 样例与生成器

`verticals/packaging/samples/carton.json` 是一个纸箱样例。生成器覆盖 10 个品类（纸箱、彩盒、手提袋、展示盒、标签、内衬、托盘、纸展架、信封、卡盒），同样在生成时用真实规则包自检，堆码载荷按楞型承重上限反算。

## 木门/定制门垂直

输入契约 `design.wooddoor@1.0.0`：材料（实木 / 多层板 / MDF / 饰面板 / 防火板，门厚与板材尺寸、每平方米单价、密度）、单件（洞口或门板宽高、封边条厚度、封边边、铰链/锁具/滑轮数量、门套型材宽度，以及玻璃、防火芯材、百叶槽等结构参数）、工艺参数（锯缝、排版间距、边料、门缝、封边修边余量、开料/CNC/钻孔/封边速度、油漆效率、组装工时）与计价参数。

### 下料计算

一个单件在 `process` 里只展开一次：

- 门板：一块下料部件，面积 = 宽 × 高。
- 门套：两根立梃（洞口高 × 型材宽）+ 一根上槛（洞口宽 × 型材宽），共三块。
- 封边米数：按声明的封边边逐条累加，门套三块各自计算。
- 油漆/贴面面积：双面面积扣除玻璃洞与百叶槽。
- 切割长度：部件外轮廓 + 玻璃洞周长 + 百叶槽周长。
- 五金孔：铰链杯 35 mm（距边 22.5 mm）、锁孔 54 mm、滑轮孔 12 mm、门套安装孔 8 mm。
- 重量：门板体积 × 密度，另加玻璃与芯材重量。

### 阶段与产物

| 阶段 | 产物 |
|---|---|
| `decompose` 拆图与下料 | `cutlist.csv`（门厚、部件、封边、五金、玻璃、芯材、百叶、单重）、每个单件一张 `P1.dxf`… |
| `nest` 排版 | `nesting.json`、`nesting.svg`（门板与门套型材排在 2440×1220 板上） |
| `cost` 用料与报价 | `quote.json`、`quote.md`（板材面积、封边米数、五金套数、油漆面积、开料/CNC/钻孔/封边/油漆/组装工时） |

DXF 为 AutoCAD R12、毫米单位，五个图层：`CUT`（部件轮廓与玻璃洞）、`EDGE`（封边边）、`HOLES`（五金孔）、`GROOVE`（百叶槽）、`LABEL`（编号与规格）。门套三块按一排展开。

规则包 `wooddoor-dfm.yaml` 共 14 条：门厚与品类匹配、门缝范围、五金孔边距/孔径/孔间距、铰链数量、封边条与修边余量、外露边必须封边、门板高厚比、防火门芯材、玻璃门安全厚度、百叶槽间距、门件尺寸与板材、饰面面积上限、排版间距、锯缝，全部是 error 级可算判据。

### 样例与生成器

`verticals/wooddoor/samples/swing-door.json` 是一扇平开门样例。生成器覆盖 10 个品类（平开门、推拉门、折叠门、防火门、入户门、橱柜门、衣柜门、百叶门、玻璃门、门套），门厚按品类取 35/40/45、18/20 或 18–25 mm，防火门自动配芯材、玻璃门自动配安全玻璃、百叶门自动排槽，每个候选规格都用真实规则包自检。

## 金属吊顶/墙面垂直

输入契约 `design.metalceiling@1.0.0`：材料（铝 1.0/1.5/2.0/2.5/3.0 mm、铝塑板 3/4 mm、蜂窝铝板 10/15/20 mm，板材尺寸、每平方米单价、密度）、单件（板面宽高、涂层 PVDF/粉末、四面折边、冲孔阵列或螺钉孔、龙骨间距）、工艺参数（激光割缝、排版间距、边料、板缝、切割/折弯/冲孔/焊接/喷涂效率）与计价参数。

### 展开计算

90° 折弯按中性层系数 K=0.44 计算：

- 折弯余量 `BA = θ·(R + 0.44T)`，θ 用弧度
- 外补偿 `OSSB = R + T`
- 折弯扣除 `BD = 2·OSSB − BA`
- 展开尺寸 = 板面尺寸 + Σ(折边高 − BD)

折弯半径按材料取 1 倍板厚（铝板、铝塑板）或 0.4 倍（蜂窝铝板）。冲孔按行列与边距生成孔心坐标，开孔率 = 孔面积 / 板面面积。涂层面积按双面展开面积计，龙骨与吊件按品类每平方米用量计。

### 阶段与产物

| 阶段 | 产物 |
|---|---|
| `decompose` 拆图与下料 | `cutlist.csv`（板厚、展开、折边、孔数、涂层、龙骨间距、焊接、单重）、每个单件一张 `P1.dxf`… |
| `nest` 排版 | `nesting.json`、`nesting.svg`（展开板排在 2440×1220 板材上） |
| `cost` 用料与报价 | `quote.json`、`quote.md`（面积、折边米数、孔数、涂层面积、龙骨/吊件、切割/折弯/冲孔/焊接/喷涂工时） |

DXF 为 AutoCAD R12、毫米单位，四个图层：`CUT`（展开轮廓）、`BEND`（折弯线）、`HOLES`（冲孔与螺钉孔）、`LABEL`（编号与规格）。

规则包 `metalceiling-dfm.yaml` 共 14 条：板厚常备规格、折边高度与板厚/板面匹配、折弯半径下限、孔边距、孔间距、板缝范围、龙骨间距上限、涂层与材料兼容、检修口尺寸、展开尺寸放得进板材、开孔率上限、折边数量下限、排版间距、激光割缝，全部是 error 级可算判据。

### 样例与生成器

`verticals/metalceiling/samples/solid-panel.json` 是一块铝单板样例。生成器覆盖 10 个品类（铝扣板、铝方通、铝格栅、铝挂片、蜂窝铝板、铝单板、铝塑板、金属吊顶、墙面铝板、检修口），折边高度按板厚与板面反算，格栅自动排冲孔阵列、检修口自动配四角螺钉孔，每个候选规格都用真实规则包自检。

## 电气成套/配电柜垂直

输入契约 `design.switchgear@1.0.0`：柜体材料（冷轧钢板 SPCC 1.5/2.0/2.5 mm、敷铝锌板 1.5/2.0 mm、304 不锈钢 1.5/2.0 mm，板材尺寸、单价、密度、表面处理喷塑/镀锌/不涂装）、单件（品类、外形宽高深、防护等级与密封条、额定电压、元件清单、铜排截面/长度/相数/电流、线缆长度与截面、电气间隙与爬电距离、接地铜排截面、母线支撑数量）、工艺参数（激光割缝、排版间距、边料、门缝、折弯半径、切割/折弯/焊接/喷涂速度、装配与接线工时）与计价参数。

### 下料计算

一个单件在 `process` 里只展开一次：

- 柜式（8 个配电品类）：前门、后背板、左右侧板、顶板、底板、安装板，共 7 块；侧板折前后两条边，门与背板四面折边，顶底板四面折边，安装板不折。
- 操作台：台面、前面板、后板、左右侧板，共 5 块。
- 母线槽：两块侧板、上下盖板、两块端板，共 6 块。
- 元件：尺寸、发热量与单价集中在 `COMPONENT_SPEC` 目录；断路器、接触器、变频器、软启动器、双电源、仪表、电容、端子、风机、门锁十类。门装元件（变频器、软启动器、仪表、门锁）在前门排布并开孔，其余装在安装板上。
- 铜排：重量 = 截面积 × 长度 × 相数 × 8.96 g/cm³；电阻 = 0.0175 Ω·mm²/m × 长度 ÷ 截面；损耗 = 相数 × I²R；温升 = 损耗 ÷（6 W/(m²·K) × 铜排表面积）。
- 柜内热平衡：允许发热 = 5.5 W/(m²·K) × 柜体六面散热面积 × 15 K + 55 W × 风机台数。
- 开孔：门装元件四角螺钉孔、门铰链孔、后背板接地孔、安装板元件螺钉孔；母线槽端板另有四颗连接螺栓孔。

### 阶段与产物

| 阶段 | 产物 |
|---|---|
| `decompose` 拆图与下料 | `cutlist.csv`（结构、板厚、表面处理、IP、电压、部件、折弯/焊接米数、元件、热负荷、铜排截面/重量/电流密度/温升、线缆）、每个单件一张 `P1.dxf`… |
| `nest` 排版 | `nesting.json`、`nesting.svg`（柜体板件排在 2440×1220 钢板上） |
| `cost` 用料与报价 | `quote.json`、`quote.md`（板材面积、元件清单、铜排重量、线缆米数、切割/折弯/焊接/喷涂/装配/接线工时） |

DXF 为 AutoCAD R12、毫米单位，四个图层：`CUT`（板件轮廓与门板开孔）、`BEND`（折弯线，画在折边内侧 20 mm）、`HOLES`（安装孔、铰链孔、接地孔、母线槽螺栓孔）、`LABEL`（板件编号、尺寸与元件种类）。

规则包 `switchgear-dfm.yaml` 共 14 条：柜体板厚与牌号、柜体外形与板件尺寸、防护等级与门缝/密封条、铜排载流量与温升、电气间隙与爬电距离、元件间距与孔边距、门板开孔、柜内散热、接地、母线支撑、表面处理与牌号兼容、折弯半径、排版间距、激光割缝，全部是 error 级可算判据。

### 样例与生成器

`verticals/switchgear/samples/power-cabinet.json` 是一台动力配电柜样例。生成器覆盖 10 个品类（动力配电柜、照明配电箱、控制柜、变频柜、软启动柜、双电源柜、电容补偿柜、计量柜、操作台、母线槽），按额定电流从标准铜排截面表反算截面，按防护等级反算门缝上限，按柜体尺寸与元件发热校核散热，每个候选规格都用真实规则包自检。

## 实验室家具垂直

输入契约 `design.labfurniture@1.0.0`：材料（环氧树脂台面 16/19/25/40 mm、理化板 12.7/13/20 mm、陶瓷台面 20/25/30 mm、304/316 不锈钢 1.2/1.5/2.0 mm、PP 板 12/15/20 mm，柜体 18 mm 防潮板或 PP 板，板材尺寸、单价、密度）、单件（品类、外形宽高深、使用介质、台面载荷、封边条厚度、台面悬挑、层板层数与层载、调平脚与减振垫、水电孔、水槽、视窗、排风量与开口/管径/风机/管道长度）、工艺参数（锯缝、排版间距、边料、开料/封边/CNC/焊接速度、装配工时）与计价参数。

### 下料计算

一个单件在 `process` 里只展开一次，台面与柜体是不同的材料，每块部件记住自己的 `material_id`：

- 实验台/边台/中央台/天平台/洗涤台：台面 + 后挡水（台面材料）+ 左右侧板 + 层板（柜体材料）；洗涤台在台面上开水槽孔。
- 柜类：顶板、底板、左右侧板、背板、两扇门板、层板，共 8 块。
- 通风柜：内衬台面 + 顶板 + 左右侧板 + 左右背板 + 左右导流板，另配 6 mm 视窗玻璃。
- 试剂架：两根立柱 + N 层层板。
- 排风罩：前后板、左右侧板、顶板、接管法兰。

面积与重量按部件所属材料分别累加；封边米数按部件声明的封边边累加；焊接米数按 PP 与不锈钢部件的半周长计。

- 面风速 = 排风量（m³/h）÷ 3600 ÷ 开口面积（m²），通风柜与排风罩都必须落在 0.4–0.6 m/s。
- 管道风速 = 排风量 ÷ 3600 ÷（π·d²/4），必须落在 8–12 m/s；生成器按目标风速 10 m/s 反算管径。
- 台面承载：实心台面按单位厚度承载力折算（环氧 13、理化板 11、陶瓷 16、PP 8 kg/m²/mm），不锈钢复合台面按 250 kg/m²。
- 水电孔：到台面边净距 ≥ 50 mm、孔间距 ≥ 100 mm、孔径 25–60 mm；水槽到台面边 ≥ 80 mm、面积占比 ≤ 45%。

### 阶段与产物

| 阶段 | 产物 |
|---|---|
| `decompose` 拆图与下料 | `cutlist.csv`（台面/柜体材料与厚度、介质、载荷、部件、封边/焊接米数、水电孔、水槽、面风速/管径/管内风速、层板）、每个单件一张 `P1.dxf`… |
| `nest` 排版 | `nesting.json`、`nesting.svg`（台面与柜体部件分别排在 2440×1220 板材上） |
| `cost` 用料与报价 | `quote.json`、`quote.md`（台面面积、柜体面积、封边米数、五金、风机/管道、开料/封边/CNC/焊接/装配工时） |

DXF 为 AutoCAD R12、毫米单位，四个图层：`CUT`（部件轮廓与水槽开孔）、`EDGE`（封边边）、`HOLES`（水电孔、铰链孔、层板孔、地脚孔）、`LABEL`（部件编号与规格）。

规则包 `labfurniture-dfm.yaml` 共 14 条：台面耐腐蚀与介质匹配、台面承重、台面厚度与边缘悬挑、柜体防酸碱、水电孔位、通风柜面风速、排风管道风速、水槽开孔、试剂架层板承重、天平台配置、整体尺寸与板材、封边条厚度、排版间距、锯缝，全部是 error 级可算判据。

### 样例与生成器

`verticals/labfurniture/samples/fume-hood.json` 是一台通风柜样例。生成器覆盖 10 个品类（实验台、通风柜、药品柜、器皿柜、天平台、洗涤台、中央台、边台、试剂架、排风罩），台面材料按介质与品类求交集，载荷按承载力反算，通风柜按面风速反算排风量、按风量反算管径，每个候选规格都用真实规则包自检。

## 地板/木饰面垂直

输入契约 `design.flooring@1.0.0`：材料（橡木 / 胡桃木 / 多层板 / SPC / 密度板，厚度 8/12/15/18 mm，表面处理 UV / 三聚氰胺 / 耐磨层，含水率、耐磨等级与耐磨层厚、板材尺寸、单价、密度）、单件（品类、铺装面积、单片长宽、损耗率、长宽厚公差与翘曲、企口或锁扣尺寸、拼花角度、踏步与踢脚线参数、封边条厚度与封边边、倒角边）、工艺参数（锯缝、排版间距、边料、开料/开槽/封边/UV/倒角速度、铺装效率）与计价参数（辅料与工时）。

### 下料计算

一个单件在 `process` 里只展开一次：

- 净片数 = ⌈铺装面积 ÷ 单片面积⌉；订货片数 = ⌈净片数 ×（1 + 损耗率）⌉，损耗率按品类取 5%（直铺）、10%（人字拼）、12%（鱼骨拼）。
- 企口：榫舌宽/厚与槽深按板厚比例给出（`TONGUE_GROOVE` 复核比例窗口）；锁扣：锁扣深度与扣合角按板厚给出。
- 部件：地板/护墙板每片一条下料记录（护墙板多一条背衬加强条），踢脚线/收边条按米下料，踏步含踏面与鼻线。
- 切割米数 = 部件周长之和；开槽米数 = 需要企口/锁扣的边；封边米数 = 声明封边边的实际长度；倒角米数 = 倒角边长度；UV 面积 = 表面面积。
- 重量 = 面积 × 板厚 × 密度；辅料按面积（防潮垫、胶）与米数（踢脚线、扣条）计。

### 阶段与产物

| 阶段 | 产物 |
|---|---|
| `decompose` 拆图与下料 | `cutlist.csv`（品类、板厚、表面、含水率、耐磨、片数/订货片数、部件、企口/锁扣、开槽/封边/倒角米数、单重）、每个单件一张 `P1.dxf`… |
| `nest` 排版 | `nesting.json`、`nesting.svg`（板条排在 2440×1220 或 1200×600 板材上，允许旋转） |
| `cost` 用料与报价 | `quote.json`、`quote.md`（板材面积、防潮垫、胶、踢脚线、扣条、开料/开槽/封边/UV/倒角/铺装工时） |

DXF 为 AutoCAD R12、毫米单位，四个图层：`CUT`（板条轮廓与人字/鱼骨切角）、`GROOVE`（企口与锁扣槽线）、`EDGE`（封边与倒角边）、`LABEL`（编号、品类与规格）。

规则包 `flooring-dfm.yaml` 共 14 条：板厚与品类、企口/锁扣尺寸与板厚、含水率区间、耐磨等级与耐磨层、尺寸公差与翘曲、铺装损耗率、拼花长宽比与切角、楼梯踏步踏面/鼻线/防滑槽、踢脚线高度、收边条宽度、部件放得进板材、封边条厚度、排版间距、锯缝，全部是 error 级可算判据。

### 样例与生成器

`verticals/flooring/samples/spc-bedroom.json` 是一间 SPC 卧室地板样例，`living-room.json` 是混合铺装样例（SPC + 人字拼 + 踢脚线 + 楼梯踏步）。生成器覆盖 10 个品类（实木地板、多层实木地板、强化地板、SPC 石塑地板、人字拼、鱼骨拼、护墙板、踢脚线、楼梯踏步、收边条），板厚按品类取窗内值，片数与损耗由面积反算，拼花长宽比与切角按图形约束选取，每个候选规格都用真实规则包自检。

## 展陈/展台垂直

输入契约 `design.exhibition@1.0.0`：场地（通道宽、展位网格、净高）、材料（18 mm 木结构板、40/80 铝型材、亚克力、喷绘布、LED 模组，按面积/米/颗计价，带防火等级与密度）、单件（品类、外形宽高深、模块最大尺寸、型材系列与立柱/横梁米数、连接件数与连接方式、面材用量、亚克力与喷绘面积、LED 颗数与散热孔、地台面载荷/横梁间距/跨度、配重）、工艺参数（排版间距、边料、开料/CNC/组装/喷绘/灯光效率）与计价参数。

### 几何与物理计算

一个展陈单件由 2–4 种材料构成，每种材料一条用量记录，各自进入 BOM 与排版：

- 面材按 `module_max_mm` 拆成可运输模块，模块同时是下料记录；板材面积按模块面积累加，亚克力同样。
- 铝型材米数按立柱与横梁推算；连接件数按型材总长每 1.2 m 一件加角件，单件连接件荷载 = 总重 ÷ 连接件数。
- 自重 = 板材 + 亚克力 + 型材 + 喷绘布 + LED；配重需 ≥ 总重 × 0.15，稳定性按高宽比 ≤ 3 校核。
- 灯箱：功率 = LED 颗数 × 单颗功率（或面积 × 功率密度），散热 = 功率 × 0.85，所需通风面积 = 功率 ÷ 300 cm²/W，表面温升 = 功率 ÷（换热系数 × 表面积）。
- 地台：均布荷载 `w`（N/mm）=（面载荷 + 面板自重）× g × 横梁间距；跨中挠度按简支梁 `5wL⁴/(384EI)`，40/80 系列型材各用自己的截面惯性矩，限值 L/300。
- 拆装复用：模块最大边 ≤ 1200 mm，`cam_lock` 复用 ≥ 20 次、`screw` ≥ 5 次。

### 阶段与产物

| 阶段 | 产物 |
|---|---|
| `decompose` 拆图与物料 | `cutlist.csv`（结构、模块、板材/亚克力面积、型材米数、喷绘面积、LED 颗数、连接件、防火等级、功率/温升、地台挠度、自重/配重）、每个单件一张 `P1.dxf`… |
| `nest` 排版 | `nesting.json`、`nesting.svg`（木板与亚克力模块排在 2440×1220 板材上） |
| `cost` 用料与报价 | `quote.json`、`quote.md`（板材面积、型材米数、亚克力面积、喷绘面积、LED 颗数、五金连接件、开料/CNC/组装/喷绘/灯光工时） |

DXF 为 AutoCAD R12、毫米单位，三个图层：`CUT`（面材与型材轮廓）、`HOLES`（连接孔、散热孔、地台螺栓孔）、`LABEL`（编号、品类与规格）。

规则包 `exhibition-dfm.yaml` 共 14 条：展位尺寸与网格、通道净宽、结构高宽比与配重、连接件承载、材料防火等级、灯箱功率密度、灯箱温升与通风面积、地台面载荷、地台横梁挠度、模块尺寸与连接件复用次数、亚克力厚度、喷绘面积占比、板件放得进板材、排版间距，全部是 error 级可算判据。

### 样例与生成器

`verticals/exhibition/samples/standard-booth.json` 是一个 3000×3000×2400 三面围合标准展位样例。生成器覆盖 10 个品类（标准展位、特装展台、展柜、展台、背景墙、接待台、层架、灯箱、地台、洽谈桌），模块尺寸按可运输上限切分，配重按自重反算，灯箱按温升与通风面积反算 LED 颗数，地台按挠度限值反算横梁间距，每个候选规格都用真实规则包自检。

## 办公家具垂直

输入契约 `design.officefurniture@1.0.0`：材料（三聚氰胺板 / 防火板 18/25 mm、钢制柜 1.0/1.2/1.5/2.0 mm、铝型材按米、布艺按面积，板材尺寸、单价、密度、表面处理）、单件（品类、外形宽高深、台面高、桌下净空、走线孔、屏风模块、层板与抽屉、门板、升降行程与承重、五金配置、倒圆半径）、工艺参数（锯缝、排版间距、边料、开料/封边/CNC/折弯/喷涂速度、组装工时）与计价参数。

### 拆件与计算

一个单件在 `process` 里只展开一次：

- 桌类：台面 + 两侧板 + 前挡板（接待台前挡板落地）；培训桌加折叠机构五金，升降桌加升降立柱五金。
- 柜类：顶板、底板、两侧板、背板、层板、门板、抽屉面板；钢制柜的板件带折弯边，折弯米数按边累加。
- 屏风：模块化台面挂板 + 布面板 + 铝框，模块数 = ⌈总宽 ÷ 1200⌉，单块高 ≤ 1800。
- 工作站：台面 + 屏风布面 + 走线槽，型材米数按屏风周长累加。
- 桌下净空 = 台面高 − 台面厚 − 横梁高；净宽 = 宽 − 2 倍侧板厚；净深 = 深 − 挡板厚。
- 走线孔数 = ⌈台面长 ÷ 1.2 m⌉，孔径 60–80 mm，孔边距 ≥ 50 mm。
- 钢件重量 = 面积 × 板厚 × 7850 kg/m³；层板承载按板厚查表（钢 1.0/1.2/1.5/2.0 → 30/40/55/75 kg，板 18/25 → 25/40 kg），整柜承载 = 层数 × 单层。
- 五金：32 mm 系统孔（孔距 32 的倍数）、孔边距 37 mm、铰链数按门高、滑轨长度与抽屉深匹配。

### 阶段与产物

| 阶段 | 产物 |
|---|---|
| `decompose` 拆图与下料 | `cutlist.csv`（品类、材料、板厚、部件、封边/折弯米数、走线孔、层板与承载、五金、倒圆、钢件重量、单重）、每个单件一张 `P1.dxf`… |
| `nest` 排版 | `nesting.json`、`nesting.svg`（板件与钢件排在 2440×1220 板材上，布艺/型材不进排版） |
| `cost` 用料与报价 | `quote.json`、`quote.md`（板材面积、钢件重量、五金、布艺面积、型材米数、开料/封边/CNC/折弯/喷涂/组装工时） |

DXF 为 AutoCAD R12、毫米单位，四个图层：`CUT`（板件与钢件轮廓）、`EDGE`（封边边）、`HOLES`（系统孔、走线孔、五金孔）、`LABEL`（编号、品类与规格）。

规则包 `officefurniture-dfm.yaml` 共 14 条：桌面高度、桌下净空、线缆管理、屏风模块尺寸、文件柜承重、防倾倒、防火等级、五金孔位（32 mm 系统与边距）、边角倒圆、升降行程与高度、钢件板厚、部件放得进板材、封边条厚度、排版间距，全部是 error 级可算判据。

### 样例与生成器

`verticals/officefurniture/samples/office-desk.json`、`file-cabinet.json`、`screen.json` 分别是办公桌、钢制文件柜与屏风样例。生成器覆盖 10 个品类（办公桌、工作站、屏风、文件柜、会议桌、培训桌、接待台、储物柜、升降桌、主管桌），桌高与净空按人体工学窗口取值，走线孔与屏风模块按尺寸反算，层板承载按板厚查表，每个候选规格都用真实规则包自检。

## 酒店家具垂直

输入契约 `design.hospitalityfurniture@1.0.0`：材料（阻燃板 / 防火板 18/25 mm、木饰面 0.6 mm、人造石 12/20 mm、不锈钢 1.0/1.2 mm，板材尺寸、单价、密度、防火等级、耐磨转数与耐污等级）、单件（品类、外形宽高深、离地高度、层板与门板、抽屉、贴面面数、人造石台面与挡水、洗手盆开孔、行李架管径与跨距、酒架格数、五金配置、门缝）、工艺参数（锯缝、排版间距、边料、开料/封边/CNC/贴面/油漆速度、组装工时）与计价参数。

### 拆件与计算

一个单件在 `process` 里只展开一次，每块部件记住自己的材料编号：

- 柜类：顶板、底板、两侧板、背板、层板、门板、抽屉面板；门板按贴面面数计算木饰面面积。
- 台面类：人造石（或木饰面）台面 + 后挡水；洗手台在台面上开盆孔。
- 行李架：不锈钢管件按跨距与管径计算，按简支梁 `5wL⁴/(384EI)` 算挠度，要求 ≤ L/300 且承载 ≥ 50 kg。
- 酒柜：酒架格数 × 每格净宽，配玻璃门与层板。
- 饰面面积 = 声明贴面的部件面积之和；油漆面积按需油漆的部件双面计。
- 洗手台防水：人造石厚度 ≥ 12 mm、挡水高 ≥ 50 mm、盆孔到台面边 ≥ 60 mm、盆孔面积占比 ≤ 35%。
- 五金：铰链按门高（衣柜门 ≥ 3）、滑轨长度 ≥ 抽屉深、拉手孔距 128/160 mm。
- 防潮：柜体离地 ≥ 80 mm 或配防潮脚垫。

### 阶段与产物

| 阶段 | 产物 |
|---|---|
| `decompose` 拆图与下料 | `cutlist.csv`（品类、材料、板厚、部件、饰面面积、封边米数、五金、人造石面积、不锈钢重量、盆孔、行李架挠度与承载、耐磨/耐污）、每个单件一张 `P1.dxf`… |
| `nest` 排版 | `nesting.json`、`nesting.svg`（板件与台面排在 2440×1220 板材上） |
| `cost` 用料与报价 | `quote.json`、`quote.md`（板材面积、饰面面积、五金、人造石、不锈钢重量、开料/封边/CNC/贴面/油漆/组装工时） |

DXF 为 AutoCAD R12、毫米单位，四个图层：`CUT`（板件与台面轮廓、盆孔）、`EDGE`（封边边）、`HOLES`（五金孔、盆孔、管孔）、`LABEL`（编号、品类与规格）。

规则包 `hospitalityfurniture-dfm.yaml` 共 14 条：阻燃等级、耐磨与耐污、客房尺寸、行李架承重与挠度、洗手台防水、五金配置、防潮、饰面面积占比、部件放得进板材、封边条厚度、排版间距、锯缝、门缝、人造石厚度，全部是 error 级可算判据。

### 样例与生成器

`verticals/hospitalityfurniture/samples/guest-room-suite.json` 是一套客房家具样例（衣柜 + 洗手台 + 行李架，覆盖多材料、盆孔与承重）。生成器覆盖 10 个品类（客房衣柜、床头柜、书桌、电视柜、行李架、迷你吧、洗手台、餐边柜、玄关柜、酒柜），尺寸按客房窗口取值，行李架按挠度与承载反算管径，洗手台按防水要求反算盆孔与挡水，每个候选规格都用真实规则包自检。

## 铝型材/门窗垂直

输入契约 `design.aluminum@1.0.0`：材料（6063-T5/T6 型材 60/70/80/100 系列，壁厚 1.4–2.4 mm，每米重量与截面惯性矩；玻璃 5+12A+5、6+12A+6，普通/钢化/夹胶）、单件（品类、洞口宽高、开启扇数与尺寸、玻璃配置、五金配置、排水孔、幕墙立柱/横梁间距、结构胶宽度）、工艺参数（锯缝、排版间距、边料、切割/铣孔/组角/装配/五金速度）与计价参数。

### 型材切割与物理计算

一个单件在 `process` 里只展开一次：

- 型材切割清单：外框上下左右（45° 组角）、开启扇（45°）、推拉扇（90°）、中梃、压条、窗台板（90°）逐条给出长度、角度、数量、用途与型材系列；型材总米数 × 每米重量 = 型材重量。
- 抗风压：`wk = 1.5 × 0.8 × μz × w0`（μz 按高度取 1.0–1.6）；型材挠度 `5wkL⁴/(384EI)` ≤ L/175；玻璃挠度按玻璃弹性模量与板厚计算。
- 玻璃：按面积与风载反算最小厚度，并校核常备规格；落地窗、门玻璃与单块面积 > 1.5 m² 必须钢化或夹胶。
- 开启扇：平开扇宽 ≤ 750、高 ≤ 1500；推拉扇宽 ≤ 1200；内开内倒宽 ≤ 900；上悬高 ≤ 600。
- 五金：按开启方式给出执手、铰链/滑撑、滑轮、锁具、传动器数量；45° 组角每个角一个角码（每框 4 个）。
- 排水：每扇排水孔 ≥ 2 个、间距 ≤ 600 mm、孔径 5–8 mm；幕墙立柱间距 ≤ 1500、横梁间距 ≤ 1200、结构胶宽 ≥ 6 mm。

### 阶段与产物

| 阶段 | 产物 |
|---|---|
| `decompose` 拆图与清单 | `cutlist.csv`（型材切割行：长度/角度/数量/用途/系列；玻璃行：规格/宽高/面积/数量；五金、角码、排水孔）、每个单件一张 `P1.dxf`… |
| `nest` 排版 | `nesting.json`、`nesting.svg`（玻璃与窗台板排在 2440×1220 或 3210×2250 板上） |
| `cost` 用料与报价 | `quote.json`、`quote.md`（型材米数/重量、玻璃面积、五金套数、角码、结构胶、切割/铣孔/组角/装配/五金工时） |

DXF 为 AutoCAD R12、毫米单位，三个图层：`CUT`（玻璃与窗台板轮廓）、`HOLES`（排水孔、五金孔）、`LABEL`（编号、品类与规格）；型材不进 DXF，进切割清单。Word 除常规章节外含「立面示意」与「节点示意」，用构件分割与型材断面图说明装配关系。

规则包 `aluminum-dfm.yaml` 共 14 条：型材壁厚、抗风压与挠度、水密等级、气密等级、玻璃厚度、玻璃安全、开启扇尺寸、五金配置、组角角码、排水孔、幕墙立柱/横梁间距、玻璃放得进板材、排版间距、锯缝，全部是 error 级可算判据。

### 样例与生成器

`verticals/aluminum/samples/casement-window.json`、`curtain-wall.json`、`sill-board.json` 分别是平开窗、幕墙窗与窗台板样例。生成器覆盖 10 个品类（平开窗、推拉窗、内开内倒、上悬窗、百叶窗、铝合金门、阳光房、纱窗、窗台板、幕墙窗），型材系列与壁厚按洞口与风载选取，玻璃厚度按面积与风载反算，开启扇与五金按开启方式配齐，每个候选规格都用真实规则包自检。

## 光伏支架垂直

输入契约 `design.solarmount@1.0.0`：材料（Q235 / Q355 钢 2.0–8.0 mm、6063 铝 2.0–3.0 mm，截面规格表含面积/惯性矩/截面模量，热浸锌层）、场地（基本风压、基本雪压、地面粗糙度、高度）、单件（品类、跨度、立柱高与数量、横梁数与间距、斜撑、倾角、组件尺寸、基础尺寸与混凝土等级、螺栓规格）、工艺参数（排版间距、边料、切割/冲孔/折弯/焊接/镀锌/组装效率）与计价参数。

### 荷载与结构计算

- 风载 `wk = 1.6 × 1.3 × μz × w0`，雪载 `sk = μr × s0`，取控制荷载。
- 横梁线荷载 `q = 控制荷载 × 受荷宽度`，弯矩 `M = qL²/8`，弯曲应力 `σ = M/W`，要求 σ ≤ 设计强度（Q235 215 MPa、Q355 305 MPa、6063-T5 90 MPa）。
- 挠度 `δ = 5qL⁴/(384EI)` ≤ L/200（车棚与跟踪支架 ≤ L/250）。
- 立柱轴压 `N/(φA) ≤ f`，稳定系数简化取 0.8。
- 防腐：热浸锌层 ≥ 65 μm（C3）或 ≥ 85 μm（C4 沿海），镀锌面积按构件表面积累加。
- 连接件：M10/M12/M16 螺栓，孔心到板边 ≥ 1.5d、孔心距 ≥ 3d。
- 基础：按抗倾覆（配重 ≥ 倾覆力矩 ÷ 力臂）反算混凝土体积，埋深 ≥ 800 mm，强度 C25；基础间距 ≤ 3000 mm，组件排间距 ≥ 组件高 × 1.2。

### 阶段与产物

| 阶段 | 产物 |
|---|---|
| `decompose` 拆图与下料 | `cutlist.csv`（钢板/型材切割行：规格/长度/数量/用途/材质/板厚；连接件行；基础行）、每个单件一张 `P1.dxf`… |
| `nest` 排版 | `nesting.json`、`nesting.svg`（连接板与底板排在 2440×1220 钢板上） |
| `cost` 用料与报价 | `quote.json`、`quote.md`（钢重量、铝重量、镀锌面积、连接件、混凝土体积、切割/冲孔/折弯/焊接/镀锌/组装工时） |

DXF 为 AutoCAD R12、毫米单位，三个图层：`CUT`（连接板与底板轮廓）、`HOLES`（螺栓孔）、`LABEL`（编号、品类与规格）。Word 含「结构示意」，画支架立面、剖面与受力示意。

规则包 `solarmount-dfm.yaml` 共 14 条：风载、雪载、弯曲应力、挠度、立柱稳定、镀锌层、连接件规格、基础尺寸、组件排间距、基础间距、钢板厚度、铝件厚度、连接板放得进板材、排版间距，全部是 error 级可算判据。

### 样例与生成器

`verticals/solarmount/samples/ground-mount.json` 是一套地面支架样例（地面支架 + 车棚 + 屋顶铝支架）。生成器覆盖 10 个品类（屋顶支架、地面支架、车棚、跟踪支架、立柱、横梁、斜撑、连接件、基础、逆变器支架），截面按跨度与荷载反算，配重按倾覆力矩反算，镀锌层与连接件按环境与节点配置，每个候选规格都用真实规则包自检。

## 医疗家具垂直

输入契约 `design.medicalfurniture@1.0.0`：材料（抗菌防火板 18/25 mm、304 不锈钢 1.0/1.2/1.5 mm、人造石 12/20 mm、铝型材按米，带防火等级、抗菌等级与耐消毒等级）、单件（品类、外形宽高深、层板与门板、抽屉、台面类型、洗手池开孔、水电孔、通风孔、圆角、离地高度）、工艺参数（锯缝、排版间距、边料、开料/封边/CNC/折弯/焊接/组装效率）与计价参数。

### 拆件与计算

一个单件在 `process` 里只展开一次，每块部件记住自己的材料编号：

- 柜体板件（顶/底板、侧板、背板、层板、门板、抽屉面板）用抗菌板或 304 不锈钢；不锈钢件带折弯边，折弯米数按边累加。
- 台面用人造石或不锈钢；护士站与检验台含台面 + 挡水 + 走线孔；洗手池柜含池体开孔与龙头孔；被服柜含通风百叶孔；候诊台含座板与支架。
- 重量 = 面积 × 板厚 × 密度；铝型材按米计。
- 承重：层板承载按材料与板厚查表（抗菌板 18/25 → 30/45 kg、304 不锈钢 1.0/1.2/1.5 → 35/45/60 kg），整柜承载 = 层数 × 单层；人造石台面承载 ≥ 200 kg/m²。
- 人机高度：护士站台面 1050–1100、下部工作台 720–760；治疗柜/药品柜 ≤ 1800 且底板离地 ≥ 100；检验台 720–780；洗手池柜 800–900；候诊座高 420–460。
- 洁净/防尘：门缝 1.5–3.0 mm、抽屉面缝 ≤ 2.5 mm、可视缝隙 ≤ 3 mm；污物柜带脚踏与密封。
- 圆角：外露角 R ≥ 3 mm 且 ≤ 板厚（不锈钢薄板按 3 倍板厚放宽），护士站与候诊台人流接触面 R ≥ 5 mm。
- 水电孔：到台面边 ≥ 60 mm、孔间距 ≥ 120 mm、孔径 25–60 mm；洗手池开孔到台面边 ≥ 80 mm、面积占比 ≤ 35%。

### 阶段与产物

| 阶段 | 产物 |
|---|---|
| `decompose` 拆图与下料 | `cutlist.csv`（品类、材料、板厚、部件、封边/折弯米数、层板承载、水电孔、池孔、通风孔、圆角、离地、单重）、每个单件一张 `P1.dxf`… |
| `nest` 排版 | `nesting.json`、`nesting.svg`（板件与台面排在 2440×1220 板材上） |
| `cost` 用料与报价 | `quote.json`、`quote.md`（板材面积、不锈钢面积与重量、人造石面积、五金、铝型材米数、封边条、开料/封边/CNC/折弯/焊接/组装工时） |

DXF 为 AutoCAD R12、毫米单位，四个图层：`CUT`（板件与台面轮廓、池孔）、`EDGE`（封边边）、`HOLES`（水电孔、五金孔、通风孔）、`LABEL`（编号、品类与规格）。Word 除常规章节外含「承载与人机校核」。

规则包 `medicalfurniture-dfm.yaml` 共 14 条：抗菌与耐消毒、柜体承重、台面承载、人体工学高度、洁净缝隙、防火等级、水电孔位、洗手池开孔、圆角、铰链数与门高、通风孔面积、封边条厚度、部件放得进板材、排版间距，全部是 error 级可算判据。

### 样例与生成器

`verticals/medicalfurniture/samples/nurse-station.json`、`scrub-sink-cabinet.json`、`waiting-bench.json` 分别是护士站、医用洗手池柜与候诊台样例。生成器覆盖 10 个品类（护士站、治疗柜、药品柜、病历柜、床头柜、医用洗手池柜、检验台、污物柜、被服柜、候诊台），台面与柜体材料按品类配置，承重按板厚查表，池孔与水电孔按边距与占比反算，每个候选规格都用真实规则包自检。

## 养老家具垂直

输入契约 `design.seniorfurniture@1.0.0`：材料（E0 环保板 18/25 mm、防潮板 18/25 mm、人造石 12/20 mm、铝合金扶手与踢脚按米）、单件（品类、外形宽高深、台面高度、层板与门板、抽屉、扶手高度/直径/离墙间隙/跨距、圆角、门缝、踢脚内缩或离地、拉手形式与长度、开门力）、工艺参数（锯缝、排版间距、边料、开料/封边/CNC/组装效率）与计价参数。

### 拆件与计算

一个单件在 `process` 里只展开一次，每块部件记住自己的材料编号：

- 柜体板件用环保板或防潮板；台面用人造石或环保板；扶手柜含铝合金扶手杆与立柱；浴室柜与助浴柜含台面挡水、盆口与排水开孔；护理台含走线孔；餐桌含桌腿与横撑。
- 重量 = 面积 × 板厚 × 密度；铝型材按米计重。
- 圆角：外露角 R ≥ 10 mm 且 ≤ 板厚，台面前缘 R ≥ 15 mm。
- 扶手：高度 800–900 mm、直径 30–40 mm、离墙间隙 35–45 mm、高于台面 ≥ 60 mm；承载按 100 kg 集中力做简支梁 `FL³/(48EI)`，挠度 ≤ L/200；浴室柜与助浴柜必须配扶手。
- 台面高度：餐桌 720–760 且净高 ≥ 680（轮椅可接近）、浴室柜与助浴柜 800–850、护理台 780–820、床头柜 450–550、玄关柜 850–900。
- 防夹：门缝 3–5 mm 或 ≥ 25 mm，抽屉与柜体间隙避开 8–25 mm 危险区。
- 易清洁：踢脚内缩 ≥ 30 mm 或离地 ≥ 100 mm，台面一体无接缝。
- 五金：D 形大拉手 ≥ 120 mm、开门力 ≤ 22 N、阻尼滑轨、铰链按门高。
- 承重：层板按材料与板厚查表（环保板 18/25 → 25/40 kg、防潮板 18/25 → 30/45 kg），整柜承载 = 层数 × 单层。

### 阶段与产物

| 阶段 | 产物 |
|---|---|
| `decompose` 拆图与下料 | `cutlist.csv`（品类、材料、板厚、部件、封边米数、圆角、扶手规格与挠度、台面高度、门缝、开门力、层板承载、单重）、每个单件一张 `P1.dxf`… |
| `nest` 排版 | `nesting.json`、`nesting.svg`（板件与台面排在 2440×1220 板材上） |
| `cost` 用料与报价 | `quote.json`、`quote.md`（板材面积、人造石面积、铝合金米数、五金、封边条、开料/封边/CNC/组装工时） |

DXF 为 AutoCAD R12、毫米单位，四个图层：`CUT`（板件与台面轮廓、开孔）、`EDGE`（封边边）、`HOLES`（拉手孔、铰链孔、排水孔、走线孔）、`LABEL`（编号、品类与规格）。Word 除常规章节外含「适老安全校核」。

规则包 `seniorfurniture-dfm.yaml` 共 14 条：圆角、扶手规格、扶手承载与挠度、台面高度、防夹间隙、易清洁、柜体承重、拉手规格、开门力、铰链数、部件放得进板材、封边条厚度、排版间距、锯缝，全部是 error 级可算判据。

### 样例与生成器

`verticals/seniorfurniture/samples/handrail-cabinet.json`、`bathroom-cabinet.json` 分别是扶手柜与浴室柜样例。生成器覆盖 10 个品类（适老衣柜、床头柜、餐桌、浴室柜、储物柜、电视柜、玄关柜、护理台、助浴柜、扶手柜），台面高度按适老窗口取值，扶手按握持净空与挠度反算，圆角与门缝按防夹要求选取，每个候选规格都用真实规则包自检。

## 测试

```bash
pytest
```

共 589 个测试，覆盖规则校验、板件分解、排版不重叠、成本与用料守恒、证据时效性、DXF 导出、Word 交付文档、批量产出、报告产物清单、规格生成器（数量、品类分布、确定性）、100 个规格批量全部通过、总目录与文档打包，以及命令行端到端。标识/包装、木门/金属吊顶、电气成套/实验室家具、地板/展陈、办公/酒店家具、铝型材门窗/光伏支架、医疗/养老家具十四个垂直各有独立的规则、几何、BOM、报价、DXF、Word 测试，并各有一组 50+50 共 100 个规格的批量测试（种子分别是 `20261218`、`20261219`、`20261220`、`20261221`、`20261222`、`20261223` 与 `20261224`）验证全部 PASS。测试只写临时目录；收尾测试会比对会话开始前后的 `git status`，确认工作树没有被改动。测试需要系统里有中文字体，CI 会先安装 `fonts-noto-cjk`。

CI 在 push 和 pull_request 到 `main` 时，用 Python 3.11 和 3.13 各跑一遍。

## 批量产出

```bash
forge batch verticals/furniture/samples --out out/batch
```

处理目录下全部 `*.json` 规格，每个产品一个子目录（以规格文件名命名），最后写出汇总索引：

- `index.json`：每个产品的规格、品类、项目名、尺寸、判定、是否打包、文件数、报价、错误。
- `index.html`：同一份内容的网页版，带报告、Word、交付包的入口链接。

单个规格失败（读不了、运行出错、判定不是 PASS）不影响其他规格。命令最后打印汇总，退出码见上文。

`--jobs N` 用 N 个进程并行处理。每个产品的输出只取决于它的输入，汇总按规格文件名排序，并行与串行的结果一致。100 个规格在 4 个进程下约 30 秒，串行约 1 分钟。

### 规格生成器

```bash
forge generate --count 100 --seed 20261215 --out out/specs
```

按品类生成能通过规则校验的规格。家具垂直有 10 个品类：衣柜、书柜、书桌、电视柜、鞋柜、餐边柜、床头柜、浴室柜、厨房地柜、阳台柜。数量在品类间尽量均分，余数按这个顺序分配。文件名是 `<品类键>-<序号>.json`。

- 同一个种子生成的文件逐字节相同。每个规格用独立的随机序列，增删规格不改变其他规格。
- 尺寸、门数、抽屉、层板、板材和颜色在常见范围内变化。抽屉高度、层板数、门数和滑轨长度按柜体尺寸推算，放不下时自动减少。
- 板材利用率由排版决定，小件在标准大板上会触发 warning 级告警，不阻断交付。

### 总目录与文档打包

```bash
forge catalog out/batch100
forge pack-docs out/batch100 --out out/batch100/product-docs-100.zip
```

`forge catalog` 读批量索引，生成三份总目录，都含品类、尺寸、报价、文件数和缩略图（柜体正视图，标注“示意图，非渲染效果图”）：

- `catalog.csv`：每行一个产品，带 BOM 的 UTF-8。
- `catalog.html`：自包含网页，缩略图内嵌，带各产品的报告和 Word 入口。
- `catalog.docx`：A4 横向，品类汇总表加逐行产品清单。

`forge pack-docs` 把每个产品的 `product.docx` 和 `catalog.docx`、`catalog.csv` 打成一个 zip。

## 按需产出

`.github/workflows/produce.yml` 只能手动触发（GitHub 页面的 Run workflow，或 `gh workflow run produce.yml`）。参数有两个：

| 输入 | 缺省 | 说明 |
|---|---|---|
| `count` | `100` | 生成的规格数量 |
| `seed` | 当天日期（`date -u +%Y%m%d`） | 随机种子，必须是整数 |

工作流依次执行：

```bash
forge generate --count "$COUNT" --seed "$SEED" --out out/specs
forge batch out/specs --out out/batch --jobs 4
forge catalog out/batch
forge pack-docs out/batch --out "out/batch/product-docs-$SEED.zip"
```

整个 `out/batch` 上传为 Actions artifact（`product-forge-batch`，保留 7 天），其中包含全部完整交付包、总目录和 `product-docs-<种子>.zip`。同一个种子重跑结果一致，换种子就换一批规格。`out/` 在 `.gitignore` 里，不会提交进仓库。

## 当前边界

- 排版是确定性的贪心算法，不保证最优。家具样例的板材利用率为 67% 到 80%。
- 家具的 DXF 只画轮廓、孔位和编号，不含刀路、封边和纹理方向；钣金与石材的 DXF 也不含刀路参数（进给、功率、磨边遍数）。
- Word 文档里的图是示意图，不是渲染效果图。
- 书柜和书桌两个样例各带板材利用率告警（warning），不阻断交付。生成的 100 个规格里大多数也带这项告警：小件在 2440×1220 的标准大板上余料多。
- 柜体模型有限：板式柜，每个柜体最多两扇平开门，抽屉为内抽屉。
- 钣金只做单件展开，不做焊接组件的装配约束；腰形孔在 DXF 里画成矩形轮廓。
- 石材/玻璃按矩形单件计算，不支持异形（圆弧、多边形）轮廓；边缘造型按米计价，不区分造型的加工道次。
- 标识件按矩形主面 + 四边单条折弯展开，不支持多道折弯、圆弧边和异形切割；UV 面积与雕刻路径长度由输入给出，不做排版优化。
- 纸制品只覆盖 10 种展开方式，不支持异形模切、自动拼版与糊盒机折合仿真；承重是按边压强度的简化估算，不做堆码试验。
- 木门只做平板门与三根型材的门套，不做门芯骨架、异形门与多道折边；玻璃洞与百叶槽按矩形计算；封边按米计价，不区分封边条材质。
- 金属板只做 90° 单道折边与规则冲孔阵列；蜂窝铝板按等效密度估算重量，不展开蜂窝芯结构；龙骨与吊件按每平方米经验用量计，不做吊顶龙骨排布。
- 电气成套按单台柜体建模：元件目录固定十类，不做一次系统图与多柜并列母线的短路电流校核；铜排温升按自然对流经验系数估算，未做流体仿真；母线槽按直段建模，不计弯头、插接箱与伸缩节。
- 实验室家具按单件建模：通风柜只算面风速与管道风速，不做柜内流场与补风联动；台面承重按单位厚度承载力折算，不做有限元挠度计算；水槽只开孔，不含给排水管路与存水弯。
- 地板只做矩形板条与直铺/人字拼/鱼骨拼三种图案：图案只校验长宽比与切角，不做整间排板优化；含水率与耐磨层由输入给出，不做材料检测；踏步按单块踏面计算，不含龙骨与基层。
- 展陈按单件建模：结构只做高宽比、配重与连接件承载的静力校核，不做整体桁架受力分析；灯箱温升按自然对流经验系数估算，未做 CFD；地台按简支梁挠度估算，不含节点刚度。
- 办公家具按单件建模：桌下净空与走线只做尺寸校核，不做人体工学仿真；柜体承载按层板板厚查表，不做整柜倾覆试验；屏风只按矩形模块计算，不含转角与门洞。
- 酒店家具按单件建模：行李架按简支梁估算挠度，不含节点刚度与疲劳；洗手台只做台面防水与盆孔校核，不含给排水管路；酒柜只计算格数与玻璃门，不含恒温与制冷。
- 铝型材门窗按单件建模：型材截面只取系列表里的等效惯性矩，不做多腔体有限元；抗风压按简化风荷载体型系数，不做风洞或整窗试验；玻璃只做厚度与安全校核，不做中空腔结露计算。
- 光伏支架按单件建模：构件按简支梁与轴压构件估算，不做整体桁架与节点刚度分析；基础按抗倾覆配重反算，不做地基承载力与冻胀验算；跟踪支架只做静力工况，不做传动与疲劳。
- 医疗家具按单件建模：抗菌与耐消毒等级由输入声明，不做抑菌试验；承重按材料与板厚查表，不做整柜倾覆试验；洁净缝隙只校核门缝与抽屉缝，不做洁净度与气流组织校核。
- 养老家具按单件建模：扶手按集中力简支梁估算挠度，不含锚固与墙体承载；防夹只校核门缝与抽屉间隙，不做夹持力测试；开门力由输入给出，不做实测。
- 不做结构强度和稳定性校核。报价费率全部来自输入。
- `cutlist` 契约校验的是内存中的板件/单件数据，`cutlist.csv` 是它的渲染。
- CI 跑测试；produce 工作流手动触发，按种子批量产出。没有发布流程。

## 新增行业

见 [docs/ADDING-A-VERTICAL.md](docs/ADDING-A-VERTICAL.md)。
