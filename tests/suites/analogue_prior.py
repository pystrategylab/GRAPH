from __future__ import annotations

from .shared import *  # noqa: F401,F403
from .shared import _gdelt_rows, _install_pyvis_stub

def test_analogue_thin_dimension() -> None:
    """极差不足以支撑判据的维度，不许被放大成满格差异。

    背景（2026-11-13 实测）：``conflict_share`` 全库只有 1979 年英国一处非零时，
    极差只有 0.029。按极差归一化，两个案例在这一维上差 0.029——不到三个百分点——
    就会被算成满格差异 1.0，与「一个有、一个没有」等价。于是这一维从**区分力最弱**
    变成**区分力最强**，而它只有一例支撑。

    阈值 0.05 与 `test_power.FLAT_GAP` 同源：本系统里受害者损害差 5pp 就算并列
    （排序由舍入噪声决定），那么 5pp 以下的**极差**也不该构成判据。
    """
    from core import analogue

    thin = analogue.MIN_SPAN / 2  # 0.025：一个撑不起判据的极差
    # ① 双方都为零 → 不参与比较（"都没有这个机制"不是同构证据）
    assert analogue._dim_diff(0.0, 0.0, thin) == (0.0, False)
    # ② 一方有一点点 → 计入，但只走半程，不是满格
    ratio, counted = analogue._dim_diff(thin, 0.0, thin)
    assert counted and 0.4 < ratio < 0.6, (ratio, counted)
    # ③ 差距超过闸门 → 照样满格（闸只压微小差异，不压真差异）
    assert analogue._dim_diff(analogue.MIN_SPAN * 4, 0.0, thin) == (1.0, True)
    # ④ 极差越过闸时按极差归一，闸不改变原有行为
    assert analogue._dim_diff(0.1, 0.0, 0.4) == (0.25, True)
    assert analogue._dim_diff(0.0, 0.0, 0.4) == (0.0, True)

    # 端到端：两个只在「薄维」上不同的指纹，距离不该被放大到 1.0。
    # 其余四维在这组数据里双方相等且极差为零 → 全部跳过，所以距离就等于
    # 那一维的比例（0.5），这也顺带证明分母只数参与比较的维度。
    base = {"price_share": 0.0, "conflict_share": 0.0, "regulatory_share": 0.0,
            "buffer": 0.2, "substitute_rate": 0.0}
    left = analogue.Fingerprint("a", "甲", "price", dict(base))
    right = analogue.Fingerprint("b", "乙", "price", {**base, "conflict_share": thin})
    spans = {"price_share": 0.0, "conflict_share": thin, "regulatory_share": 0.0,
             "buffer": 0.0, "substitute_rate": 0.0}
    assert left.distance(right, spans) == 0.5, left.distance(right, spans)
    # 若闸失效（分母改回极差），同一对会变成 1.0——这条是变异自证的靶心
    assert left.distance(right, spans) < 1.0
    # 冲击类型不同仍然直接判 1.0，闸不影响硬门槛
    other = analogue.Fingerprint("c", "丙", "physical", {**base, "conflict_share": thin})
    assert left.distance(other, spans) == 1.0


def test_phenomenon_is_card_data_not_code() -> None:
    """现象类别必须是**卡片字段**，不是代码里那张字典。

    它决定一张卡进不进得了同构参照库。留在代码里会有三个后果：加卡要改代码、
    领域判断无法被 review/diff、数据层没有分组依据。所以这里钉住：

    ① 每张有史实基准的卡都必须声明 phenomenon，且在登记表内；
    ② ``phenomenon_of`` 必须**卡片优先**——卡片改了而代码里的旧表没改时，
       结果要跟着卡片走，否则等于旧表仍是权威。
    """
    from core import analogue, cards as card_store

    library, _ = card_store.load_cards(include_draft=False)
    for card in library:
        if not card.ground_truth:
            continue  # 情景卡不是史料，允许为空
        assert card.phenomenon, f"{card.key} 有 ground_truth 却没声明 phenomenon"
        assert card.phenomenon in card_store.PHENOMENON_TYPES, (card.key, card.phenomenon)

    prefers = analogue.Fingerprint(
        key="1973_oil_crisis", label="x", shock_type="price",
        values={name: 0.0 for name in analogue.FEATURES}, phenomenon="粮食价格",
    )
    assert analogue.phenomenon_of(prefers) == "粮食价格", "卡片字段没有优先于代码旧表"
    legacy = analogue.Fingerprint(
        key="1973_oil_crisis", label="x", shock_type="price",
        values={name: 0.0 for name in analogue.FEATURES},
    )
    assert analogue.phenomenon_of(legacy) == analogue.PHENOMENON["1973_oil_crisis"]


def test_leave_one_out_reports_whether_it_can_fail() -> None:
    """留一法必须报出"这份命中率有多少是真正的检验"。

    改造前只有 accuracy，于是 17/17=100% 读起来像"五维很准"。真实情况是：
    每个冲击类型里只有一个多成员类别，唯一的异类总是排最远——命中几乎不可能失败。
    所以每一行都要带 ``可证伪``，并且"间距 < MIN_SPAN"必须被计成并列。
    """
    from core import analogue

    rows = analogue.leave_one_out()
    assert rows
    for row in rows:
        for column in ("间距", "并列数", "可证伪"):
            assert column in row, f"留一法缺列：{column}"
        if row["命中"] is not None:
            assert isinstance(row["可证伪"], bool)
            assert int(row["并列数"] or 0) >= 1

    stats = analogue.verifiability(rows)
    assert stats["scored"] == sum(1 for row in rows if row["命中"] is not None)
    assert stats["falsifiable"] + stats["unfalsifiable"] == stats["scored"]
    # 结构上不可能失败的行即使命中，也不许被算成"可证伪"的证据
    assert stats["falsifiable_hits"] <= stats["falsifiable"]
    assert "可证伪" in analogue.format_verifiability(stats)


def test_conflict_magnitude_anchored() -> None:
    """对峙成本必须落在史料能支撑的量级内，不能靠放大系数硬顶上去。

    两个锚点，都用可数的量，**都不涉及真值排序**（否则就是拿答案反推参数）：

      1979 英国：「不满之冬」罢工损失约 2974 万个工作日 ÷ 当时约 62.5 亿个年工作日
                  ≈ 0.48% 直接产出损失，乘 1.5–2 倍供应链中断 ⇒ 0.7%–1.0%。
      1973 英国：NIESR 1975 年报记 1974 年全部工业指数跌近 3%（制造业 −2%），
                  其中对峙的额外贡献约 1.5pp。

    旧值 `CONFLICT_AMPLIFY = 15` 让 1973 英国产生 11.3% 的对峙损失、gdp 口径合计
    14.5%，而同口径史料是 3% 量级——高估 5 倍。更麻烦的是它曾「对上」1979 卡的
    6.8% 锚点，但那个锚点是 1980 年工业生产降幅，主因是英镑升值 30%–40% 与利率 17%
    （见该卡 magnitude_basis 的归因警告）：**两个错误互相抵消出一个好看的比值**。
    """
    case = next(c for c in backtest.load_cases() if c.key == "1973_oil_crisis")
    sim = StrategicSandboxModel(
        case.graph, case.profile, shock_target=case.epicenter, seed=7,
        transmission_key="expectation", step_days=case.step_days,
    )
    sim.run(case.steps)
    row = next(r for r in sim.damage_report() if r["id"] == "GBR")
    assert 0.4 <= row["conflict_pct"] <= 3.0, row
    assert row["gdp_loss_pct"] <= 8.0, row
    # 1973 的排序必须回到真值的形状：日本最重。这条不是"调参调出来的"——
    # 它是量级修正的副产品；若有人把放大系数调回去，它会红。
    #
    # ★ 原来这里还断言了 `ITA > GBR`。撤掉国家尺度上的 `asset_multiplier` 之后
    # 它红了，而**红得对**：查 1973 卡，意英两国除 `asset_multiplier`（2.7 / 2.5）
    # 之外所有参数几乎逐字相同——`stock_days` 都是 45、`self_sufficiency` 都是 0.01、
    # `volatility` 0.60 / 0.55、`commodity_import_share` 0.013 / 0.012。
    # 也就是说那条断言**实质是在断言 asset_multiplier 的排序**，而国家的权益乘数
    # 是本轮刚论证过没有定义的量（真实宏观杠杆率日本最高，卡上最低）。
    #
    # 真值侧核实（IMF IFS《Oil Imports as a Share of GNP》，FRASER 转载 1980）：
    #   1973（涨价前）意大利 2.21%、英国 2.27% —— **英国略高**
    #   1974（涨价后）意大利 5.68%、英国 5.40% —— 意大利反超
    #   增量：意大利 +3.47pp、英国 +3.13pp，只差 0.34pp
    # 所以「意大利重于英国」在真值里是一个 0.3pp 量级的差，而模型能给出的
    # 可靠分辨率远大于它。断言它 = 断言噪声。
    # 历史评价上意大利确实最惨（「The plight of Italy is the most serious」，
    # 借债＋进口限制都止不住外流），但那来自**国际收支与借债能力**这条模型
    # 没有的通道，不是石油账单本身 —— 记为数据缺口，不拿排序去冒充。
    victims = {r["id"]: r["damage_pct"] for r in sim.damage_report() if r["id"] in ("JPN", "ITA", "GBR")}
    assert victims["JPN"] == max(victims.values()), victims
    # 日本必须**显著**最重，而不只是排第一：0.5pp 的领先说明石油依赖这条通道塌了
    assert victims["JPN"] - sorted(victims.values())[-2] > 0.5, victims


def test_ai_labels_do_not_invent_mechanisms() -> None:
    """标签必须自带限定词；AI 造出的机制名要被抓住，且不得静默过滤。

    2026-11-21 实例：代码把 `conflict_share` 只写成「对峙成本」，AI 在能源/中东
    语境下扩写成「存在**明确的**地缘对峙成本」——模型里没有这个变量，
    而那张卡的 conflict_share 只有 0.006。**数字幻觉有正则抓，机制幻觉此前没人抓**，
    可后者更危险：它读起来通顺、专业，没人会去查模型里到底有没有这个变量。

    这里钉四件事：
      1. 维度标签写「劳资对峙」，不能只写「对峙」（限定词是防幻觉的第一道闸）；
      2. 通道名里不许出现「制裁」——它属于市场准入，不属于劳资对峙；
      3. 提示词必须显式给出维度语义与「禁止发明机制」；
      4. `parse_verdict` 必须把造出来的机制名原样报出来（不静默过滤）。
    """
    import json

    from core import ai_analogue, analogue

    assert "劳资对峙" in analogue.CONDITION_RULES["conflict_share"][0]
    assert "劳资对峙" in ai_analogue.FEATURE_TEXT["conflict_share"]
    assert "制裁" not in ai_analogue.CHANNEL_TEXT["conflict"], ai_analogue.CHANNEL_TEXT["conflict"]

    import inspect

    prompt_source = inspect.getsource(ai_analogue.build_prompt)
    assert "维度语义" in prompt_source, "提示词没有给出维度语义"
    assert "劳资对峙" in prompt_source
    assert "禁止发明" in prompt_source, "提示词没有禁止发明机制"

    dirty = {
        "mechanism": "沙特通过地缘对峙成本向高依赖进口国传导",
        "matches": [],
        "decoys": [],
        "outside_library": [],
    }
    verdict = ai_analogue.parse_verdict(json.dumps(dirty, ensure_ascii=False), allowed_keys=())
    assert "地缘对峙" in verdict["invented_mechanisms"], verdict["invented_mechanisms"]
    # 原样报出，不改写：静默过滤会让人以为模型很守规矩
    assert "地缘对峙" in verdict["mechanism"]

    clean = {"mechanism": "价格通道经中等缓冲后向高进口占比国家传导", "matches": [], "decoys": [], "outside_library": []}
    verdict2 = ai_analogue.parse_verdict(json.dumps(clean, ensure_ascii=False), allowed_keys=())
    assert verdict2["invented_mechanisms"] == [], verdict2["invented_mechanisms"]


def test_lessons_are_self_consistent() -> None:
    """每张卡的「可迁移经验」前提必须在它自己身上成立。

    2026-12-03 加 lessons 时立刻抓到四处自相矛盾，两类原因截然不同：

      1. **写错前提**（4+7 集采、光伏）：判据变量选错——集采卡 price 恒为 0，
         用它当检验变量等于没检验；
      2. **卡与史实冲突**（小麦卡）：`substitute_rate` 是 0.75，
         因为「承接边 ÷ 总边数」把出口国之间的转单也算成了替代能力，
         而现实里粮食无替代。这条冲突本身值得记录，不该用一句
         「几乎无替代」把它盖住。

    所以这条测试既是护栏，也是**探针**：只要新写的经验前提在自家卡上不成立，
    smoke 会立刻指出来——它逼作者先想清楚「这条经验到底靠什么变量成立」。
    """
    import importlib.util
    from pathlib import Path

    from core import analogue, cards as card_store

    spec = importlib.util.spec_from_file_location(
        "lesson_audit", Path("run_lesson_audit.py")
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    lessons = mod.load_lessons()
    assert len(lessons) >= 20, f"经验覆盖不足：只有 {len(lessons)} 张卡"

    #: 必须传 card：`env_of` 的 control / fixed_cost / weight 来自卡片本身，
    #: 不传就恒为 0，含这些变量的前提会全部误判为不成立（2026-12-03 实测）。
    card_map = {card.key: card for card in card_store.load_cards(include_draft=True)[0]}
    missing = [key for key in lessons if key not in card_map]
    assert not missing, f"经验表里有不存在的卡片 key：{missing}"

    pool = {fp.key: fp for fp in analogue.fingerprints(include_scenario=True)}
    for key, items in lessons.items():
        fp = pool.get(key)
        if fp is None:
            continue
        env = mod.env_of(fp, card_map.get(key))
        for item in items:
            assert item.get("claim") and item.get("holds_when"), f"{key} 的经验缺字段"
            assert mod.holds(item["holds_when"], env), (
                f"{key} 的经验前提在自己身上不成立：{item['claim'][:30]}"
                f"（{item['holds_when']}，实际 {env}）"
            )


def test_coordinate_columns_have_tooltips() -> None:
    """机制坐标表的每一列都必须能在悬停时给出解释。

    `_table` 是按**列名**去 `glossary.TERMS` 里找解释的：名字差一个字，
    问号就静默消失。而界面上「这一列没解释」和「这一列不存在」长得一样，
    没人会去查——所以这里同时钉三件事：

      1. 五个坐标列名都在术语表里；
      2. 两个面板（检索面板 / AI 面板）真的用了这五个列名；
      3. 旧列名「对峙成本」不再出现——它会被读成「地缘对峙」，
         而模型里没有这个机制（2026-11-21 实测）。
    """
    import inspect

    from core import glossary, ui

    for name in ui.COORD_COLUMNS:
        assert name in glossary.TERMS, f"列「{name}」没有术语解释：悬停时不会出现问号"
        assert len(glossary.TERMS[name]) >= 20, f"「{name}」的解释太短，等于没说"

    # 解释必须写清「怎么读」，不能只有定义
    conflict_text = glossary.TERMS["劳资对峙成本"]
    assert "地缘" in conflict_text, "劳资对峙的解释没有排除「地缘对抗」——这正是要防的误读"

    for func in (ui._render_analogue_panel, ui._render_ai_analogue):
        source = inspect.getsource(func)
        for name in ui.COORD_COLUMNS:
            assert f'"{name}":' in source, f"{func.__name__} 里缺列「{name}」"
        assert '"对峙成本":' not in source, (
            f"{func.__name__} 仍有旧列名「对峙成本」：它会被读成地缘对峙"
        )


def test_diff_text_is_human_readable() -> None:
    """差异项必须写清「谁 vs 谁」与「门槛是多少」。

    2026-11-21 用户实测反馈「这里我没看懂」，根因三条：
      ① 写「本案例 / 对方」而不写名字 —— 读者要回头翻候选表才知道谁是谁；
      ② 「厚缓冲」「价格次要」不写阈值 —— 0.25 到底算多算少没人知道；
      ③ 多个维度用分号挤在一格 —— 读起来像电报。

    这三条都不是"表述风格"，而是**可读性缺陷**：同构项/差异项是这张表的
    主要输出，读不懂等于没算。所以这里把它钉住，避免以后又退回缩写。
    """
    import inspect

    from core import ai_analogue, analogue, ui

    pool = [fp for fp in analogue.fingerprints(include_scenario=False) if fp.key in analogue.PHENOMENON]
    spans = analogue.feature_ranges(pool)
    by_key = {fp.key: fp for fp in pool}
    target = by_key["2014_russia_food_ban"]
    other = by_key["2021_chip_shortage"]

    _, diff = analogue.compare(target, other, spans, left_label=target.label, right_label=other.label)
    assert diff, "这一对候选必须有差异项，否则测试没有验证力"
    text = " ".join(diff)
    assert "本案例" not in text and "对方" not in text, f"仍在用「本案例/对方」：{text}"
    assert "门槛" in text, f"差异项没有写门槛：{text}"

    # 每一条差异都只讲一维，编号后能数清「差几条」
    assert all(item.count("门槛") == 1 for item in diff), diff
    numbered = ui._numbered(["甲", "乙"])
    assert numbered.startswith("①") and "②" in numbered, numbered
    assert ui._numbered([]) == "无"
    assert ui._numbered(["只有一条"]) == "只有一条"

    # AI 支路必须复用同一份写法，否则两条路径会各说各话
    source = inspect.getsource(ai_analogue._compare)
    assert "describe_diff" in source, "AI 支路的差异项没有复用 analogue.describe_diff"


def test_coordinate_guide_is_written_down() -> None:
    """五维坐标的「怎么算、多大算大、怎么读」必须写进系统，而不是只活在对话里。

    2026-11-22 用户实测：「这里面的数字都是什么意思、价格次要是什么意思」。
    这说明表格只给了数，没给**读法**——而读法是这张表唯一的用途。

    这条测试钉五件事：
      1. 五个维度每个都有「公式 / 档位 / 读法 / 实例」四段，缺一段就是没写清；
      2. 档位必须写出具体门槛（不能只有「主导/次要」这种词）；
      3. 两条最容易被误读的话必须在（0 ≠ 没事、份额 ≠ 损失%）；
      4. 界面真的渲染这份说明（否则只是死代码）；
      5. 报告里也有同一份文字（否则界面与报告迟早说法不一）。
    """
    import inspect

    from core import analogue, backtest as bt, glossary, ui

    names = [item["name"] for item in glossary.COORDINATE_GUIDE]
    expected = ["价格份额", "劳资对峙成本", "监管成本", "缓冲（年）", "补偿供给"]
    assert names == expected, f"坐标说明缺维度或乱序：{names}"

    for item in glossary.COORDINATE_GUIDE:
        for key in ("formula", "bands", "reads", "example"):
            assert len(item[key]) >= 10, f"「{item['name']}」的 {key} 太短，等于没写"

    text = glossary.coordinate_guide_markdown()
    for name in names:
        assert name in text
    assert "≥0.5" in text and "≥0.1" in text, "档位没有写出具体门槛"
    assert "0.000 不等于" in text, "缺「0 不代表没事」这条误读提示"
    assert "份额不是损失百分比" in text, "缺「份额 ≠ 损失%」这条误读提示"
    assert "domestic_pass_through" in text, "缺口径边界说明（分子分母不同源）"

    # 界面与报告必须真的用到它
    ui_source = inspect.getsource(ui._render_analogue_panel) + inspect.getsource(ui._render_ai_analogue)
    assert "coordinate_guide_markdown" in ui_source, "界面上没有渲染坐标说明"
    assert "coordinate_guide_markdown" in inspect.getsource(bt.format_markdown), "报告里没有渲染坐标说明"


def test_power_anchor_and_rigidity() -> None:
    """power 由 GDP 换算；成本刚性让价格回落后损失继续扩大。"""
    # 1) power_anchor：2022 卡片用 GDP 标度
    card = next(item for item in card_store.load_cards()[0] if item.key == "2022_europe_energy")
    graph = card_store.compile_graph(card, card.profile)
    assert graph["power_anchor"]["reference_usd_tn"] == 25.5
    powers = {node["id"]: node["power"] for node in graph["nodes"]}
    assert powers["USA"] == 100
    assert powers["RUS"] == round(100 * 2.2 / 25.5)

    model = StrategicSandboxModel(graph, card.profile, shock_target="RUS", seed=1, step_days=card.step_days)
    # 编译时 power 取整用于展示，引擎保留原值，允许 0.5 以内差异
    assert abs(model.agents["RUS"].initial_power - powers["RUS"]) < 0.5

    # 2) 收入/成本分离：固定成本占比越高，同样的收入下滑吃掉越多利润
    def power_after(share: float, steps: int) -> float:
        data = {
            "nodes": [
                {"id": "S", "label": "供给方", "power": 90, "asset_multiplier": 1.5, "buffer_days": 120,
                 "volatility": 0.3, "fixed_cost_share": share, "strategic_intent_group": 1},
                {"id": "A", "label": "需求方", "power": 80, "asset_multiplier": 2.0, "buffer_days": 30,
                 "volatility": 0.3, "strategic_intent_group": 2},
            ],
            "edges": [{"source": "S", "target": "A", "weight": 10, "type": "trade"}],
            "epicenter_rent": {"after_steps": 0, "rate": 0.2, "decay_after": 2, "decay_rate": 0.5},
        }
        model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=3)
        model.run(steps)
        return model.agents["S"].power

    rigid = power_after(0.6, 8)
    flexible = power_after(0.0, 8)
    assert rigid < flexible, (rigid, flexible)

    # 会计恒等式：固定成本 60% + 收入掉到 70% → 利润率只剩 25%
    data = {
        "nodes": [
            {"id": "S", "label": "供给方", "power": 100, "asset_multiplier": 1.0, "buffer_days": 30,
             "volatility": 0.0, "fixed_cost_share": 0.6, "strategic_intent_group": 1},
        ],
        "edges": [],
    }
    model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=1)
    agent = model.agents["S"]
    agent.damage_factor = 0.7  # 收入掉 30%
    model.transmission.settle_costs(model)
    assert abs(agent.power - 100 * 0.25) < 1e-6, agent.power
    # 收入只掉 30%，被固定成本放大后实力掉了 75%；额外的 64% 是"利润率压缩"
    assert abs(agent.cost_penalty - (1 - 0.25 / 0.7)) < 1e-6, agent.cost_penalty

    # 3) 自给率：只被切断进口那一部分，等效缓冲被放大
    def damage_with(share: float) -> float:
        data = {
            "nodes": [
                {"id": "S", "label": "禁运方", "power": 60, "control": 25, "asset_multiplier": 1.0,
                 "buffer_days": 200, "volatility": 0.4, "strategic_intent_group": 1},
                {"id": "A", "label": "依赖方", "power": 90, "asset_multiplier": 2.0, "buffer_days": 70,
                 "volatility": 0.3, "self_sufficiency": share, "strategic_intent_group": 2},
            ],
            "edges": [{"source": "S", "target": "A", "weight": 10, "type": "trade"}],
        }
        model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=7)
        model.run(5)
        return next(row["damage_pct"] for row in model.damage_report() if row["id"] == "A")

    assert damage_with(0.65) < damage_with(0.0)  # 自给率高 → 受损轻


def test_historical_analogue() -> None:
    """历史同构坐标：留一验证要能找回同类，且区分"无候选"与"配错"。"""
    from core import analogue

    rows = analogue.leave_one_out()
    # 不写死案例数：卡片 phenomenon 已迁入 YAML 字段，PHENOMENON 仅作旧卡兜底；
    # 这里钉的是「留一法输出条数 == 全部历史卡片数」。
    hist_pool = [fp for fp in analogue.fingerprints(include_scenario=False) if analogue.is_historical(fp)]
    assert len(rows) == len(hist_pool) >= len(analogue.PHENOMENON) >= 10, (
        f"留一法输出 {len(rows)} 例，历史池 {len(hist_pool)} 例"
    )
    assert analogue.accuracy(rows) >= 0.70, analogue.accuracy(rows)

    by_case = {row["案例"]: row for row in rows}
    # 1973 与 1979 必须互为最近邻（同类能源价格冲击）
    assert by_case["1973 第一次石油危机"]["同构类别"] == "能源价格"
    assert by_case["1979 第二次石油危机"]["同构类别"] == "能源价格"
    trade = next(row for key, row in by_case.items() if "贸易战" in key)
    assert trade["命中"] is True, f"贸易战没能找回贸易准入同类：{trade}"
    assert trade["同构类别"] == "贸易准入", trade

    # 「同类仅此一例」显式披露守卫：库内各现象类别均已扩充至 >=5 例，
    # 这里用合成单例池单独钉住「无同类时必须标无候选且命中为 None」，防止该分支退化成死代码。
    synthetic_pool = [
        analogue.Fingerprint(
            key="syn_a", label="合成甲", shock_type="price",
            values={name: 0.2 for name in analogue.FEATURES}, phenomenon="独有类别",
        ),
        analogue.Fingerprint(
            key="syn_b", label="合成乙", shock_type="price",
            values={name: 0.3 for name in analogue.FEATURES}, phenomenon="对照类别",
        ),
        analogue.Fingerprint(
            key="syn_c", label="合成丙", shock_type="price",
            values={name: 0.35 for name in analogue.FEATURES}, phenomenon="对照类别",
        ),
    ]
    syn_rows = analogue.leave_one_out(pool=synthetic_pool)
    lonely = [row for row in syn_rows if "同类仅此一例" in str(row["最近同构"])]
    assert lonely, "同类只有一例的案例消失了：它必须出现在表里并标为无候选"
    assert all(row["命中"] is None for row in lonely)
    assert "无候选" in analogue.format_table(syn_rows)

    # 硬门槛：类型不同不互比
    fps = analogue.fingerprints(include_scenario=False)
    price = next(fp for fp in fps if fp.shock_type == "price")
    physical = next(fp for fp in fps if fp.shock_type == "physical")
    assert price.distance(physical) == 1.0


def test_analogue_group_dimensions() -> None:
    """「五维坐标」要按冲击类型读，不能按库读。

    2026-11-14 实测：距离的分母取**全库**极差，只要全库有分歧，某一维在某一组里
    就算"有效"——哪怕该组五例取值全同，分子恒 0、分母照占。物理断供组因此实际
    只有缓冲与承接两维在投票，距离被压成 2/5。排序不受影响（同一组除以同一个数），
    但「留一验证 7/8 = 五维都很准」这个读法是错的。

    同时钉住另一处：极差不足 MIN_SPAN 的维度**仍然参与投票**，只是改了分母。
    报告曾写它「不参与判定」，与同一张表里它出现在差异项自相矛盾。
    """
    from core import analogue

    pool = [fp for fp in analogue.fingerprints(include_scenario=False) if fp.key in analogue.PHENOMENON]
    rows = analogue.group_dimension_audit(pool)
    assert {row["shock_type"] for row in rows} == {fp.shock_type for fp in pool}

    for row in rows:
        group = [fp for fp in pool if fp.shock_type == row["shock_type"]]
        if len(group) < 2:
            # 单例组没有比较对象，不能报「维度都有效」——那是没比较，不是比过了
            assert row["comparable"] is False
            assert row["active"] == [] and row["flat"] == []
            continue
        assert row["comparable"] is True
        assert set(row["active"]) | set(row["flat"]) == set(analogue.FEATURES)
        assert not (set(row["active"]) & set(row["flat"]))
        for name in row["flat"]:
            assert len({fp.values[name] for fp in group}) == 1, (row["shock_type"], name)
        for name in row["active"]:
            assert len({fp.values[name] for fp in group}) > 1, (row["shock_type"], name)

    # 物理断供组：若它仍有「组内全员相同」的维度，报告必须把这层压降披露出来
    physical = next((row for row in rows if row["shock_type"] == "physical"), None)
    if physical and physical["comparable"] and physical["flat"]:
        assert len(physical["active"]) < len(analogue.FEATURES)

    # 极差不足 MIN_SPAN 但取值不等的维度：必须仍产生一条判定，不许静默跳过
    base = {
        "price_share": 0.2,
        "conflict_share": 0.0,
        "regulatory_share": 0.0,
        "buffer": 0.2,
        "substitute_rate": 0.0,
    }
    spans = {
        "price_share": 0.4,
        "conflict_share": 0.024,  # <= MIN_SPAN
        "regulatory_share": 0.9,
        "buffer": 0.4,
        "substitute_rate": 0.3,
    }
    left = analogue.Fingerprint("a", "甲", "price", {**base, "conflict_share": 0.024})
    right = analogue.Fingerprint("b", "乙", "price", {**base, "conflict_share": 0.006})
    same, diff = analogue.compare(left, right, spans)
    assert any("对峙" in item for item in same + diff), (same, diff)


def test_scene_fingerprint_matches_card_fingerprint() -> None:
    """同一张卡，走「卡片指纹」和「运行时沙盘」必须得到同一组五维。

    这是本次改动里**最重要的一条**：两条路径算法同源，但输入不同——
    一个数 ``card.relations``，一个数 ``data["edges"]``。只要 ``compile_graph``
    少搬一个字段（曾经就没搬 ``semantics``），两边就会在不报错的情况下
    用两套口径算同一个名字，而面板上并排显示时会显得完全正常。

    实测这条断言一次也没漂，但它漂的那天才真正需要它。
    """
    from core import ai_analogue, analogue

    cards, _ = card_store.load_cards()
    pool = analogue.fingerprints(include_scenario=True)
    by_key = {fp.key: fp for fp in pool}
    for card in cards:
        fp = by_key[card.key]
        data = card_store.as_sandbox_data(card, card.profile)
        scene = ai_analogue.scene_profile(
            data,
            card.profile,
            shock=card.epicenter,
            steps=card.steps,
            seed=7,
            step_days=card.step_days,
        )
        for name in ai_analogue.FEATURES:
            delta = abs(scene.values[name] - fp.values[name])
            assert delta < 1e-3, f"{card.key} 的 {name} 两条路径相差 {delta:.4f}"
        assert scene.shock_type == card.impact_kind, card.key
        assert scene.shock_source == "card", card.key
        assert not scene.missing, f"{card.key} 不该有缺维：{scene.missing}"


def test_ai_analogue_declares_shock_source() -> None:
    """类型来源必须能区分「卡片声明」与「推断」。

    自由沙盘（LLM 现造 / GDELT 抓的图）没有卡片，类型只能从通道占比推。
    推断可能是错的，而候选是按类型过滤的——**错一个类型，整张候选表就跑偏**。
    所以来源必须是一个字段，不是一句注释：界面据此决定要不要警告。
    """
    from core import ai_analogue, analogue

    cards, _ = card_store.load_cards()
    card = next(item for item in cards if item.key == "2023_red_sea_shipping")
    data = card_store.as_sandbox_data(card, card.profile)
    kwargs = dict(shock=card.epicenter, steps=card.steps, seed=7, step_days=card.step_days)

    declared = ai_analogue.scene_profile(data, card.profile, **kwargs)
    assert declared.shock_source == "card"
    assert declared.shock_type == card.impact_kind

    stripped = copy.deepcopy(data)
    stripped["provenance"].pop("impact_kind", None)
    inferred = ai_analogue.scene_profile(stripped, card.profile, **kwargs)
    assert inferred.shock_source == "inferred", "没有卡片声明时必须标成推断"
    # 推断结论可以和卡片一致——但一致不等于同源，来源字段是分开的
    assert inferred.shock_type in {"price", "physical", "access", "regulatory_cost", "mixed"}
    for source in ("card", "inferred"):
        assert source in ai_analogue.SHOCK_SOURCE_TEXT

    # 留一：卡片不能当自己的同构候选。不排除的话，距离恒为 0，
    # 每次检索的第一名都是「它自己」——一个看起来完美、实际毫无信息的结果。
    pool = analogue.fingerprints(include_scenario=True)
    spans = analogue.feature_ranges([fp for fp in pool if fp.key in analogue.PHENOMENON])
    found = ai_analogue.candidates(declared, pool, spans, k=5)
    assert found, "红海在同类型里应当有候选"
    assert all(item.key != card.key for item in found), "自己是自己的同构"


def test_ai_analogue_skips_missing_dims() -> None:
    """缺维不能按 0 参与比对。

    补偿供给要 ``edge["semantics"]``，而 GDELT / LLM 生成的图没有这个字段。
    若把「没标」当成空串再按 relief 计，任何沙盘都会凭空多出一条「无承接」
    的同构项，距离被系统性压低——**看起来更像历史，实际上只是缺数据**。
    """
    from core import ai_analogue, analogue

    cards, _ = card_store.load_cards()
    card = next(item for item in cards if item.key == "2023_red_sea_shipping")
    data = card_store.as_sandbox_data(card, card.profile)
    pool = analogue.fingerprints(include_scenario=True)
    spans = analogue.feature_ranges([fp for fp in pool if fp.key in analogue.PHENOMENON])
    kwargs = dict(shock=card.epicenter, steps=card.steps, seed=7, step_days=card.step_days)

    full = ai_analogue.scene_profile(data, card.profile, **kwargs)
    assert "substitute_rate" not in full.missing

    stripped = copy.deepcopy(data)
    for edge in stripped["edges"]:
        edge.pop("semantics", None)
    gap = ai_analogue.scene_profile(stripped, card.profile, **kwargs)
    assert "substitute_rate" in gap.missing, "缺 semantics 必须标成缺维"

    # 缺维不能出现在「差异项」里：否则等于拿一个没观测的值去比
    other = next(fp for fp in pool if fp.key == "2021_chip_shortage")
    same_items, diff_items = ai_analogue._compare(gap, other, spans)
    assert not any("补偿供给" in text for text in diff_items), diff_items
    assert not any("承接" in text for text in same_items), same_items


def test_ai_verdict_guards() -> None:
    """模型输出的四道闸：白名单、必填、库内重复、越界数字。

    四条都**不静默**：丢弃与越界都要进返回值，界面再显示出来。
    静默过滤会让结果看起来干净，而干净的原因只是没人看见被删了什么。
    """
    from core import ai_analogue, analogue

    library = [
        analogue.Fingerprint(
            key="2011_thai_flood",
            label="2011 泰国水灾",
            shock_type="physical",
            values={name: 0.0 for name in ai_analogue.FEATURES},
        )
    ]
    payload = {
        "mechanism": "价格通道为主，成本上升约 12%",
        "matches": [
            {"case_key": "2019_japan_korea_materials", "why": "都断供", "limits": "对方有替代源"},
            {"case_key": "编造出来的案例", "why": "x", "limits": "y"},
            {"case_key": "2011_tohoku_earthquake", "why": "只有 why", "limits": ""},
        ],
        "outside_library": [
            {"event": "2011 泰国洪灾汽车供应链中断", "period": "2011", "why": "x", "missing_fields": ["a"]},
            {"event": "1956 苏伊士运河危机", "period": "1956", "why": "运河断航", "missing_fields": ["航程天数"]},
        ],
        "decoys": [
            {"case_key": "1979_second_oil_crisis", "looks_like": "都像能源危机", "why_not": "机制不同"}
        ],
    }
    verdict = ai_analogue.parse_verdict(
        json.dumps(payload, ensure_ascii=False),
        ["2019_japan_korea_materials"],
        library=library,
    )
    assert [m["case_key"] for m in verdict["matches"]] == ["2019_japan_korea_materials"]
    assert any("编造出来的案例" in item for item in verdict["dropped"]), verdict["dropped"]
    assert any("2011_tohoku_earthquake" in item for item in verdict["dropped"]), "缺 limits 必须丢弃"
    assert verdict["duplicates"], "库内案例被当成库外推荐时必须点出来"
    assert [item["event"] for item in verdict["outside_library"]] == ["1956 苏伊士运河危机"]
    assert verdict["numeric_claims"], "模型写了百分比必须被记下来"
    assert len(verdict["decoys"]) == 1


def test_prior_warnings_respects_role_and_caliber() -> None:
    """先验警告只问"能解释"的偏离，不把角色差异与口径差异报成异常。

    两条都是 2026-12-05 全库实测：
      · ``control`` 的 23 个命中里 22 个是震中（96%）——震中按定义就是
        控制力最高的一方，报它等于把"谁是震中"复述一遍；
      · ``buffer_days`` 的 18 条里 13 条只来自"中位 2 倍"，而它的天数口径
        跨卡不同（库存 / 进口覆盖 / 准入），倍数比较没有意义。
    """
    from core import prior

    cards, _ = card_store.load_cards(include_draft=True)

    # ① 震中的 control 即便出界也不报。先找一组「合法值能出界」的参照组，
    #    否则 stub 即使不被豁免也不会触发，这条测试就是恒真的。
    reference = None
    for card in cards:
        if not (card.phenomenon and card.usable):
            continue
        stats = prior.parameter_prior(card.phenomenon, "control")
        if stats and stats["max"] < 100:
            reference = card
            break
    assert reference is not None, "没有一组 control 的上界 < 100，本测试失去判别力"
    stub = types.SimpleNamespace(
        key="stub",
        phenomenon=reference.phenomenon,
        epicenter="EPI",
        actors=[types.SimpleNamespace(id="EPI", attrs={"control": 100})],
    )
    assert prior.prior_warnings(stub) == []

    # ② buffer_days 落在同类区间内、但超过中位 3 倍时不报；只报真出界。
    probe = None
    for phenomenon in sorted({card.phenomenon for card in cards if card.phenomenon}):
        stats = prior.parameter_prior(phenomenon, "buffer_days")
        if stats and stats["median"] * 3 < stats["max"]:
            probe = (phenomenon, stats["median"] * 3)
            break
    assert probe, "没有一组能让 buffer_days「倍数超限但不出界」，本测试失去判别力"
    phenomenon, value = probe
    stub.actors = [types.SimpleNamespace(id="A", attrs={"buffer_days": value})]
    assert not any("`buffer_days`" in item for item in prior.prior_warnings(stub))
    assert "buffer_days" in prior.OUT_OF_RANGE_ONLY
    assert "control" in prior.EPICENTER_EXEMPT


def test_prior_adoption_is_explicit_and_bounded() -> None:
    """采纳同类先验只用于对照重跑：目标值必须在同类区间内，且不写回卡片。

    真实用途（2026-12-05 实测）：2011 泰国洪灾的 NIDEC/STX 控制力出界，
    采纳后重跑 TOSHIBA -9.3pp、STX -7.1pp，但前三名次序不变。结论是
    「这次偏离不改变排序」，不是「原值正确」——这两句话不能混。
    """
    import copy

    import run_branch_compare as branch
    from core import prior

    cards, _ = card_store.load_cards(include_draft=True)
    card = next(item for item in cards if item.key == "2011_thai_flood")
    deviations = prior.prior_deviations(card)
    assert deviations, "2011 卡应当有控制力偏离（前提失效，不是在通过）"
    for item in deviations:
        assert item.low <= item.target <= item.high, item
        assert item.kind in {"out", "multiple"}, item
        if item.kind == "out":
            assert item.target in (item.low, item.high), item

    graph = copy.deepcopy(backtest.card_to_case(card).graph)
    adopted = branch._adopt_prior(graph, card)
    assert len(adopted) == len(deviations), (len(adopted), len(deviations))
    by_id = {node["id"]: node for node in graph["nodes"]}
    for item, before in adopted:
        assert by_id[item.actor][item.field_name] == item.target
        assert abs(before - item.target) > 1e-9

    #: 采纳是内存内的对照输入，不是校正：卡片文件与 actor 原值必须原样。
    engine_card = next(item for item in cards if item.key == "2011_thai_flood")
    assert float(next(actor for actor in engine_card.actors if actor.id == "NIDEC").attrs["control"]) == 70


def test_cross_type_candidates_are_research_only() -> None:
    """跨类型对照必须标出 ``type_mismatch``，且不进入生产路径。

    背景（2026-12-05）：2026 稀土卡与 2010 稀土限制、BIS 卡与 2022 芯片管制，
    坐标几乎全同，却因 ``physical`` / ``access`` 的门槛互不可见。两张卡改成
    ``access`` 后已回到同类候选池；跨类型函数仍保留，只用于"只是标签不同"
    的研究场景——它不能被 ``prior`` / ``verdict`` 调用，也不参与任何闸门。
    """
    import inspect

    from core import analogue
    from core import prior as prior_mod
    from core import verdict as verdict_mod

    pool = analogue.fingerprints(include_scenario=True)
    historical = [fp for fp in pool if analogue.is_historical(fp)]
    target = next(fp for fp in pool if fp.key == "2026_critical_minerals_controls")
    rows = analogue.cross_type_candidates("2026_critical_minerals_controls", k=len(historical))
    assert rows, "跨类型对照没有返回任何候选"
    distances = [item.distance for item in rows]
    assert distances == sorted(distances), "候选没有按距离升序"
    for item in rows:
        assert item.type_mismatch == (item.fingerprint.shock_type != target.shock_type), item
    assert any(item.type_mismatch for item in rows), "列表里没有任何类型不同项"

    # 同类型检索仍严格过滤类型
    same = analogue.analogue_for("2026_critical_minerals_controls", k=5)
    assert same and all(
        "export_control" in (fp.instruments or (fp.instrument,)) for _, fp in same
    )
    # 未标工具的卡沿用旧逻辑：按 shock_type 分池，不因候选标了 instrument 被排除
    legacy = analogue.analogue_for("2026_shipping_carbon_levy", k=5)
    assert legacy and all(fp.shock_type == "price" for _, fp in legacy)

    # 类型修正后，两张政策卡的真正孪生已回到同类候选池
    critical = {fp.key for _, fp in analogue.analogue_for("2026_critical_minerals_controls", k=6)}
    assert "2010_china_rare_earth" in critical, critical
    chips = {fp.key for _, fp in analogue.analogue_for("2026_bis_remote_compute_rule", k=3)}
    assert "2022_us_chip_export_control" in chips, chips

    # 生产路径不调用跨类型函数（源码级检查，防"顺手接进闸门"）
    for module in (prior_mod, verdict_mod):
        assert "cross_type_candidates" not in inspect.getsource(module), module.__name__


def test_analogue_band_does_not_split_ties() -> None:
    """并列带必须包含所有与最近者差 < ``TIE_DISTANCE`` 的候选，不能按 k 截断。

    用红海卡（未标 ``instrument``，走旧的同通道分池）验证「带 = 排序前缀」；
    稀土卡另验 ``instrument`` 分池后 2010 稀土仍在带内。
    """
    from core import analogue

    band = analogue.analogue_band("2023_red_sea_shipping")
    assert band and len(band) >= 3
    best = band[0][0]
    assert all(distance <= best + analogue.TIE_DISTANCE for distance, _ in band)
    top = analogue.analogue_for("2023_red_sea_shipping", k=len(band))
    assert [distance for distance, _ in top] == [distance for distance, _ in band]

    rare = {fp.key for _, fp in analogue.analogue_band("2026_critical_minerals_controls")}
    assert "2010_china_rare_earth" in rare, rare


def test_instrument_pool_prefers_same_tool() -> None:
    """同构先按政策工具分池，再按坐标距离；未标工具的卡沿用旧逻辑。

    稀土出口许可与芯片出口管制通道可以不同，但工具相同。2026-12-05 前，
    按 ``shock_type`` 分池会把它们互相排除，把苏伊士/巴拿马放进来。
    """
    from core import analogue

    cards, _ = card_store.load_cards(include_draft=True)
    by_key = {card.key: card for card in cards}
    for key in (
        "2010_china_rare_earth",
        "2022_us_chip_export_control",
        "2026_critical_minerals_controls",
        "2026_bis_remote_compute_rule",
    ):
        assert by_key[key].instrument == "export_control", key

    pool = analogue.analogue_for("2026_critical_minerals_controls", k=5)
    assert pool, "仪器分池后没有候选"
    assert len(pool) >= 5, len(pool)
    assert all(
        "export_control" in (fp.instruments or (fp.instrument,)) for _, fp in pool
    )
    keys = {fp.key for _, fp in pool}
    assert {"2010_china_rare_earth", "2022_us_chip_export_control"} <= keys, keys

    #: 已标工具：候选池只留同族；红海全部落在 blockade（允许副工具成员）
    blocked = analogue.analogue_band("2023_red_sea_shipping")
    assert blocked and all(
        "blockade" in (fp.instruments or (fp.instrument,)) for _, fp in blocked
    )

    #: 价格族：统一标 price_shock，候选仍是价格通道
    legacy = analogue.analogue_for("2026_shipping_carbon_levy", k=5)
    assert legacy and all(fp.shock_type == "price" for _, fp in legacy)

    #: 真正的未标卡：回退到 shock_type（合成指纹，不依赖某张卡是否已标）
    from core.analogue import Fingerprint, _candidate_pool

    target = Fingerprint(key="t", label="t", shock_type="access", values={}, instrument="")
    peer = Fingerprint(key="p", label="p", shock_type="access", values={}, instrument="")
    candidates, ignore_type = _candidate_pool(target, [peer])
    assert not ignore_type and [fp.key for fp in candidates] == ["p"]


def test_outcome_overlap_is_the_candidates_own_fidelity() -> None:
    """同构候选要带「锚点自身复现度」，且与单案例回测同值。

    机制像不等于可迁移：如果模型在该历史案例自己身上都复现不了史实排序，
    这个锚点就不能单独支撑结论。它是「候选可不可信」，不是跨案例方向匹配。
    """
    import copy

    from core import analogue, backtest as bt

    value = analogue.outcome_overlap("2010_china_rare_earth")
    assert value is not None and 0.0 <= value <= 1.0, value

    card = next(
        item
        for item in card_store.load_cards(include_draft=True)[0]
        if item.key == "2010_china_rare_earth"
    )
    score = bt.evaluate_case(bt.card_to_case(card), "expectation", seeds=(0,))
    assert value == round(float(score.overlap), 3), (value, score.overlap)

    #: 情景卡没有史实排序，不能编一个复现度
    assert analogue.outcome_overlap("2026_critical_minerals_controls") is None


def test_outcome_overlap_uses_requested_model() -> None:
    """锚点复现度必须按当前传导模型算，不能永远拿 expectation 冒充。"""
    from core import analogue, backtest as bt

    card = next(
        item
        for item in card_store.load_cards(include_draft=True)[0]
        if item.key == "2011_thai_flood"
    )
    value = analogue.outcome_overlap(card.key, "economic")
    assert value is not None and 0.0 <= value <= 1.0
    score = bt.evaluate_case(bt.card_to_case(card), "economic", seeds=(0,))
    assert value == round(float(score.overlap), 3), (value, score.overlap)


def test_outcome_profile_reports_model_dependence() -> None:
    """锚点要在多个模型下看，不能只报当前模型的一个数。"""
    from core import analogue

    profile = analogue.outcome_profile(
        "2021_suez_ever_given", models=("expectation", "economic")
    )
    assert set(profile) == {"expectation", "economic"}
    assert all(value is None or 0.0 <= value <= 1.0 for value in profile.values())
    hits, total = analogue.anchor_hits(profile)
    assert total == 2 and 0 <= hits <= 2
    assert analogue.outcome_profile("2026_critical_minerals_controls") == {}


def test_anchor_verdict_threshold_is_explicit() -> None:
    """模型命中要压成可测试的分档，不能只在提示词里写「少于 3 个」。"""
    from core import analogue

    assert analogue.anchor_verdict(0, 5) == "不可用"
    assert analogue.anchor_verdict(2, 5) == "不稳"
    assert analogue.anchor_verdict(3, 5) == "较稳"
    assert analogue.anchor_verdict(5, 5) == "强"
    assert analogue.anchor_verdict(4, 5) == "较稳"
    assert analogue.anchor_verdict(0, 0) == "不可用"


def test_anchor_label_and_pool_size() -> None:
    """锚点分档必须沿用回测阈值；池子厚度必须可查（薄池只能当弱证据）。"""
    from core import analogue

    assert analogue.anchor_label(None) == "无史实基准"
    assert analogue.anchor_label(0.0) == "未命中"
    assert analogue.anchor_label(0.5) == "部分命中"
    assert analogue.anchor_label(1.0) == "方向命中"

    assert analogue.pool_size("2023_red_sea_shipping") >= 5
    assert analogue.pool_size("2026_critical_minerals_controls") >= 5
    assert analogue.pool_size("not_a_card") == 0


def test_instrument_pool_audit_reports_thin_families() -> None:
    """审计必须把「哪些工具族不足 5 例」印出来，不能只报带内几例。"""
    import run_analogue_audit as audit

    text = "\n".join(audit.instrument_audit())
    assert "export_control" in text
    assert "trade_restriction" in text
    assert "price_shock" in text
    assert "不足" not in text

