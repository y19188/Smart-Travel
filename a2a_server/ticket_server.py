"""通过票务工具查询车次、航班和演唱会，并处理模拟预订。"""

from python_a2a import A2AServer, run_server, AgentCard, AgentSkill, TaskStatus, TaskState
from mcp_tools import load_mcp_tools

from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate
from langchain.agents import create_tool_calling_agent, AgentExecutor

from datetime import datetime
import pytz

from config import Config
from create_logger import logger

# 1. 初始化大模型

conf = Config()

# 初始化LLM
llm = ChatOpenAI(
    model=conf.model_name,
    base_url=conf.base_url,
    api_key=conf.api_key,
    temperature=conf.temperature
)
# 2. 定义AgentCard，6个skill

# ==================== Agent Card（代理卡片） ====================
# 描述票务代理的能力、技能等信息
# 主助手通过这个卡片决定是否将票务相关任务路由到这个代理

agent_card = AgentCard(
    name="TicketAssistant",  # 代理名称
    description="基于 LangChain 提供票务查询和预订服务的统一助手",  # 代理描述
    url="http://localhost:5006",  # 代理的访问地址
    version="2.0.0",  # 版本号
    capabilities={"streaming": True, "memory": True},  # 支持的能力
    skills=[
        # 技能1：火车票查询
        AgentSkill(
            name="query train tickets",
            description="查询火车票/火车票，支持指定出发城市、到达城市、日期和座位类型",
            examples=["火车票 北京 上海 2025-07-31", "北京到广州的高铁 明天 二等座"]
        ),
        # 技能2：机票查询
        AgentSkill(
            name="query flight tickets",
            description="查询机票/航班，支持指定出发城市、到达城市、日期和舱位类型",
            examples=["机票 北京 上海 2025-07-31", "北京到深圳的机票 后天 经济舱"]
        ),
        # 技能3：演唱会门票查询
        AgentSkill(
            name="query concert tickets",
            description="查询演唱会门票，支持指定城市、艺人、日期和票档类型",
            examples=["演唱会 北京 刀郎 2025-08-23", "周杰伦演唱会门票 上海"]
        ),
        # 技能4：火车票预定
        AgentSkill(
            name="order train tickets",
            description="根据车次、座位类型和数量预定火车票",
            examples=["预定G1次列车 2025-11-15 北京到上海 二等座 1张"]
        ),
        # 技能5：机票预定
        AgentSkill(
            name="order flight tickets",
            description="根据航班号、舱位类型和数量预定机票",
            examples=["预定MU5101 2025-12-11 上海到北京 公务舱 2张"]
        ),
        # 技能6：演唱会门票预定
        AgentSkill(
            name="order concert tickets",
            description="根据艺人、场地、日期、票档和数量预定演唱会门票",
            examples=["预定刀郎演唱会 2025-08-23 北京 看台票 2张"]
        )
    ]
)

MCP_URL = 'http://127.0.0.1:8001'


# 3. 定义类，继承A2AServer
class TicketServer(A2AServer):
    # 4. 实现初始化
    def __init__(self):
        super().__init__(agent_card=agent_card)

    # 5. 实现handle_task
    # 接收用户的请求，使用langchain-agent自动去调用对应的工具集
    def handle_task(self, task):
        # 5.1 从task里面获取message
        content = (task.message or {}).get("content", {})
        query = content.get("text", "") if isinstance(content, dict) else content
        # 5.3 构建提示词模板(prompt)
        prompt = ChatPromptTemplate.from_messages([
            ("system",
             "你是票务助手，只执行当前 query，history 仅用于补充条件。查询必须调用对应工具。"
             "票档预算仅用于演唱会，不影响高铁查询。金额不能当作 ticket_type。先查询全部票档，再按价格推荐，保留票档名称。"
             "用户只给出大致票价时只推荐票档并请用户确认，不能视作下单指令，也不要报告预订失败。"
             "只有用户明确确认具体选项、张数和预订意愿后才能模拟预订，缺少必需参数时追问，不能编造。"
             "模拟预订无需姓名、证件或支付信息，不要索取。预订结果须注明为模拟，未真实出票或扣款。当前日期{current_date}"),
            ("human", "{input}"),
            ("placeholder", "{agent_scratchpad}"),
        ])
        try:
            tools = load_mcp_tools(MCP_URL, query)
            agent = create_tool_calling_agent(llm, tools, prompt)
            agent_executor = AgentExecutor(agent=agent, tools=tools, verbose=True)
            result = agent_executor.invoke({'input': query,
                                            'current_date':datetime.strftime(datetime.now(), '%Y-%m-%d')
                                            })
            output = result['output']
            # 5.6 根据返回结果封装Task.Status和artifacts
            # ① 缺少参数
            if "缺少" in output:
                task.status = TaskStatus(
                    state=TaskState.INPUT_REQUIRED,
                    message={"role": "agent", "content": {"text": output}}
                )
            else:
                # ② 运行成功
                task.status = TaskStatus(
                    state=TaskState.COMPLETED,
                    message={"role": "agent", "content": {"text": "运行成功"}}
                )
                task.artifacts = [{"parts": [{"type": "text", "text": output}]}]
            return task
        except Exception as e:
            # ③ 运行失败
            task.status = TaskStatus(TaskState.FAILED,

                                     message={"role": "agent", "content": {"text": f"agent执行失败：{e}"}}
                                     )
            return task
if __name__ == "__main__":
    # 创建票务查询服务器实例
    ticket_server = TicketServer()

    # 打印服务器信息，方便确认启动状态
    print("\n=== 服务器信息 ===")
    print(f"名称: {ticket_server.agent_card.name}")
    print(f"描述: {ticket_server.agent_card.description}")
    print("\n技能:")
    for skill in ticket_server.agent_card.skills:
        print(f"- {skill.name}: {skill.description}")

    # 启动 A2A 服务器，监听 5006 端口
    # 主助手会通过 http://localhost:5006 连接本服务器
    run_server(ticket_server, host="127.0.0.1", port=5006)
