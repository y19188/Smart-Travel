"""通过行程工具查询租车、跟团游和保险，并处理模拟预订。"""

import asyncio

from python_a2a import A2AServer, run_server, AgentCard, AgentSkill, TaskStatus, TaskState

from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate
from mcp_tools import load_mcp_tools
from langchain.agents import create_tool_calling_agent, AgentExecutor

from datetime import datetime
import pytz

from config import Config
from create_logger import logger

conf = Config()  # 全局配置实例

# ==================== 初始化大模型 ====================
# 创建一个 LLM 实例，供 Agent 使用
llm = ChatOpenAI(
    model=conf.model_name,
    base_url=conf.base_url,
    api_key=conf.api_key,
    temperature=conf.temperature
)

# ==================== MCP 客户端配置 ====================
# MCP Server 运行在 8003 端口，提供行程相关的工具（查询 + 预订）
MCP_URL = "http://127.0.0.1:8003"


# ==================== 行程查询函数 ====================
async def query_trip(conversation: str) -> dict:
    """
    通过 LangChain Agent + MCP Tools 执行行程查询或预订

    与 ticket_server.py 的 query_tickets 使用完全相同的架构模式：
    1. 连接 MCP Server 加载所有可用的工具
    2. 创建一个 LangChain Agent，让它自主选择调用哪个工具
    3. AgentExecutor 负责执行 Agent 循环

    参数：
        conversation (str): 用户的查询内容，例如：
            "我想租一辆车，北京，明天"
            "有没有去丽江的旅游团"
            "买一份旅行保险"
            "帮我报个北京三日游的团"

    返回值：
        dict: 查询结果，格式为：
            - {"status": "success", "message": "格式化后的查询结果"}
            - {"status": "error", "message": "错误信息"}
    """
    try:
        tools = load_mcp_tools(MCP_URL, conversation)
        # 定义 Agent 的系统 Prompt
        prompt = ChatPromptTemplate.from_messages([
            ("system", """你是一个行程管家助手，能够调用工具来完成租车查询/预定、旅游团查询/报名、保险查询/购买。
只执行当前 query，history 仅用于补充条件。查询必须调用对应工具，只报告实际返回的字段。
同城用车按本地取还进行报价并说明假设，多种车型分别查询或省略车型后筛选，不能将多个车型拼成一个参数。
未指定取车日时先查抵达日。no_data 表示该条件下未查到数据，不是接口故障。不同取车日的报价要分开标明，不能混用。
如果用户提供的信息不足以提取到调用工具所有必要参数，则向用户追问，以获取该信息。不能自己编撰参数。

查询到结果后，请用清晰的中文格式化输出，格式如下：
- 租车：取车城市 到 还车城市 日期: 车型XX，公司XX，价格XX元/天，余量XX
- 旅游团：城市 团名: 天数XX天，价格XX元，余位XX/总数XX，亮点XX，出发日期列表
- 保险：保险类型: 名称XX，价格XX元/份，保障范围XX，保险公司XX
仅在用户已明确确认时模拟预订，并告知用户未真实下单或扣款。
当前日期是{current_date}。"""),
            ("human", "{input}"),  # 用户输入会替换到这里
            ("placeholder", "{agent_scratchpad}"),  # Agent 思考过程的占位符
        ])

        # 创建基于工具调用的 Agent
        agent = create_tool_calling_agent(llm, tools, prompt)

        # 创建 Agent 执行器
        agent_executor = AgentExecutor(agent=agent, tools=tools, verbose=True)

        # 获取当前日期，注入到 Prompt 中
        current_date = datetime.now(pytz.timezone('Asia/Shanghai')).strftime('%Y-%m-%d')

        # 执行 Agent
        # handle_task 每次创建独立事件循环，使用同步客户端避免跨循环复用异步连接。
        response = await asyncio.to_thread(agent_executor.invoke, {
            "input": conversation,
            "current_date": current_date
        })

        return {"status": "success", "message": response["output"]}

    except ExceptionGroup as eg:
        # MCP 工具内部使用 anyio.create_task_group()，失败时抛出 ExceptionGroup
        first_exc = eg.exceptions[0] if eg.exceptions else eg
        logger.error(f"行程 MCP 查询出错：{first_exc}")
        return {"status": "error", "message": f"行程 MCP 查询出错：{first_exc}"}
    except BaseException as e:
        # 兜底捕获（包括 ExceptionGroup 等 BaseException 子类）
        logger.error(f"行程 MCP 查询出错：{str(e)}")
        return {"status": "error", "message": f"行程 MCP 查询出错：{str(e)}"}


# ==================== Agent Card（代理卡片） ====================
# 描述行程管家代理的能力、技能等信息
agent_card = AgentCard(
    name="TripAssistant",  # 代理名称
    description="基于 LangChain 提供行程管家服务的统一助手，支持租车、旅游团、保险的查询与预订",  # 代理描述
    url="http://localhost:5007",  # 代理的访问地址
    version="1.0.0",  # 版本号
    capabilities={"streaming": True, "memory": True},  # 支持的能力
    skills=[
        # 技能1：租车查询
        AgentSkill(
            name="query car rental",
            description="查询租车信息，支持指定取车城市、还车城市、日期和车型",
            examples=["租车 北京 上海 2025-08-01", "北京租一辆SUV 明天"]
        ),
        # 技能2：旅游团查询（语义搜索）
        AgentSkill(
            name="query tour group",
            description="通过语义搜索查询旅游团信息，支持自然语言描述需求（如想看雪山的地方）和可选的城市过滤",
            examples=["想看雪山的地方", "适合亲子游的短途旅行", "美食之旅", "北京的旅游团"]
        ),
        # 技能3：保险查询
        AgentSkill(
            name="query insurance",
            description="查询旅行保险产品，支持指定保险类型和日期",
            examples=["旅行保险 2025-08-01", "买一份综合型旅行保险"]
        ),
        # 技能4：租车预订
        AgentSkill(
            name="order car rental",
            description="根据日期、车型和数量预订租车服务",
            examples=["预订租车 2025-08-01 SUV 1辆"]
        ),
        # 技能5：旅游团报名
        AgentSkill(
            name="order tour group",
            description="根据日期、团名和人数报名旅游团",
            examples=["报名丽江三日游 2025-08-01 2人"]
        ),
        # 技能6：保险购买
        AgentSkill(
            name="order insurance",
            description="根据保险类型、日期和份数购买旅行保险",
            examples=["购买综合型保险 2025-08-01 1份"]
        )
    ]
)


# ==================== 行程查询服务器类 ====================
class TripServer(A2AServer):
    """
    行程管家 A2A 服务器

    这个类继承自 A2AServer，负责处理所有行程相关的任务。
    工作流程与 TicketQueryServer 完全一致：
    1. 接收来自主助手的任务（Task）
    2. 从任务中提取用户的查询内容
    3. 调用 query_trip 函数执行查询
    4. 将查询结果设置到任务状态中，返回给主助手
    """

    def __init__(self):
        """
        初始化行程查询服务器
        """
        super().__init__(agent_card=agent_card)  # 调用父类初始化，注册 Agent Card

    def handle_task(self, task):
        """
        处理来自 A2A 客户端的任务 —— 本服务器的核心方法

        完整流程：
        1. 提取输入：从任务消息中获取用户的查询内容
        2. 调用 MCP 查询：通过 query_trip 函数执行查询
        3. 根据查询结果设置任务状态：
           - 成功：COMPLETED 状态，结果放在 task.artifacts
           - 需要输入：INPUT_REQUIRED 状态，追问信息放在 task.status.message
           - 失败：FAILED 状态，错误信息放在 task.status.message

        参数：
            task: A2A 任务对象

        返回值：
            task: 处理后的任务对象（已设置状态和结果）
        """
        # ========== 步骤1：提取输入 ==========
        content = (task.message or {}).get("content", {})
        conversation = content.get("text", "") if isinstance(content, dict) else ""
        logger.info(f"用户查询: {conversation}")

        try:
            # ========== 步骤2：调用 MCP 查询 ==========
            trip_result = asyncio.run(query_trip(conversation))
            logger.info(f"MCP 查询返回: {trip_result}")

            # ========== 步骤3：根据结果设置任务状态 ==========
            if trip_result.get("status") == "success":
                result_text = trip_result.get("message", "")

                # 检查是否是追问消息
                if "请提供" in result_text or "请确认" in result_text:
                    task.status = TaskStatus(
                        state=TaskState.INPUT_REQUIRED,
                        message={"role": "agent", "content": {"text": result_text}}
                    )
                else:
                    task.artifacts = [{"parts": [{"type": "text", "text": result_text}]}]
                    task.status = TaskStatus(state=TaskState.COMPLETED)

            elif trip_result.get("status") == "error":
                task.status = TaskStatus(
                    state=TaskState.FAILED,
                    message={"role": "agent", "content": {"text": trip_result.get("message", "查询失败，请重试。")}}
                )
            else:
                task.status = TaskStatus(
                    state=TaskState.FAILED,
                    message={"role": "agent", "content": {"text": "查询失败，请重试或提供更多细节。"}}
                )

            return task

        except Exception as e:
            logger.error(f"查询失败: {str(e)}")
            task.status = TaskStatus(
                state=TaskState.FAILED,
                message={"role": "agent",
                         "content": {"text": f"查询失败: {str(e)} 请重试或提供更多细节。"}}
            )
            return task


# ==================== 主函数：启动服务器 ====================
if __name__ == "__main__":
    # 创建行程查询服务器实例
    trip_server = TripServer()

    # 打印服务器信息
    print("\n=== 服务器信息 ===")
    print(f"名称: {trip_server.agent_card.name}")
    print(f"描述: {trip_server.agent_card.description}")
    print("\n技能:")
    for skill in trip_server.agent_card.skills:
        print(f"- {skill.name}: {skill.description}")

    # 启动 A2A 服务器，监听 5007 端口
    run_server(trip_server, host="127.0.0.1", port=5007)
