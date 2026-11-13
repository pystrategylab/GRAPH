"""节点 → 经纬度：沙盘地图的**唯一**定位来源。

## 为什么需要一张表

卡片里 66 个节点一个坐标都没有。要在地图上画它们，必须有人先回答
「西部数据在哪」。只有三种可能：猜、按名字查、显式写下来。前两种都会
造出**看起来对的点**，而这类错误在地图上是看不见的——点就是点，没人
能凭肉眼判断它偏了 800 公里。所以这里全部显式写死，并由测试钉住覆盖率：
新增节点必须同时把坐标补进来，否则 `test_geo_points_cover_all_actors` 红。

## 为什么用首都/总部，而不是国家几何中心

俄罗斯的几何中心在西伯利亚（约 61°N 100°E）。在「2022 欧洲能源危机」
这张图上，它会被画到离欧洲 4000 公里外的地方，读者第一眼就找不到它。
权力从首都行使，节点代表的是**决策主体**而不是territory，所以统一取首都。
公司同理取总部——但**震中不等于总部**：瑞萨的冲击发生在茨城县那珂工厂
（见卡片 `geo.sites`），此时工厂坐标优先于总部坐标。

## 精度口径

坐标为首都 / 总部 / 设施的大致位置（小数两位，约 1 公里级），**只用于
示意**，不用于测距或制图。这与渲染层「不画国界」是同一个决定：一旦画了
边界或等距线，读者就会开始用这张图做精确判断，而它撑不起那个精度。

## 未定位怎么办

`resolve()` 返回 `None`，**绝不返回 (0, 0)**。0,0 在几内亚湾，是一个真实
存在的位置——把「没有数据」画成那里，等于凭空造了一个坐标。渲染层会把
未定位的节点列在面板底部，让缺口可见。
"""

from __future__ import annotations

from typing import Any

#: 国家级节点：**首都**坐标（不是几何中心）
COUNTRY_POINTS: dict[str, tuple[float, float]] = {
    "USA": (38.91, -77.04),    # 华盛顿
    "CHN": (39.90, 116.41),    # 北京
    "JPN": (35.68, 139.69),    # 东京
    "KOR": (37.57, 126.98),    # 首尔
    "TWN": (25.03, 121.57),    # 台北（中国台湾）
    "IND": (28.61, 77.21),     # 新德里
    "VNM": (21.03, 105.85),    # 河内
    "SAU": (24.71, 46.68),     # 利雅得
    "IRN": (35.69, 51.39),     # 德黑兰
    "UAE": (24.45, 54.38),     # 阿布扎比
    "QAT": (25.29, 51.53),     # 多哈
    "TUR": (39.93, 32.86),     # 安卡拉
    "EGY": (30.04, 31.24),     # 开罗
    "ZAF": (-25.75, 28.19),    # 比勒陀利亚
    "RUS": (55.75, 37.62),     # 莫斯科
    "DEU": (52.52, 13.40),     # 柏林
    "FRA": (48.86, 2.35),      # 巴黎
    "GBR": (51.51, -0.13),     # 伦敦
    "ITA": (41.90, 12.50),     # 罗马
    "NLD": (52.37, 4.90),      # 阿姆斯特丹
    "POL": (52.23, 21.01),     # 华沙
    "NOR": (59.91, 10.75),     # 奥斯陆
    "BRA": (-15.79, -47.88),   # 巴西利亚
    "AUS": (-35.28, 149.13),   # 堪培拉
    "MEX": (19.43, -99.13),    # 墨西哥城
}

#: 非国家节点：历史主体、武装组织、超国家机构（**不是 ISO3**）
SPECIAL_POINTS: dict[str, tuple[float, float]] = {
    "SUN": (55.75, 37.62),     # 苏联 → 莫斯科（1973 年的决策地）
    "HUT": (15.37, 44.19),     # 胡塞武装 → 萨那；真正的冲击点是曼德海峡，见卡片 sites
    "EU": (50.85, 4.35),       # 欧盟 → 布鲁塞尔
    "IMO": (51.51, -0.13),     # 国际海事组织 → 伦敦总部
}

#: 公司/监管机构：**总部**坐标
COMPANY_POINTS: dict[str, tuple[float, float]] = {
    # 存储与 PC
    "WDC": (37.34, -121.89),      # 西部数据 → 圣何塞；工厂在大城府，见卡片 sites
    "STX": (37.55, -121.99),      # 希捷 → 弗里蒙特
    "HPQ": (37.44, -122.14),      # 惠普 → 帕洛阿尔托
    "DELL": (30.51, -97.68),      # 戴尔 → 圆石城
    "LENOVO": (39.90, 116.41),    # 联想 → 北京
    "TOSHIBA": (35.68, 139.69),   # 东芝 → 东京
    # 日本零部件
    "NIDEC": (35.01, 135.77),     # 日本电产 → 京都；马达厂在大城府
    "RENESAS": (35.68, 139.69),   # 瑞萨 → 东京；那珂工厂在茨城
    "SHINETSU": (35.68, 139.69),  # 信越化学 → 东京
    "SUMCO": (35.68, 139.69),     # 胜高 → 东京
    "TOYOTA": (35.08, 137.16),    # 丰田 → 丰田市
    "NISSAN": (35.44, 139.64),    # 日产 → 横滨
    "BOSCH": (48.80, 9.06),       # 博世 → 格尔林根
    "VW": (52.42, 10.79),         # 大众 → 沃尔夫斯堡
    "GM": (42.33, -83.05),        # 通用 → 底特律
    # 半导体
    "TSMC": (24.80, 120.97),      # 台积电 → 新竹
    "SAMSUNG": (37.26, 127.03),   # 三星电子 → 水原
    "ASML": (51.40, 5.40),        # 阿斯麦 → 费尔德霍芬
    "AAPL": (37.32, -122.03),     # 苹果 → 库比蒂诺
    "NVDA": (37.35, -121.95),     # 英伟达 → 圣克拉拉
    "QCOM": (32.72, -117.16),     # 高通 → 圣迭戈
    # 加州光伏（2023 NEM 3.0）
    "CPUC": (37.77, -122.42),     # 加州公用事业委员会 → 旧金山
    "IOU": (37.77, -122.42),      # PG&E 等三大电网 → 旧金山
    "SUNW": (38.75, -121.29),     # Sunworks → 罗斯维尔
    "SPWR": (37.34, -121.89),     # SunPower → 圣何塞
    "RUN": (37.77, -122.42),      # Sunrun → 旧金山
    "SEDG": (32.16, 34.84),       # SolarEdge → 海尔兹利亚
    "ENPH": (37.55, -121.99),     # Enphase → 弗里蒙特
    "TSLA": (30.27, -97.74),      # Tesla → 奥斯汀
    # 数据中心（2026 情景）
    "VA_SCC": (37.54, -77.44),    # 弗吉尼亚州公司委员会 → 里士满
    "MSFT": (47.67, -122.12),     # 微软 → 雷德蒙德
    "AMZN": (47.61, -122.33),     # 亚马逊 → 西雅图
    "DLR": (30.27, -97.74),       # Digital Realty → 奥斯汀
    "EQIX": (37.49, -122.24),     # Equinix → 红木城
    "CRWV": (40.79, -74.33),      # CoreWeave → 利文斯顿（新泽西）
    "GEV": (42.37, -71.11),       # GE Vernova → 剑桥（麻省）
    "CEG": (39.29, -76.61),       # Constellation Energy → 巴尔的摩
}

#: 所有可查表定位的节点
ALL_POINTS: dict[str, tuple[float, float]] = {
    **COUNTRY_POINTS,
    **SPECIAL_POINTS,
    **COMPANY_POINTS,
}

#: 别名 → 主键。**不映射的话，非卡片来源的图会整张落到「未定位」里。**
#:
#: 卡片用 ISO3（USA）和 ticker（TSMC），这是坐标表自己定的约定；但沙盘还有另外
#: 两个入口：LLM 生成的图、用户手建的图。前者习惯 ISO2（US/CN），后者习惯中文名
#: （台积电/大众）。只认 ISO3 的结果是：那两类图打开地图是一片空白，面板底部写着
#: 「未定位 8 个节点」——用户会以为地图坏了。
#:
#: 公司中文名放在这里而不是并进 `COMPANY_POINTS`，是为了让主键保持唯一：
#: 同一个点可以有五个别名，但只能有一个键，否则「某节点坐标」会有多个真相。
ALIASES: dict[str, str] = {
    # ISO2 → ISO3
    "US": "USA", "CN": "CHN", "JP": "JPN", "KR": "KOR", "TW": "TWN",
    "IN": "IND", "VN": "VNM", "SA": "SAU", "IR": "IRN", "AE": "UAE",
    "QA": "QAT", "TR": "TUR", "EG": "EGY", "ZA": "ZAF", "RU": "RUS",
    "DE": "DEU", "FR": "FRA", "GB": "GBR", "UK": "GBR", "IT": "ITA",
    "NL": "NLD", "PL": "POL", "NO": "NOR", "BR": "BRA", "AU": "AUS",
    "MX": "MEX",
    # 中文国家名
    "美国": "USA", "中国": "CHN", "日本": "JPN", "韩国": "KOR", "印度": "IND",
    "越南": "VNM", "沙特阿拉伯": "SAU", "沙特": "SAU", "伊朗": "IRN",
    "阿联酋": "UAE", "卡塔尔": "QAT", "土耳其": "TUR", "埃及": "EGY",
    "南非": "ZAF", "俄罗斯": "RUS", "德国": "DEU", "法国": "FRA",
    "英国": "GBR", "意大利": "ITA", "荷兰": "NLD", "波兰": "POL",
    "挪威": "NOR", "巴西": "BRA", "澳大利亚": "AUS", "墨西哥": "MEX",
    "苏联": "SUN", "欧盟": "EU", "胡塞武装": "HUT",
    # 公司中文名 / 常用英文名
    "台积电": "TSMC", "三星电子": "SAMSUNG", "三星": "SAMSUNG", "苹果": "AAPL",
    "英伟达": "NVDA", "高通": "QCOM", "阿斯麦": "ASML", "丰田": "TOYOTA",
    "大众": "VW", "博世": "BOSCH", "通用汽车": "GM", "通用": "GM",
    "日产": "NISSAN", "瑞萨": "RENESAS", "瑞萨电子": "RENESAS",
    "信越化学": "SHINETSU", "信越": "SHINETSU", "胜高": "SUMCO",
    "西部数据": "WDC", "希捷": "STX", "惠普": "HPQ", "戴尔": "DELL",
    "东芝": "TOSHIBA", "日本电产": "NIDEC", "特斯拉": "TSLA",
    "微软": "MSFT", "亚马逊": "AMZN", "联想": "LENOVO",
    "Tesla": "TSLA", "Apple": "AAPL", "Nvidia": "NVDA", "Samsung": "SAMSUNG",
}

#: 站点类型 → 显示符号与颜色（渲染层与校验共用同一份枚举）
SITE_KINDS: dict[str, tuple[str, str]] = {
    "chokepoint": ("海峡/运河", "#F1C40F"),
    "plant": ("工厂/矿区", "#9B59B6"),
    "port": ("港口", "#3498DB"),
    "quake": ("自然震源", "#E67E22"),
    "capital": ("行政中心", "#95A5A6"),
}


def resolve(
    actor_id: str,
    attrs: dict[str, Any] | None = None,
    sites: dict[str, dict[str, Any]] | None = None,
) -> tuple[float, float] | None:
    """定位一个节点。优先级：显式坐标 → 站点引用 → id 精确 → label → 别名 → None。

    为什么 label 排在「id 的别名」前面：``TW`` 既可能是台湾（ISO2）也可能是台积电
    的 ticker 前缀。看 label 就能分清——label 是「台积电」的往新竹放，是「中国台湾」
    的往台北放。id 精确命中仍然最先，因为卡片里的 ISO3/ticker 是可信的。

    **查不到一律返回 None**，不猜、不落 (0, 0)。理由见模块 docstring。
    """
    if attrs:
        lat, lon = attrs.get("lat"), attrs.get("lon")
        if lat is not None and lon is not None:
            return (float(lat), float(lon))
        site_id = str(attrs.get("site_id") or "")
        if site_id and sites and site_id in sites:
            site = sites[site_id]
            if site.get("lat") is not None and site.get("lon") is not None:
                return (float(site["lat"]), float(site["lon"]))

    for candidate in (actor_id, str((attrs or {}).get("label") or "")):
        if not candidate:
            continue
        if candidate in ALL_POINTS:
            return ALL_POINTS[candidate]
        alias = ALIASES.get(candidate)
        if alias and alias in ALL_POINTS:
            return ALL_POINTS[alias]
    return None


def looks_like_country(actor_id: str) -> bool:
    """这个 id 是不是一个国家（用于「该不该期望它有首都坐标」的判断）。"""
    if actor_id in COUNTRY_POINTS:
        return True
    return ALIASES.get(actor_id, "") in COUNTRY_POINTS
