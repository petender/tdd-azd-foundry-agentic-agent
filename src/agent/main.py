"""Foundry prompt agent with code interpreter and locally executed functions."""

import json
import os
import uuid

from azure.ai.projects import AIProjectClient
from azure.ai.projects.models import CodeInterpreterTool, FunctionTool, PromptAgentDefinition
from azure.identity import DefaultAzureCredential
from dotenv import load_dotenv

from tools import ALL_TOOL_SCHEMAS, FUNCTION_HANDLERS

load_dotenv()


def create_agent(client: AIProjectClient, model: str):
    """Create an isolated agent so cleanup cannot remove another user's agent."""
    tools = [CodeInterpreterTool()]
    for schema in ALL_TOOL_SCHEMAS:
        function = schema["function"]
        parameters = {**function["parameters"], "additionalProperties": False}
        tools.append(FunctionTool(
            name=function["name"],
            description=function["description"],
            parameters=parameters,
            strict=True,
        ))
    return client.agents.create_version(
        agent_name=f"foundry-demo-{uuid.uuid4().hex}",
        definition=PromptAgentDefinition(
            model=model,
            instructions=(
                "You are a helpful assistant with access to code interpreter and functions. "
                "Weather and inventory functions return fictional demo data."
            ),
            tools=tools,
        ),
    )


def run_conversation(client, agent_name: str) -> None:
    """Run the demo and submit any model-requested function outputs."""
    prompts = [
        "What's the weather like in Stockholm and Tokyo?",
        "Check inventory for SKU-1234 and SKU-5678. Which one is out of stock?",
        "Use code interpreter to calculate compound interest on $10,000 at 5% "
        "annually over 10 years, compounded monthly. Show the formula and result.",
    ]
    previous_response_id = None
    with client.get_openai_client() as openai_client:
        for prompt in prompts:
            response = openai_client.responses.create(
                input=prompt,
                previous_response_id=previous_response_id,
                extra_body={"agent_reference": {"name": agent_name, "type": "agent_reference"}},
            )
            for _ in range(10):
                if response.status != "completed":
                    raise RuntimeError(f"Agent response ended with status {response.status}: {response.error}")
                calls = [item for item in response.output if item.type == "function_call"]
                if not calls:
                    break
                outputs = []
                for call in calls:
                    handler = FUNCTION_HANDLERS.get(call.name)
                    if handler is None:
                        raise RuntimeError(f"Unknown function requested: {call.name}")
                    outputs.append({
                        "type": "function_call_output",
                        "call_id": call.call_id,
                        "output": handler(json.loads(call.arguments)),
                    })
                response = openai_client.responses.create(
                    input=outputs,
                    previous_response_id=response.id,
                    extra_body={"agent_reference": {"name": agent_name, "type": "agent_reference"}},
                )
            else:
                raise RuntimeError("The agent exceeded the function-call limit.")
            if response.status != "completed":
                raise RuntimeError(f"Agent response ended with status {response.status}: {response.error}")
            if not response.output_text:
                raise RuntimeError("The agent returned no text response.")
            print(f"\nUser: {prompt}\nAssistant: {response.output_text}")
            previous_response_id = response.id


def main() -> None:
    endpoint = os.environ.get("AZURE_AI_PROJECT_ENDPOINT")
    if not endpoint:
        raise RuntimeError("Set AZURE_AI_PROJECT_ENDPOINT in .env or the environment.")
    model = os.environ.get("AI_MODEL_DEPLOYMENT_NAME", "gpt-5.4-mini")
    with DefaultAzureCredential() as credential, AIProjectClient(
        endpoint=endpoint, credential=credential
    ) as client:
        agent = create_agent(client, model)
        try:
            run_conversation(client, agent.name)
        finally:
            client.agents.delete(agent.name)


if __name__ == "__main__":
    main()
