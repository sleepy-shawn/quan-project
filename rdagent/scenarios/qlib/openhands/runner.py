"""Run a factor coding conversation in the dedicated OpenHands environment."""

import argparse
import sys
import time
from functools import partial
from pathlib import Path
from threading import Lock

from openhands.sdk import LLM, Agent, AgentContext, Conversation, Tool
from openhands.sdk.conversation.exceptions import ConversationRunError
from openhands.sdk.conversation.visualizer.base import ConversationVisualizerBase
from openhands.sdk.event import ActionEvent, MessageEvent, ObservationEvent
from openhands.sdk.event.base import Event
from openhands.sdk.llm.exceptions.types import LLMTimeoutError
from openhands.sdk.subagent import AgentDefinition, register_agent
from openhands.tools.file_editor import FileEditorTool
from openhands.tools.task import TaskToolSet
from openhands.tools.terminal import TerminalTool


class TaskTrace(ConversationVisualizerBase):
    """Persist child events even when the SDK removes child conversation state."""

    def __init__(self, path: Path, lock: Lock, label: str | None = None) -> None:
        super().__init__()
        self.path, self.lock, self.label = path, lock, label

    def create_sub_visualizer(self, agent_id: str) -> "TaskTrace":
        return TaskTrace(self.path, self.lock, agent_id)

    def on_event(self, event: Event) -> None:
        if self.label is None or not isinstance(event, (ActionEvent, MessageEvent, ObservationEvent)):
            return
        import json

        row = {"task_label": self.label, "conversation_id": str(self._state.id), "event": event.model_dump(mode="json")}
        with self.lock, self.path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def build_worker(llm: LLM, *, instruction: str, tool_names: tuple[str, ...]) -> Agent:
    return Agent(
        llm=llm,
        tools=[Tool(name=name) for name in tool_names],
        agent_context=AgentContext(skills=[], system_message_suffix=instruction),
    )


def register_factor_team(workspace: Path) -> None:
    editor = FileEditorTool.name
    for role, description, tools, iterations in (
        ("hypothesis", "Propose and rank causal financial factor hypotheses.", (), 4),
        ("implementation", "Implement the assigned factor and check its syntax.", (editor, TerminalTool.name), 10),
        ("feedback", "Audit the candidate and recommend the next research assignment.", (editor,), 6),
    ):
        name = f"factor_{role}"
        instruction = (workspace / "roles" / role / "instruction.md").read_text(encoding="utf-8")
        register_agent(
            name,
            partial(build_worker, instruction=instruction, tool_names=tools),
            AgentDefinition(
                name=name,
                description=description,
                tools=list(tools),
                level="programmatic",
                max_iteration_per_run=iterations,
            ),
        )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--trajectory", type=Path, required=True)
    parser.add_argument("--proxy-url", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--research-deadline", type=float, default=0)
    parser.add_argument("--multi-agent", action="store_true")
    parser.add_argument("--no-continue", action="store_true")
    parser.add_argument("--request-timeout", type=int, default=180)
    args = parser.parse_args()

    proxy_key = sys.stdin.read().strip()
    if not proxy_key:
        parser.error("A LiteLLM proxy key is required on stdin")

    llm = LLM(
        model=f"litellm_proxy/{args.model}",
        api_key=proxy_key,
        base_url=args.proxy_url,
        api_mode="chat",
        native_tool_calling=True,
        force_string_serializer=True,
        capability_overrides={
            "send_reasoning_content": True,
            "supports_prompt_cache": False,
            "supports_sampling_params": False,
            "supports_vision": False,
        },
        litellm_extra_body={"thinking": {"type": "enabled"}},
        timeout=args.request_timeout,
        num_retries=2 if args.no_continue else 5,
    )
    tools = [Tool(name=TerminalTool.name), Tool(name=FileEditorTool.name)]
    if args.multi_agent:
        register_factor_team(args.workspace)
        tools.append(Tool(name=TaskToolSet.name))
    agent = Agent(
        llm=llm,
        tools=tools,
        agent_context=AgentContext(skills=[]),
    )

    instruction = (args.workspace / "instruction.md").read_text(encoding="utf-8")
    with args.trajectory.open("x", encoding="utf-8", buffering=1) as trajectory:

        def record(event: ActionEvent | ObservationEvent | MessageEvent) -> None:
            if isinstance(event, (ActionEvent, ObservationEvent, MessageEvent)):
                trajectory.write(event.model_dump_json() + "\n")

        conversation = Conversation(
            agent=agent,
            workspace=args.workspace,
            persistence_dir=args.workspace / ".conversation",
            callbacks=[record],
            max_iteration_per_run=180 if args.no_continue else 24,
            visualizer=TaskTrace(args.trajectory.with_name("subagents.jsonl"), Lock()) if args.multi_agent else None,
        )
        try:
            conversation.send_message(instruction)
            try:
                conversation.run()
            except ConversationRunError as exc:
                if not (args.no_continue and args.research_deadline and isinstance(exc.__cause__, LLMTimeoutError)):
                    raise
                args.trajectory.with_name("request-timeout.txt").write_text(
                    "The model request exhausted its timeout retries. Archived candidates remain eligible.\n",
                    encoding="utf-8",
                )
            while not args.no_continue and time.time() < args.research_deadline:
                remaining = max(0, round((args.research_deadline - time.time()) / 60, 1))
                conversation.send_message(
                    f"Research time remaining is {remaining} minutes. Propose and validate another distinct factor. "
                    "Review earlier validation evidence and record lessons. The harness will freeze the best candidate."
                    + (" Route the next assignment through the specialized sub-agents." if args.multi_agent else "")
                )
                conversation.run()
        finally:
            conversation.close()


if __name__ == "__main__":
    main()
