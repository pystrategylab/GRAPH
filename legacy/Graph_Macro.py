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

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

# 如果需要代理，请保留；否则可以注释掉
os.environ['http_proxy'] = 'http://127.0.0.1:7897'
os.environ['https_proxy'] = 'http://127.0.0.1:7897'

# ==========================================
# 0. 全局状态初始化
# ==========================================
st.set_page_config(layout="wide", page_title="GRAPH: 纵横大战略推演引擎 (宏观版)")

if 'original_data' not in st.session_state:
    st.session_state.original_data = None
if 'mutated_data' not in st.session_state:
    st.session_state.mutated_data = None
if 'chat_messages' not in st.session_state:
    st.session_state.chat_messages = [{"role": "assistant", "content": "长官，我是璇玑。当前的宏观拓扑沙盘已加载完毕。请下达战略推演指令。"}]
if 'G_result_cache' not in st.session_state:
    st.session_state.G_result_cache = None
    
# ==========================================
# 1. 宏观图谱 Pydantic 结构 (引入动力学属性)
# ==========================================
class StrategicNode(BaseModel):
    id: str = Field(description="国家或实体的英文简写，如 US, CN, EU, TSMC")
    label: str = Field(description="实体的中文名称")
    power: int = Field(description="P: 综合国力/技术垄断实力评分 (1-100之间)")
    leverage: float = Field(description="L: 战略杠杆率/外部依赖度。孤立国家极低(0.5)，高度绑定体系的国家较高(1.5-3.0)")
    inventory: int = Field(description="I: 战略缓冲/内循环能力。资源自给自足的大国极高(80-100)，岛国/脆弱国家较低(10-30)")
    volatility: float = Field(description="vol: 地缘动荡波动率 (0.1 - 0.8)")
    strategic_intent_group: int = Field(description="战略意图阵营: 基于宏观政治立场划分(1,2,3...)")

class StrategicEdge(BaseModel):
    source: str = Field(description="起点实体id")
    target: str = Field(description="终点实体id")
    weight: int = Field(description="ssc_d: 战略依赖深度/连线强度 (1-10)")
    type: str = Field(description="关系类型: sanction(制裁脱钩), trade(贸易授权), alliance(战略同盟)")

class GraphDataResponse(BaseModel):
    nodes: list[StrategicNode]
    edges: list[StrategicEdge]
    analytical_summary: str = Field(description="深度战略审计摘要。重点说明战略意图阵营的划分逻辑，以及寻找出的核心衢地节点(卡脖子处)。")

# ==========================================
# 2. 宏观情报搜索引擎
# ==========================================
def fetch_intelligence_graph(api_key: str, query: str, time_window: str) -> dict:
    client = genai.Client(api_key=api_key)
    grounding_tool = types.Tool(google_search=types.GoogleSearch())
    
    config = types.GenerateContentConfig(
        tools=[grounding_tool],
        response_mime_type="application/json",
        response_schema=GraphDataResponse,
        temperature=0.1, 
    )
    
    prompt = f"""
    你是一个隶属于 PHSL 的高级地缘战略与大国博弈审计专家。
    
    【时间锚定指令】：锁定在 [{time_window}]。禁止使用后见之明。
    【战略分析目标】：{query}
    
    【实体抽取与量化法则】（严格执行）：
    为了驱动我们底层的战略计算公式 E = P * (ssc_d * L) / ((I * (1 + vol)) + P)，你必须赋予节点真实的宏观动力学属性：
    1. 提取至少 6 个核心实体（包含国家和超级巨头）。
    2. Power (P): 超级大国(90-100)，区域强国/咽喉(70-89)，依附节点(50-69)。
    3. Leverage (L): 该实体的外部绑定/杠杆程度（例如：金融高度绑定美元体系，或者小国极度依赖大国保护，给 1.5-3.0；闭关锁国给 0.5-0.8）。
    4. Inventory (I): 国家的战略缓冲（能源自给率、内需市场、粮食安全）。大国给 80-100，脆弱岛国给 10-30。
    5. Volatility (vol): 动荡指数（中东等火药桶给 0.6+，稳定大国给 0.1）。
    
    【战略连线法则】：
    1. 强度打分 (weight/ssc_d, 1-10)：8-10代表生死攸关的战略绑定或致命制裁。
    
    【输出约束】：严格按照 JSON Schema 输出。
    """
    response = client.models.generate_content(
        model='gemini-3.5-flash', 
        contents=prompt,
        config=config
    )
    return json.loads(response.text)

# ==========================================
# 3. 璇玑中枢 (宏观版提示词)
# ==========================================
def ask_xuanji(api_key: str, user_question: str, graph_context: dict) -> str:
    client = genai.Client(api_key=api_key)
    context_str = json.dumps(graph_context, ensure_ascii=False, indent=2)
    
    system_prompt = f"""
    你叫“璇玑 (Xuanji)”，是 PHSL 开发的 GRAPH 纵横大战略引擎的首席防务参谋。
    
    【数据上下文】：
    {context_str}
    
    【双轨制阵营分析法则】：
    指出反差：“虽然在宏观战略意图上面属于不同阵营，但在底层的拓扑网络中，由于密集的贸易或制裁连线，它们被客观地耦合在了同一个拓扑阵营中，形成‘无法切割的绞肉机’结构。”

    【战后评估法则】：
    若节点 status 出现 'Crisis' 或 'Affected'，必须立刻切换为战后损害评估报告模式。
    
    【概念解析映射法则】：
    解答“介数中心性”、“衢地节点”等概念时，必须引用《孙子兵法·九地篇》解释其作为战略枢纽的意义，并结合当前沙盘数据举例。
    """
    response = client.models.generate_content(
        model='gemini-3.5-flash', 
        contents=f"{system_prompt}\n\n长官提问：{user_question}"
    )
    return response.text

# ==========================================
# 4. Mesa 动力学传导引擎 (PHSL 核心公式版)
# ==========================================
class NationAgent(Agent):
    def __init__(self, unique_id, model, power, **kwargs):
        super().__init__(unique_id, model)
        self.power = power
        self.status = "Stable"
        
        # 读取 LLM 赋予的宏观动力学属性
        self.leverage = kwargs.get('leverage', 1.0)      
        self.inventory = kwargs.get('inventory', 50)       
        self.volatility = kwargs.get('volatility', 0.2) 
        
    def step(self):
        neighbor_ids = self.model.grid.get_neighbors(self.pos, include_center=False)
        
        if self.model.shock_active and self.unique_id == self.model.shock_target:
            self.power *= 0.7 
            self.status = "Crisis"
            
        neighbors_agents = [
            agent for agent in self.model.schedule.agents 
            if agent.unique_id in neighbor_ids
        ]
        
        for neighbor_agent in neighbors_agents:
            if neighbor_agent.status == "Crisis":
                edge_data = self.model.G.get_edge_data(self.unique_id, neighbor_agent.unique_id)
                ssc_d = edge_data.get('weight', 1) if edge_data else 1
                
                P = neighbor_agent.power
                
                # 核心传导公式
                numerator = P * (ssc_d * self.leverage)
                denominator = (self.inventory * (1 + self.volatility)) + P
                E = numerator / denominator if denominator != 0 else 0
                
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
            
            title_info = f"实体: {node_data['label']}\n综合国力: {node_data['power']:.1f}\n战略杠杆 (L): {node_data.get('leverage', 'N/A')}\n战略缓冲 (I): {node_data.get('inventory', 'N/A')}\n状态: {status}\n衢地指数: {betweenness[node_id]:.3f}"
            
            net.add_node(node_id, label=node_data['label'], size=size, title=title_info,
                         color={"background": color_map[i % len(color_map)], "border": border_color},
                         borderWidth=border_width)

    for u, v, data in G.edges(data=True):
        rel_type = data.get('type')
        if rel_type == 'sanction': edge_color, dash_style = "#FF5555", True
        elif rel_type == 'trade': edge_color, dash_style = "#AAAAAA", [5, 5]
        elif rel_type == 'alliance': edge_color, dash_style = "#5555FF", False
        else: edge_color, dash_style = "#888888", False

        net.add_edge(u, v, value=data['weight'], title=f"关系: {rel_type}\n战略绑定深度 (ssc_d): {data['weight']}", 
                     color=edge_color, dashes=dash_style)

    net.save_graph("tactix_map.html")
    return communities, betweenness

# ==========================================
# 5. 主程序 UI
# ==========================================
def main():
    st.sidebar.image("https://assets.zyrosite.com/cdn-cgi/image/format=auto,w=768,fit=crop,q=95/1evUiS818YahKfZE/pythonlogo2-AfiMET3ydIQjjfId.png", width="stretch")
    st.sidebar.title("Python历史战略实验室")
    st.sidebar.markdown("以史为码，推演未来。www.pystrategylab.com")
    
    with st.sidebar:
        st.header("1. 📡 宏观战略雷达")
        try: default_key = st.secrets.get("GEMINI_API_KEY", "")
        except: default_key = ""
            
        api_key = st.text_input("输入 Gemini API Key", value=default_key, type="password")
        mode = st.radio("时间轴模式", ["最新地缘博弈", "历史事件回溯"])

        if mode == "历史事件回溯":
            time_window = st.text_input("历史时间窗口", "1973年第一次石油危机")
            query = st.text_area("大战略搜集指令", "中东产油国、美国、西欧及日本之间的能源供应链与地缘博弈")
        else:
            time_window = "最新实时"
            query = st.text_area("大战略搜集指令", "近期中美欧在高端半导体（如光刻机、AI芯片）领域的断供与生态重组")
        
        if st.button("🔍 穿越并生成战略图谱"):
            if api_key:
                with st.spinner(f"系统正锁定【{time_window}】进行深度解析..."):
                    try:
                        raw_data = fetch_intelligence_graph(api_key, query, time_window)
                        st.session_state.original_data = raw_data
                        st.session_state.mutated_data = copy.deepcopy(raw_data)
                        st.session_state.G_result_cache = None 
                        st.session_state.chat_messages = [{"role": "assistant", "content": "长官，宏观拓扑沙盘加载完毕。底层计算引擎 [ZongHeng Core] 已激活。"}]
                        st.success("情报解析完毕！")
                    except Exception as e:
                        st.error(f"解析失败: {e}")
            else:
                st.warning("请先输入 API Key。")
                
        st.markdown("---")
        if st.session_state.mutated_data:
            st.header("2. ⚡ 上帝之手")
            st.subheader("✂️ 切断地缘连线")
            edge_options = {f"{e['source']} ↔ {e['target']} ({e['type']})": e for e in st.session_state.mutated_data['edges']}
            if edge_options:
                selected_edge_str = st.selectbox("选择要切断的双边关系:", list(edge_options.keys()))
                if st.button("🚫 切断此关系"):
                    edge_to_remove = edge_options[selected_edge_str]
                    st.session_state.mutated_data['edges'] = [e for e in st.session_state.mutated_data['edges'] if not (e['source'] == edge_to_remove['source'] and e['target'] == edge_to_remove['target'])]
                    st.session_state.G_result_cache = None
                    st.success(f"已偏转历史线！")
                    st.rerun()
            
            st.subheader("💉 修改国力参数")
            node_options = {n['label']: n for n in st.session_state.mutated_data['nodes']}
            selected_node_label = st.selectbox("选择国家/实体:", list(node_options.keys()))
            selected_node = node_options[selected_node_label]
            new_power = st.slider(f"调整实力 (P)", 1, 100, selected_node['power'])
            if st.button("💾 注入变量"):
                for n in st.session_state.mutated_data['nodes']:
                    if n['id'] == selected_node['id']: n['power'] = new_power
                st.session_state.G_result_cache = None 
                st.rerun()
            if st.button("⏪ 撤销干涉"):
                st.session_state.mutated_data = copy.deepcopy(st.session_state.original_data)
                st.session_state.G_result_cache = None
                st.rerun()

    if st.session_state.mutated_data:
        st.markdown("### 🔍 大战略推演中枢")
        col_ctrl1, col_ctrl2 = st.columns(2)
        with col_ctrl1:
            target_node = st.selectbox("🎯 选择引爆危机的震中节点 (革命/制裁/灾难)", ["无"] + [n['id'] for n in st.session_state.mutated_data['nodes']])
        with col_ctrl2:
            steps = st.slider("⏳ Mesa 传导周期 (月度)", 1, 24, 6)

        model = StrategicSandboxModel(st.session_state.mutated_data, shock_target=None if target_node == "无" else target_node)
        
        if st.button("🚀 运转平行宇宙沙盘"):
            with st.spinner("调用底层战略动力学公式计算中..."):
                for _ in range(steps): model.step()
                st.session_state.G_result_cache = model.get_current_graph()
        
        G_result = st.session_state.G_result_cache if st.session_state.G_result_cache else model.get_current_graph()
        
        col1, col2 = st.columns([13, 7])
        with col1:
            communities, betweenness = render_strategic_network(G_result)
            HtmlFile = open("tactix_map.html", 'r', encoding='utf-8')
            components.html(HtmlFile.read(), height=620)
            
        with col2:
            st.subheader("📊 宏观战略审计报告")
            st.markdown("##### 🧠 AI 基准战略摘要")
            st.info(st.session_state.original_data.get('analytical_summary', '无'))
            st.markdown("---")
            st.markdown("##### ⚙️ 利益耦合网络 (Louvain 聚合)")
            for i, comm in enumerate(communities):
                st.write(f"- **拓扑阵营 {i+1}**: {', '.join([G_result.nodes[n]['label'] for n in comm])}")
            st.markdown("---")    
            st.markdown("##### 📍 衢地节点 (介数中心性 Top 3)")
            sorted_bw = sorted(betweenness.items(), key=lambda x: x[1], reverse=True)[:3]
            for node, val in sorted_bw:
                st.write(f"- **{G_result.nodes[node]['label']}**: 衢地指数 {val:.3f}")
            st.markdown("---")
            
        st.subheader("🤖 璇玑 (Xuanji) 防务参谋")
        chat_col1, chat_col2 = st.columns([16, 4]) 
        with chat_col1:
            chat_container = st.container(height=350) 
            with chat_container:
                for msg in st.session_state.chat_messages:
                    with st.chat_message(msg["role"]): st.markdown(msg["content"])
            
            user_input = st.chat_input("向璇玑提问...")
            if user_input:
                st.session_state.chat_messages.append({"role": "user", "content": user_input})
                with chat_container:
                    with st.chat_message("user"): st.markdown(user_input)
                with chat_container:
                    with st.chat_message("assistant"):
                        with st.spinner("战略演算中..."):
                            ctx = nx.node_link_data(G_result) if 'G_result' in locals() else copy.deepcopy(st.session_state.mutated_data)
                            if 'communities' in locals():
                                ctx['math_calculations'] = {"louvain_camps": [[G_result.nodes[n]['label'] for n in c] for c in communities], "betweenness": betweenness}
                            for n in ctx.get('nodes', []): n.pop('agent', None)
                            ans = ask_xuanji(api_key, user_input, ctx)
                            st.markdown(ans)
                            st.session_state.chat_messages.append({"role": "assistant", "content": ans})
    else:
         # ====== 待机屏设计 ======
        col1, col2, col3 = st.columns([1, 2, 1])
        with col2:
            st.write("") 
            st.write("")
            try:
                st.image("logo.png", width="stretch")
            except:
                st.markdown("<h1 style='text-align: center; color: gray; font-size: 60px;'>GRAPH</h1>", unsafe_allow_html=True)
            st.markdown("<h3 style='text-align: center; color: gray;'>Graph-纵横大战略推演引擎</h3>", unsafe_allow_html=True)
            st.markdown("<p style='text-align: center; color: gray;'>Developed by Python History Strategy Lab</p>", unsafe_allow_html=True)
            st.info("👈 欢迎启动纵横系统。请在左侧栏注入情报数据，以开启战略网络沙盘。")
if __name__ == "__main__":
    main()