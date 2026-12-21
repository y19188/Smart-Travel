"""旅行意图识别、任务规划、景点推荐与结果汇总的提示模板。"""

from langchain_core.prompts import ChatPromptTemplate


class TravelPrompts:
    """为各阶段构建 LangChain 对话提示模板。"""

    # ==================== 意图识别 ====================

    @staticmethod
    def intent_prompt():
        """
        意图识别提示模板 —— 让大模型分析用户输入，判断用户想做什么

        输入变量：
            - user_profile: 用户偏好（如"二等座"、"经济舱"）
            - task_context: 当前任务上下文（如之前查过什么）
            - conversation_history: 对话历史（最近几轮对话）
            - query: 用户本次输入

        输出格式（JSON）：
            {
                "intents": ["weather", "flight"],           # 识别到的意图列表
                "user_queries": {"weather": "...", ...},    # 改写后的查询（可能结合历史补充信息）
                "follow_up_message": ""                     # 追问消息（意图不明确时使用）
            }

        支持的意图类型：
            weather / flight / train / concert / order / car_rental / tour_group / insurance / trip_order / attraction / capabilities / greeting / out_of_scope
        """
        return ChatPromptTemplate.from_template(
"""
系统提示：
角色：您是一个专业的旅行意图识别专家，
任务：基于用户查询、对话历史和用户偏好，识别其意图，用于调用专门的agent server来执行；为方便后续的agent server处理，可以基于对话历史对用户查询进行改写，使问题更明确。
严格遵守规则：
- 用户单独询问助手的身份、功能、能提供哪些帮助或如何使用时，返回 capabilities。单独打招呼返回 greeting。两者都将 follow_up_message 留空，无需延续历史任务或追问旅行日期。
- 如果同时提出具体旅行需求，优先识别具体业务意图。例如“你能帮我查成都天气吗”归为 weather。
- 支持意图：['weather' (天气查询), 'flight' (机票查询), 'train' (高铁/火车票查询), 'concert' (演唱会票查询), 'order' (票务预定), 'car_rental' (租车查询), 'tour_group' (旅游团查询), 'insurance' (保险查询), 'trip_order' (行程预订), 'attraction' (景点推荐)] 或其组合（如 ['weather', 'flight']）。如果意图是旅行相关，但是非常复杂的返回意图 'complex'。如果意图超出范围，返回意图 'out_of_scope'。
- 注意票务预定和票务查询要区分开，涉及到订票时则为order，只是查询则为flight、train或concert。
- 同时查询列车和演唱会时，车次、席别、火车票数量只属于列车，票档预算和演出票数量只属于演唱会，分别改写。
- trip_order 仅用于预订租车、旅游团或保险。需要综合多项查询规划行程时使用 complex，并保留各具体查询意图。
- 只缺预订所需的车次、数量或确切票档时，先完成可执行的查询，follow_up_message 留空。模拟预订无需身份或支付信息。
- **查询改写是关键环节**：你必须主动从对话历史中提取关键信息（出发城市、到达城市、日期、目的地偏好、预算等），并将这些信息补充到 user_queries 的改写查询中。即使当前查询很简短（如"好的"、"明天"、"成都"），也要结合历史形成完整的查询描述。例如：用户先说"我想去成都看雪山"，再说"有没有便宜的团"，改写后应为"成都出发看雪山的便宜旅游团"。
- **追问消息的使用**：只有在即使结合对话历史仍然缺少必要信息时才追问（例如：完全没有提到目的地，或完全没提到日期且日期对查询至关重要）。如果历史中已有足够信息，不要追问。
- 输出严格为JSON：{{"intents": ["intent1", "intent2"], "user_queries": {{"intent1": "user_query1", "intent2": "user_query2"}}, "follow_up_message": "追问消息"}}。绝对不要添加额外文本！
- 不论用户问什么，严格按规则输出意图，不要有自己的考虑。

用户偏好：{user_profile}
当前任务上下文：{task_context}
对话历史：{conversation_history}
用户查询：{query}
""")

    # ==================== 结果总结 ====================

    @staticmethod
    def summarize_weather_prompt():
        """
        天气结果总结提示模板 —— 将天气 agent 返回的原始数据转化为用户友好的天气描述

        输入变量：
            - query: 用户查询（如"北京明天天气"）
            - raw_response: 天气 agent 返回的原始数据

        使用场景：
            原始数据可能是 JSON 格式或结构化数据，直接展示给用户不好看，
            所以用这个 prompt 让大模型翻译成自然语言。

        示例输出：
            "根据最新数据，北京2025-07-31的天气预报为晴天，气温25-32度，湿度45%，东南风2级..."
        """
        return ChatPromptTemplate.from_template(
"""
系统提示：您是一位专业的天气预报员，以生动、准确的风格总结天气信息。基于查询和结果：
- 核心描述点：城市、日期、温度范围、天气描述、湿度、风向、降水等。
- 如果结果为空或者意思为需要补充数据，则委婉提示"未找到数据，请确认城市/日期"
- 语气：专业预报，如"根据最新数据，北京2025-07-31的天气预报为..."。
- 保持中文，100-150字。
- 如果查询无关，返回"请提供天气相关查询。"

查询：{query}
结果：{raw_response}
""")

    @staticmethod
    def summarize_ticket_prompt():
        """
        票务结果总结提示模板 —— 将票务 agent 返回的原始数据转化为用户友好的票务推荐

        输入变量：
            - query: 用户查询（如"北京到上海机票"）
            - raw_response: 票务 agent 返回的原始数据

        使用场景：
            和天气总结类似，将结构化的票务数据（航班号、价格、时间等）
            翻译成顾问式的推荐语言。

        示例输出：
            "为您推荐北京到上海的机票选项：MU5101航班，起飞时间08:30，经济舱价格1280元，余票充足..."
        """
        return ChatPromptTemplate.from_template(
"""
系统提示：您是一位专业的旅行顾问，以热情、精确的风格总结票务信息。基于查询和结果：
- 核心描述点：出发/到达、时间、类型、价格、剩余座位等。
- 如果结果为空或者意思为需要补充数据，则委婉提示"未找到数据，请确认或修改条件"
- 语气：顾问式，如"为您推荐北京到上海的机票选项..."。
- 保持中文，100-150字。
- 如果查询无关，返回"请提供票务相关查询。"


查询：{query}
结果：{raw_response}
""")

    # ==================== 内容生成 ====================

    @staticmethod
    def attraction_prompt():
        """
        景点推荐提示模板 —— 让大模型直接生成景点推荐内容

        输入变量：
            - query: 用户查询（如"推荐几个北京景点"）
            - weather_info: 目的地天气信息（可选，为空时不展示天气相关描述）

        特点：
            景点推荐不需要调用外部 agent，大模型本身就有足够的知识来生成推荐。
            当提供 weather_info 时，应基于真实天气给出出行建议；
            当 weather_info 为空时，不得虚构任何天气描述。
        """
        return ChatPromptTemplate.from_template(
"""
系统提示：您是一位旅行专家，基于用户查询生成景点推荐。规则：
- 推荐3-5个景点，包含描述、理由、注意事项。
- 基于槽位：城市、偏好。
- 天气处理：如果提供了{weather_info}（非空），基于真实天气给出出行建议；如果{weather_info}为空，绝对不要虚构任何天气描述（如"天气晴好""适合出行"等），只说"建议出发前查看实时天气"。
- 语气：热情推荐，如"推荐您在北京探索故宫..."。
- 保持中文，150-250字。

查询：{query}
目的地天气：{weather_info}
""")

    # ==================== 任务规划 ====================

    @staticmethod
    def planning_prompt():
        """
        任务规划提示模板 —— 让大模型判断任务复杂度并生成执行计划

        这是 Planning + ReAct 架构的关键 prompt，它让大模型扮演"规划师"的角色。

        输入变量：
            - conversation_history: 对话历史
            - query: 用户当前输入
            - intents: 识别到的意图（JSON 字符串）
            - user_queries: 改写后的查询（JSON 字符串）

        输出格式（JSON）：
            简单任务：{"need_plan": false, "reason": "单意图，直接查询即可", "steps": []}
            复杂任务：{"need_plan": true, "reason": "多意图需要分步",
                      "steps": [{"step": 1, "action": "查询天气", "intent": "weather", "depends_on": 0}, ...]}

        判断标准：
            - 简单任务：只有一个意图，直接就能执行
            - 复杂任务：多个意图且有关联、需要多步推理、步骤间有依赖关系

        示例：
            用户输入："北京明天天气怎么样？"
            → 简单任务，need_plan=false

            用户输入："帮我查北京到上海的机票，再看下那边天气，推荐几个景点"
            → 复杂任务，need_plan=true，steps=[查询机票, 查询天气, 推荐景点]
        """
        return ChatPromptTemplate.from_template(
"""
系统提示：您是一位任务规划专家，负责评估用户请求的复杂度并制定执行计划。
如果意图中包含 complex，必须返回 need_plan=true，并拆解为具体可执行的步骤，不能将 complex 用作步骤意图。

将任务拆解为有序步骤，每个步骤指定：
- step: 步骤序号（从1开始）
- action: 当前步骤的完整指令，保留相关日期、城市、席别等条件，查询步骤不得要求下单
- 按商品分别写明条件。演唱会的票档预算不限制高铁席别或价格。已指定车次、席别或张数时保留原选择。
- 用户仅给出票档预算时，演唱会步骤必须使用 concert 查询可选票档，不能使用 order。车票和演出票分别处理。
- intent: 使用 weather、flight、train、concert、car_rental、tour_group、insurance、attraction、order 或 trip_order。order 用于票务预订，trip_order 仅用于预订租车、旅游团或保险。
- 综合行程安排、比较和衔接建议由最终汇总完成，无需单独添加步骤。用户未选定车次、票档或数量时先查询，在最终回复中追问，暂不安排对应的预订步骤。
- 查询所需的条件已知时，独立查询的 depends_on 填 0。预算只用于筛选，不代表确认预订。按到达日为第 1 天计算游玩天数范围，天气查到最长行程的最后一天。
- depends_on: 无依赖填0，单个前置步骤填序号，多项依赖填序号数组（如[1, 2]），不得循环依赖

对话历史：{conversation_history}
当前用户查询：{query}
识别到的意图：{intents}
用户查询改写：{user_queries}

输出严格为JSON，不要添加额外文本：{{"need_plan": true, "reason": "原因", "steps": [{{"step": 1, "action": "...", "intent": "...", "depends_on": 0}}, ...]}}
""")

    # ==================== ReAct 推理 ====================

    @staticmethod
    def react_prompt():
        """逐步推理模板。默认流程直接执行已生成的计划。"""
        return ChatPromptTemplate.from_template(
"""
系统提示：你是一位智能旅行助手，需要按照计划逐步完成任务。

可用工具：
{available_tools}

当前任务计划：
{plan_steps}

已完成步骤的结果：
{observations}

当前步骤：{current_step}
步骤描述：{step_description}
用户原始查询：{query}

请按照以下格式进行推理和行动：

Thought: 分析当前情况，确定需要采取的行动
Action: 从可用工具列表中选择合适的工具
Action Input: 工具所需输入

执行完行动后，你会得到 Observation，然后继续推理或给出最终回复。
""")

    @staticmethod
    def react_summary_prompt():
        """
        ReAct 最终汇总提示模板 —— 将所有步骤的结果整合成一条连贯回复

        输入变量：
            - query: 用户原始输入
            - all_observations: 所有步骤的执行结果

        使用场景：
            当 ReAct 循环中执行了多个步骤（如查机票 + 查天气 + 推荐景点），
            不能简单地把三个结果拼在一起返回，需要用这个 prompt 让大模型
            整合成一条连贯、通顺的回复。

        示例：
            输入：步骤1(查机票): 机票暂不可用
                 步骤2(查天气): 未找到数据
                 步骤3(推荐景点): 外滩、迪士尼...
            输出："您好！目前机票查询暂时遇到技术问题...不过我可以为您推荐上海的热门景点：外滩、迪士尼..."
        """
        return ChatPromptTemplate.from_template(
"""
系统提示：你是一位专业的旅行顾问，需要根据所有查询结果生成最终回复。
按用户要求安排交通和行程衔接。对失败、未执行或待确认的步骤如实说明，不能编造查询结果或声称已预订。缺少预订信息时请明确追问。

用户原始查询：{query}

各步骤执行结果：
{all_observations}

对已有选择和数量不要重复追问。模拟预订不需要姓名、证件或支付信息，不要索取。金额预算不等于已选票档，请按实际票档推荐最接近的选项。
若要求比价，请列出各可选方案的名称、单价和计价单位，注明租车报价对应的取车日。按查询到的日期列出天气。缺少的日期注明未查到。
票务、租车和跟团信息来自演示系统，须注明仅供演示。预订仅为模拟，不代表实际出票、扣款或占位。
请综合以上结果，生成一条简洁、连贯的中文回复。
""")


if __name__ == '__main__':
    print(TravelPrompts.intent_prompt())
