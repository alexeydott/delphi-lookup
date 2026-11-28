"""Bounded native backend recovery with configuration/document replay."""
import asyncio
from types import SimpleNamespace

from transport import RpcError


class NativeSession:
    def __init__(self, factory, replay, log, max_attempts=3, timeout=20, health_interval=30, health_params=None, prepare=None):
        self.factory, self.replay, self.log = factory, replay, log
        self.prepare = prepare
        self.max_attempts, self.timeout, self.health_interval = max_attempts, timeout, health_interval
        self.health_params = health_params
        self.peer = None
        self.capabilities = {}
        self.attempts = 0
        self.last_reason = None
        self.state = 'starting'
        self.closing = False
        self.lock = asyncio.Lock()
        self.watchdog = None
        self.dirty_replay = False
        self.recovery_tasks = set()
        self.startup_task = None

    @property
    def process(self):
        return self.peer.process if self.peer else SimpleNamespace(returncode=1, pid=None)

    @property
    def transport_error(self):
        return self.peer.transport_error if self.peer else self.last_reason or 'Native backend unavailable'

    def status(self):
        return {'state': self.state, 'maxAttempts': self.max_attempts, 'attemptsUsed': self.attempts,
                'attemptsRemaining': max(0, self.max_attempts - self.attempts), 'lastReason': self.last_reason,
                'responseTimeout': self.timeout, 'healthInterval': self.health_interval}

    async def start(self):
        try:
            self.peer = await self.factory()
            self.capabilities = self.peer.capabilities
            await self.replay(self.peer)
        except Exception as error:
            self.last_reason = str(error)
            # Finish frontend initialization after the first failure; retry a
            # failed native handshake in the background, within the same budget.
            self.startup_task = asyncio.create_task(self.recover(self.peer, self.last_reason))
            return
        self.state = 'connected'
        self.watchdog = asyncio.create_task(self.monitor())

    async def restart(self, failed_peer, reason):
        async with self.lock:
            if self.closing:
                return False
            if self.peer is None and self.state == 'exhausted':
                return False
            if self.peer is not failed_peer and self.peer and not self.peer.transport_error and self.peer.process.returncode is None:
                return True  # Another request has already restored this generation.
            self.last_reason = str(reason)
            self.state = 'restarting'
            old, self.peer = self.peer, None
            if old:
                await old.close()
            while self.attempts < self.max_attempts and not self.closing:
                self.attempts += 1
                self.state = 'restarting'
                await self.log(f'Restarting selected DelphiLSP ({self.attempts}/{self.max_attempts}): {reason}')
                await asyncio.sleep(min(.25 * 2 ** (self.attempts - 1), 5))
                candidate = None
                try:
                    candidate = await self.factory()
                    self.dirty_replay = True
                    while self.dirty_replay:
                        self.dirty_replay = False
                        await self.replay(candidate)
                    if self.closing:
                        await candidate.close()
                        return False
                    self.peer = candidate
                    self.capabilities = candidate.capabilities
                    self.state = 'connected'
                    if self.watchdog is None or self.watchdog.done():
                        self.watchdog = asyncio.create_task(self.monitor())
                    return True
                except BaseException as error:
                    if candidate:
                        await candidate.close()
                    if isinstance(error, asyncio.CancelledError):
                        raise
                    self.last_reason = str(error)
            self.state = 'exhausted'
            await self.log('DelphiLSP restart budget exhausted; indexed navigation remains available')
            return False

    async def request(self, method, params=None, timeout=None):
        while True:
            peer = self.peer
            if peer is None:
                raise RpcError(-32001, 'Native backend unavailable; inspect restart status')
            try:
                if self.prepare is not None:
                    await self.prepare(peer)
                return await peer.request(method, params, self.timeout if timeout is None else timeout)
            except (RpcError, asyncio.TimeoutError, OSError) as error:
                # An ordinary JSON-RPC error proves the peer is responding; do
                # not restart a compiler for a bad query or missing capability.
                if isinstance(error, RpcError) and not peer.transport_error and peer.process.returncode is None:
                    raise
                if not await self.recover(peer, str(error) or f'{method} timed out'):
                    raise RpcError(-32001, 'Native backend failed and restart budget is exhausted') from error

    async def notify(self, method, params=None):
        if self.state == 'restarting' and method.startswith('textDocument/did'):
            # The server has already updated its complete in-memory document
            # state. Replay deltas rather than queueing every keystroke payload.
            self.dirty_replay = True
            return
        peer = self.peer
        if peer is None:
            raise RpcError(-32001, 'Native backend unavailable')
        try:
            await peer.notify(method, params)
        except (RpcError, OSError) as error:
            if not await self.recover(peer, error):
                raise
            # Replay has already applied the latest complete document state.
            if not method.startswith('textDocument/did'):
                await self.peer.notify(method, params)

    async def recover(self, peer, reason):
        # Client cancellation stops its query, not the shared backend recovery.
        task = asyncio.create_task(self.restart(peer, reason))
        self.recovery_tasks.add(task)
        task.add_done_callback(self.recovery_tasks.discard)
        return await asyncio.shield(task)

    async def monitor(self):
        while not self.closing and self.peer:
            peer = self.peer
            death = asyncio.create_task(peer.process.wait())
            try:
                while not self.closing and peer is self.peer:
                    done, _ = await asyncio.wait({death}, timeout=self.health_interval or None)
                    if done or peer.transport_error:
                        await self.restart(peer, peer.transport_error or f'Process exited {peer.process.returncode}')
                        break
                    if not peer.pending and self.health_params and peer.capabilities.get('hoverProvider'):
                        try:
                            await peer.request('textDocument/hover', self.health_params, self.timeout)
                        except RpcError as error:
                            if peer.transport_error or peer.process.returncode is not None:
                                await self.restart(peer, error)
                                break
                        except (asyncio.TimeoutError, OSError):
                            await self.restart(peer, 'Native health check timed out')
                            break
            finally:
                death.cancel()
                await asyncio.gather(death, return_exceptions=True)

    async def close(self):
        self.closing = True
        if self.startup_task:
            self.startup_task.cancel()
            await asyncio.gather(self.startup_task, return_exceptions=True)
        if self.watchdog:
            self.watchdog.cancel()
            await asyncio.gather(self.watchdog, return_exceptions=True)
        for task in list(self.recovery_tasks):
            task.cancel()
        await asyncio.gather(*list(self.recovery_tasks), return_exceptions=True)
        if self.peer:
            await self.peer.close()
        self.state = 'stopped'
