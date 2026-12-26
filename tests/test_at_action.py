"""`@` writes out the described action; `~` keeps the old `@` behaviour.

- render-action.jinja2 renders the player's description as a writing task.
- conversation/dialogue.jinja2 switches to it when direct_instruction starts
  with the "[render]" marker that process-input sets for `@`.
- process-input.json strips `@` into that marker, and checks `~` on the raw
  text to give the stock `@` behaviour.
"""

import asyncio  # noqa: F401
from unittest.mock import AsyncMock, Mock

import pytest

import talemate.agents  # noqa: F401
import talemate.game.engine.nodes.load_definitions  # noqa: F401
import talemate.instance as instance
from talemate.agents.context import active_agent
from talemate.agents.conversation import ConversationAgent
from talemate.agents.summarize import SummarizeAgent
from talemate.context import active_scene
from talemate.game.engine.nodes.layout import load_graph_from_file
from talemate.game.engine.nodes.registry import import_initial_node_definitions
from talemate.prompts.base import Prompt
from talemate.scene_message import CharacterMessage
from prompts.helpers import create_mock_agent, create_scene_with_characters

GRAPH = "src/talemate/game/engine/nodes/modules/scene/process-input.json"
DESC = (
    "She slips the knife into her boot. She glances at the door, then tells him "
    "she'll be back by dawn. She leaves."
)


def _conversation_stub(agent=None):
    conv = Mock()
    conv.actions = {"content": Mock()}
    conv.actions["content"].config = {
        "use_scene_intent": Mock(value=True),
        "use_writing_style": Mock(value=True),
    }
    conv.content_use_scene_intent = True
    conv.content_use_writing_style = True
    conv.rag_build = AsyncMock(return_value=[])
    conv.knowledge_perspective = AsyncMock(return_value=None)
    if agent is not None:
        conv.history_context = agent.history_context
    return conv


@pytest.fixture
def scene():
    s = create_scene_with_characters()
    s.count_messages = Mock(return_value=10)
    token = active_scene.set(s)
    yield s
    active_scene.reset(token)


@pytest.fixture(autouse=True)
def restore_agents():
    saved = dict(instance.AGENTS)
    yield
    instance.AGENTS.clear()
    instance.AGENTS.update(saved)


def _render_action_template(scene):
    instance.AGENTS["conversation"] = _conversation_stub()
    token = active_agent.set(create_mock_agent("conversation"))
    try:
        hero = scene.get_character("Hero") or scene.characters[0]
        prompt = Prompt.get(
            "conversation.render-action",
            vars={
                "scene": scene,
                "max_tokens": 8192,
                "talking_character": hero,
                "action_description": " " + DESC,
            },
        )
        prompt.agent_type = "conversation"
        return prompt.render(), hero
    finally:
        active_agent.reset(token)


def test_render_action_template(scene):
    out, hero = _render_action_template(scene)
    assert DESC in out
    assert "has NOT happened" in out
    assert f"what {hero.name} does next" in out
    assert "next part" not in out
    assert "Hello there, traveler." in out


@pytest.fixture
def converse(scene):
    client = AsyncMock()
    client.send_prompt = AsyncMock(return_value="She tucks the blade into her boot.")
    for k, v in dict(
        max_token_length=4096,
        decensor_enabled=False,
        can_be_coerced=True,
        model_name="test-model",
        data_format="json",
        section_format=None,
        optimize_prompt_caching=False,
        enforce_response_length="cap_tokens_and_instructions",
        reason_enabled=False,
        double_coercion=None,
        name="test-client",
    ).items():
        setattr(client, k, v)

    agent = ConversationAgent(client=client)
    agent.scene = scene
    instance.AGENTS["conversation"] = _conversation_stub(agent)
    summ = SummarizeAgent(client=client)
    summ.scene = scene
    instance.AGENTS["summarizer"] = summ
    elena = scene.get_character("Elena")

    async def run(instruction):
        client.send_prompt.reset_mock()
        msgs = await agent.converse(elena.actor, instruction=instruction)
        sent = client.send_prompt.call_args
        prompt = str(sent.args[0]) if sent.args else str(sent.kwargs.get("prompt"))
        return prompt, msgs

    return run


async def test_at_marker_selects_render_action(converse):
    p, m = await converse("[render] " + DESC)
    assert DESC in p
    assert "has NOT happened" in p
    assert "next part" not in p
    assert "[render]" not in p
    assert isinstance(m[0], CharacterMessage)
    assert m[0].message.startswith("Elena: ")


async def test_regenerate_keeps_marker(converse):
    _, m = await converse("[render] " + DESC)
    assert m[0].from_choice == "[render] " + DESC


async def test_tilde_text_gets_stock_instruction_framing(converse):
    p, _ = await converse(" walk to the river")
    assert (
        "(Instructions for Elena's next part in the scene:  walk to the river)" in p
    )
    assert "has NOT happened" not in p


async def test_no_instruction_is_stock_prompt(converse):
    p, _ = await converse(None)
    assert "has NOT happened" not in p


async def test_empty_at_falls_back_to_stock(converse):
    p, _ = await converse("[render]   ")
    assert "has NOT happened" not in p
    assert "[render]" not in p


@pytest.fixture(scope="module")
def graph():
    import_initial_node_definitions()
    g, _ = load_graph_from_file(GRAPH)
    return g


def _by_title(graph, title):
    return [n for n in graph.nodes.values() if n.title == title]


def test_graph_edges_hit_real_sockets(graph):
    nodes = graph.nodes
    bad = []
    for src, dsts in graph.edges.items():
        a, o = src.rsplit(".", 1)
        for x in dsts:
            b, i = x.rsplit(".", 1)
            if a not in nodes or b not in nodes:
                bad.append(f"missing node {src}->{x}")
                continue
            if o not in [s.name for s in nodes[a].outputs]:
                bad.append(f"no output {nodes[a].title}.{o}")
            if i not in [s.name for s in nodes[b].inputs]:
                bad.append(f"no input {nodes[b].title}.{i}")
    assert not bad, bad[:5]


def test_graph_at_replaced_by_render_marker(graph):
    (at,) = _by_title(graph, "@ -> [render]")
    assert at.registry == "data/string/Replace"
    assert (at.get_property("old"), at.get_property("new"), at.get_property("count")) == (
        "@",
        "[render] ",
        1,
    )


def test_graph_tilde_checks_raw_text(graph):
    nodes = graph.nodes
    (tilde,) = _by_title(graph, "Starts With ~")
    assert len(_by_title(graph, "SET local.quick_action_instruction")) == 2
    trims = [
        n
        for n in _by_title(graph, "Trim")
        if f"{tilde.id}.string" in graph.edges.get(f"{n.id}.result", [])
    ]
    assert len(trims) == 1
    srcs = [
        nodes[s.rsplit(".", 1)[0]].title
        for s, ds in graph.edges.items()
        for x in ds
        if x == f"{trims[0].id}.string"
    ]
    assert srcs == ["RSwitch Advanced"]
    assert not _by_title(graph, "Render Action Prompt")
