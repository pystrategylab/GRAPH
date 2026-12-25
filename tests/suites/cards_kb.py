from __future__ import annotations

from .shared import *  # noqa: F401,F403
from .shared import _gdelt_rows, _install_pyvis_stub

def test_draft_cards_never_enter_reference_pool() -> None:
    """草稿卡**永远不能**被当成历史同构候选或类内先验。

    这条防的是一个刚被引入的失效：``phenomenon`` 进了卡片字段之后，draft 卡也会
    带上现象类别，于是「有 phenomenon 就算史料」的旧写法会把没签核的骨架
    塞进候选项——它们坐标齐全、看着像史料，唯独数值没核过。

    三条断言各钉一个入口：
      ① ``prior.historical_cards`` 里没有 draft；
      ② ``analogue.is_historical`` 对 draft 指纹恒为 False；
      ③ 草稿数量 > 0（否则本测试会因为"没有草稿"而变成恒真）。
    """
    from core import analogue, cards as card_store, prior

    cards, _ = card_store.load_cards(include_draft=True)
    drafts = [card for card in cards if card.status == "draft"]
    assert drafts, "库里没有草稿卡：本测试的前提失效（不是在通过，是没被测到）"

    reference = {card.key for card in prior.historical_cards()}
    leaked = [card.key for card in drafts if card.key in reference]
    assert not leaked, f"草稿卡混进参照库：{leaked}"

    pool = analogue.fingerprints(include_scenario=True)
    by_key = {fp.key: fp for fp in pool}
    for card in drafts:
        fp = by_key.get(card.key)
        if fp is None:
            continue
        assert fp.draft, f"{card.key} 的指纹没标 draft"
        assert not analogue.is_historical(fp), f"{card.key} 被当成史料候选"


def test_calibration_is_checked_without_ground_truth() -> None:
    """没有 ``ground_truth`` 的卡片，``calibration`` 也必须被校验。

    2026-12-04 发现的失效：``calibration`` 与 ``epicenter_rent`` 两段校验被嵌在
    ``if isinstance(truth, dict):`` 里，于是七张情景卡（有 price_shock、无 ground_truth）
    的 calibration 声称**一次都没被校验过**。而 ``calibration`` 的全部意义就是
    「这些数我声称有出处、那些是我拍的」——不被校验的声称等于没有声称。

    这与文件里已有的同类修正（``price_shock`` 被特意挪到 truth 块外）是同一个坑，
    所以这里钉两条：
      ① 无 ground_truth 时，``judgment`` 里的未定义字段必须报错；
      ② ``card_level_sourced`` 只接受白名单，否则它会退化成第二个 ``note``。
    """
    from core import cards as card_store

    base = {
        "key": "t_probe",
        "label": "探针",
        "profile": "macro",
        "epicenter": "A",
        "steps": 3,
        "step_days": 60,
        "sources": ["源"],
        "actors": [
            {"id": "A", "label": "甲", "role": "震中", "power": 50, "evidence": ["S1"]},
            {"id": "B", "label": "乙", "role": "受害方", "power": 40, "evidence": ["S1"]},
        ],
        "relations": [
            {"source": "A", "target": "B", "type": "trade", "weight": 5, "evidence": ["S1"]}
        ],
        "status": "draft",
    }
    assert "ground_truth" not in base, "本测试的前提是「没有 ground_truth」"

    bad_field = dict(base)
    bad_field["calibration"] = {"sourced": [], "judgment": ["不存在的字段"]}
    errors, _ = card_store.validate(bad_field, None, strict=False)
    assert any("含未定义字段" in item for item in errors), (
        "calibration 在没有 ground_truth 的卡上没被校验——校验被嵌回 truth 块了",
        errors,
    )

    bad_level = dict(base)
    bad_level["calibration"] = {"sourced": [], "judgment": [], "card_level_sourced": ["随便写的"]}
    errors, _ = card_store.validate(bad_level, None, strict=False)
    assert any("未知卡片级字段" in item for item in errors), errors

    ok_level = dict(base)
    ok_level["calibration"] = {
        "sourced": [],
        "judgment": [],
        "card_level_sourced": ["price_shock.multiple"],
    }
    errors, _ = card_store.validate(ok_level, None, strict=False)
    assert not any("card_level_sourced" in item for item in errors), errors


def test_settlement_separates_no_record_from_zero_record() -> None:
    """「实验性签核 + 论证」要能成为**可检查的终态**，而它的判据不能混淆两件事。

    这条防的是一个刚踩到的失效：``pivotal`` 用真值判断时，``pivotal: []``
    （测过、承重字段为 0）和「根本没测」都返回 ``unregistered``，于是 11 张
    结论完全不依赖判断值的卡被报成"漏测"。**测出零是结论，没测过是待办。**

    五条断言各钉一个状态，缺一条都会让"结项"变成一句口号：
      ① 缺 ``pivotal`` 键 ⇒ unregistered（不能当成已结项）
      ② ``pivotal: []``   ⇒ settled（承重为零，无事可结项）
      ③ 承重字段全有交代 ⇒ settled
      ④ 承重字段有缺口   ⇒ open，且缺口要点名
      ⑤ ``signoff=human`` 优先 ⇒ human（不论 pivotal 如何）
    """
    from core import cards as cs

    base = {
        "key": "t_probe",
        "label": "探针",
        "profile": "macro",
        "epicenter": "A",
        "steps": 3,
        "step_days": 60,
        "sources": ["源"],
        "status": "verified",
        "actors": [
            {"id": "A", "label": "甲", "role": "震中", "power": 50, "evidence": ["S1"]},
            {"id": "B", "label": "乙", "role": "受害方", "power": 40, "evidence": ["S1"]},
        ],
        "relations": [
            {"source": "A", "target": "B", "type": "trade", "weight": 5, "evidence": ["S1"]}
        ],
    }

    import tempfile
    from pathlib import Path as _Path

    import yaml as _yaml

    def card(calibration: dict, actor_extra: dict | None = None) -> cs.Card:
        """走**真实的载入路径**（写临时 YAML → load_card），不手工拼 Card。

        理由：手工拼很容易绕开 ``validate``，于是测试通过而卡片实际非法——
        这个库已经因为"校验被嵌在错误的分支里"吃过一次亏。

        ``actor_extra`` 用来给**所有节点**补同一组字段（测"部分节点已核"时，
        必须先让每个节点都载着那个字段，否则"承载节点集合"只有一处）。
        """
        actors = [dict(item) for item in base["actors"]]
        if actor_extra:
            actors = [{**item, **actor_extra} for item in actors]
        payload = {**base, "calibration": calibration, "actors": actors}
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".yaml", delete=False, encoding="utf-8"
        )
        try:
            _yaml.safe_dump(payload, handle, allow_unicode=True, sort_keys=False)
            handle.close()
            return cs.load_card(handle.name)
        finally:
            _Path(handle.name).unlink(missing_ok=True)

    # ① 没有 pivotal 键 ⇒ 未登记
    assert card({"signoff": "experimental"}).settlement == "unregistered"

    # ② 登记为空的承重列表 ⇒ 结项（测过，承重 0）
    zero = card({"signoff": "experimental", "pivotal": [], "judgment": ["power"]})
    assert zero.settlement == "settled", zero.settlement

    # ③ 承重字段有交代（这里用 reasoned）⇒ 结项
    argued = card(
        {
            "signoff": "experimental",
            "pivotal": ["power"],
            "judgment": ["power"],
            "reasoned": {"control": "论证"},
        }
    )
    # power 不在 reasoned 里 ⇒ 应判 open；改成 control 才结项
    assert argued.settlement == "open", argued.settlement
    closed = card(
        {
            "signoff": "experimental",
            "pivotal": ["power"],
            "judgment": [],
            "sourced": ["power"],
        }
    )
    assert closed.settlement == "settled", closed.settlement

    # ④ **部分节点已核不算交代**：两个节点都填了 buffer_days，只核了其中一个
    #    ⇒ 仍要报 open。否则"只查了三个国家"会让整列算作已结项，未核的节点搭便车
    #    （1990 海湾卡把韩国排错，就是这么一路放行的）。
    partial_full = card(
        {
            "signoff": "experimental",
            "pivotal": ["buffer_days"],
            "judgment": ["buffer_days"],
            "node_sourced": {"A": ["buffer_days"], "B": ["buffer_days"]},
        },
        actor_extra={"buffer_days": 90},
    )
    assert partial_full.settlement == "settled", partial_full.settlement
    partial_half = card(
        {
            "signoff": "experimental",
            "pivotal": ["buffer_days"],
            "judgment": ["buffer_days"],
            "node_sourced": {"B": ["buffer_days"]},
        },
        actor_extra={"buffer_days": 90},
    )
    assert partial_half.settlement == "open", partial_half.settlement
    assert partial_half.pivotal_unattributed == ("buffer_days",)

    # ⑤ human 优先
    human = card({"signoff": "human", "pivotal": ["power"]})
    assert human.settlement == "human"


def test_commodity_share_is_derived_from_bill() -> None:
    """商品进口占比必须能**由发票算出来**，而不是只接受一个手填比值。

    2026-12-05 的教训：``commodity_import_share`` 决定价格通道的国别次序，
    但抽验三个节点发现实测比卡片值低 1.5—8 倍——填的是「占贸易额」而非「占 GDP」。
    两种口径都自洽，**内部不变量查不出来**（试过「账单不得超过全部进口」，
    37 个可校验节点全部通过），所以只能改数据结构：交发票，比值现算。

    三条断言各钉一个失效：
      ① 有账单 + GDP ⇒ 比值 == 账单 ÷ (GDP×1000)，并进 ``derivations``；
      ② 账单与手填比值冲突 ⇒ **报错**（两套口径并存比一个错值更危险）；
      ③ 只有账单、缺 GDP ⇒ 报警而不是静默算个 0。
    """
    import tempfile
    from pathlib import Path as _Path

    import yaml as _yaml

    from core import cards as cs

    base = {
        "key": "t_share",
        "label": "探针",
        "profile": "macro",
        "epicenter": "A",
        "steps": 3,
        "step_days": 60,
        "sources": ["源"],
        "status": "draft",
        "actors": [
            {"id": "A", "label": "甲", "role": "震中", "power": 50, "evidence": ["S1"]},
            {
                "id": "B",
                "label": "乙",
                "role": "受害方",
                "power": 40,
                "commodity_import_usd_bn": 5.845135,
                "gdp_usd_tn": 0.279117,
                "evidence": ["S1"],
            },
        ],
        "relations": [
            {"source": "A", "target": "B", "type": "trade", "weight": 5, "evidence": ["S1"]}
        ],
    }

    def load(payload: dict):
        handle = tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False, encoding="utf-8")
        try:
            _yaml.safe_dump(payload, handle, allow_unicode=True, sort_keys=False)
            handle.close()
            return cs.load_card(handle.name)
        finally:
            _Path(handle.name).unlink(missing_ok=True)

    card = load(base)
    graph = cs.compile_graph(card)
    by_id = {node["id"]: node for node in graph["nodes"]}
    #: 断言用**相对误差**而不是等式：编译图会把节点字段按各自的精度舍入
    #: （GDP 到 0.01 万亿美元、账单到 0.01 十亿美元），派生值因此与"未经舍入的
    #: 精确算术"有 1—2% 的差。把等式写死会得到一个永远修不好的测试，
    #: 而那正是本项目最反对的一类测试——它测的是舍入实现，不是口径正确性。
    expected = 5.845135 / (0.279117 * 1000)
    actual = by_id["B"]["commodity_import_share"]
    assert abs(actual - expected) / expected < 0.02, (actual, expected)
    derived = [row for row in graph["derivations"] if row["field"] == "commodity_import_share"]
    assert derived and derived[0]["entity"] == "B", graph["derivations"]
    assert "10" in derived[0]["formula"] or "1000" in derived[0]["formula"]

    # ② 手填值与发票冲突 ⇒ 报错
    conflict = {**base}
    conflict["actors"] = [
        dict(base["actors"][0]),
        {**base["actors"][1], "commodity_import_share": 0.032},
    ]
    errors, _ = cs.validate(conflict, None, strict=False)
    assert any("相差超过 10%" in item for item in errors), errors

    # ③ 有账单缺 GDP ⇒ 报警
    lonely = {**base}
    lonely["actors"] = [
        dict(base["actors"][0]),
        {
            key: value
            for key, value in base["actors"][1].items()
            if key != "gdp_usd_tn"
        },
    ]
    errors, warnings = cs.validate(lonely, None, strict=False)
    assert not errors, errors
    assert any("无法派生" in item for item in warnings), warnings


def test_price_ranking_is_limited_to_invoiced_nodes() -> None:
    """价格通道的排序只能**在有发票的节点之间**成立。

    2026-12-05 的口径故事：``commodity_import_share`` 决定价格通道的国别次序，
    而 114 个节点里只有 3 个交出了账单（账单金额 + GDP），其余是手填比值，
    抽验显示偏高 1.5—8 倍。

    这里钉的是**限域**这件事本身——它与参照组闸门性质不同：那道是否决
    （不够格就不印名次），这道是缩小范围（只在有支撑的子集里排）。

      ① ``price_scope`` 要能分出 eligible / unbacked；
      ② 有资格集合非空时，名次只在这些节点之间，且排除项要点名；
      ③ 一个都没有时，判据直接判 flat（gate=scope），而不是退回全量排序。
    """
    import tempfile
    from pathlib import Path as _Path

    import yaml as _yaml

    from core import cards as cs, verdict as vd

    base = {
        "key": "t_scope",
        "label": "探针",
        "profile": "macro",
        "epicenter": "A",
        "steps": 3,
        "step_days": 60,
        "sources": ["源"],
        "status": "draft",
        "price_shock": {"multiple": 2.0, "caliber": "peak", "share_caliber": "grain_import_bill"},
        "actors": [
            {"id": "A", "label": "甲", "role": "震中", "power": 50, "evidence": ["S1"]},
            {
                "id": "B",
                "label": "乙",
                "role": "受害方",
                "power": 40,
                "commodity_import_usd_bn": 4.0,
                "gdp_usd_tn": 0.2,
                "evidence": ["S1"],
            },
            {
                "id": "C",
                "label": "丙",
                "role": "受害方",
                "power": 40,
                "commodity_import_usd_bn": 2.0,
                "gdp_usd_tn": 0.5,
                "evidence": ["S1"],
            },
            {
                "id": "D",
                "label": "丁",
                "role": "受害方",
                "power": 30,
                "commodity_import_share": 0.03,
                "evidence": ["S1"],
            },
        ],
        "relations": [
            {"source": "A", "target": "B", "type": "trade", "weight": 5, "evidence": ["S1"]},
            {"source": "A", "target": "C", "type": "trade", "weight": 5, "evidence": ["S1"]},
            {"source": "A", "target": "D", "type": "trade", "weight": 5, "evidence": ["S1"]},
        ],
    }

    def load(payload: dict):
        handle = tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False, encoding="utf-8")
        try:
            _yaml.safe_dump(payload, handle, allow_unicode=True, sort_keys=False)
            handle.close()
            return cs.load_card(handle.name)
        finally:
            _Path(handle.name).unlink(missing_ok=True)

    # ① 分档
    scope = cs.price_scope(load(base))
    assert scope["mode"] == "partial", scope
    assert set(scope["eligible"]) == {"B", "C"}, scope
    assert scope["unbacked"] == ["D"], scope

    # ② 限域：名次只在前两个之间，丁被排除
    rows = [
        {"id": "B", "entity": "乙", "damage_pct": 30.0},
        {"id": "C", "entity": "丙", "damage_pct": 12.0},
        {"id": "D", "entity": "丁", "damage_pct": 2.0},
    ]
    full = vd.verdict(rows)
    assert full["n"] == 3 and full["ranking"][:3] == ["乙", "丙", "丁"]
    scoped = vd.verdict(rows, eligible=scope["eligible"], scope_note=scope["note"])
    assert scoped["n"] == 2, scoped
    assert scoped["ranking"] == ["乙", "丙"], scoped["ranking"]
    assert scoped["scope_excluded"] == ["D"], scoped

    # ③ 一个都没有 ⇒ 直接 flat，不退回全量
    only_judged = {**base}
    only_judged["actors"] = [
        dict(base["actors"][0]),
        dict(base["actors"][3]),
    ]
    only_judged["relations"] = [dict(base["relations"][2])]
    empty = cs.price_scope(load(only_judged))
    assert empty["mode"] == "none", empty
    blocked = vd.verdict([{"id": "D", "entity": "丁", "damage_pct": 9.0}], eligible=[])
    assert blocked["level"] == "flat" and blocked["gate"] == "scope", blocked
    assert blocked["ranking"] is None


def test_gdelt_pipeline() -> None:
    events = parse_events(_gdelt_rows(), watchlist=["USA", "CHN", "TWN", "GBR"])
    assert len(events) == 4  # GOV / 自环 / 短行被剔除
    assert all(event["a1"] != event["a2"] for event in events)

    limited = parse_events(_gdelt_rows(), watchlist=["USA", "GBR"])
    assert len(limited) == 1 and {limited[0]["a1"], limited[0]["a2"]} == {"USA", "GBR"}

    result = build_graph(events, GEOPOLITICS, top_edges=10, max_nodes=10, min_events=1)
    pairs = {frozenset((edge["source"], edge["target"])) for edge in result.edges}
    assert frozenset(("USA", "CHN")) in pairs
    assert frozenset(("GOV", "USA")) not in pairs

    conflict = next(edge for edge in result.edges if frozenset(("USA", "CHN")) == frozenset((edge["source"], edge["target"])))
    assert conflict["type"] == "sanction"
    assert 1 <= conflict["weight"] <= 10
    assert conflict["mentions"] == 20 and conflict["avg_tone"] < 0
    assert all(1 <= node["power"] <= 100 for node in result.nodes)
    assert {node["label"] for node in result.nodes} >= {"美国", "中国"}
    assert "GDELT" in result.analytical_summary


def test_merge_attributes() -> None:
    schema = build_attribute_schema(MACRO)
    assert "edges" not in schema.model_fields
    assert "asset_multiplier" in schema.model_fields["nodes"].annotation.__args__[0].model_fields

    base = {
        "nodes": [
            {"id": "USA", "label": "美国", "power": 40, "asset_multiplier": 1.0, "buffer_days": 50, "volatility": 0.2, "strategic_intent_group": 1},
            {"id": "CHN", "label": "中国", "power": 40, "asset_multiplier": 1.0, "buffer_days": 50, "volatility": 0.2, "strategic_intent_group": 2},
        ],
        "edges": [{"source": "USA", "target": "CHN", "weight": 9, "type": "sanction", "mentions": 20}],
        "analytical_summary": "事件库摘要",
        "provenance": {"source": "GDELT"},
    }
    patch = {
        "nodes": [
            {"id": "USA", "label": "美国", "power": 96, "asset_multiplier": 2.6, "buffer_days": 88, "volatility": 0.25, "strategic_intent_group": 1},
            {"id": "CHN", "label": "中国", "power": 90, "asset_multiplier": 2.0, "buffer_days": 82, "volatility": 0.2, "strategic_intent_group": 2},
        ],
        "analytical_summary": "赋权后摘要",
    }
    merged = merge_attributes(base, patch, MACRO)
    assert [node["power"] for node in merged["nodes"]] == [96, 90]
    assert merged["nodes"][0]["asset_multiplier"] == 2.6
    assert merged["edges"] == base["edges"]  # 拓扑不允许被模型改动
    assert merged["analytical_summary"] == "赋权后摘要"
    assert merged["provenance"]["attribute_model"]


def test_card_time_scale_guard() -> None:
    """步长/步数守卫：过粗的时间离散会把结论变成人为产物。

    2026-11-19 实测（`reports/step-granularity-eval.md`）：固定 360 天时间窗，
    7–60 天区间内名次集合不变；到 180 天（2 步），`hit = rate × step_days/365`
    被放大到能顶穿利润率下限——俄禁令卡出现 49 次触顶、洗衣机卡 12 次。
    一旦成片触顶，排序退化为按字母序，**名次本身失效**。

    这里钉两件事：① 校验器真的会报警（否则守卫是死代码）；
    ② 现有卡库没有任何一张踩线（否则说明有人把步长写粗了还进了基准集）。
    """
    from core import cards as card_store

    sample = {
        "key": "probe_step_days",
        "label": "步长探针",
        "profile": "macro",
        "epicenter": "A",
        "steps": 2,
        "step_days": 180,
        "time_window": "探针",
        "narrative": "只用于校验步长守卫",
        "status": "draft",
        "version": 1,
        "updated_at": "2026-11-19",
        "sources": ["探针"],
        "actors": [
            {"id": "A", "label": "甲", "role": "震中"},
            {"id": "B", "label": "乙", "role": "受害方"},
        ],
        "relations": [{"source": "A", "target": "B", "type": "trade", "weight": 5}],
    }
    _, warnings = card_store.validate(sample)
    assert any("过粗" in item for item in warnings), f"step_days=180 没有触发告警：{warnings}"
    assert any("过少" in item for item in warnings), f"steps=2 没有触发告警：{warnings}"

    cards, _ = card_store.load_cards()
    flagged = {card.key for card in cards if any("过粗" in w or "过少" in w for w in card.warnings)}
    #: 已知例外（允许名单）：长周期跨年结构危机/监管过渡期（2—8 年），已在卡片中显式标明长步长。
    #: 允许名单的作用是：**新出现的粗步长卡会立刻失败**，而既有跨年卡不被一刀切误伤。
    allowed = {
        "1979_second_oil_crisis",
        "1967_suez_closure",
        "1984_tanker_war",
        "2013_basel3_capital",
        "2018_mifid2",
    }
    assert flagged <= allowed, f"以下卡片步长/步数被判过粗且不在允许名单内：{sorted(flagged - allowed)}"


def test_ingest_optional_pipeline() -> None:
    """情报入库（可选功能）：三条纪律各钉一个断言，缺一条这个功能就该删掉。

    1. **筛选只用硬指标**：若改成语义打分，就没有可审计的口径解释"这张卡为什么被选中"；
    2. **幂等**：失效的话每天重跑都会新建一批同义草稿，卡片库变垃圾场；
    3. **绝不自动签核**：draft 一旦带 ground_truth 就会混进基准集，回测当场失去意义。

    全程离线（fixture），不碰网络——CI 里跑的就是这一段。
    """
    import tempfile
    from pathlib import Path as _Path

    from core import cards as card_store
    from core import gdelt, ingest, profiles

    rows, windows = ingest.read_fixture(_Path("tests/fixtures/gdelt_sample.tsv"))
    watch = ["SAU", "JPN", "IND", "DEU", "USA", "CHN", "KOR", "NOR"]
    events = gdelt.parse_events(rows, watch)
    assert len(events) == 12, f"fixture 解析出 {len(events)} 条事件"

    candidates = ingest.group_events(events)
    selected, thin = ingest.pick(candidates, top=3)
    assert len(selected) == 3
    mentions = [item.mentions for item in selected]
    assert mentions == sorted(mentions, reverse=True), f"候选没有按报道量排序：{mentions}"
    assert all(item.mentions >= ingest.MIN_MENTIONS and item.events >= ingest.MIN_EVENTS
               for item in selected)
    assert thin, "样例里应当有未达门槛的国家对，否则这是筛选失效而不是数据干净"
    assert all(item.mentions < ingest.MIN_MENTIONS or item.events < ingest.MIN_EVENTS
               for item in thin)

    provenance = {
        "source": "fixture",
        "fetched_at": "2026-11-14",
        "stamp": "20261114",
        "windows": windows,
        "events_scanned": len(events),
    }
    with tempfile.TemporaryDirectory() as tmp:
        first = ingest.ingest(events, profiles.get("macro"), provenance, top=3, out_dir=tmp)
        assert len(first.written) == 3, first.failed
        paths = sorted(_Path(tmp).glob("*.yaml"))
        assert len(paths) == 3
        import yaml as _yaml

        for path in paths:
            text = path.read_text(encoding="utf-8")
            payload = _yaml.safe_load(text)
            assert payload["status"] == "draft", path.name
            # 断言的是**结构**而不是子串：notes 里写着「无 ground_truth」，
            # 按字符串找会自己撞自己（第一版就是这么挂的）。
            assert "ground_truth" not in payload, f"{path.name}：draft 不得带真值"
            assert "provenance" in str(payload.get("notes") or ""), f"{path.name}：provenance 没落盘"
            assert path.stem == path.stem.lower(), f"{path.name}：key 必须全小写"

        known, _ = card_store.load_cards(tmp)
        second = ingest.ingest(
            events, profiles.get("macro"), provenance, top=3, out_dir=tmp, known_cards=known
        )
        assert not second.written, "重跑不应新建任何草稿"
        assert any("幂等跳过" in item["reason"] for item in second.skipped), second.skipped

    # 没有 --fixture / --windows 时 CLI 必须什么都不做（可选功能，不许"顺手联网"）
    source = (_Path("run_ingest.py")).read_text(encoding="utf-8")
    assert "if not args.fixture and args.windows <= 0:" in source
    assert "raise SystemExit(2)" in source


def test_geo_channels_off_by_default_and_bounded() -> None:
    """地缘通道（2026-11-22 新增）：默认关闭，且只在显式赋值时改变读数。

    这是这个项目里最容易被做坏的一类改动——**加一个"更真实"的机制，然后默认打开**，
    于是全部 20 个历史案例的读数悄悄变了，而报告里的数字没人重算。
    所以这里钉三件事：

      1. `geo_channels` 默认 False，`min_alignment` 有明确取值；
      2. 政治风险折减**只在填了 political_risk 时生效**（缺省 0 ⇒ 一字不变），
         且折减后**公式文本必须跟着变**——否则界面写着「30×外储÷进口」，
         算出来的天数却对不上，读者只会认为程序错了；
      3. 阵营门控只作用于「替代收益」，不影响任何节点的损害。
    """
    import copy

    from core import backtest as bt
    from core import derive
    from core import transmission as tx
    from core.engine import StrategicSandboxModel

    assert tx.TransmissionModel.geo_channels is False, "地缘通道默认必须是关闭的"
    assert 0.0 < tx.TransmissionModel.min_alignment <= 1.0

    plain = derive.compute("physical", {"stock_days": 90})
    zero = derive.compute("physical", {"stock_days": 90, "political_risk": 0.0})
    risky = derive.compute("physical", {"stock_days": 90, "political_risk": 1.0})
    assert plain is not None and zero is not None and risky is not None
    assert plain.value == zero.value, "political_risk=0 不该改变任何读数"
    assert abs(risky.value - plain.value * (1 - derive.POLITICAL_RISK_CUT)) < 1e-6
    assert "政治风险" in risky.formula, "折减后公式文本没跟着变：读数与算式对不上"

    # 阵营门控：只掐替代收益。用 2013 光伏卡（尚德受损 → 英利承接）
    case = next(c for c in bt.load_cases() if c.key == "2013_eu_china_solar_undertaking")
    gated = copy.deepcopy(case.graph)
    for edge in gated["edges"]:
        if edge.get("source") == "SUNE" and edge.get("target") == "YGE":
            edge["align"] = 0.0

    def yge_gain(graph, geo: bool) -> float:
        old = tx.TransmissionModel.geo_channels
        tx.TransmissionModel.geo_channels = geo
        try:
            best = 0.0
            for seed in range(10):
                model = StrategicSandboxModel(
                    graph, case.profile, shock_target=case.epicenter, seed=seed,
                    transmission_key="economic", step_days=case.step_days,
                )
                model.run(case.steps)
                row = next(r for r in model.damage_report() if r["id"] == "YGE")
                best = max(best, float(row.get("gain_total_pct", 0.0)))
            return best
        finally:
            tx.TransmissionModel.geo_channels = old

    #: 2026-11-22 加入 ``entity_kind`` 之后，这条断言的方向变了，而且变得更对：
    #: 尚德→英利是**企业间**转单，阵营一致度对它没有意义——开关打开也不该动它。
    #: （此前它是用来看「门控生效」的，但那等于在问「这两家公司是不是同盟」。）
    closed = yge_gain(gated, False)
    opened = yge_gain(gated, True)
    assert closed > 0, "关闭开关时，align 字段不该影响收益"
    assert opened == closed, (
        f"企业间转单被阵营逻辑误伤：关闭 {closed} / 打开 {opened}"
    )


def test_alignment_registry_is_sourced() -> None:
    """阵营一致度必须来自「条约状态」，而不是人打的分。

    2026-11-22：`align` 引入时是卡片里的判断值，而它能把 2013 光伏卡的
    英利收益从 12.0% 打到 0.0%——一个改动 12pp 的参数不能没有出处。
    本测试钉住来源层的三条纪律：

      1. 存档里的每一对都带 `source`（条约名），不是裸数字；
      2. 查询对称（A–B 与 B–A 等价）且表外返回 None（不猜、不插值）；
      3. `engine.edge_alignment` 的回落顺序是「卡片显式 → 条约表 → 1.0」。
    """
    from core import alignment, cards as card_store
    from core import engine

    table = alignment.load()
    assert table, "来源表为空：align 又退回了判断值"
    for key, entry in table.items():
        assert entry["source"], f"{key} 没有出处（source 为空）"
        assert 0.0 <= entry["value"] <= 1.0, key

    assert alignment.value("AUS", "USA") == alignment.value("USA", "AUS")
    assert alignment.value("AUS", "USA") == 1.0, "ANZUS 应映射为共同防御（1.0）"
    assert alignment.value("JPN", "AUS") == 0.8, "日澳 RAA 应映射为准同盟（0.8）"
    assert alignment.value("NOR", "BRA") is None, "表外国家对必须返回 None"

    # 回落链：卡片显式 > 条约表 > 1.0
    graph = {
        "nodes": [{"id": "AUS"}, {"id": "USA"}, {"id": "NOR"}, {"id": "BRA"}],
        "edges": [
            {"source": "AUS", "target": "USA", "weight": 4, "type": "substitute"},
            {"source": "AUS", "target": "USA", "weight": 4, "type": "trade", "align": 0.1},
            {"source": "NOR", "target": "BRA", "weight": 4, "type": "substitute"},
        ],
    }
    class _Graph:
        """只实现 ``get_edge_data`` 的最小图：edge_alignment 只用到这一个方法。"""

        def get_edge_data(self, u, v):
            for edge in graph["edges"]:
                if edge["source"] == u and edge["target"] == v:
                    return edge
            return {}

    class _Stub:
        graph = _Graph()

    stub = _Stub()
    assert engine.StrategicSandboxModel.edge_alignment(stub, "AUS", "USA") == 1.0
    assert engine.StrategicSandboxModel.edge_alignment(stub, "NOR", "BRA") == alignment.DEFAULT_ALIGN

    rows = alignment.audit(card_store.load_cards(include_draft=True)[0])
    assert rows, "没有审到任何替代边"
    assert {row["来源"] for row in rows} <= {
        "条约表",
        "边级显式",
        "缺省",
        "不适用（非国家间）",
        "不适用（历史案例）",
    }
    #: 子主体归一化：`RUS_AGRI` 是俄方农业主体，不是另一个国家。
    #: 不做归一化，`POL→RUS_AGRI` 就永远查不到 `POL–RUS`，同一张卡里同一个国家两种答案。
    assert alignment.value("POL", "RUS_AGRI") == 0.0
    assert alignment.embargo("POL", "RUS_AGRI") is True
    #: 边级 embargo 优先于国家对（2022 能源卡：问的是承接方能不能卖）
    assert any(row["来源"] == "边级显式" for row in rows), "边级 embargo 没有被审计识别"
    #: 两个维度必须分开：同盟（bloc）回答「战时站不站一边」，
    #: 禁运（embargo）回答「现在能不能卖货」。混成一个数，
    #: `CHN→VNM` 这种无条约但无禁运的转单会被误杀。
    assert alignment.embargo("AUS", "USA") is False, "ANZUS 之间没有禁运"
    assert alignment.embargo("NOR", "BRA") is None, "表外国家对必须返回 None"
    assert any(row["来源"] == "不适用（历史案例）" for row in rows), (
        "历史案例没有被标出：把 2026 年的条约表套到 1973 年是时代错置"
    )
    #: 分类必须真的分出来：企业间转单不能被记成「缺口」。
    #: 首次审计（没有 entity_kind 时）57 条边里 55 条被记成缺省，
    #: 而其中 38 条根本是企业间转单——那不是缺数据，是用错了适用范围。
    assert any(row["来源"] == "不适用（非国家间）" for row in rows), (
        "没有识别出企业间转单：entity_kind 没接上"
    )

    # 节点类型推断：国家卡 state、企业卡 firm
    from core import cards as _cs

    all_cards = _cs.load_cards(include_draft=True)[0]
    state_card = next(c for c in all_cards if c.key == "2014_russia_food_ban")
    firm_card = next(c for c in all_cards if c.key == "2004_sox_404")
    assert {n["kind"] for n in _cs.compile_graph(state_card)["nodes"]} == {"state"}
    assert {n["kind"] for n in _cs.compile_graph(firm_card)["nodes"]} == {"firm"}

    # 门控必须带类型判断，否则会对企业间边问「你俩是不是同盟」
    gate_source = __import__("inspect").getsource(
        __import__("core.transmission", fromlist=["x"]).EconomicCascade.settle_benefits
    )
    assert "node_kind" in gate_source, "门控没有类型判断：企业间边会被阵营逻辑误伤"


def test_embargo_is_honored_without_geo_channels() -> None:
    """边上的禁运/许可约束只掐收益侧，不必连带打开政治封锁通道。

    2026-11-29 拆开：原先 ``embargo`` 挂在 ``geo_channels`` 下，于是
    「韩国给中国供货要美方许可」这一条，想测就得连缓冲折减与损害上浮一起打开，
    整张卡读数全变，等于没法单独验证。

    现在 ``honor_embargo`` 默认 True、只作用于 relief/reroute 的收益，
    且**不改变任何历史读数**——全库 verified 卡片没有一条 ``embargo: true``，
    这一条也在这里钉住，防止哪天有人给历史卡标了 embargo 就悄悄改了回测。
    """
    from core import cards as card_store
    from core import transmission as tx

    assert tx.TransmissionModel.honor_embargo is True, "禁运约束默认应当被承认"
    assert tx.TransmissionModel.geo_channels is False, "政治封锁通道仍默认关闭"

    #: 必须显式按 ``verified`` 过滤：``load_cards()`` 默认**也返回草稿**，
    #: 只是标记不可用。不筛就会把草案卡算进「历史读数」里（2026-11-29 实测踩到）。
    all_cards, _ = card_store.load_cards(include_draft=True)
    verified = [card for card in all_cards if card.verified]
    flagged = {
        f"{card.key}:{rel.source}->{rel.target}"
        for card in verified
        for rel in card.relations
        if getattr(rel, "embargo", None)
    }
    #: 2022 美国芯片出口管制卡片本身就是出口禁运案例，显式允许；其余历史卡禁止静默加 embargo。
    allowed_embargo = {"2022_us_chip_export_control:USA_CHIP->CHN"}
    assert flagged <= allowed_embargo, f"verified 卡片出现未登记的 embargo 标记，会改历史读数：{sorted(flagged - allowed_embargo)}"

    # 草案卡上确实标了（否则这条机制在库里没有样本可测）
    drafts, _ = card_store.load_cards(include_draft=True)
    bis = next((c for c in drafts if c.key == "2026_bis_remote_compute_rule"), None)
    if bis is not None:
        marked = [r for r in bis.relations if getattr(r, "embargo", None)]
        assert marked, "BIS 卡的替代边应标 embargo: true（韩国供货需许可）"


def test_repo_files_are_writable() -> None:
    """仓库文件必须可写——否则「改了没反应」会被误读成「模型不敏感」。

    2026-11-29 实测：191 个文件带只读属性（从只读介质复制时带进来的）。
    后果是连续三轮「改参数 → 读数不变」，每一轮都被解释成机制问题
    （先说 market_access 压平、再说转移效率），真正原因是没写进文件。
    这类失败最贵：模型不准只影响一个数，写入失败会让后续结论全部悬空。
    """
    import stat as stat_mod
    from pathlib import Path

    read_only: list[str] = []
    for folder in ("cards", "core", "tests"):
        root = Path(folder)
        if not root.exists():
            continue
        for path in root.rglob("*"):
            if path.is_file() and not (path.stat().st_mode & stat_mod.S_IWRITE):
                read_only.append(str(path).replace("\\", "/"))
    assert not read_only, (
        "以下文件是只读的，写入会静默失败（先 attrib -R 再改）："
        + "、".join(read_only[:5])
    )


def test_glossary_qa_covers_every_term_plainly() -> None:
    """璇玑的术语直答：每个概念都要有一句人话，且不需要 API Key。

    定义类问题交给模型改写是危险的：实测代码写「对峙」、模型补成「地缘对峙」，
    而模型里没有这个变量。所以术语走确定性直答（固定文本、可引用）。

    钉四件事：① 术语库 ≥50 条且都有定义；② 算法层术语在库；
    ③ 定义题能对上、因果题不被劫走；④ ui 在**检查 Key 之前**就接了这条路。
    """
    import inspect

    from core import advisor, glossary_qa, ui

    rows = glossary_qa.audit()
    assert len(rows) >= 50, f"术语只有 {len(rows)} 条，覆盖不足"
    blank = [row["term"] for row in rows if not row["has_plain"]]
    assert not blank, f"以下术语没有定义：{blank}"

    for name in ("flat", "Gower 距离", "同构", "门槛", "饱和度", "机制幻觉", "经济公式"):
        assert name in glossary_qa.catalog(), f"算法层术语「{name}」缺失"

    assert glossary_qa.match("什么是 flat") == "flat"
    assert glossary_qa.match("同构项是什么意思") == "同构项", "最长匹配失效"
    assert glossary_qa.match("触顶是什么意思") == "饱和度"
    assert glossary_qa.match("案例里德国为什么排第三") is None, "因果问句被术语劫走"
    assert "固定文本" in (glossary_qa.answer("什么是 flat") or "")

    assert "glossary_qa" in inspect.getsource(advisor.ask_xuanji), "advisor 没接术语直答"
    ui_source = inspect.getsource(ui)
    assert "glossary_qa.answer" in ui_source, "界面没接术语直答"
    assert ui_source.index("glossary_qa.answer") < ui_source.index("请先在左侧边栏输入 API Key"), (
        "术语直答排在 Key 检查之后：没配 Key 的用户问不了定义题"
    )


def test_glossary_sidebar_extends_coordinate_entries() -> None:
    """侧栏速查里的五个维度要自动补上「实例」，且不许重复贴同一段。

    为什么专门钉重复：第一版是手写两份（悬停一份、长版一份），
    两处「档位」措辞不同（一处带括注、一处不带）→ `explain()` 的去重判断失效 →
    侧栏把同一段贴了两遍。**同一句话写两遍，早晚会不一致**，
    所以现在悬停文案由 `COORDINATE_GUIDE` 生成，`explain()` 只补缺的那几段。
    """
    from core import glossary

    for item in glossary.COORDINATE_GUIDE:
        text = glossary.explain(item["name"])
        assert "公式：" in text and "档位：" in text, f"{item['name']} 缺公式或档位"
        assert item["example"] in text, f"{item['name']} 侧栏没补上实例"
        assert text.count("档位：") == 1, f"{item['name']} 的「档位」被贴了多遍：{text}"
        assert text.count("公式：") == 1, f"{item['name']} 的「公式」被贴了多遍"

    # 非坐标术语不能被篡改
    assert glossary.explain("距离").startswith("四维机制坐标")
    assert "实例：" not in glossary.explain("距离")
    # 未登记时给兜底，而不是抛异常或返回空串
    assert "尚未登记" in glossary.explain("不存在的术语")


def test_kb_refuses_when_terms_absent_and_skips_templates() -> None:
    """检索必须区分「命中」与「库里没有」；模板文档不得当证据。

    2026-11-22 实测的两个缺陷（都在真实查询里复现过）：

      ① **没有相关性下限**：问「碳边境调节 机制 CBAM」（库里没有 CBAM 文档），
         五个查询词里三个被丢掉，只剩「机制」这种通用词 → 含「机制」的段落
         拿到满覆盖 3.50 分 → 返回 NEM3 / 贸易战 / 模板三条错配，
         而界面上它们和真命中完全同款。这种「有出处但答错题」比没有结果更糟。

      ② **模板污染**：`00_史料录入模板.md` 在「1973 石油禁运」查询里排到第 3 位。
         它只是告诉你怎么写卡片，含「事件时间线」「出处」这些高分词，
         但把格式样例当史料引用，等于伪造证据。

    测试自建临时库（从 `data/docs` 增量入库），不依赖本机 `data/kb.sqlite3`——
    后者在 .gitignore 里，CI 会重建，拿它当断言基线等于测环境而不是测代码。
    """
    import tempfile
    from pathlib import Path as _Path

    from core import kb as kb_mod

    docs = _Path("data/docs")
    if not docs.exists():  # 史料目录缺失时不做断言（CI 会先重建知识库）
        return

    with tempfile.TemporaryDirectory() as tmp:
        store = kb_mod.KnowledgeBase(_Path(tmp) / "kb.sqlite3")
        store.add_directory(docs)

        hits = store.search("1973 石油禁运", limit=6)
        assert hits, "正常查询不该被新门槛误杀"
        assert all("模板" not in hit.title for hit in hits), [h.title for h in hits]

        #: ★ 不要再用「CBAM」当「库里没有」的样本：2026-11-22 当天它就进了库
        #: （`data/docs/2026_cbam_definitive.md`），于是这条断言从「守卫生效」变成了
        #: 「守卫误判」。**拿真实主题当反例，主题一进库测试就死**——
        #: 改用不会成为史料的话题（武侠），它恒不在语料里。
        assert store.search("玄铁重剑 铸造 秘法", limit=3) == [], (
            "库里没有这个话题，却返回了结果——相关性下限失效"
        )
        assert store.search("石油危机", limit=2), "单主题查询仍应命中"
        # 反向：真主题 + 明显无关词，不该被门槛误杀（覆盖率按字符算，不是按词数）
        assert store.search("石油危机 玄铁重剑", limit=2), "真主题不应被无关词连累"


def test_manual_docs_use_current_terminology() -> None:
    """手册文档不能停在旧术语上：用户按旧名搜到的解释会与界面打架。

    2026-11-22 实测：`09_同构检索.md` 里还写着「对峙成本」，
    而界面、卡片、报告早已改成「劳资对峙成本」——同一套系统两种叫法，
    读者会以为是两个不同的东西（其中一种还会被读成「地缘对峙」）。
    """
    from pathlib import Path as _Path

    files = sorted(_Path("data/manual").glob("*.md"))
    assert files, "手册目录为空，测试没有验证力"
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert "**对峙成本**" not in text, f"{path.name} 仍用旧术语「对峙成本」"
    assert any("劳资对峙成本" in p.read_text(encoding="utf-8") for p in files), (
        "手册里应当出现新术语「劳资对峙成本」"
    )


def test_kb_and_citations() -> None:
    text_a = (
        "1973 年 10 月，OAPEC 对美国和荷兰实施石油禁运，油价由约 3 美元升至约 12 美元。\n\n"
        "日本石油几乎全部依赖进口，1974 年 CPI 同比上涨约 23%，工业产出明显下滑。\n\n"
        "意大利受创同样严重，英国则因矿工罢工与通胀叠加而恶化。"
    )
    text_b = "2022 年俄罗斯管道气骤减，德国能源密集型工业减产，意大利次之，法国因核电基荷相对较轻。"

    with tempfile.TemporaryDirectory() as tmp:
        kb = kb_mod.KnowledgeBase(Path(tmp) / "kb.sqlite3")
        assert kb.stats()["chunks"] == 0

        doc_id, added = kb.add_document("1973 石油危机史料", text_a, source="OECD", published="1974")
        assert doc_id > 0 and added >= 1
        kb.add_document("2022 欧洲能源", text_b, source="IEA")
        assert kb.stats()["documents"] == 2

        # 二字中文实体必须能命中（trigram 分词器做不到，这里靠 CJK 二元切分）
        assert kb.search("德国")[0].title.startswith("2022")
        assert kb.search("意大利")[0].title
        assert kb.search("石油危机")[0].title.startswith("1973")
        assert kb.search("OAPEC")[0].title.startswith("1973")

        # 幂等：同内容重复入库不新增
        _, again = kb.add_document("1973 石油危机史料", text_a, source="OECD", published="1974")
        assert again == 0 and kb.stats()["documents"] == 2

        hit = kb.search("日本")[0]
        assert kb.get(hit.ref) is not None
        assert kb.get(f"[{hit.ref}]") is not None
        assert kb.get("E999999") is None
        assert kb_mod.format_evidence([hit]).startswith(f"[{hit.ref}]")

        # 引用校验：真实编号保留，编造编号剔除
        answer = attach_citations(f"日本受创最重 [{hit.ref}]，另据 [E999999]。", [hit])
        assert "**引用**" in answer and f"[{hit.ref}]" in answer
        assert "忽略" in answer
        # 完全未引用时降级提示
        assert "未被引用" in attach_citations("结论如下。", [hit])

        kb.clear()
        assert kb.stats()["chunks"] == 0


def test_cards() -> None:
    cards, problems = card_store.load_cards()
    assert not problems, problems
    # 已签核史料卡片 + 情景卡（draft，不参与回测、不打分）。
    # 数量只钉下界：补卡是常态，硬编码会让每次补卡撞断言、被顺手改成新数字。
    verified = [card for card in cards if card.usable]
    scenarios = [card for card in cards if not card.usable]
    assert len(verified) >= 10, len(verified)
    assert len(scenarios) >= 5, [card.key for card in scenarios]

    # 每张情景卡落在哪个冲击类型完全由卡片数据推导。钉住它：改了 price_shock
    # 或边上的 buffer 声明，这里会立刻失败，避免「检索进了错误的组」这种静默错误。
    # 只校验下表列出的卡（字典包含式），新增情景卡不必回来改这个断言。
    kinds = {card.key: card.impact_kind for card in scenarios}
    expected = {
        "2026_hormuz_closure": "price",
        "2026_shipping_carbon_levy": "price",
        "2026_cbam_full_rollout": "access",
        #: 2026-12-05 修正：出口管制是「准入」不是「物理中断」——与 2010 稀土、
        #: 2022 芯片管制同一口径。判成 physical 会让同构检索错配到航道中断。
        "2026_critical_minerals_controls": "access",
        "2026_bis_remote_compute_rule": "access",
        "2026_datacenter_backlash": "regulatory_cost",
        # 同一件事的另一半：加条件型是 regulatory_cost，准入否决型必须是 access。
        # 两张卡若判成同一类，说明「成本」与「准入」没被分开。
        "2026_datacenter_moratorium": "access",
    }
    assert not (set(expected) - set(kinds)), set(expected) - set(kinds)
    wrong = {key: kinds[key] for key in expected if kinds[key] != expected[key]}
    assert not wrong, wrong

    scenario = next(card for card in cards if card.key == "2026_hormuz_closure")
    assert scenario.status == "draft" and not scenario.ground_truth

    for card in verified:
        assert card.status == "verified" and card.usable
        assert card.ground_truth and card.ground_truth.ranked
        graph = card_store.compile_graph(card, card.profile)
        assert len(graph["nodes"]) == len(card.actors)
        assert len(graph["edges"]) + len(graph.get("feedback_edges") or ()) == len(card.relations)
        ids = {node["id"] for node in graph["nodes"]}
        assert card.epicenter in ids
        assert set(card.ground_truth.ranked) <= ids
        assert all(actor.evidence for actor in card.actors), card.key
        assert all(relation.evidence for relation in card.relations), card.key
        assert card.to_payload()["status"] == "verified"

    # 多档案：国家口径的卡片同时服务地缘与宏观，不复制第二份真相
    oil = next(card for card in cards if card.key == "1973_oil_crisis")
    assert set(oil.profile_keys) == {"geo", "macro"}
    assert oil.serves("geo") and not oil.serves("micro")
    assert "profiles" in oil.to_payload()

    # 冲击类型必须由数据推导，且推导结果与机制口径一致
    kinds = {card.key: card.impact_kind for card in cards}
    assert kinds["1973_oil_crisis"] == "price"
    assert kinds["2022_europe_energy"] == "price"
    assert kinds["2018_trade_war"] == "access"        # 无显式 buffer，走档案策略
    assert kinds["2023_red_sea_shipping"] == "physical"  # 边显式声明了 physical
    assert kinds["2019_japan_korea_materials"] == "physical"  # 材料断供，不是市场准入
    # 只有价格型案例才可能报幅度；情景卡（无史料锚点）同样不报
    for card in cards:
        if card.impact_kind != "price":
            assert not card.reports_magnitude, card.key
    assert sum(1 for card in cards if card.reports_magnitude) == 3

    payload = copy.deepcopy(cards[0].to_payload())
    bad_profile = copy.deepcopy(payload)
    bad_profile["profiles"] = ["geo", "nope"]
    assert any("profiles" in issue for issue in card_store.validate(bad_profile)[0])

    # 关系类型必须在所属档案里注册过，否则会静默降级成普通损害边
    bad_type = copy.deepcopy(payload)
    bad_type["relations"][0]["type"] = "foobar"
    assert any("合法集合" in issue for issue in card_store.validate(bad_type)[0])
    micro_payload = copy.deepcopy(next(card for card in cards if card.profile_key == "micro").to_payload())
    micro_payload["relations"][0]["type"] = "sanction"  # 微观测没有制裁关系
    assert any("合法集合" in issue for issue in card_store.validate(micro_payload)[0])

    # 手填 shock_type 会被拒绝（只有 mixed 例外）
    manual_type = copy.deepcopy(payload)
    manual_type["shock_type"] = "price"
    assert any("自动推导" in issue for issue in card_store.validate(manual_type)[0])
    mixed_type = copy.deepcopy(payload)
    mixed_type["shock_type"] = "mixed"
    assert not any("自动推导" in issue for issue in card_store.validate(mixed_type)[0])

    # 无证据的图谱必须被显式提示，避免把演示图当成分析结论
    assert card_store.evidence_notice({})[0] == "warning"
    assert card_store.evidence_notice({"evidence": ["E1"]})[0] == "info"
    assert card_store.evidence_notice({"sourced_fields": ["buffer_days"]}) is None
    scenario_notice = card_store.evidence_notice({"scenario": True})
    assert scenario_notice and "情景卡" in scenario_notice[1]
    # 已签核的 1973 卡片带 sourced 字段，不应再打扰
    oil = next(card for card in cards if card.key == "1973_oil_crisis")
    assert card_store.evidence_notice(card_store.as_sandbox_data(oil, oil.profile)["provenance"]) is None

    # 排序里的「推断名次」必须显式标注，且必须是排序中的实体
    inferred_card = next(card for card in cards if card.key == "2018_trade_war")
    assert inferred_card.ground_truth.inferred == ("KOR", "DEU", "JPN", "TWN")
    assert "CHN" not in inferred_card.ground_truth.inferred  # 中国是史料直陈
    assert set(inferred_card.ground_truth.inferred) <= set(inferred_card.ground_truth.ranked)
    bad_inferred = copy.deepcopy(inferred_card.to_payload())
    bad_inferred["ground_truth"]["inferred"] = ["VNM"]  # 不在排序里
    assert any("不在排序里" in issue for issue in card_store.validate(bad_inferred)[0])

    # 非价格案例声明幅度锚点会被拒绝（路线 A）
    no_price = copy.deepcopy(payload)
    no_price.pop("price_shock", None)
    no_price.setdefault("ground_truth", {})["magnitude"] = {"JPN": 4.0}
    no_price["ground_truth"]["magnitude_basis"] = "测试用"
    assert any("只对价格冲击给幅度" in issue for issue in card_store.validate(no_price)[0])

    # 输入可信度标注：字段名必须在档案里定义过
    bad_calibration = copy.deepcopy(payload)
    bad_calibration["calibration"] = {"sourced": ["nope"], "judgment": ["power"]}
    assert any("未定义字段" in issue for issue in card_store.validate(bad_calibration)[0])
    assert all(card.calibration for card in verified)  # 史料卡片必须标明可信度

    # 严格模式：缺证据必须拒绝
    broken = copy.deepcopy(payload)
    broken["actors"][0]["evidence"] = []
    errors, _ = card_store.validate(broken, strict=True)
    assert any("evidence" in issue for issue in errors), errors
    lax_errors, lax_warnings = card_store.validate(broken, strict=False)
    assert not any("evidence" in issue for issue in lax_errors)
    assert any("evidence" in issue for issue in lax_warnings)

    # 结构性错误在两种模式下都拒绝
    bad_epicenter = copy.deepcopy(payload)
    bad_epicenter["epicenter"] = "NOPE"
    assert any("epicenter" in issue for issue in card_store.validate(bad_epicenter)[0])
    bad_weight = copy.deepcopy(payload)
    bad_weight["relations"][0]["weight"] = 0
    assert any("weight" in issue for issue in card_store.validate(bad_weight)[0])
    bad_ref = copy.deepcopy(payload)
    bad_ref["actors"][0]["evidence"] = ["X9"]
    assert any("无法识别" in issue for issue in card_store.validate(bad_ref)[0])
    bad_source = copy.deepcopy(payload)
    bad_source["actors"][0]["evidence"] = ["S99"]
    assert any("超出 sources" in issue for issue in card_store.validate(bad_source)[0])

    # 缺证据的卡片过不了签核
    try:
        card_store.verify_payload(broken)
    except ValueError as exc:
        assert "evidence" in str(exc)
    else:
        raise AssertionError("缺证据的卡片不应通过签核")

    # 草稿可保存、载入沙盘被拒
    with tempfile.TemporaryDirectory() as tmp:
        draft = copy.deepcopy(payload)
        draft.update({"key": "tmp_draft", "status": "draft", "version": 1})
        draft["actors"][0]["evidence"] = []
        path = card_store.save_card(draft, tmp)
        assert path.exists()
        reloaded, problems = card_store.load_cards(tmp)
        assert not problems and reloaded and reloaded[0].status == "draft"
        assert not reloaded[0].usable

    # 起草：骨架来自沙盘，证据按实体名确定性挂接
    hits = [
        kb_mod.Hit(1, 1, "1973 材料", "OECD", "1974", "日本石油几乎全部依赖进口，美国对沙特施压。", 0.0),
        kb_mod.Hit(2, 1, "1973 材料", "OECD", "1974", "意大利与英国同样受创。", 0.0),
    ]
    graph_data = {
        "nodes": [
            {"id": "JPN", "label": "日本", "power": 78, "asset_multiplier": 3.0, "buffer_days": 22,
             "volatility": 0.6, "strategic_intent_group": 2},
            {"id": "USA", "label": "美国", "power": 95, "asset_multiplier": 1.5, "buffer_days": 72,
             "volatility": 0.35, "strategic_intent_group": 2},
        ],
        "edges": [{"source": "USA", "target": "JPN", "weight": 9, "type": "alliance"}],
    }
    draft = card_store.draft_from_graph(graph_data, MACRO, "1973 oil", hits, api_key="")
    assert draft["status"] == "draft" and draft["profile"] == "macro"
    assert draft["actors"][0]["evidence"] == ["E1"]
    assert draft["relations"][0]["evidence"] == ["E1"]  # 两端同时出现才挂接
    assert draft["sources"] == ["1973 材料"]
    # 起草结果（无证据字段时）可宽松保存
    with tempfile.TemporaryDirectory() as tmp:
        assert card_store.save_card(draft, tmp).exists()


def test_card_match() -> None:
    cards, _ = card_store.load_cards()
    cases = {
        "1973 石油危机": "1973_oil_crisis",
        "1973年第一次石油危机": "1973_oil_crisis",
        "2021 芯片荒": "2021_chip_shortage",
        "欧洲能源危机": "2022_europe_energy",
        "台积电断供 汽车": "2021_chip_shortage",  # 靠卡片独有的参与方命中
        "中美半导体断供": None,
        "量子计算突破": None,
        "宁德时代 供应链": None,
    }
    for query, expected in cases.items():
        match = card_store.match_card(query, cards)
        actual = match.card.key if match else None
        assert actual == expected, f"{query} -> {actual}（期望 {expected}）"
        if match:
            assert match.score >= 0.45 and match.reason


def test_cost_share_is_a_cost_rate_not_a_margin() -> None:
    """`fixed_cost_share` 必须是**成本率**。填成 EBITDA margin 会把同样的冲击放大一倍。

    2026-11-13 实测：两张数据中心卡的这一列全部填成了 Adj.EBITDA margin
    （Digital Realty 0.55 vs 真实 margin 54.6%、CoreWeave 0.60 vs 60.3%，
    精度到 0.4pp 以内 ⇒ 不可能是巧合）。错的方向是「高毛利被判成高成本刚性」，
    于是轻资产的算力租赁商排在重资产云厂商前面 —— **被污染的是排序本身**。

    这条守卫钉的是口径，不是数字：`settle_costs` 的 docstring 举例
    「固定成本占 60%，收入掉到 70% → 利润率从 40% 掉到 10%」是唯一的口径定义，
    把它变成数值之后，任何人想把这一列改回「填 margin」都会在这里断掉。
    """
    def net(revenue: float, share: float) -> float:
        margin = 1.0 - share
        return (revenue - share) / margin

    # 无冲击时恒等（这是 settle_costs 的归一化前提）
    assert abs(net(1.0, 0.40) - 1.0) < 1e-12
    assert abs(net(1.0, 0.60) - 1.0) < 1e-12

    # 一家 EBITDA margin 60%（成本率 40%）的公司，收入掉 30% ⇒ 利润 1.0 → 0.5，掉 50%
    assert abs(net(0.70, 0.40) - 0.50) < 1e-12

    # 若误把 margin 0.60 当成本率填进去 ⇒ 掉到 0.25，损害被放大一倍
    assert abs(net(0.70, 0.60) - 0.25) < 1e-12
    assert net(0.70, 0.40) > net(0.70, 0.60)


def test_manual_kb() -> None:
    """系统手册：独立库、M 前缀、可检索，且与史料库互不污染。"""
    import tempfile
    from pathlib import Path as _Path

    from core import advisor, manual
    from core.kb import Hit

    tmp = _Path(tempfile.mkdtemp(prefix="manual_test_")) / "manual.sqlite3"
    store = manual.kb(tmp)
    if store.stats()["chunks"] == 0:
        manual.refresh(tmp)

    stats = manual.stats(tmp)
    assert stats["documents"] >= 3, stats

    hits = manual.search("稳定性 阈值", limit=2, path=tmp)
    assert hits, "手册检索应命中"
    assert all(hit.ref.startswith("M") for hit in hits), [hit.ref for hit in hits]

    # 史料库仍然是 E 前缀，两套编号不混
    from core.kb import KnowledgeBase

    kb_hits = KnowledgeBase().search("油价", limit=1)
    if kb_hits:
        assert kb_hits[0].ref.startswith("E")

    # 编造的 [M99] 必须被剔除并注明
    fake = Hit(chunk_id=7, doc_id=1, title="手册样例", source="manual", published="", body="x", score=1.0, prefix="M")
    answer = advisor.attach_citations("结论见 [M7]，另有 [M99] 与 [E5]。", [fake], prefix="M")
    assert "[M99]" in answer and "已忽略无法溯源的引用" in answer
    assert "M7" in answer


def test_manual_kb_sync() -> None:
    """手册库必须与目录**当前状态**一致，否则「接了知识库」等于没接。

    四条，每条都对应一次真实踩坑：

    ① **新增要生效**。``manual.kb()`` 曾经写成「只在库为空时扫一遍」，
       于是往 data/manual 加文档后索引永远不更新，界面上的篇数还是旧的。
    ② **改动要替换**。``add_document`` 按内容 sha 去重，只能保证同一份内容不重复入库；
       文档一改 sha 就变，旧版本分块留在库里继续被命中——问一个问题会召回改前改后的两套说法。
    ③ **删除要移除**。否则引用会指向已经不存在的段落，而 ``get()`` 校验不出来。
    ④ **M 号要取得到**。``_REF`` 曾经只认 E 前缀，``get("M3")`` 恒为 None，
       手册引用点了没反应；同时 E 库不能拿 M 号取文（两套编号必须互不认）。
    """
    import tempfile
    from pathlib import Path as _Path

    from core.kb import KnowledgeBase, query_terms

    folder = _Path(tempfile.mkdtemp(prefix="kb_sync_"))
    (folder / "a.md").write_text("# 甲篇\n\n库存天数是一种物理口径，可以撑住不断供。", encoding="utf-8")
    (folder / "b.md").write_text("# 乙篇\n\n前三命中两个算通过，这个阈值是硬性约定。", encoding="utf-8")
    store = KnowledgeBase(_Path(tempfile.mkdtemp(prefix="kb_db_")) / "t.sqlite3", prefix="M")

    out = store.sync_directory(folder)
    assert out["added"] == 2, out
    assert store.search("物理口径"), "入库后应能检索到"

    # ② 改动 → 替换，不是追加
    (folder / "a.md").write_text("# 甲篇\n\n外储覆盖净进口是金融口径，与库存不是一回事。", encoding="utf-8")
    out = store.sync_directory(folder)
    assert out["replaced"] == 1 and out["added"] == 0, out
    assert store.stats()["documents"] == 2, store.stats()
    assert not [h for h in store.search("物理口径 撑住", limit=10) if "撑住不断供" in h.body], \
        "旧版本内容仍在库里（替换没生效）"

    # ③ 删除 → 移除
    (folder / "b.md").unlink()
    out = store.sync_directory(folder)
    assert out["removed"] >= 1, out
    assert store.stats()["documents"] == 1, store.stats()
    assert not [h for h in store.search("阈值 硬性约定", limit=10) if h.title.startswith("乙")], \
        "已删除的文档仍被召回"

    # 无变化时幂等
    out = store.sync_directory(folder)
    assert out["added"] == out["replaced"] == out["removed"] == 0, out

    # ④ M 号取原文；E 库不认 M 号
    hits = store.search("外储 净进口", limit=1)
    assert hits, "应能检索到"
    back = store.get(hits[0].ref)
    assert back is not None and back.body == hits[0].body, f"M 号取不回原文：{hits[0].ref}"
    other = KnowledgeBase(_Path(tempfile.mkdtemp(prefix="kb_e_")) / "e.sqlite3", prefix="E")
    assert other.get(hits[0].ref) is None, "史料库不应接受 M 编号"

    # 疑问虚词不能污染查询：'是什么' 三个字曾占掉 4 个 token 里的 3 个
    terms = query_terms("MIN_SPAN 是什么")
    assert "min_span" in terms, terms
    assert not {"是什", "什么", "是什么"} & set(terms), f"疑问虚词未剔除：{terms}"


def test_manual_chunks_and_recall() -> None:
    """手册库的两条质量线：块要有**单一主题**，召回要落在**正确的小节**上。

    为什么这两条必须分开测（2026-11-14 实测）：
        只统计「top-3 里有没有出现期望篇目」时，覆盖率能到 100%，但抽查看实际内容，
        问「缓冲有几种口径」召回的是「没有哪个模型最优」——命中了同一篇，答的是另一件事。
        篇目级指标太粗，掩盖了块内混主题与排序被标题污染两件事。

    ① **块内只许有一个小节标题**。分块若按字数灌满 700，一个块会同时装下
       「模型怎么排」的后半段和「缓冲七种口径」的前半段，命中后读者看到的是开头那半截。
    ② **top-1 必须真的讲这件事**。这条用关键词钉住几个代表性问法；文档改写让它变红是
       预期的——它提醒你回头检查召回，而不是让你放宽断言。
    """
    import tempfile
    from pathlib import Path as _Path

    from core import manual
    from core.kb import split_text

    tmp = _Path(tempfile.mkdtemp(prefix="manual_chunk_")) / "m.sqlite3"

    # ① 小节边界即块边界
    sample = (
        "# 篇名\n\n## 第一节\n\n" + "甲" * 300 + "\n\n## 第二节\n\n" + "乙" * 300
        + "\n\n## 第三节\n\n" + "丙" * 300
    )
    chunks = split_text(sample)
    for index, chunk in enumerate(chunks):
        assert chunk.count("## ") <= 1, f"第 {index} 块混了多个小节：{chunk[:40]}"
    assert len(chunks) >= 3, f"三个小节应切成至少三块，实际 {len(chunks)}"

    # ② 召回落在讲这件事的小节上
    cases = [
        ("缓冲有几种口径", "七种口径"),
        ("超极差是什么意思", "超极差"),
        ("替代边为什么不传损害", "替代边"),
    ]
    for question, keyword in cases:
        hits = manual.search(question, limit=3, path=tmp)
        assert hits, f"「{question}」应有命中"
        assert keyword in hits[0].body, (
            f"「{question}」top-1 未命中「{keyword}」，实际段落：{hits[0].body[:60]}"
        )


def test_duplicate_edge_pairs_are_warned() -> None:
    """同一对节点有两条边时，nx.Graph 会静默覆盖；必须出警告。"""
    from core import cards as cs

    cards, _ = cs.load_cards(include_draft=True)
    solar = next(item for item in cards if item.key == "2013_eu_china_solar_undertaking")
    assert any("同一对节点" in warning for warning in solar.warnings), solar.warnings

