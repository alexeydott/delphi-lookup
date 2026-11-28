"""MCP tools for Codex, Claude Code and other agents, backed directly by the shared navigation engine."""
import argparse
from collections import deque
from contextlib import asynccontextmanager
import asyncio
import os
import math
from pathlib import Path
from typing import Annotated, Literal
from pydantic import Field

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from indexed import source_text
from transport import RpcError
from delphi_lsp import Server


class Bridge:
    def __init__(self, home, database, state_home):
        self.home, self.database, self.state_home = home, database, state_home
        self.service = None
        self.active_calls = {}
        self.workspace = None
        self.versions = {}
        self.notifications = deque(maxlen=100)
        self.lock = asyncio.Lock()
        self.navigation_timeout = 295

    async def notify(self, message):
        self.notifications.append(message)

    async def close(self):
        service, self.service = self.service, None
        if service is not None:
            tasks = [task for task, owner in list(self.active_calls.items())
                     if owner is service and task is not asyncio.current_task()]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await service.close()

    async def connect(self, workspace, delphi_root, settings_file, index_only, native_restart_attempts, native_timeout, native_health_interval, native_lsp=None):
        async with self.lock:
            selected = Path(workspace)
            if not selected.is_absolute():
                raise ValueError('Pass an absolute workspace path')
            if not selected.is_dir():
                raise ValueError('Workspace directory does not exist')
            if not 0 <= native_restart_attempts <= 20 or not math.isfinite(native_timeout) or native_timeout <= 0 or not math.isfinite(native_health_interval) or native_health_interval < 0:
                raise ValueError('Restart attempts must be 0..20, timeout positive and health interval nonnegative')
            if not Path(delphi_root).is_absolute() or (settings_file and not Path(settings_file).is_absolute()) or (native_lsp and not Path(native_lsp).is_absolute()):
                raise ValueError('Pass absolute IDE and project settings paths')
            await self.close()
            self.navigation_timeout = max(60, (native_timeout * 3 + 10) * (native_restart_attempts + 1) + 15)
            self.workspace = selected.resolve()
            options = argparse.Namespace(lookup_home=self.home, database=self.database,
                delphi_root=Path(delphi_root).resolve(), native_lsp=Path(native_lsp).resolve() if native_lsp else None,
                settings=Path(settings_file).resolve() if settings_file else None,
                native_timeout=native_timeout, native_restart_attempts=native_restart_attempts,
                native_health_interval=native_health_interval, state_home=self.state_home,
                index_only=index_only, index_project=True)
            self.service = Server(options, event_sink=self.notify)
            # MCP owns stdout framing. Core events are collected as diagnostics;
            # the MCP adapter calls the shared engine directly, without a local
            # LSP subprocess, CLI output parsing or client-internal hooks.
            self.versions.clear()
            self.notifications.clear()
            try:
                await self.service.dispatch('initialize', {
                    'processId': os.getpid(), 'rootUri': self.workspace.as_uri(),
                    'workspaceFolders': [{'uri': self.workspace.as_uri(), 'name': self.workspace.name}],
                    'capabilities': {'workspace': {'configuration': True}}})
                await self.service.dispatch('initialized', {})
                return await self.request('delphi/indexStatus', {})
            except BaseException:
                await self.close()
                raise

    async def request(self, method, params, service=None):
        selected = service or self.service
        if selected is None:
            raise ValueError('Call delphi_connect first to select the workspace and IDE')
        if selected is not self.service:
            raise RuntimeError('Workspace session changed; retry against the selected project')
        task = asyncio.current_task()
        self.active_calls[task] = selected
        try:
            timeout = self.navigation_timeout if method == 'delphi/navigation' else 60
            return await asyncio.wait_for(selected.dispatch(method, params), timeout)
        except asyncio.CancelledError:
            if selected is not self.service:
                raise RuntimeError('Workspace session changed; retry against the selected project') from None
            raise
        finally:
            self.active_calls.pop(task, None)


def create_server(home, database, state_home):
    bridge = Bridge(home, database, state_home)

    @asynccontextmanager
    async def lifespan(server):
        try:
            yield bridge
        finally:
            await bridge.close()

    app = FastMCP('delphi-lookup', lifespan=lifespan, log_level='WARNING',
        instructions='Connect to a workspace and its matching Delphi IDE first. Search identifiers in the project/index, then request compiler navigation at the original use site. Indexed fallback results are approximate; inspect backend and index status.')
    read = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
    local = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)

    @app.tool(annotations=local)
    async def delphi_connect(workspace: str, delphi_root: str = r'D:\Embarcadero RAD Studio\23.0',
                             settings_file: str | None = None, index_only: bool = False,
                             native_restart_attempts: Annotated[int, Field(ge=0, le=20)] = 3,
                             native_timeout: Annotated[float, Field(gt=0, allow_inf_nan=False)] = 20,
                             native_health_interval: Annotated[float, Field(ge=0, allow_inf_nan=False)] = 30,
                             native_lsp: str | None = None) -> dict:
        """Select an absolute project/worktree and IDE; load its .delphilsp.json and index in the background. Returns actual native availability and index status. Separate sessions are required for different IDE projects."""
        return await bridge.connect(workspace, delphi_root, settings_file, index_only,
                                    native_restart_attempts, native_timeout, native_health_interval, native_lsp)

    @app.tool(annotations=read)
    async def delphi_search(query: str, scope: Literal['project', 'index', 'all'] = 'all',
                            limit: Annotated[int, Field(ge=1, le=1000)] = 100) -> dict:
        """Find identifiers by name prefix in scope project, index (shared RTL/VCL/FMX/libraries), or all. These are index candidates, not compiler bindings; empty query enumerates a bounded set."""
        service = bridge.service
        rows = await bridge.request('delphi/searchIdentifiers', {'query': query, 'scope': scope, 'limit': limit}, service=service)
        return {'backend': 'index', 'approximate': True, 'results': rows,
                'status': await bridge.request('delphi/indexStatus', {}, service=service)}

    @app.tool(annotations=read)
    async def delphi_navigation(file: str, operation: Literal['definition', 'declaration', 'implementation', 'typeDefinition', 'hover', 'references', 'documentSymbol', 'completion', 'signatureHelp'] = 'definition',
                                line: Annotated[int, Field(ge=0)] = 0, character: Annotated[int, Field(ge=0)] = 0,
                                include_declaration: bool = True) -> dict:
        """Navigate at the ORIGINAL use site, after index preselection. Operations: definition, declaration, implementation, typeDefinition, hover, references, documentSymbol, completion, signatureHelp. Coordinates are zero-based UTF-16. Returns native/index provenance; indexed references are lexical."""
        if not Path(file).is_absolute():
            raise ValueError('Pass an absolute source file path')
        params = {'textDocument': {'uri': Path(file).resolve().as_uri()}}
        if operation != 'documentSymbol':
            params['position'] = {'line': line, 'character': character}
        if operation == 'references':
            params['context'] = {'includeDeclaration': include_declaration}
        return await bridge.request('delphi/navigation', {'method': 'textDocument/' + operation, 'params': params})

    @app.tool(annotations=local)
    async def delphi_open_document(file: str, text: str | None = None) -> dict:
        """Synchronize a source file or an explicit UNSAVED buffer with DelphiLSP. No source files are written. Omit text to reload the actual disk source."""
        if not Path(file).is_absolute():
            raise ValueError('Pass an absolute source file path')
        path = Path(file).resolve()
        uri = path.as_uri()
        method = 'textDocument/didChange' if uri in bridge.versions else 'textDocument/didOpen'
        version = bridge.versions.get(uri, 0) + 1
        value = text if text is not None else source_text(path)
        if not bridge.service:
            raise ValueError('Call delphi_connect first')
        params = {'textDocument': {'uri': uri, 'version': version}}
        if method.endswith('didOpen'):
            params['textDocument'].update(languageId='pascal', text=value)
        else:
            params['contentChanges'] = [{'text': value}]
        native_error = None
        try:
            await bridge.request(method, params)
        except RpcError as error:
            native_error = str(error)
        bridge.versions[uri] = version
        return {'uri': uri, 'version': version, 'diskWritten': False, 'nativeError': native_error}

    @app.tool(annotations=read)
    async def delphi_status() -> dict:
        """Report selected IDE/native executable, capabilities, and background project index progress/errors."""
        return await bridge.request('delphi/indexStatus', {})

    @app.tool(annotations=local)
    async def delphi_reindex(force: bool = False) -> dict:
        """Refresh isolated project indexes in the background after disk edits, branch changes or generated units. Use force after include/define changes. Never writes the shared index or project sources."""
        return await bridge.request('delphi/reindex', {'force': force})

    return app


if __name__ == '__main__':
    home = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--lookup-home', type=Path, default=home)
    parser.add_argument('--database', type=Path, default=home / 'delphi_symbols.db')
    parser.add_argument('--state-home', type=Path, default=Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'delphi-lookup')
    args = parser.parse_args()
    create_server(args.lookup_home.resolve(), args.database.resolve(), args.state_home.resolve()).run(transport='stdio')
