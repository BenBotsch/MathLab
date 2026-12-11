"""Internal research event bus (UI §15.1, §15.2; ADR-0004; F-14.11).

Agents, CAS and solvers publish ``EventDraft`` objects. The bus persists each draft in the
event store and then fans the stored ``EventEnvelope`` out to its subscribers, for example the
live stream and the orchestrator. Following ADR-0004 (option B) the bus runs in-process on
``asyncio``; the blocking store call runs in a worker thread so it does not stall the loop.

Exactly-once persistence relies on the store being idempotent per ``event_id`` (F-02.04): a
redelivered draft returns the stored event without consuming a new sequence. The bus also
remembers which ``event_id`` values it has already fanned out, so subscribers see a redelivered
event only once. That memory lives in the process; after a restart subscribers catch up from
the store by ``sequence`` instead (F-14.03).

The orchestrator emits synchronously but must not stall the loop while the store writes
(F-14.15). It writes through ``DeferredSink``: ``enqueue`` validates the payload at once, queues
the draft and returns. One writer task stores the queue in order, each draft in a worker thread,
and fans the stored event out afterwards. ``publish`` joins the same queue, so persist-then-publish
holds and a command's audit event cannot overtake an orchestrator event queued before it. If
storing a queued draft fails, the bus marks its run as failed: later drafts of that run are
dropped and ``enqueue`` raises ``EventWriteError``, so no event is stored after a missing
predecessor. ``flush`` waits until the queue is stored.

The writer queue is bounded (``max_pending``, F-14.24): a slow store must not let it grow without
limit. ``publish`` waits for room before it queues, so its callers are held back and the limit
holds for them exactly. ``enqueue`` is synchronous and never loses a draft, so it may exceed the
limit; its callers wait at an await point with ``wait_for_capacity``, which the orchestrator does
between its steps and in ``AgentContext.checkpoint``. Waiting does not reorder anything: the queue
stays first in, first out and the writer stores each draft once.

When the loop shuts down, it cancels every task, the writer included. The writer still stores the
whole queue (F-00.12): otherwise ``flush`` would wait forever for drafts nobody writes, and a write
abandoned in its worker thread could race with the next one.

Code in a worker thread, such as the end-of-run hook, appends through ``append_from_thread``: it
hands the draft to the loop's writer queue and waits until it is stored (F-10.15).

``append`` stays synchronous for callers that need the stored event at once; it blocks the loop
for the store call and bypasses the writer queue, so its events can reach subscribers
before an earlier sequence that ``publish`` is still storing. Consumers that need gap-free order,
such as the live stream, fill a gap from the store (F-14.12).

With an artifact store, the bus moves oversized string values of a payload into it before
persisting and keeps only their ``ArtifactRef`` inline (UI §16.4; F-14.06). The stream and the
store therefore never carry a large Lean log; ``GET /artifacts/{ref}`` returns it.

Subscribers get a bounded queue. A subscriber that falls behind is dropped and its iterator
ends with ``SubscriberOverflowError``, so one slow consumer cannot block publishers.
"""

import asyncio
import contextlib
import contextvars
import logging
from collections import OrderedDict
from collections.abc import AsyncIterator, Callable
from typing import Protocol
from uuid import UUID

from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import validate_payload
from mathlab.storage.artifacts import (
    DEFAULT_MAX_INLINE_BYTES,
    ArtifactStore,
    offload_large_values,
)
from mathlab.storage.events import EventDraft

DEFAULT_QUEUE_SIZE = 1000
DEFAULT_MAX_PENDING = 10_000
"""Drafts the writer queue holds before ``publish`` and ``wait_for_capacity`` wait (F-14.24)."""
DEFAULT_DEDUP_WINDOW = 65_536
"""Event ids the bus remembers to drop a redelivered event instead of fanning it out twice."""

log = logging.getLogger(__name__)


class EventSink(Protocol):
    """Persists drafts idempotently per ``event_id``; ``PostgresEventStore`` satisfies it."""

    def append(self, draft: EventDraft) -> EventEnvelope: ...


class SubscriberOverflowError(Exception):
    """A subscriber's queue was full; it was dropped and must resubscribe and catch up."""


class EventWriteError(Exception):
    """A queued draft of this run could not be stored; the run's later drafts are dropped."""


class _Closed:
    pass


_CLOSED = _Closed()


class Subscription:
    """Async iterator over the events delivered to one subscriber."""

    def __init__(
        self,
        bus: "ResearchEventBus",
        predicate: Callable[[EventEnvelope], bool],
        maxsize: int,
    ) -> None:
        self._bus = bus
        self._predicate = predicate
        self._queue: asyncio.Queue[EventEnvelope | _Closed] = asyncio.Queue(maxsize)
        self.overflowed = False

    def _offer(self, event: EventEnvelope) -> bool:
        """Queue ``event`` if it matches; return ``False`` if the queue is full."""
        if not self._predicate(event):
            return True
        try:
            self._queue.put_nowait(event)
        except asyncio.QueueFull:
            return False
        return True

    def _close(self, *, overflowed: bool = False) -> None:
        self.overflowed = overflowed
        while True:
            try:
                self._queue.put_nowait(_CLOSED)
                return
            except asyncio.QueueFull:
                self._queue.get_nowait()

    def close(self) -> None:
        """Unsubscribe; the iterator ends after the events already queued."""
        self._bus._unsubscribe(self)

    def __aiter__(self) -> AsyncIterator[EventEnvelope]:
        return self

    async def __anext__(self) -> EventEnvelope:
        item = await self._queue.get()
        if isinstance(item, _Closed):
            if self.overflowed:
                raise SubscriberOverflowError("subscriber fell behind and was dropped")
            raise StopAsyncIteration
        return item


class ResearchEventBus:
    """Persist-then-publish bus for one process."""

    def __init__(
        self,
        sink: EventSink,
        *,
        queue_size: int = DEFAULT_QUEUE_SIZE,
        artifacts: ArtifactStore | None = None,
        max_inline_bytes: int = DEFAULT_MAX_INLINE_BYTES,
        dedup_window: int = DEFAULT_DEDUP_WINDOW,
        max_pending: int = DEFAULT_MAX_PENDING,
    ) -> None:
        if dedup_window < 1:
            raise ValueError("dedup_window must be at least 1")
        if max_pending < 1:
            raise ValueError("max_pending must be at least 1")
        self._max_pending = max_pending
        self._room: list[asyncio.Future[None]] = []
        """Callers of ``wait_for_capacity`` and ``publish`` waiting for the queue to drain."""
        self._sink = sink
        self._dedup_window = dedup_window
        self._artifacts = artifacts
        self._max_inline_bytes = max_inline_bytes
        self._queue_size = queue_size
        self._subscriptions: list[Subscription] = []
        # Ids of the most recently fanned-out events, oldest first. A redelivery comes from an
        # idempotent re-append shortly after the original, so a bounded window suffices (F-14.16).
        self._delivered: OrderedDict[UUID, None] = OrderedDict()
        self._closed = False
        self._pending: asyncio.Queue[tuple[EventDraft, asyncio.Future[EventEnvelope] | None]] = (
            asyncio.Queue()
        )
        self._writer: asyncio.Task[None] | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        """Loop of the last draft put on the queue; ``append_from_thread`` hands over to it."""
        self._failed: dict[UUID, BaseException] = {}

    def subscribe(self, *, run_id: UUID | None = None, maxsize: int | None = None) -> Subscription:
        """Receive events published from now on, optionally only those of ``run_id``."""
        subscription = Subscription(
            self,
            (lambda e: True) if run_id is None else (lambda e: e.run_id == run_id),
            self._queue_size if maxsize is None else maxsize,
        )
        if self._closed:
            subscription._close()
        else:
            self._subscriptions.append(subscription)
        return subscription

    def _unsubscribe(self, subscription: Subscription, *, overflowed: bool = False) -> None:
        if subscription in self._subscriptions:
            self._subscriptions.remove(subscription)
            subscription._close(overflowed=overflowed)

    async def publish(self, draft: EventDraft) -> EventEnvelope:
        """Persist ``draft`` and deliver the stored event to matching subscribers once.

        The draft joins the writer queue behind the drafts already enqueued, so fan-out stays
        in store order. Errors from the sink, such as schema violations or
        ``EventIdConflictError``, propagate and nothing is delivered.
        """
        await self.wait_for_capacity()
        done: asyncio.Future[EventEnvelope] = asyncio.get_running_loop().create_future()
        self._put(draft, done)
        return await done

    @property
    def pending(self) -> int:
        """Drafts waiting in the writer queue, not counting the one being stored."""
        return self._pending.qsize()

    async def wait_for_capacity(self) -> None:
        """Wait until the writer queue has room for another draft (F-14.24).

        Writers that cannot wait while they queue, such as the orchestrator's ``enqueue``, call
        this between their steps. It returns at once while the queue is below ``max_pending``.
        There is no await between the return and the caller's next put, so ``publish`` never
        exceeds the limit.
        """
        while self._pending.qsize() >= self._max_pending:
            waiting: asyncio.Future[None] = asyncio.get_running_loop().create_future()
            self._room.append(waiting)
            try:
                await waiting
            finally:
                if waiting in self._room:
                    self._room.remove(waiting)

    def _release_waiters(self) -> None:
        """Wake the callers waiting for room; each checks the queue again."""
        room, self._room = self._room, []
        for waiting in room:
            if not waiting.done():
                waiting.set_result(None)

    def append(self, draft: EventDraft) -> EventEnvelope:
        """Persist and deliver ``draft`` synchronously; call it only from the loop's thread.

        It blocks the loop for the store call; the orchestrator uses ``DeferredSink`` instead.
        """
        event = self._store(draft)
        self._fan_out(event)
        return event

    def append_from_thread(self, draft: EventDraft) -> EventEnvelope:
        """Persist and deliver ``draft`` from a worker thread; it waits until the event is stored.

        The draft joins the writer queue on the bus's loop like ``publish``, so subscribers get
        it in store order and the loop is not blocked. Before the bus has seen any draft, or once
        its loop is closed, no subscriber can be served; the draft is then only stored.

        Raises:
            RuntimeError: If called from the bus's own loop thread, where waiting would deadlock.
        """
        loop = self._loop
        if loop is None or loop.is_closed():
            return self._store(draft)
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            raise RuntimeError("append_from_thread would block the bus's own loop; use publish")
        return asyncio.run_coroutine_threadsafe(self.publish(draft), loop).result()

    def enqueue(self, draft: EventDraft) -> None:
        """Queue ``draft`` for the writer task and return without waiting for the store.

        Call it only from the loop's thread. The payload is validated before queueing, so a
        schema violation raises here like with ``append``.

        Raises:
            EventWriteError: If an earlier draft of the same run could not be stored.
            UnknownEventTypeError, pydantic.ValidationError: If the payload is invalid.
        """
        if draft.run_id in self._failed:
            raise EventWriteError(f"an earlier event of run {draft.run_id} was not stored")
        validate_payload(EventEnvelope(**dict(draft), sequence=1))
        self._put(draft, None)

    async def flush(self, run_id: UUID | None = None) -> None:
        """Wait until every queued draft is stored and fanned out.

        Raises:
            EventWriteError: If a queued draft of ``run_id`` could not be stored.
        """
        await self._pending.join()
        if run_id is not None and run_id in self._failed:
            failure = self._failed[run_id]
            raise EventWriteError(f"an event of run {run_id} was not stored") from failure

    def _put(self, draft: EventDraft, done: "asyncio.Future[EventEnvelope] | None") -> None:
        self._loop = asyncio.get_running_loop()
        self._pending.put_nowait((draft, done))
        if self._writer is None or self._writer.done():
            self._start_writer()

    def _start_writer(self) -> None:
        self._writer = asyncio.get_running_loop().create_task(self._write_pending())
        self._writer.add_done_callback(self._writer_ended)

    def _writer_ended(self, writer: "asyncio.Task[None]") -> None:
        """Replace a writer that was cancelled before its first step and stored nothing."""
        if writer is self._writer and not self._pending.empty():
            self._start_writer()

    async def _write_pending(self) -> None:
        """Store the queue in order; ``publish`` gets its error, a queued draft marks its run.

        A cancellation does not stop it, see ``_store_in_thread``.
        """
        while not self._pending.empty():
            draft, done = self._pending.get_nowait()
            self._release_waiters()
            try:
                if done is None and draft.run_id in self._failed:
                    log.error("dropped event %s of failed run %s", draft.event_id, draft.run_id)
                    continue
                event = await self._store_in_thread(draft)
                self._fan_out(event)
            except Exception as error:
                if done is not None:
                    if not done.done():  # the publisher may have been cancelled
                        done.set_exception(error)
                    continue
                self._failed[draft.run_id] = error
                log.exception("could not store event %s of run %s", draft.event_id, draft.run_id)
            else:
                if done is not None and not done.done():
                    done.set_result(event)
            finally:
                self._pending.task_done()

    async def _store_in_thread(self, draft: EventDraft) -> EventEnvelope:
        """Store ``draft`` in a worker thread and wait for the result even when cancelled.

        The thread cannot be interrupted. ``run_in_executor`` returns a plain future, which the
        loop's shutdown does not cancel, unlike a task around ``asyncio.to_thread``.
        """
        context = contextvars.copy_context()
        stored = asyncio.get_running_loop().run_in_executor(None, context.run, self._store, draft)
        while not stored.done():
            with contextlib.suppress(asyncio.CancelledError):
                await asyncio.wait({stored})
        return stored.result()

    def _store(self, draft: EventDraft) -> EventEnvelope:
        if self._artifacts is not None:
            payload = offload_large_values(draft.payload, self._artifacts, self._max_inline_bytes)
            if payload is not draft.payload:
                draft = draft.model_copy(update={"payload": payload})
        return self._sink.append(draft)

    def _fan_out(self, event: EventEnvelope) -> None:
        if event.event_id in self._delivered:
            return
        self._delivered[event.event_id] = None
        if len(self._delivered) > self._dedup_window:
            self._delivered.popitem(last=False)
        for subscription in list(self._subscriptions):
            if not subscription._offer(event):
                self._unsubscribe(subscription, overflowed=True)

    def close(self) -> None:
        """End every subscription; later subscriptions end immediately."""
        self._closed = True
        for subscription in list(self._subscriptions):
            self._unsubscribe(subscription)


class RunEventReader(Protocol):
    """Reading side of ``PostgresEventStore``."""

    def read(self, run_id: UUID, after_sequence: int = 0) -> list[EventEnvelope]: ...


class BusRunEvents:
    """Event log for code in worker threads: reads the store, appends through the bus.

    The end-of-run hooks run in a worker thread and write ``knowledge.updated`` and the other
    events of the post-processing. Appending through the bus lets the live stream of the run show
    them (F-10.15) while the store stays the single place of record.
    """

    def __init__(self, reader: RunEventReader, bus: ResearchEventBus) -> None:
        self._reader = reader
        self._bus = bus

    def read(self, run_id: UUID, after_sequence: int = 0) -> list[EventEnvelope]:
        return self._reader.read(run_id, after_sequence)

    def append(self, draft: EventDraft) -> EventEnvelope:
        return self._bus.append_from_thread(draft)


class DeferredSink:
    """Write-behind view of a bus for the orchestrator; ``append`` queues and returns ``None``.

    ``wait_for_capacity`` lets the orchestrator hold back while a slow store keeps the writer
    queue full (F-14.24).
    """

    def __init__(self, bus: ResearchEventBus) -> None:
        self._bus = bus

    def append(self, draft: EventDraft) -> None:
        self._bus.enqueue(draft)

    async def wait_for_capacity(self) -> None:
        await self._bus.wait_for_capacity()


__all__ = [
    "DEFAULT_DEDUP_WINDOW",
    "DEFAULT_MAX_PENDING",
    "DEFAULT_QUEUE_SIZE",
    "BusRunEvents",
    "DeferredSink",
    "EventSink",
    "EventWriteError",
    "ResearchEventBus",
    "RunEventReader",
    "SubscriberOverflowError",
    "Subscription",
]
