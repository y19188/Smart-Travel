"""在项目根目录执行 python -m unittest discover -s tests。"""

import asyncio
import json
import unittest
from unittest.mock import AsyncMock, Mock, patch

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from langchain_core.tools import ToolException
from langchain_core.utils.function_calling import convert_to_openai_tool
from python_a2a import Task, TaskState, TaskStatus

from chat_service import ChatService
from mcp_tools import load_mcp_tools
from memory import ConversationMemory


class DirectReplyTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.chat = ChatService.__new__(ChatService)
        self.chat.memory = ConversationMemory()
        self.chat.messages = []
        self.chat.conversation_history = ""

    async def test_capabilities_after_travel_chat(self):
        self.chat.memory.add_message("user", "帮我查成都跟团游")
        for question in ("你还可以做什么？", "你都能帮我做些什么呢？", "请问，你有哪些功能？"):
            answer = await self.chat.chat(question)
            streamed = "".join([part async for part in self.chat.chat_stream(question)])
            self.assertEqual(answer, streamed)
            self.assertIn("跟团游", answer)
            self.assertIn("模拟", answer)
            self.assertEqual(self.chat.memory.short_term_messages[-1]["content"], answer)

    async def test_empty_out_of_scope_reply(self):
        for intents, follow_up in [(["out_of_scope"], ""), (["out_of_scope"], "  "), ([], None)]:
            self.chat.intent_agent = Mock(return_value=(intents, {}, follow_up))
            answer = await self.chat.chat("其他问题")
            self.assertIn("旅行", answer)
            self.assertEqual([c async for c in self.chat.chat_stream("其他问题")], [answer])

    async def test_greeting_and_actual_query(self):
        self.assertIn("你好", await self.chat.chat("你好！"))
        result = {"intents": ["greeting", "weather"], "user_queries": {"weather": "成都天气"},
                  "follow_up_message": "要查哪一天的天气？"}
        self.chat.llm = RunnableLambda(lambda _: AIMessage(content=json.dumps(result)))
        self.assertEqual(await self.chat.chat("你好，你能帮我查成都天气吗？"), result["follow_up_message"])
        result["follow_up_message"] = ""
        self.chat._call_agent_intent = AsyncMock(return_value="成都天气查询结果")
        self.assertEqual(await self.chat.chat("你能帮我查成都天气吗？"), "成都天气查询结果")
        self.chat._call_agent_intent.assert_awaited_once_with("weather", "成都天气")


class ToolTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.http = patch("mcp_tools.requests").start()
        self.addCleanup(patch.stopall)
        fields = ["departure_city", "arrival_city", "date", "seat_type"]
        schema = {"type": "object", "properties": {k: {"type": "string"} for k in fields},
                  "required": fields[:3]}
        self.http.get.return_value.json.return_value = [
            {"name": "query_train", "description": "查车票", "parameters": schema},
            {"name": "order_train", "description": "模拟预订", "parameters": {
                "type": "object", "properties": {"number": {"type": "integer"}}, "required": ["number"]}},
        ]
        self.query, self.order = load_mcp_tools("http://test")
        self.params = dict(departure_city="北京", arrival_city="成都", date="2026-12-20")

    async def test_named_parameters_sync_and_async(self):
        schema = convert_to_openai_tool(self.query)["function"]["parameters"]
        self.assertEqual(schema["required"], list(self.params))
        self.assertIn("seat_type", schema["properties"])
        self.http.post.return_value.json.return_value = {"content": [{"text": "G351"}]}
        self.assertEqual(self.query.invoke(self.params), "G351")
        self.http.post.assert_called_with("http://test/tools/query_train", json=self.params, timeout=60)
        params = dict(self.params, seat_type="二等座")
        self.assertEqual(await self.query.ainvoke(params), "G351")
        self.http.post.assert_called_with("http://test/tools/query_train", json=params, timeout=60)
        self.order.invoke({"number": 1})
        self.http.post.assert_called_with("http://test/tools/order_train", json={"number": 1}, timeout=60)

    def test_mcp_and_business_errors(self):
        for payload in ({"isError": True, "content": [{"text": "参数异常"}]},
                        {"content": [{"text": json.dumps({"status": "error", "message": "查询异常"})}]}):
            self.http.post.return_value.json.return_value = payload
            with self.assertRaisesRegex(ToolException, "异常"):
                self.query.invoke(self.params)

    def test_query_cannot_access_order_tools_from_history(self):
        request = json.dumps({"intent": "train", "query": "查余票", "history": "帮我订高铁票"})
        tools = load_mcp_tools("http://test", request)
        self.assertEqual([tool.name for tool in tools], ["query_train"])
        with self.assertRaisesRegex(ToolException, "query_concert"):
            load_mcp_tools("http://test", json.dumps({"intent": "concert"}))
        self.assertEqual(len(load_mcp_tools("http://test", "帮我查高铁票")), 2)

    def test_approximate_concert_budget_is_not_a_selection(self):
        definitions = self.http.get.return_value.json.return_value
        definitions.extend([dict(definitions[0], name="query_concert"),
                            dict(definitions[1], name="order_concert")])
        request = {"intent": "order", "query": "预订内场B区1张",
                   "history": "User: G351，1张火车票，票档1000元左右，1张就行了"}
        available = {t.name for t in load_mcp_tools("http://test", json.dumps(request))}
        self.assertEqual(available, {"query_concert", "query_train", "order_train"})
        request["history"] += "\nAssistant: 推荐内场B区980元\nUser: 确认订内场B区1张"
        self.assertIn("order_concert", [t.name for t in load_mcp_tools("http://test", json.dumps(request))])


class PlanTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.chat = ChatService.__new__(ChatService)
        self.chat.memory = Mock()
        self.chat.memory.get_short_term_text.return_value = ""
        self.chat.agent_network = Mock()
        self.agent = self.chat.agent_network.get_agent.return_value
        self.steps = [
            dict(step=1, action="查高铁", intent="train", depends_on=0),
            dict(step=2, action="查演出", intent="concert", depends_on=0),
            dict(step=3, action="核对衔接", intent="concert", depends_on=[1, 2]),
            dict(step=4, action="模拟预订", intent="order", depends_on=[1, 3]),
        ]

    async def test_independent_queries_run_concurrently(self):
        started = set()
        both_started = asyncio.Event()

        async def execute(step, queries, context):
            number = step["step"]
            started.add(number)
            if number in (1, 2):
                if {1, 2} <= started:
                    both_started.set()
                await asyncio.wait_for(both_started.wait(), timeout=2)
            elif number == 3:
                self.assertEqual(context, "步骤 1：结果1\n步骤 2：结果2")
            else:
                self.assertEqual(context, "步骤 1：结果1\n步骤 3：结果3")
            return f"结果{number}"

        self.chat.execute_step = execute
        results = await self.chat._execute_plan(self.steps, {})
        self.assertEqual([r["step"] for r in results], [1, 2, 3, 4])

    async def test_failed_or_pending_query_blocks_only_dependents(self):
        for state in (TaskState.FAILED, TaskState.INPUT_REQUIRED):
            async def send(task):
                query = json.loads(task.message["content"]["text"])["query"]
                if query == "查高铁":
                    task.status = TaskStatus(state=state, message={"content": {"text": "待核实"}})
                else:
                    task.status = TaskStatus(state=TaskState.COMPLETED)
                    task.artifacts = [{"parts": [{"text": "演出信息"}]}]
                return task

            self.agent.send_task_async = AsyncMock(side_effect=send)
            results = await self.chat._execute_plan(self.steps, {})
            self.assertEqual(self.agent.send_task_async.await_count, 2)
            self.assertEqual([r["result"] for r in results[:2]], ["待核实", "演出信息"])
            for result in results[2:]:
                self.assertIn("未执行", result["result"])

    async def test_stream_preserves_failed_response(self):
        failed = Task(id="test", status=TaskStatus(state=TaskState.FAILED,
                      message={"content": {"text": "查询失败"}}))
        self.agent.send_task_async = AsyncMock(return_value=failed)
        chunks = [chunk async for chunk in self.chat._call_agent_intent_stream("weather", "成都天气")]
        self.assertEqual(chunks, ["查询失败"])

    def test_complex_requires_planning(self):
        self.assertFalse(self.chat._should_skip_planning(["complex"]))
        self.assertTrue(self.chat._should_skip_planning(["train"]))

    def test_planner_retries_non_executable_complex(self):
        self.chat.messages = [{"content": "订北京到成都的高铁，顺便看演唱会，帮我规划一下"}]
        valid = {"need_plan": True, "steps": self.steps[:2]}
        for invalid in ({"need_plan": False, "steps": []},
                        {"need_plan": True, "steps": [{"intent": "complex"}]}):
            plans = iter([invalid, valid])
            self.chat.llm = RunnableLambda(lambda _: AIMessage(content=json.dumps(next(plans))))
            self.assertEqual(self.chat.planning_agent(["complex"], {}), valid)

    async def test_queries_keep_intent_history_and_full_quote(self):
        history = "G351 二等座 1 张，演唱会票档约 1000 元"
        self.chat.memory.get_short_term_text.return_value = history
        quote = "12月20日取车，SUV 和豪华型报价"
        async def send(task):
            task.status = TaskStatus(state=TaskState.COMPLETED)
            task.artifacts = [{"parts": [{"text": quote}]}]
            return task

        self.agent.send_task_async = AsyncMock(side_effect=send)
        query = "成都租车比价"
        self.assertEqual(await self.chat._call_agent_intent("car_rental", query), quote)
        chunks = [c async for c in self.chat._call_agent_intent_stream("car_rental", query)]
        self.assertEqual(chunks, [quote])
        for call in self.agent.send_task_async.await_args_list:
            request = json.loads(call.args[0].message["content"]["text"])
            self.assertEqual(request, {"history": history, "intent": "car_rental", "query": query})
