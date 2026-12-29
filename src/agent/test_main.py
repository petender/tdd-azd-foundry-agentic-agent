import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import main
from tools import get_weather


class AgentTests(unittest.TestCase):
    def test_create_agent_registers_current_tools(self):
        client = MagicMock()
        main.create_agent(client, "model")
        definition = client.agents.create_version.call_args.kwargs["definition"]
        self.assertEqual({tool.type for tool in definition.tools}, {"function", "code_interpreter"})
        self.assertEqual({tool.name for tool in definition.tools if tool.type == "function"},
                         {"get_weather", "lookup_inventory"})

    def test_function_outputs_and_conversation_chain(self):
        client = MagicMock()
        openai = client.get_openai_client.return_value.__enter__.return_value
        call = SimpleNamespace(type="function_call", name="get_weather",
                               arguments='{"city":"Tokyo"}', call_id="call-1")
        openai.responses.create.side_effect = [
            SimpleNamespace(id="r1", output=[call], output_text="", status="completed"),
            SimpleNamespace(id="r2", output=[], output_text="Tokyo weather", status="completed"),
            SimpleNamespace(id="r3", output=[], output_text="Inventory", status="completed"),
            SimpleNamespace(id="r4", output=[], output_text="Interest", status="completed"),
        ]
        with patch("builtins.print"):
            main.run_conversation(client, "demo")
        calls = openai.responses.create.call_args_list
        self.assertEqual(calls[1].kwargs["previous_response_id"], "r1")
        self.assertEqual(calls[1].kwargs["input"][0]["call_id"], "call-1")
        self.assertEqual(calls[2].kwargs["previous_response_id"], "r2")
        self.assertEqual(calls[3].kwargs["previous_response_id"], "r3")

    def test_unknown_tool_fails(self):
        client = MagicMock()
        openai = client.get_openai_client.return_value.__enter__.return_value
        call = SimpleNamespace(type="function_call", name="unexpected", arguments="{}", call_id="c")
        openai.responses.create.return_value = SimpleNamespace(output=[call], status="completed")
        with self.assertRaisesRegex(RuntimeError, "Unknown function"):
            main.run_conversation(client, "demo")

    def test_unknown_weather_does_not_invent_data(self):
        self.assertIn("error", get_weather("Unknown"))

    def test_failed_response_is_not_treated_as_success(self):
        client = MagicMock()
        client.get_openai_client.return_value.__enter__.return_value.responses.create.return_value = (
            SimpleNamespace(status="failed", error="failed")
        )
        with self.assertRaisesRegex(RuntimeError, "failed"):
            main.run_conversation(client, "demo")


if __name__ == "__main__":
    unittest.main()
