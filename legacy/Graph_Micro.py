import streamlit as st
import networkx as nx
import os
from pyvis.network import Network
import streamlit.components.v1 as components
from mesa import Agent, Model
from mesa.time import RandomActivation
from mesa.space import NetworkGrid
import json
import random
import copy

# 引入最新标准的 Google Gen AI SDK
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

# 如果需要代理，请保留；否则可以注释掉
os.environ['http_proxy'] = 'http://127.0.0.1:7897'
os.environ['https_proxy'] = 'http://127.0.0.1:7897'

# ==========================================
# 0. 全局状态初始化 (防弹架构)
# ==========================================
st.set_page_config(layout="wide", page_title="GRAPH: 纵横大战略推演引擎 (B2B 企业版)")

if 'original_data' not in st.session_state:
    st.session_state.original_data = None
if 'mutated_data' not in st.session_state:
    st.session_state.mutated_data = None
if 'chat_messages' not in st.session_state:
    st.session_state.chat_messages = [{"role": "assistant", "content": "您好，我是璇玑 (Xuanji) 战略参谋。有什么关于当前推演沙盘、算法或者节点策略的问题，都可以问我。"}]
if 'G_result_cache' not in st.session_state:
    st.session_state.G_result_cache = None
    
# ==========================================
# 1. 定义企业级情报图谱的 Pydantic 结构 (适配经济学公式)
# ==========================================
class StrategicNode(BaseModel):
    id: str = Field(description="企业代码或英文简写，如 AAPL, TSMC, CATL")
    label: str = Field(description="企业中文名称")
    power: int = Field(description="P: 综合实力/市值体量评估 (1-100)")
    leverage: float = Field(description="L: 资产负债率杠杆，通常在 0.5 到 3.5 之间")
    inventory: int = Field(description="I: 战略缓冲/现金流或存货周转能力 (10-100)")
    volatility: float = Field(description="vol: 行业环境波动率 (0.1 - 0.8)")
    strategic_intent_group: int = Field(description="生态位阵营: 如 1(甲方/品牌), 2(代工/核心供应商), 3(竞品)")

class StrategicEdge(BaseModel):
    source: str = Field(description="起点实体id")
    target: str = Field(description="终点实体id")
    weight: int = Field(description="ssc_d: 供应链/营收依赖深度 (1-10，10代表单一客户绝对依赖)")
    type: str = Field(description="关系类型: supply_chain(供应链), capital_flow(资金/股权), competition(竞品)")

class GraphDataResponse(BaseModel):
    nodes: list[StrategicNode]
    edges: list[StrategicEdge]
    analytical_summary: str = Field(description="财报与供应链脆弱性摘要。重点指出介数最高的衢地节点，以及杠杆率异常的风险点。")

# ==========================================
# 2. 上市公司情报雷达与大模型提纯引擎
# ==========================================
def mock_financial_api_fetch(company_name: str) -> str:
    """
    【预留接口】：这里模拟从真实的金融数据库 (如 Wind, Bloomberg, 企查查) 获取的财报数据。
    未来您只需将此函数替换为真实的 API 请求即可。
    """
    return f"""
    [模拟财报数据 API 抓取结果]
    标的公司: {company_name}
    最新市值体量: 极度庞大 (P 高)
    资产负债率 (L): 约 65% (适中偏高)
    现金流储备 (I): 极其充裕 (能支撑数月停产)
    
    已知供应链与生态位情报:
    1. 核心上游供应商 A: 依赖度极高 (贡献了该标的 40% 的关键产能)，且该供应商负债率高达 80%，抗风险能力差。
    2. 核心上游供应商 B: 提供基础材料，有替代方案，依赖度一般。
    3. 下游分销商群 C: 极度依赖该标的公司生存 (账期压制严重)。
    4. 核心竞品 D: 体量相当，但现金流更健康，双方在市场上激烈厮杀。
    """

def fetch_intelligence_graph(api_key: str, query: str) -> dict:
    raw_financial_data = mock_financial_api_fetch(query)
    client = genai.Client(api_key=api_key)
    
    config = types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=GraphDataResponse,
        temperature=0.1, 
    )
    
    prompt = f"""
    你是一个隶属于 PHSL 的高级企业审计与供应链排雷专家。
    
    我们刚刚从金融数据库中抓取了关于【{query}】的原始情报：
    {raw_financial_data}
    
    【你的任务】：
    请基于上述原始情报（并结合你的公开知识库进行合理补全，提取至少 6 个具体节点），将它们提纯为结构化的战略图谱数据。
    
    【核心经济学量化映射法则】（极其重要）：
    你提取的节点属性必须能完美驱动我们的危机传导公式：E = P * (ssc_d * L) / ((I * (1 + vol)) + P)
    - Power (P): 市值或市场统治力（巨头给90-100，普通供应商50-70）。
    - Leverage (L): 资产负债率/杠杆（重资产或高负债企业给 2.0-3.0，现金牛给 0.8-1.5）。
    - Inventory (I): 现金流或备货缓冲（账上现金越多，数字越大，80-100）。
    - Volatility (vol): 行业波动率（消费电子/半导体极高 0.6+，传统制造 0.2）。
    
    【边与依赖度(ssc_d)】：
    - Weight必须反映营收依赖或断链停产风险（绝对垄断/单一客户给 9-10，多源供应给 3-5）。
       
    【输出约束】：
    严格按照 JSON Schema 输出，必须包含具体的企业名称。
    """
    
    response = client.models.generate_content(
        model='gemini-3.5-flash', 
        contents=prompt,
        config=config
    )
    return json.loads(response.text)

# ==========================================
# 3. 璇玑 (Xuanji) AI 助手问答接口 (衢地节点版)
# ==========================================
def ask_xuanji(api_key: str, user_question: str, graph_context: dict) -> str:
    client = genai.Client(api_key=api_key)
    context_str = json.dumps(graph_context, ensure_ascii=False, indent=2)
    
    system_prompt = f"""
    你叫“璇玑 (Xuanji)”，是 PHSL 实验室开发的 GRAPH 纵横战略系统的首席战略参谋。
    
    【当前沙盘的数据上下文】：
    {context_str}
    
    【双轨制阵营分析法则】：
    当用户问及阵营时，你必须对比分析：
    1. 生态位阵营 ('strategic_intent_group')：基于产业链上下游的主观阵营（面子）。
    2. 拓扑聚合阵营 ('math_calculations' 中的 'louvain_topological_camps')：基于连线权重算出的底层数学耦合体（里子）。
    -> 指出反差：“虽然在商业生态上位列不同阵营，但在底层拓扑中，它们由于深度的资金流耦合被锁死在了同一个绞肉机结构中。”

    【战后评估法则】：
    如果数据中存在节点 status 为 'Crisis' 或 'Affected'，必须立刻切换为《战后损害评估报告》模式，用具体折损的 'power' 数值和连线权重说话。
    
    【概念解析映射法则】（极其重要）：
    如果用户询问纯理论概念（如“介数中心性”、“衢地节点”、“传导效率”、“Louvain算法”等）：
    1. 必须用极具战略高度的语言解释其本质。特别是遇到“介数中心性”或“衢地节点”时，必须引用《孙子兵法·九地篇》解释其作为多方势力交汇枢纽的拓扑学意义。
    2. 必须强行绑定当前沙盘数据举例！顺势点出：“在当前沙盘中，衢地指数（介数中心性）最高的是节点X，它控制了最多的最短路径，一旦被上帝之手切断，将导致网络发生级联坍塌……”
    
    【回答原则】：
    1. 语气极其专业、冷酷，符合顶级商业智库幕僚身份。
    2. 语言简练，直击要害，用 Markdown 呈现。
    """
    response = client.models.generate_content(
        model='gemini-3.5-flash', 
        contents=f"{system_prompt}\n\n长官提问：{user_question}"
    )
    return response.text

# ==========================================
# 4. 战略智能体模型 (Mesa) 与 拓扑渲染 (PyVis)
# ==========================================
class NationAgent(Agent):
    def __init__(self, unique_id, model, power, **kwargs):
        super().__init__(unique_id, model)
        self.power = power
        self.status = "Stable"
        
        # 🚀 终极进化：读取大模型提纯后的真实商业数据
        self.leverage = kwargs.get('leverage', 1.5)      
        self.inventory = kwargs.get('inventory', 50)       
        self.volatility = kwargs.get('volatility', 0.2) 
        
    def step(self):
        # 1. 获取 ID 列表
        neighbor_ids = self.model.grid.get_neighbors(self.pos, include_center=False)
        
        if self.model.shock_active and self.unique_id == self.model.shock_target:
            self.power *= 0.7 
            self.status = "Crisis"
            
        # 2. 绕过 Mesa bug，直接从 schedule 提取对象
        neighbors_agents = [
            agent for agent in self.model.schedule.agents 
            if agent.unique_id in neighbor_ids
        ]
        
        # 3. 执行 PHSL 计量经济学传导公式
        for neighbor_agent in neighbors_agents:
            if neighbor_agent.status == "Crisis":
                edge_data = self.model.G.get_edge_data(self.unique_id, neighbor_agent.unique_id)
                ssc_d = edge_data.get('weight', 1) if edge_data else 1
                
                P = neighbor_agent.power
                
                # E = P * (ssc_d * L) / ((I * (1 + vol)) + P)
                numerator = P * (ssc_d * self.leverage)
                denominator = (self.inventory * (1 + self.volatility)) + P
                E = numerator / denominator if denominator != 0 else 0
                
                # 归一化并限定阈值
                transmission_probability = min(E / 10.0, 0.95) 
                
                if random.random() < transmission_probability:
                    self.status = "Affected"
                    damage_ratio = 1 - (min(E / 20.0, 0.5)) 
                    self.power *= damage_ratio

class StrategicSandboxModel(Model):
    def __init__(self, graph_data, shock_target=None):
        self.schedule = RandomActivation(self)
        self.G = nx.Graph()
        self.shock_active = shock_target is not None
        self.shock_target = shock_target
        
        for node in graph_data['nodes']:
            self.G.add_node(node['id'], **node)
        for edge in graph_data['edges']:
            self.G.add_edge(edge['source'], edge['target'], weight=edge['weight'], type=edge['type'])
            
        self.grid = NetworkGrid(self.G)
        
        for node_id in self.G.nodes():
            node_data = self.G.nodes[node_id]
            # 将 kwargs 一并传给 Agent
            agent = NationAgent(node_id, self, node_data['power'], **node_data)
            self.grid.place_agent(agent, node_id)
            self.schedule.add(agent)

    def step(self):
        self.schedule.step()
        
    def get_current_graph(self):
        for agent in self.schedule.agents:
            self.G.nodes[agent.unique_id]['power'] = agent.power
            self.G.nodes[agent.unique_id]['status'] = agent.status
        return self.G

def render_strategic_network(G):
    communities = nx.community.greedy_modularity_communities(G)
    betweenness = nx.betweenness_centrality(G, weight='weight')
    
    net = Network(height="600px", width="100%", bgcolor="#1E1E1E", font_color="white")
    net.force_atlas_2based()
    color_map = ["#E74C3C", "#3498DB", "#2ECC71", "#F1C40F", "#9B59B6", "#1ABC9C"]
    
    for i, comm in enumerate(communities):
        for node_id in comm:
            node_data = G.nodes[node_id]
            size = max(node_data['power'] * 0.4, 10)
            status = node_data.get('status', 'Stable')
            border_color = "#FF0000" if status in ["Crisis", "Affected"] else color_map[i % len(color_map)]
            border_width = 4 if status != "Stable" else 2
            
            title_info = f"实体: {node_data['label']}\n实力/市值: {node_data['power']:.1f}\n杠杆率 (L): {node_data.get('leverage', 'N/A')}\n现金流缓冲 (I): {node_data.get('inventory', 'N/A')}\n状态: {status}\n衢地指数: {betweenness[node_id]:.3f}"
            
            net.add_node(node_id, label=node_data['label'], size=size, title=title_info,
                         color={"background": color_map[i % len(color_map)], "border": border_color},
                         borderWidth=border_width)

    for u, v, data in G.edges(data=True):
        rel_type = data.get('type')
        if rel_type == 'supply_chain': edge_color, dash_style = "#2ECC71", False
        elif rel_type == 'capital_flow': edge_color, dash_style = "#F1C40F", [10, 5]
        elif rel_type == 'tech_license': edge_color, dash_style = "#9B59B6", [2, 2]
        elif rel_type == 'competition': edge_color, dash_style = "#FF5555", True
        else: edge_color, dash_style = "#888888", False

        net.add_edge(u, v, value=data['weight'], title=f"关系: {rel_type}\n深度 (ssc_d): {data['weight']}", 
                     color=edge_color, dashes=dash_style)

    net.save_graph("tactix_map.html")
    return communities, betweenness

# ==========================================
# 5. 主程序与 UI 组装
# ==========================================
def main():
    st.sidebar.image(
        "https://assets.zyrosite.com/cdn-cgi/image/format=auto,w=768,fit=crop,q=95/1evUiS818YahKfZE/pythonlogo2-AfiMET3ydIQjjfId.png", 
        width="stretch"
    )
    st.sidebar.title("Python历史战略实验室")
    st.sidebar.markdown("以史为码，推演未来。www.pystrategylab.com")
    
    with st.sidebar:
        st.header("1. 📡 商业情报接入")
        try:
            default_key = st.secrets.get("GEMINI_API_KEY", "")
        except Exception:
            default_key = ""
            
        api_key = st.text_input("输入 Gemini API Key", value=default_key, type="password")
        
        # 默认使用企业级搜集指令
        query = st.text_input("输入目标上市公司代码或简称", "宁德时代 (CATL)")
        
        if st.button("🔍 链接财报库并提取图谱"):
            if api_key:
                with st.spinner(f"系统正锁定【{query}】进行供应链深度审计..."):
                    try:
                        raw_data = fetch_intelligence_graph(api_key, query)
                        st.session_state.original_data = raw_data
                        st.session_state.mutated_data = copy.deepcopy(raw_data)
                        st.session_state.G_result_cache = None 
                        st.session_state.chat_messages = [{"role": "assistant", "content": f"长官，【{query}】及其核心生态圈图谱已加载。请指示下一步审计动作。"}]
                        st.success("情报解析完毕！")
                    except Exception as e:
                        st.error(f"解析失败: 请检查网络或 API Key。详细错误: {e}")
            else:
                st.warning("请先输入 API Key。")
                
        st.markdown("---")
        
        if st.session_state.mutated_data:
            st.header("2. ⚡ 上帝之手 (篡改变量)")
            
            st.subheader("✂️ 切断业务线")
            edge_options = {f"{e['source']} ↔ {e['target']} ({e['type']})": e 
                            for e in st.session_state.mutated_data['edges']}
            if edge_options:
                selected_edge_str = st.selectbox("选择要切断的供应链/资金流:", list(edge_options.keys()))
                if st.button("🚫 切断此关系"):
                    edge_to_remove = edge_options[selected_edge_str]
                    st.session_state.mutated_data['edges'] = [
                        e for e in st.session_state.mutated_data['edges'] 
                        if not (e['source'] == edge_to_remove['source'] and e['target'] == edge_to_remove['target'])
                    ]
                    st.session_state.G_result_cache = None
                    st.success(f"已切断 {selected_edge_str}！业务线已剥离。")
                    st.rerun()
            else:
                st.info("网络已完全断裂。")
                
            st.subheader("💉 修改节点属性")
            node_options = {n['label']: n for n in st.session_state.mutated_data['nodes']}
            selected_node_label = st.selectbox("选择企业节点:", list(node_options.keys()))
            selected_node = node_options[selected_node_label]
            
            new_power = st.slider(f"调整 {selected_node_label} 实力 (P)", 1, 100, selected_node['power'])
            # 这里可以继续扩展滑块来修改 leverage 和 inventory，目前仅展示 Power 修改
            if st.button("💾 注入变量"):
                for n in st.session_state.mutated_data['nodes']:
                    if n['id'] == selected_node['id']:
                        n['power'] = new_power
                st.session_state.G_result_cache = None 
                st.success(f"已将 {selected_node_label} 实力重置为 {new_power}。")
                st.rerun()

            if st.button("⏪ 撤销干涉 (回归原始财报)"):
                st.session_state.mutated_data = copy.deepcopy(st.session_state.original_data)
                st.session_state.G_result_cache = None
                st.rerun()

    if st.session_state.mutated_data:
        st.markdown("### 🔍 推演控制面板")
        col_ctrl1, col_ctrl2 = st.columns(2)
        with col_ctrl1:
            target_node = st.selectbox("🎯 选择引爆危机的企业节点 (遭遇债务违约/断供)", 
                                       ["无"] + [n['id'] for n in st.session_state.mutated_data['nodes']])
        with col_ctrl2:
            steps = st.slider("⏳ 传导周期 (Mesa)", 1, 24, 6)

        shock = None if target_node == "无" else target_node
        model = StrategicSandboxModel(st.session_state.mutated_data, shock_target=shock)
        
        if st.button("🚀 运转平行宇宙沙盘"):
            with st.spinner("系统动力学传导演算中..."):
                for _ in range(steps):
                    model.step()
                st.session_state.G_result_cache = model.get_current_graph()
        
        G_result = st.session_state.G_result_cache if st.session_state.G_result_cache else model.get_current_graph()
        
        col1, col2 = st.columns([13, 7])
        with col1:
            communities, betweenness = render_strategic_network(G_result)
            HtmlFile = open("tactix_map.html", 'r', encoding='utf-8')
            components.html(HtmlFile.read(), height=620)
            
        with col2:
            st.subheader("📊 战略审计洞察报告")
            st.markdown("##### 🧠 AI 基准商业摘要")
            summary_text = st.session_state.original_data.get('analytical_summary', '未生成摘要。')
            st.info(summary_text)
            
            st.markdown("---")
            st.markdown("##### ⚙️ 拓扑结构计算 (基于底层财务耦合)")
            st.markdown("**利益耦合网络 (Louvain 模块度聚合)**")
            for i, comm in enumerate(communities):
                st.write(f"- **拓扑阵营 {i+1}**: {', '.join([G_result.nodes[n]['label'] for n in comm])}")
                
            st.markdown("**衢地节点 (介数中心性 Top 3)**")
            st.caption("注：语出《孙子兵法》，指多方势力交汇、网络拓扑中介数最高之必争枢纽（系统单点故障）。")
            sorted_bw = sorted(betweenness.items(), key=lambda x: x[1], reverse=True)[:3]
            for node, val in sorted_bw:
                st.write(f"- **{G_result.nodes[node]['label']}**: 衢地指数 {val:.3f}")
            st.markdown("---")
            
        st.subheader("🤖 璇玑 (Xuanji) 引导中枢")
        chat_col1, chat_col2 = st.columns([16, 4]) 
        with chat_col1:
            chat_container = st.container(height=350) 
            with chat_container:
                for msg in st.session_state.chat_messages:
                    with st.chat_message(msg["role"]):
                        st.markdown(msg["content"])
            
            user_input = st.chat_input("向璇玑提问，例如：'分析当前供应链的脆弱性' 或 '什么是衢地节点？'")
            if user_input:
                if not api_key:
                    st.error("请先在左侧边栏输入 API Key！")
                else:
                    st.session_state.chat_messages.append({"role": "user", "content": user_input})
                    with chat_container:
                        with st.chat_message("user"):
                            st.markdown(user_input)
                    
                    with chat_container:
                        with st.chat_message("assistant"):
                            with st.spinner("璇玑正在进行战略演算..."):
                                try:
                                    if st.session_state.G_result_cache:
                                        current_context_raw = nx.node_link_data(st.session_state.G_result_cache)
                                    else:
                                        current_context_raw = copy.deepcopy(st.session_state.mutated_data)
                                        
                                    current_context = copy.deepcopy(current_context_raw)
                                    
                                    if 'communities' in locals() and 'betweenness' in locals():
                                        current_context['math_calculations'] = {
                                            "louvain_topological_camps": [[G_result.nodes[n]['label'] for n in comm] for comm in communities],
                                            "betweenness_centrality": betweenness
                                        }

                                    for node in current_context.get('nodes', []):
                                        node.pop('agent', None)
                                        if 'strategic_intent_group' in node:
                                            # 保留此字段用于 AI 对比
                                            pass

                                    answer = ask_xuanji(api_key, user_input, current_context)
                                    st.markdown(answer)
                                    st.session_state.chat_messages.append({"role": "assistant", "content": answer})
                                except Exception as e:
                                    st.error(f"连接通讯网络失败: 请检查 API Key 或网络连通性。错误详情: {e}")
    else:
        col1, col2, col3 = st.columns([1, 2, 1])
        with col2:
            st.write("") 
            st.write("")
            st.markdown("<h1 style='text-align: center; color: gray; font-size: 60px;'>GRAPH</h1>", unsafe_allow_html=True)
            st.markdown("<h3 style='text-align: center; color: gray;'>Graph-商业拓扑与结构风险审计引擎</h3>", unsafe_allow_html=True)
            st.markdown("<p style='text-align: center; color: gray;'>Developed by Python History Strategy Lab</p>", unsafe_allow_html=True)
            st.info("👈 欢迎启动纵横系统商业版。请在左侧栏输入上市公司代码，以开启供应链网络排雷。")

if __name__ == "__main__":
    main()