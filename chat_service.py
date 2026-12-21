"""处理多轮对话，按依赖关系调度票务、天气与行程助手，支持普通和流式回复。"""

from graphlib import CycleError, TopologicalSorter
import asyncio
import json
import uuid
from datetime import datetime
import pytz
import re
import mysql.connector

# python_a2a 是 A2A 协议的 Python 客户端库
from python_a2a import AgentNetwork, TextContent, Message, MessageRole, Task
from python_a2a.client import A2AClient

from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate

# 导入项目内部模块
from config import APP_NAME, Config
from create_logger import logger
from main_prompts import TravelPrompts
from memory import ConversationMemory

conf = Config()  # 全局配置实例，包含模型参数、意图映射等

CAPABILITIES = (
    f"我是 {APP_NAME} 旅行助手，可以帮你做这些事：\n\n"
    "- **查交通和演出**：查高铁、机票和演唱会门票，比较价格和时间。\n"
    "- **规划行程**：查天气、推荐景点，把交通和游玩安排到每天。\n"
    "- **比较出行方案**：查租车、跟团游和旅行保险，按预算挑选。\n\n"
    "你可以直接问我：“成都玩三天，租车和跟团哪个更划算？”\n\n"
    "预订仅供模拟，不能实际出票、扣款或占位。"
)


class AgentTaskIncomplete(Exception):
    """代理失败或需要用户补充信息，不能把提示文本当作前置查询结果。"""


def _agent_result(response: Task) -> str:
    if response.status.state == "completed" and response.artifacts:
        return response.artifacts[0]["parts"][0]["text"]
    message = response.status.message or {}
    raise AgentTaskIncomplete(message.get("content", {}).get("text") or "代理未返回有效结果。")


class ChatService:
    """共享对话上下文，统一处理直接回复、单项查询和多步骤行程。"""

    def __init__(self):
        """
        初始化 ChatService 实例

        完成以下初始化工作：
        1. 配置子代理网络（注册天气代理和票务代理）
        2. 初始化大模型连接
        3. 初始化记忆管理器
        4. 初始化对话历史和工具列表缓存
        """
        # ========== 1. 配置 A2A 代理网络 ==========
        # 记录每个子代理的访问地址
        self.agent_urls = {
            "WeatherQueryAssistant": "http://localhost:5005",  # 天气查询代理的地址
            "TicketAssistant": "http://localhost:5006",        # 票务代理的地址
            "TripAssistant": "http://localhost:5007"           # 行程管家代理的地址
        }
        # 创建代理网络实例，给它起个名字
        self.agent_network = AgentNetwork(name="旅行助手网络")
        # 向网络中注册子代理，使用自定义超时（120秒），避免子代理 LLM+MCP 调用链超时
        self.agent_network.add("WeatherQueryAssistant", A2AClient("http://localhost:5005", timeout=120))
        self.agent_network.add("TicketAssistant", A2AClient("http://localhost:5006", timeout=120))
        self.agent_network.add("TripAssistant", A2AClient("http://localhost:5007", timeout=120))

        # ========== 2. 初始化大模型连接 ==========
        # 使用 LangChain 的 ChatOpenAI 接口连接大模型
        # SiliconFlow 兼容 OpenAI API 格式，所以可以用 ChatOpenAI
        self.llm = ChatOpenAI(
            model=conf.model_name,     # 模型名称，如 "Qwen/Qwen2.5-72B-Instruct"
            api_key=conf.api_key,      # API 密钥
            base_url=conf.base_url,    # API 基础地址
            temperature=0.1            # 温度参数：越小输出越确定、越稳定（0.1表示比较严谨）
        )

        # ========== 3. 初始化记忆和对话状态 ==========
        self.memory = ConversationMemory(short_term_limit=10)  # 短期记忆最多保留10条对话
        self.messages = []           # 对话消息列表，格式：[{"role": "user/assistant", "content": "..."}]
        self.conversation_history = ""  # 完整对话历史字符串，用于调试和展示
        self._available_tools_text = "" # 缓存的可用工具列表文本，避免重复查询

        # 城市提取 prompt，用于从景点推荐查询中提取目的地城市
        self._city_extract_prompt = ChatPromptTemplate.from_template(
"""从以下用户查询和对话历史中提取目的地城市（用于天气查询）。规则：
- 只输出城市名称，不要输出其他内容。
- 如果查询中没有明确城市，尝试从对话历史中推断。
- 如果无法确定城市，输出"未知"。

对话历史：{conversation_history}
用户查询：{query}
""")

        # ========== 4. 初始化数据库连接，加载持久化记忆 ==========
        self._init_db_and_load_memory()

    def get_available_tools(self) -> str:
        """
        从 A2A 代理网络中动态获取可用工具列表，格式化为文本

        这是 ReAct 架构的关键：告诉大模型当前有哪些工具/agent 可以调用，
        让大模型在推理时从这些工具中选择合适的。

        优势：当新增或删除 agent 时，无需修改 prompt 模板，系统自动感知变化。

        返回值：
            str: 格式化的工具列表文本，例如：
                - Agent: WeatherQueryAssistant, 查询天气信息
                  Skill: 天气查询: 根据城市查询天气
                - Agent: TicketQueryAssistant, 查询票务信息
                  Skill: 票务查询: 查询机票、火车票等
        """
        try:
            # 调用 get_agent_cards() 获取所有在线 agent 的卡片信息
            cards = self.get_agent_cards()
            lines = []
            for card in cards:
                # 每个 agent 一行，包含名称和描述
                lines.append(f"- Agent: {card['name']}, {card['description']}")
                # 每个 agent 的技能作为子项列出
                for skill in card['skills']:
                    lines.append(f"  Skill: {skill}")
            self._available_tools_text = "\n".join(lines)
        except Exception as e:
            # 如果 agent server 没有启动或网络不通，使用默认的工具列表作为降级方案
            logger.warning(f"获取可用工具列表失败: {e}")
            self._available_tools_text = (
                "- WeatherQueryAssistant: 查询天气信息\n"
                "- TicketQueryAssistant: 查询票务信息（机票/高铁票/演唱会票）\n"
                "- TicketAssistant: 预定票务\n"
                "- TripAssistant: 行程管家（租车/旅游团/保险的查询与预订）"
            )
        return self._available_tools_text

    def _init_db_and_load_memory(self):
        """
        初始化数据库连接，并从数据库加载持久化记忆

        启动流程：
        1. 创建 MySQL 连接，注入到 memory 实例
        2. 从数据库加载用户偏好、查询历史、短期对话
        """
        try:
            db_conn = mysql.connector.connect(
                host=conf.host,
                user=conf.user,
                password=conf.password,
                database=conf.database
            )
            self.memory.set_db_connection(db_conn)
            logger.info("数据库连接初始化成功")

            # 从数据库恢复记忆数据
            self.memory.load_profile_from_db()
            self.memory.load_entities_from_db()
            self.memory.load_messages_from_db()

            # 将加载的短期消息同步到 messages 列表
            for msg in self.memory.short_term_messages:
                self.messages.append({"role": msg["role"], "content": msg["content"]})

            logger.info(f"记忆加载完成: 偏好={len(self.memory.user_profile)}项, "
                        f"历史={len(self.memory.entity_history)}条, 对话={len(self.memory.short_term_messages)}条")
        except Exception as e:
            logger.warning(f"数据库连接初始化失败: {e}")
            self.memory.set_db_connection(None)

    async def _fetch_weather_for_attraction(self, query_str: str) -> str:
        """
        为景点推荐查询目的地天气，返回简要天气信息。
        如果无法确定目的地，返回空字符串。

        参数：
            query_str (str): 用户的景点查询内容

        返回值：
            str: 天气信息摘要，或空字符串
        """
        try:
            # 从查询中提取目的地城市
            chain = self._city_extract_prompt | self.llm
            city = chain.invoke({
                "conversation_history": self.memory.get_short_term_text(),
                "query": query_str
            }).content.strip()

            if city == "未知" or not city:
                logger.info(f"无法从查询中提取目的地城市: {query_str}")
                return ""

            logger.info(f"从景点查询中提取到城市: {city}")

            # 通过天气代理查询该城市天气
            agent = self.agent_network.get_agent("WeatherQueryAssistant")
            if agent is None:
                return ""

            weather_query = f"{city}明天天气"
            msg = Message(content=TextContent(text=weather_query), role=MessageRole.USER)
            task = Task(id="task-" + str(uuid.uuid4()), message=msg.to_dict())

            raw_response = await asyncio.get_event_loop().run_in_executor(
                None, lambda: asyncio.run(agent.send_task_async(task))
            )

            if raw_response.status.state == 'completed' and raw_response.artifacts:
                return raw_response.artifacts[0]['parts'][0]['text']
            return ""

        except Exception as e:
            logger.warning(f"查询景点天气失败: {e}")
            return ""

    def update_user_profile(self, profile: dict):
        """
        更新用户偏好设置，由前端 API 直接调用

        参数：
            profile (dict): 用户偏好键值对，如 {"seat_type": "二等座", "cabin_type": "经济舱"}
                           会合并到现有偏好中（新增/覆盖），不会删除已有项
        """
        self.memory.update_profile(profile)
        logger.info(f"更新用户偏好: {profile}")

    def intent_agent(self, user_input: str):
        """
        意图识别：分析用户输入，判断用户想做什么

        工作流程：
        1. 将用户输入 + 对话历史 + 装用户偏好等上下文组后发送给大模型
        2. 大模型返回 JSON，包含识别到的意图列表、改写后的查询、追问消息

        支持的意图类型：
            - weather: 天气查询
            - flight: 机票查询
            - train: 高铁/火车票查询
            - concert: 演唱会票查询
            - order: 票务预定
            - attraction: 景点推荐
            - capabilities: 介绍助手的功能
            - out_of_scope: 超出系统能力范围

        参数：
            user_input (str): 用户本次的输入内容

        返回值：
            tuple: (intents, user_queries, follow_up_message)
                - intents (list): 识别到的意图列表，如 ["weather", "flight"]
                - user_queries (dict): 改写后的查询，如 {"weather": "北京明天天气", "flight": "北京到上海机票"}
                - follow_up_message (str): 追问消息，当意图不明确时用于追问用户
        """
        # 只匹配整句，避免把“你能帮我查成都天气吗”这类业务请求截走。
        text = re.sub(r"\s+", "", user_input).strip("？?！!。.")
        if re.fullmatch(r"你好|您好|嗨|hi|hello", text, re.I):
            return ["greeting"], {}, ""
        if re.fullmatch(
            r"(?:你好[，,]?|请问[，,]?)?(?:你|您|你们)?(?:还|都|又)?"
            r"(?:(?:能|可以|会)(?:帮我|为我)?(?:做|干)(?:些|点)?什么|"
            r"(?:有|提供|支持)(?:哪些|什么)(?:功能|服务)|是谁)(?:呢|呀|啊)?",
            text,
        ):
            return ["capabilities"], {}, ""

        # 组装 Prompt 模板 + 大模型，形成完整的处理链
        chain = TravelPrompts.intent_prompt() | self.llm

        # 获取当前日期，注入到 prompt 中（用户可能说"明天"、"后天"等相对时间）
        current_date = datetime.now(pytz.timezone('Asia/Shanghai')).strftime('%Y-%m-%d')

        # 调用大模型，传入所有上下文信息
        intent_response = chain.invoke({
            "conversation_history": self.memory.get_short_term_text(),  # 短期对话历史
            "query": user_input,          # 用户本次输入
            "current_date": current_date, # 当前日期
            "user_profile": self.memory.get_profile_text(),  # 用户偏好（如"二等座"、"经济舱"）
            "task_context": json.dumps(self.memory.current_task, ensure_ascii=False)  # 当前任务上下文
        }).content.strip()  # .content 获取文本内容，.strip() 去掉首尾空白
        logger.info(f"意图识别原始响应: {intent_response}")

        # 大模型有时会返回 ```json ... ``` 格式的代码块，需要用正则去掉
        intent_response = re.sub(r'^```json\s*|\s*```$', '', intent_response).strip()
        logger.info(f"清理后响应: {intent_response}")

        # 将 JSON 字符串解析为 Python 字典
        intent_output = json.loads(intent_response)
        intents = intent_output.get("intents", [])  # 意图列表，如 ["weather", "flight"]
        user_queries = intent_output.get("user_queries", {})  # 改写后的查询字典
        follow_up_message = intent_output.get("follow_up_message", "")  # 追问消息
        logger.info(f"intents: {intents}||user_queries: {user_queries}||follow_up_message: {follow_up_message} ")

        return intents, user_queries, follow_up_message

    def _resolve_request(self, user_input: str):
        """普通和流式入口共享直接回复，避免把空追问写入对话记忆。"""
        intents, queries, follow_up = self.intent_agent(user_input)
        follow_up = (follow_up or "").strip()
        # 问候和具体查询同时出现时，优先处理具体查询。
        tasks = [i for i in intents if i not in {"greeting", "capabilities", "out_of_scope"}]
        if tasks:
            return tasks, queries, follow_up
        if "capabilities" in intents:
            return [], queries, CAPABILITIES
        if "greeting" in intents:
            return [], queries, f"你好！我是 {APP_NAME} 旅行助手。你想去哪儿，或者想先了解我能做什么？"
        return [], queries, follow_up or (
            "我主要帮你查询旅行信息、比较价格和规划行程。你可以告诉我目的地和出行时间，"
            "也可以问我“你能做什么？”"
        )

    def _should_skip_planning(self, intents: list) -> bool:
        """
        启发式判断：是否可以跳过 planning_agent，直接执行

        判断规则（满足任一即跳过）：
        1. 单意图：只有一个意图，无需拆解
        2. 多意图但全部为独立查询类意图（weather/flight/train/concert/attraction），
           彼此之间无依赖，可以直接并行或串行执行

        需要进入 planning 的情况：
        - 包含 order（预订）等需要分步决策的意图
        - 意图之间存在明显的先后依赖（如先查天气再决定是否租车）

        优化收益：省去 1 次 LLM 调用（planning_agent），大幅降低简单请求的响应时间

        参数：
            intents (list): 识别到的意图列表

        返回值：
            bool: True 表示跳过 planning_agent，False 表示需要调用 planning_agent
        """
        # complex 是规划标记，没有可直接调用的代理。
        if "complex" in intents:
            return False
        # 规则1：单意图直接跳过
        if len(intents) <= 1:
            return True

        # 规则2：多意图但全部为独立查询类，无需分步规划
        independent_intents = {"weather", "flight", "train", "concert", "attraction",
                               "car_rental", "tour_group", "insurance", "trip_order"}
        for intent in intents:
            if intent not in independent_intents:
                # 存在需要分步的意图（如 order），不跳过
                return False
        return True

    def planning_agent(self, intents: list, user_queries: dict) -> dict:
        """
        任务规划：直接进行任务的拆解

        注意：在调用此方法前会先通过 _should_skip_planning 做启发式判断，
        只有复杂任务才会进入此方法，省去不必要的 LLM 调用。

        参数：
            intents (list): 识别到的意图列表，如 ["weather", "flight", "attraction"]
            user_queries (dict): 改写后的查询字典，如 {"weather": "...", "flight": "..."}

        返回值：
            dict: 规划结果，格式为：
                - 简单任务：{"need_plan": false, "reason": "单意图，直接查询即可", "steps": []}
                - 复杂任务：{"need_plan": true, "reason": "多意图需要分步执行",
                            "steps": [{"step": 1, "action": "...", "intent": "weather", "depends_on": 0}, ...]}
        """
        chain = TravelPrompts.planning_prompt() | self.llm

        inputs = {
            "conversation_history": self.memory.get_short_term_text(),
            "query": self.messages[-1]["content"] if self.messages else "",
            "intents": json.dumps(intents, ensure_ascii=False),
            "user_queries": json.dumps(user_queries, ensure_ascii=False)
        }
        for _ in range(2):
            response = chain.invoke(inputs).content.strip()
            logger.info(f"规划响应: {response}")
            plan = json.loads(re.sub(r'^```json\s*|\s*```$', '', response).strip())
            if "complex" not in intents:
                return plan
            steps = plan.get("steps")
            if (plan.get("need_plan") and steps and
                    all(s.get("intent") in conf.intent or s.get("intent") == "attraction" for s in steps)):
                return plan
            # 规划标记不能直接分发，即使模型遗漏步骤也不把 complex 当成代理。
            inputs["query"] += "\n上次未给出可执行的计划。请重新拆成具体工具步骤，返回 need_plan=true。"
        raise ValueError("未能将行程拆分为可执行步骤")

    async def _call_agent_intent(self, intent: str, query_str: str) -> str:
        """
        统一调用 agent 的底层逻辑

        这是一个私有方法（以 _ 开头），不直接对外暴露，供以下两个场景复用：
        1. 简单任务直接执行时（chat 方法的 else 分支）
        2. ReAct 循环中的步骤执行时（execute_step 方法）

        这样做的好处：避免了代码重复，修改 agent 调用逻辑时只需改一处。

        处理逻辑说明：
        - 如果是景点推荐（attraction），直接让大模型生成，不需要调子代理
        - 如果是其他意图，通过 A2A 协议调用对应的子代理
        - 收到结果后，根据代理类型做适当的总结（天气/票务需要总结，其他直接返回）

        参数：
            intent (str): 意图类型，如 "weather"、"flight"、"attraction"
            query_str (str): 查询内容，如 "北京明天天气"

        返回值：
            str: agent 返回的结果文本
        """
        # 根据意图类型，从配置中查找对应的 agent 名称
        agent_name = conf.intent.get(intent)

        # ========== 情况1：景点推荐 ===========
        # 景点推荐不需要调用子代理，直接让大模型生成推荐内容
        # 但会先查询目的地天气，确保推荐基于真实天气而非虚构
        if intent == "attraction":
            chain = TravelPrompts.attraction_prompt() | self.llm
            weather_info = await self._fetch_weather_for_attraction(query_str)
            return chain.invoke({"query": query_str, "weather_info": weather_info}).content.strip()

        # ========== 情况2：需要调用子代理 ===========
        elif agent_name:
            # 对于票务查询类意图，提取关键实体（城市、日期等）保存到记忆中
            # 这样后续对话可以引用这些实体（多轮对话场景）
            # extract_entities 内部已自动持久化到数据库
            if intent in ["flight", "train", "concert", "car_rental", "tour_group", "insurance"]:
                self.memory.extract_entities(intent, query_str)
                self.memory.update_task_context({"type": intent, "query": query_str})

            # 从代理网络中获取对应的 agent 实例
            agent = self.agent_network.get_agent(agent_name)
            if agent is None:
                # agent 未注册或不可用时，返回友好提示
                logger.warning(f"未找到代理：{agent_name}")
                raise AgentTaskIncomplete(f"抱歉，{agent_name} 暂时不可用，请稍后重试。")

            # 构建发送给 agent 的消息：结构化传递对话历史和当前查询
            agent_input = json.dumps({
                "intent": intent,
                "history": self.memory.get_short_term_text(),
                "query": query_str
            }, ensure_ascii=False)
            msg = Message(content=TextContent(text=agent_input), role=MessageRole.USER)
            task = Task(id="task-" + str(uuid.uuid4()), message=msg.to_dict())

            # 通过 A2A 协议异步发送任务给子代理
            # run_in_executor 将异步操作放到线程池中执行（避免阻塞事件循环）
            try:
                raw_response = await asyncio.get_event_loop().run_in_executor(
                    None, lambda: asyncio.run(agent.send_task_async(task))
                )
                logger.info(f"{agent_name} 原始响应: {raw_response}")
            except Exception as e:
                # agent 服务不可用（如网络不通、服务崩溃），返回友好错误提示
                logger.error(f"{agent_name} 调用异常: {str(e)}")
                raise AgentTaskIncomplete(f"{agent_name} 服务暂时不可用：{e}") from e

            agent_result = _agent_result(raw_response)
            # 根据代理类型，使用对应的总结 prompt 处理结果
            # 天气和行程助手已按天、按产品整理过结果，二次压缩会丢失日期或报价。
            if agent_name == "TicketQueryAssistant":
                chain = TravelPrompts.summarize_ticket_prompt() | self.llm
                return chain.invoke({"query": query_str, "raw_response": agent_result}).content.strip()
            else:
                # 其他代理直接返回原始结果
                return agent_result

        # ========== 情况3：未识别的意图 ===========
        else:
            raise AgentTaskIncomplete("暂不支持此意图。")

    async def execute_step(self, step: dict, user_queries: dict, context: str = "") -> str:
        """执行当前动作，避免同一意图的查询和下单复用相同指令。"""
        intent = step.get("intent", "")
        query = step.get("action") or user_queries.get(intent) or (
            self.messages[-1]["content"] if self.messages else ""
        )
        if context:
            query += f"\n前置步骤结果（仅作参考）：\n{context}"
        logger.info(f"执行步骤 {step['step']}：{step.get('action', '')}，意图：{intent}")
        return await self._call_agent_intent(intent, query)

    async def _execute_plan(self, steps: list, user_queries: dict) -> list:
        """先校验整份计划，再并行执行前置条件已满足的步骤。"""
        by_id = {}
        dependencies = {}
        for step in steps:
            number = step.get("step")
            if type(number) is not int or number <= 0 or number in by_id:
                raise ValueError("计划步骤编号必须是唯一的正整数")
            raw = step.get("depends_on", 0)
            deps = raw if isinstance(raw, list) else [raw]
            if any(type(dep) is not int or dep < 0 for dep in deps):
                raise ValueError(f"步骤 {number} 的依赖编号无效")
            by_id[number] = step
            dependencies[number] = tuple(dict.fromkeys(dep for dep in deps if dep))

        for number, deps in dependencies.items():
            if any(dep not in by_id for dep in deps):
                raise ValueError(f"步骤 {number} 引用了不存在的前置步骤")
        graph = TopologicalSorter(dependencies)
        try:
            graph.prepare()
        except CycleError as exc:
            raise ValueError("计划中存在循环依赖") from exc

        results = {}
        incomplete = set()

        async def run_step(number):
            deps = dependencies[number]
            blocked = [str(dep) for dep in deps if dep in incomplete]
            if blocked:
                incomplete.add(number)
                return f"前置步骤 {'、'.join(blocked)} 未完成，本步骤未执行。"
            context = "\n".join(f"步骤 {dep}：{results[dep]['result']}" for dep in deps)
            try:
                return await self.execute_step(by_id[number], user_queries, context)
            except AgentTaskIncomplete as exc:
                incomplete.add(number)
                return str(exc)

        while graph.is_active():
            ready = graph.get_ready()
            batch = await asyncio.gather(*(run_step(number) for number in ready))
            for number, result in zip(ready, batch):
                step = by_id[number]
                results[number] = {
                    "step": number,
                    "description": step.get("description", step.get("action", "")),
                    "result": result,
                }
                logger.info(f"ReAct 步骤 {number} 结果: {result[:100]}...")
            graph.done(*ready)
        return list(results.values())

    async def react_loop(self, steps: list, user_queries: dict) -> str:
        """
        ReAct 循环：按规划步骤逐步执行，直接行动（Action），跳过 Thought 推理

        执行流程：
        1. 按依赖关系分组步骤
        2. 无依赖的步骤并行执行
        3. 记录每步结果（Observation）
        4. 最终汇总生成连贯回复

        优化：省略 Thought LLM 调用（plan 已确定动作，Thought 无额外决策价值），
        省去每步 1 次 LLM 调用，多步骤场景下显著减少响应时间。

        参数：
            steps (list): 计划步骤列表，如：
                [{"step": 1, "action": "...", "intent": "flight", "depends_on": 0},
                 {"step": 2, "action": "...", "intent": "weather", "depends_on": 0}]
            user_queries (dict): 改写后的查询字典

        返回值：
            str: 综合所有步骤结果的最终回复
        """
        step_results = await self._execute_plan(steps, user_queries)

        if len(step_results) > 1:
            # 多个步骤：使用专门的汇总 prompt，将各步骤结果整合成一条连贯回复
            summary_chain = TravelPrompts.react_summary_prompt() | self.llm
            all_obs = "\n".join([f"步骤{s['step']} ({s['description']}): {s['result']}" for s in step_results])
            final_response = summary_chain.invoke({
                "query": self.messages[-1]["content"] if self.messages else "",
                "all_observations": all_obs
            }).content.strip()
        else:
            # 只有一个步骤：直接使用该步骤的结果
            final_response = step_results[0]["result"] if step_results else "暂无结果"

        return final_response

    async def chat(self, user_input: str) -> str:
        """
        处理用户输入的主方法 —— 整个对话流程的入口

        完整流程：
        1. 记录用户消息到记忆中
        2. 意图识别：判断用户想做什么
        3. 处理特殊情况（超出范围 / 需要追问）
        4. 任务规划：判断是简单任务还是复杂任务
        5. 执行：简单任务直接执行，复杂任务进入 ReAct 循环
        6. 记录回复到记忆中
        7. 返回最终回复

        参数：
            user_input (str): 用户的输入内容

        返回值：
            str: 助手的回复内容

        使用示例：
            service = ChatService()
            response = await service.chat("北京明天天气怎么样？")
        """
        # 将用户消息保存到记忆中（短期记忆、对话历史等）
        self.memory.add_message("user", user_input)
        self.messages.append({"role": "user", "content": user_input})
        self.conversation_history += f"\nUser: {user_input}"

        try:
            # ========== 步骤1：意图识别 ==========
            intents, user_queries, direct_reply = self._resolve_request(user_input)
            if direct_reply:
                response = direct_reply
            else:
                # ========== 步骤3：任务规划 ==========
                # 启发式判断：单意图或独立多意图跳过 planning_agent，省去1次LLM调用
                if self._should_skip_planning(intents):
                    plan = {"need_plan": False, "reason": "启发式判断：任务简单，可直接执行", "steps": []}
                    logger.info(f"跳过规划: {plan['reason']}")
                else:
                    plan = self.planning_agent(intents, user_queries)
                need_plan = plan.get("need_plan", False)
                logger.info(f"规划结果: need_plan={need_plan}, reason={plan.get('reason', '')}")

                if need_plan:
                    # ========== 复杂任务：进入 ReAct 循环 ==========
                    # 获取计划步骤，逐步执行
                    steps = plan.get("steps", [])
                    response = await self.react_loop(steps, user_queries)
                else:
                    # ========== 简单任务：直接执行 ==========
                    # 对每个识别到的意图，直接调用对应的处理逻辑
                    responses = []    # 收集每个意图的回复
                    routed_agents = []  # 记录路由到了哪些 agent

                    for intent in intents:
                        logger.info(f"处理意图：{intent}")
                        # 获取改写后的查询内容
                        query_str = user_queries.get(intent, {})
                        # 统一调用 agent 处理
                        try:
                            result = await self._call_agent_intent(intent, query_str)
                        except AgentTaskIncomplete as exc:
                            result = str(exc)
                        responses.append(result)
                        # 记录路由到的 agent（景点推荐不走 agent，不记录）
                        if intent != "attraction" and conf.intent.get(intent):
                            routed_agents.append(conf.intent[intent])

                    # 将多个意图的回复用空行拼接成最终回复
                    response = "\n\n".join(responses)
                    if routed_agents:
                        logger.info(f"路由到代理：{routed_agents}")

            # 将助手回复也保存到记忆中
            self.memory.add_message("assistant", response)
            self.conversation_history += f"\nAssistant: {response}"
            self.messages.append({"role": "assistant", "content": response})
            return response

        except json.JSONDecodeError as e:
            # 大模型返回的不是有效 JSON（虽然概率低，但偶尔会发生）
            logger.error(f"意图识别JSON解析失败")
            error_message = f"意图识别JSON解析失败：{str(e)}。请重试。"
            self.memory.add_message("assistant", error_message)
            self.messages.append({"role": "assistant", "content": error_message})
            return error_message
        except Exception as e:
            # 捕获其他所有异常（网络错误、服务不可用等）
            logger.error(f"处理异常: {str(e)}")
            error_message = f"处理失败：{str(e)}。请重试。"
            self.memory.add_message("assistant", error_message)
            self.messages.append({"role": "assistant", "content": error_message})
            return error_message

    def get_agent_cards(self) -> list:
        """
        获取所有代理的卡片信息

        Agent Card 是 A2A 协议中描述一个 agent 能力的方式，
        包含：名称、技能列表、描述、地址、状态等。

        返回值：
            list: 代理卡片列表，每个卡片格式为：
                {
                    "name": "WeatherQueryAssistant",
                    "skills": ["天气查询: 根据城市查询天气"],
                    "description": "天气查询助手",
                    "url": "http://localhost:5005",
                    "status": "在线"
                }
        """
        cards = []
        for agent_name in self.agent_network.agents.keys():
            agent_card = self.agent_network.get_agent_card(agent_name)
            agent_url = self.agent_urls.get(agent_name, "未知地址")
            cards.append({
                "name": agent_name,
                # 将每个技能对象格式化为 "技能名: 技能描述" 的字符串
                "skills": [s.name + ": " + s.description for s in agent_card.skills],
                "description": agent_card.description,
                "url": agent_url,
                "status": "在线"
            })
        return cards

    def get_memory_state(self) -> dict:
        """
        获取当前记忆状态的摘要信息（用于调试和展示）

        返回值：
            dict: 包含以下信息：
                - short_term_messages: 最近5条对话消息
                - user_profile: 用户偏好
                - current_task: 当前任务上下文
                - entity_history: 最近5条实体记录
        """
        return {
            "short_term_messages": [
                {"role": "用户" if m["role"] == "user" else "助手", "content": m["content"], "timestamp": m["timestamp"]}
                for m in self.memory.short_term_messages[-5:]
            ],
            "user_profile": self.memory.user_profile,
            "current_task": self.memory.current_task,
            "entity_history": self.memory.entity_history[-5:]
        }

    def clear_memory(self):
        """
        清空所有记忆（短期记忆、用户偏好、任务上下文等）

        用户输入 'clear' 命令时调用，用于重置对话状态。
        memory.clear() 内部会自动清理数据库中的持久化数据。
        """
        self.memory.clear()
        self.messages.clear()
        self.conversation_history = ""

    async def chat_stream(self, user_input: str):
        """
        流式处理用户输入的主方法 —— 与普通 chat 方法流程相同，但最终回复通过 yield 逐字返回

        完整流程：
        1. 记录用户消息到记忆中
        2. 意图识别：判断用户想做什么
        3. 处理特殊情况（超出范围 / 需要追问）
        4. 任务规划：判断是简单任务还是复杂任务
        5. 执行：简单任务直接执行，复杂任务进入 ReAct 循环
        6. 最终回复通过 yield 逐字返回

        参数：
            user_input (str): 用户的输入内容

        Yields：
            str: 助手回复的文本片段
        """
        self.memory.add_message("user", user_input)
        self.messages.append({"role": "user", "content": user_input})
        self.conversation_history += f"\nUser: {user_input}"

        try:
            intents, user_queries, direct_reply = self._resolve_request(user_input)
            if direct_reply:
                response = direct_reply
                yield response
            else:
                if self._should_skip_planning(intents):
                    plan = {"need_plan": False, "reason": "启发式判断：任务简单，可直接执行", "steps": []}
                    logger.info(f"跳过规划(stream): {plan['reason']}")
                else:
                    plan = self.planning_agent(intents, user_queries)
                need_plan = plan.get("need_plan", False)
                logger.info(f"规划结果: need_plan={need_plan}, reason={plan.get('reason', '')}")

                if need_plan:
                    steps = plan.get("steps", [])
                    parts = []
                    async for chunk in self._react_loop_stream(steps, user_queries):
                        parts.append(chunk)
                        yield chunk
                    response = "".join(parts)
                else:
                    responses = []
                    for intent in intents:
                        logger.info(f"处理意图：{intent}")
                        query_str = user_queries.get(intent, {})
                        parts = []
                        async for chunk in self._call_agent_intent_stream(intent, query_str):
                            parts.append(chunk)
                            yield chunk
                        responses.append("".join(parts))

                    response = "\n\n".join(responses)

            self.memory.add_message("assistant", response)
            self.conversation_history += f"\nAssistant: {response}"
            self.messages.append({"role": "assistant", "content": response})

        except json.JSONDecodeError as e:
            logger.error(f"意图识别JSON解析失败")
            error_message = f"意图识别JSON解析失败：{str(e)}。请重试。"
            self.memory.add_message("assistant", error_message)
            self.messages.append({"role": "assistant", "content": error_message})
            yield error_message
        except Exception as e:
            logger.error(f"处理异常: {str(e)}")
            error_message = f"处理失败：{str(e)}。请重试。"
            self.memory.add_message("assistant", error_message)
            self.messages.append({"role": "assistant", "content": error_message})
            yield error_message

    async def _call_agent_intent_stream(self, intent: str, query_str: str):
        """
        流式版本的 _call_agent_intent，仅在生成最终回复时使用流式输出
        调用方需要自行收集 yield 的片段拼接为完整回复
        """
        agent_name = conf.intent.get(intent)

        if intent == "attraction":
            chain = TravelPrompts.attraction_prompt() | self.llm
            async for chunk in chain.astream({"query": query_str}):
                yield chunk.content if hasattr(chunk, 'content') else str(chunk)

        elif agent_name:
            if intent in ["flight", "train", "concert", "car_rental", "tour_group", "insurance"]:
                self.memory.extract_entities(intent, query_str)
                self.memory.update_task_context({"type": intent, "query": query_str})

            agent = self.agent_network.get_agent(agent_name)
            if agent is None:
                logger.warning(f"未找到代理：{agent_name}")
                yield f"抱歉，{agent_name} 暂时不可用，请稍后重试。"
            else:
                chat_history = json.dumps({
                    "intent": intent,
                    "history": self.memory.get_short_term_text(),
                    "query": query_str,
                }, ensure_ascii=False)
                msg = Message(content=TextContent(text=chat_history), role=MessageRole.USER)
                task = Task(id="task-" + str(uuid.uuid4()), message=msg.to_dict())

                try:
                    raw_response = await asyncio.get_event_loop().run_in_executor(
                        None, lambda: asyncio.run(agent.send_task_async(task))
                    )
                    logger.info(f"{agent_name} 原始响应: {raw_response}")

                    agent_result = _agent_result(raw_response)
                except AgentTaskIncomplete as exc:
                    yield str(exc)
                    return
                except Exception as e:
                    logger.error(f"{agent_name} 调用异常: {str(e)}")
                    yield f"{agent_name} 服务暂时不可用：{e}"
                    return

                if agent_name == "WeatherQueryAssistant":
                    chain = TravelPrompts.summarize_weather_prompt() | self.llm
                elif agent_name in ("TicketQueryAssistant", "TicketAssistant"):
                    chain = TravelPrompts.summarize_ticket_prompt() | self.llm
                else:
                    yield agent_result
                    return

                async for chunk in chain.astream({"query": query_str, "raw_response": agent_result}):
                    yield chunk.content if hasattr(chunk, 'content') else str(chunk)

        else:
            yield "暂不支持此意图。"

    async def _react_loop_stream(self, steps: list, user_queries: dict):
        """
        流式版本的 ReAct 循环，直接行动（跳过 Thought 推理），最终汇总时流式输出

        优化：与 react_loop 一致，省略 Thought LLM 调用，减少每步 1 次 LLM 请求。
        调用方需要自行收集 yield 的片段拼接为完整回复。
        """
        step_results = await self._execute_plan(steps, user_queries)

        if len(step_results) > 1:
            summary_chain = TravelPrompts.react_summary_prompt() | self.llm
            all_obs = "\n".join([f"步骤{s['step']} ({s['description']}): {s['result']}" for s in step_results])
            async for chunk in summary_chain.astream({
                "query": self.messages[-1]["content"] if self.messages else "",
                "all_observations": all_obs
            }):
                yield chunk.content if hasattr(chunk, 'content') else str(chunk)
        else:
            yield step_results[0]["result"] if step_results else "暂无结果"
