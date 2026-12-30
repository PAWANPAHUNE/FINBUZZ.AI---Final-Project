"""Measure the real first-request size of a Deep Agent carrying the 81 upstream skills. Offline, fake model."""

import sys, json
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langchain_core.utils.function_calling import convert_to_openai_tool
from deepagents import create_deep_agent
from deepagents.backends.filesystem import FilesystemBackend
import tiktoken

enc = tiktoken.get_encoding("o200k_base")
seen = {}


class M(GenericFakeChatModel):
    def bind_tools(self, tools, **k):
        seen["tools"] = [convert_to_openai_tool(t) for t in tools]
        return self

    def _generate(self, messages, *a, **k):
        seen["m"] = messages
        return super()._generate(messages, *a, **k)


root = sys.argv[1]
for label, skills in (("no skills", None), ("81 skills", ["/skills/"])):
    a = create_deep_agent(
        model=M(messages=iter([AIMessage("ok")])),
        backend=FilesystemBackend(root_dir=root, virtual_mode=True),
        skills=skills,
    )
    a.invoke({"messages": [{"role": "user", "content": "Build me a portfolio"}]})
    s = sum(
        len(enc.encode(m.content if isinstance(m.content, str) else json.dumps(m.content)))
        for m in seen["m"]
    )
    t = len(enc.encode(json.dumps(seen["tools"])))
    print(label, "prompt", s, "tool schemas", t, "total", s + t)
