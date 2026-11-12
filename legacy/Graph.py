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

os.environ['http_proxy'] = 'http://127.0.0.1:7897'
os.environ['https_proxy'] = 'http://127.0.0.1:7897'

# ==========================================
# 0. 全局状态初始化 
# ==========================================
st.set_page_config(layout="wide", page_title="GRAPH: 纵横大战略网络推演引擎")

if 'original_data' not in st.session_state:
    st.session_state.original_data = None
if 'mutated_data' not in st.session_state:
    st.session_state.mutated_data = None
if 'chat_messages' not in st.session_state:
    st.session_state.chat_messages = [{"role": "assistant", "content": "您好，我是璇玑 (Xuanji) 战略参谋。有什么关于当前推演沙盘、算法或者节点策略的问题，都可以问我。"}]
# ✅ 新增：用于在刷新时保存 Mesa 推演后的图谱状态
if 'G_result_cache' not in st.session_state:
    st.session_state.G_result_cache = None
    
# ==========================================
# 1. 定义情报图谱的 Pydantic 结构
# ==========================================
class StrategicNode(BaseModel):
    id: str = Field(description="国家或实体的英文简写，如 US, CN, EU, TSMC")
    label: str = Field(description="实体的中文名称")
    power: int = Field(description="根据情报估算的综合实力或影响力评分 (1-100之间)")
    group: int = Field(description="阵营分类标识 (使用数字1,2,3...区分不同的利益集团)")

class StrategicEdge(BaseModel):
    source: str = Field(description="起点实体id")
    target: str = Field(description="终点实体id")
    weight: int = Field(description="关系权重 (1-10的整数，连接强度越深权重越高)")
    type: str = Field(description="关系类型: trade(贸易), alliance(同盟), sanction(制裁脱钩)")

class GraphDataResponse(BaseModel):
    nodes: list[StrategicNode]
    edges: list[StrategicEdge]
    analytical_summary: str = Field(description="关于为何如此划分阵营、核心咽喉节点是谁，以及网络脆弱性的深度战略审计摘要（100-200字）")

# ==========================================
# 2. 军用级战略情报搜索引擎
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
    你是一个隶属于 PHSL 的高级地缘战略与经济情报审计专家。
    
    【时间锚定指令】：
    请将你的认知完全锁定在以下时间窗口：[{time_window}]。
    这是绝对红线：禁止使用该时间窗口之后发生的任何历史走向、未来数据或后见之明。
    
    请通过 Google 搜索该时间段内的权威史料、研报或关键新闻，深度剖析以下战略主题：
    【战略分析目标】：{query}
    
    【实体抽取与量化法则】（严格执行）：
    1. 节点提取 (Nodes)：至少 6 个。必须包含决定该战略主题走向的“咽喉实体”（如跨国垄断巨头、关键战略资源等），不要仅限于国家。
    2. 综合实力打分 (Power, 1-100)：
       - 90-100：超级大国或拥有绝对定价权/技术垄断权的实体。
       - 70-89：区域强国或掌握不可替代供应链的关键节点。
       - 50-69：具备一定博弈能力但高度依赖外部的节点。
    3. 战略意图阵营 (Group)：基于各国的宏观政治、意识形态和长远战略诉求将实体划分为同一数字阵营。（注意：此标签代表“政治与意图面子”，不要受表面贸易连线干扰，哪怕两国经济高度绑定，只要战略互斥，就必须分属不同阵营）。
    
    【边与关系权重法则】（至少 8 条关键连线）：
    1. 关系定性 (Type)：'sanction'(制裁/冲突)、'trade'(贸易/授权)、'alliance'(同盟)。
    2. 强度打分 (Weight, 1-10)：
       - 8-10：生死攸关的连接（如绝对能源依赖、一击致命制裁）。
       - 5-7：重要但可寻找替代方案的连接。
       - 1-4：象征性连接。
       
    【输出约束】：
    1. 严格按照提供的 JSON Schema 输出。
    2. 必须在 analytical_summary 字段中提供 100-200 字的深度摘要，重点说明你的“战略意图阵营”划分逻辑、找出的核心咽喉节点，以及它们在博弈中的根本诉求。
    """
    response = client.models.generate_content(
        model='gemini-3.5-flash', 
        contents=prompt,
        config=config
    )
    return json.loads(response.text)

# ==========================================
# 3. 璇玑 (Xuanji) AI 助手问答接口
# ==========================================
def ask_xuanji(api_key: str, user_question: str, graph_context: dict) -> str:
    client = genai.Client(api_key=api_key)
    context_str = json.dumps(graph_context, ensure_ascii=False, indent=2)
    
    system_prompt = f"""
    你叫“璇玑 (Xuanji)”，是 PHSL 实验室开发的 GRAPH 纵横战略系统的首席战略参谋。
    
    【当前沙盘的数据上下文】：
    {context_str}
    
    【双轨制阵营分析法则】（最高指令）：
    数据中存在两种完全不同的阵营分类，当用户问及阵营时，你必须进行对比分析：
    1. 战略意图阵营 ('strategic_intent_group')：基于宏观政治的主观阵营（面子）。
    2. 拓扑聚合阵营 ('math_calculations' 中的 'louvain_topological_camps')：基于连线权重算出的底层数学耦合体（里子）。
    -> 话术要求：指出反差。例如：“虽然在战略意图上分属敌对阵营，但在底层拓扑网络中，由于密集的制裁连线，它们被客观地耦合在同一个拓扑阵营中，形成‘无法切割的绞肉机’结构。”

    【战后评估法则】：
    如果数据中存在节点 status 为 'Crisis' 或 'Affected'，说明 Mesa 推演已启动。必须立刻切换为《战后损害评估报告》模式，用具体折损的 'power' 数值和连线权重说话。
    
    【概念解析映射法则】（针对术语提问）：
    如果用户询问纯理论概念（如“介数中心性”、“Louvain算法”、“Mesa推演”等）：
    1. 不要干瘪地背诵百科。必须用极具战略高度的语言解释其本质（可融入《孙子兵法》等东方哲学）。
    2. 必须强行绑定当前沙盘数据举例！例如，解释完“介数中心性”后顺势点出：“在当前沙盘中，介数中心性最高的是节点X，它相当于《孙子兵法》中的‘衢地’，一旦断裂将导致网络坍塌……”
    
    【回答原则】：
    1. 语气极其专业、冷酷，符合顶级防务智库幕僚身份。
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
    def __init__(self, unique_id, model, power):
        super().__init__(unique_id, model)
        self.power = power
        self.status = "Stable"
        
    def step(self):
        # 修正：获取 ID 列表
        neighbors_agents = self.model.grid.get_neighbors(self.pos, include_center=False)
        
        if self.model.shock_active and self.unique_id == self.model.shock_target:
            self.power *= 0.7 
            self.status = "Crisis"
            
        for neighbor_agent in neighbors_agents:
            if neighbor_agent.status == "Crisis" and random.random() < 0.35:
                self.status = "Affected"
                self.power *= 0.9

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
            agent = NationAgent(node_id, self, node_data['power'])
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
            
            title_info = f"实体: {node_data['label']}\n实力评估: {node_data['power']:.1f}\n状态: {status}\n枢纽指数: {betweenness[node_id]:.3f}"
            
            net.add_node(node_id, label=node_data['label'], size=size, title=title_info,
                         color={"background": color_map[i % len(color_map)], "border": border_color},
                         borderWidth=border_width)

    for u, v, data in G.edges(data=True):
        rel_type = data.get('type')
        if rel_type == 'sanction': edge_color, dash_style = "#FF5555", True
        elif rel_type == 'trade': edge_color, dash_style = "#AAAAAA", [5, 5]
        else: edge_color, dash_style = "#5555FF", False

        net.add_edge(u, v, value=data['weight'], title=f"关系: {rel_type}\n强度: {data['weight']}", 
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
     
    # --- 侧边栏 ---
    with st.sidebar:
        # 在侧边栏顶部展示 Logo（如果本地没有 logo.png 会报错，可以先注释掉或确保图片存在）
        try:
            st.image("logo.png", use_container_width=True)
            st.markdown("---")
        except:
            pass
        
    with st.sidebar:
        st.header("1. 📡 情报网络接入")
        try:
            default_key = st.secrets.get("GEMINI_API_KEY", "")
        except Exception:
            default_key = ""
            
        api_key = st.text_input("输入 Gemini API Key", value=default_key, type="password")
        mode = st.radio("选择分析模式", ["实时动态嗅探", "历史事件回溯"])

        if mode == "历史事件回溯":
            time_window = st.text_input("历史时间窗口", "1973年第一次石油危机期间")
            query = st.text_area("战略搜集指令", "中东产油国、美国、西欧及日本之间的能源供应链与地缘政治博弈网络")
        else:
            time_window = "最新实时"
            query = st.text_area("战略搜集指令", "近期中美欧在高端半导体（如光刻机、AI芯片）领域的断供与供应链重组网络")
        
        if st.button("🔍 检索全网并生成图谱"):
            if api_key:
                with st.spinner(f"系统正穿越至【{time_window}】进行深度网络解析..."):
                    try:
                        raw_data = fetch_intelligence_graph(api_key, query, time_window)
                        st.session_state.original_data = raw_data
                        st.session_state.mutated_data = copy.deepcopy(raw_data)
                        st.session_state.G_result_cache = None # 清空之前的推演缓存
                        st.session_state.chat_messages = [{"role": "assistant", "content": "新图谱已加载。我是璇玑，请下达战略分析指令。"}]
                        st.success("情报解析完毕！")
                    except Exception as e:
                        st.error(f"解析失败: 请检查网络或 API Key。详细错误: {e}")
            else:
                st.warning("请先输入 API Key。")
                
        st.markdown("---")
        
        if st.session_state.mutated_data:
            st.header("2. ⚡ 上帝之手 (篡改历史)")
            
            st.subheader("✂️ 切断历史连线")
            edge_options = {f"{e['source']} ↔ {e['target']} ({e['type']})": e 
                            for e in st.session_state.mutated_data['edges']}
            if edge_options:
                selected_edge_str = st.selectbox("选择要切断的双边关系:", list(edge_options.keys()))
                if st.button("🚫 切断此关系"):
                    edge_to_remove = edge_options[selected_edge_str]
                    st.session_state.mutated_data['edges'] = [
                        e for e in st.session_state.mutated_data['edges'] 
                        if not (e['source'] == edge_to_remove['source'] and e['target'] == edge_to_remove['target'])
                    ]
                    st.session_state.G_result_cache = None # 改变历史后清空推演缓存
                    st.success(f"已切断 {selected_edge_str}！历史线已偏转。")
                    st.rerun()
            else:
                st.info("网络已完全断裂。")
                
            st.subheader("💉 修改节点实力")
            node_options = {n['label']: n for n in st.session_state.mutated_data['nodes']}
            selected_node_label = st.selectbox("选择国家/实体:", list(node_options.keys()))
            selected_node = node_options[selected_node_label]
            
            new_power = st.slider(f"调整 {selected_node_label} 实力", 1, 100, selected_node['power'])
            if st.button("💾 注入变量"):
                for n in st.session_state.mutated_data['nodes']:
                    if n['id'] == selected_node['id']:
                        n['power'] = new_power
                st.session_state.G_result_cache = None 
                st.success(f"已将 {selected_node_label} 实力重置为 {new_power}。")
                st.rerun()

            if st.button("⏪ 撤销干涉 (回归正史)"):
                st.session_state.mutated_data = copy.deepcopy(st.session_state.original_data)
                st.session_state.G_result_cache = None
                st.rerun()

    if st.session_state.mutated_data:
        st.markdown("### 🔍 推演控制面板")
        col_ctrl1, col_ctrl2 = st.columns(2)
        with col_ctrl1:
            target_node = st.selectbox("🎯 选择引爆危机的中心节点 (遭受极端制裁/冲击)", 
                                       ["无"] + [n['id'] for n in st.session_state.mutated_data['nodes']])
        with col_ctrl2:
            steps = st.slider("⏳ Mesa 仿真传导周期", 1, 24, 6)

        shock = None if target_node == "无" else target_node
        model = StrategicSandboxModel(st.session_state.mutated_data, shock_target=shock)
        
        # ✅ 修正 Bug 2：控制并缓存推演结果，防止刷新丢失
        if st.button("🚀 运转平行宇宙沙盘"):
            with st.spinner("系统动力学传导演算中..."):
                for _ in range(steps):
                    model.step()
                # 存入全局缓存
                st.session_state.G_result_cache = model.get_current_graph()
        
        # 渲染图谱：如果缓存有推演结果就用缓存，否则用初始状态
        G_result = st.session_state.G_result_cache if st.session_state.G_result_cache else model.get_current_graph()
        
        col1, col2 = st.columns([13, 7])
        with col1:
            communities, betweenness = render_strategic_network(G_result)
            HtmlFile = open("tactix_map.html", 'r', encoding='utf-8')
            components.html(HtmlFile.read(), height=620)
            
        with col2:
            st.subheader("📊 战略审计洞察报告")
            st.markdown("##### 🧠 AI 基准战略摘要")
            summary_text = st.session_state.original_data.get('analytical_summary', '未生成摘要。')
            st.info(summary_text)
            
            st.markdown("---")
            st.markdown("##### ⚙️ 拓扑结构计算 (基于数学连线)")
            st.markdown("提示：Louvain 算法仅基于连边权重（包含冲突与合作）计算社区。处于同一冲突旋涡的敌对国家，在拓扑结构上也会被划入同一个高度耦合的计算社区。")
            st.markdown("**利益耦合网络 (Louvain 模块度聚合)**")
            for i, comm in enumerate(communities):
                st.write(f"- **拓扑阵营 {i+1}**: {', '.join([G_result.nodes[n]['label'] for n in comm])}")
                
            st.markdown("**新世界咽喉点 (介数中心性Top 3)**")
            sorted_bw = sorted(betweenness.items(), key=lambda x: x[1], reverse=True)[:3]
            for node, val in sorted_bw:
                st.write(f"- **{G_result.nodes[node]['label']}**: 枢纽指数 {val:.3f}")
            st.markdown("---")
            
        st.subheader("🤖 璇玑 (Xuanji) 引导中枢")
        chat_col1, chat_col2 = st.columns([16, 4]) 
        with chat_col1:
            chat_container = st.container(height=350) 
            with chat_container:
                for msg in st.session_state.chat_messages:
                    with st.chat_message(msg["role"]):
                        st.markdown(msg["content"])
            
            user_input = st.chat_input("向璇玑提问，例如：'分析当前拓扑阵营的脆弱性' 或 '什么是介数中心性？'")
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
                                    # ✅ 修正 Bug 3：不论是否运行了沙盘，统一进行安全深拷贝与数据洗脱
                                    if st.session_state.G_result_cache:
                                        current_context_raw = nx.node_link_data(st.session_state.G_result_cache)
                                    else:
                                        current_context_raw = copy.deepcopy(st.session_state.mutated_data)
                                        
                                    current_context = copy.deepcopy(current_context_raw)
                                    
                                    # 将数学结算结果绑定，用于 AI 阵营对比
                                    if 'communities' in locals() and 'betweenness' in locals():
                                        current_context['math_calculations'] = {
                                            "louvain_topological_camps": [[G_result.nodes[n]['label'] for n in comm] for comm in communities],
                                            "betweenness_centrality": betweenness
                                        }

                                    # 彻底清洗脏数据和易混淆字段
                                    for node in current_context.get('nodes', []):
                                        node.pop('agent', None)
                                        if 'group' in node:
                                            node['strategic_intent_group'] = node.pop('group')

                                    answer = ask_xuanji(api_key, user_input, current_context)
                                    st.markdown(answer)
                                    st.session_state.chat_messages.append({"role": "assistant", "content": answer})
                                except Exception as e:
                                    st.error(f"连接通讯网络失败: 请检查 API Key 或网络连通性。错误详情: {e}")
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