"""Claude Code, Codex and Antigravity talking to ``mock_model.py`` instead of a paid model.

Each agent starts the mock inside its sandbox, next to the harness, before the harness launches.
Point the harness at it with its base-URL variable (see ``configs/check-native.json``), then read
``agent/mock-model.jsonl`` for the tools each harness offered and the results it sent back.
"""
from pathlib import Path
import shlex

from jigsawbench.harness.installed import Antigravity, ClaudeCode, Codex

PORT = 8790
_REMOTE = '/tmp/jigsaw-mock-model.py'
_LAUNCHES = ('codex exec ', 'claude --verbose ', 'uv run --locked --script ')


class _MockModel:
    async def run(self, instruction, environment, context):
        await environment.upload_file(Path(__file__).with_name('mock_model.py'), _REMOTE)
        await super().run(instruction, environment, context)

    async def exec_as_agent(self, environment, command, env=None, cwd=None, timeout_sec=None):
        if any(launch in command for launch in _LAUNCHES):
            serve = shlex.join(['python3', '-I', _REMOTE, '--port', str(PORT), '--log', '/logs/agent/mock-model.jsonl'])
            ready = f'python3 -c "import socket,time; [time.sleep(.2) for _ in range(50) if socket.socket().connect_ex((\'127.0.0.1\',{PORT}))]"'
            command = f'({serve} >/logs/agent/mock-model.out 2>&1 &); {ready}; {command}'
        return await super().exec_as_agent(environment, command, env=env, cwd=cwd, timeout_sec=timeout_sec)


class MockClaudeCode(_MockModel, ClaudeCode):
    pass


class MockCodex(_MockModel, Codex):
    async def exec_as_agent(self, environment, command, env=None, cwd=None, timeout_sec=None):
        if 'codex exec ' in command:  # Record which MCP servers Codex loaded, and its MCP client log.
            command = command.replace('codex exec ', 'codex mcp list >/logs/agent/codex-mcp-list.txt 2>&1; codex features list >/logs/agent/codex-features.txt 2>&1; '
                                      'RUST_LOG=warn,codex_rmcp_client=debug,codex_core::mcp_connection_manager=debug '
                                      'codex exec ', 1)
        return await super().exec_as_agent(environment, command, env=env, cwd=cwd, timeout_sec=timeout_sec)


class MockAntigravity(_MockModel, Antigravity):
    pass
