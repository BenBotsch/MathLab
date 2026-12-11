"""Internal research event bus (F-14.11) and its write-behind path (F-14.15)."""

import asyncio
import os
import threading
import time
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from mathlab.bus import (
    BusRunEvents,
    DeferredSink,
    EventWriteError,
    ResearchEventBus,
    SubscriberOverflowError,
    Subscription,
)
from mathlab.core.event import EventEnvelope
from mathlab.storage.events import EventDraft, EventIdConflictError, PostgresEventStore

NOW = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)
URL = os.environ.get("MATHLAB_TEST_DATABASE_URL")


def draft(run_id: UUID, **overrides: object) -> EventDraft:
    fields: dict[str, object] = {
        "event_id": uuid4(),
        "timestamp": NOW,
        "type": "problem.created",
        "schema_version": 1,
        "run_id": run_id,
        "trace_id": uuid4(),
        "payload": {"problem_id": str(uuid4()), "title": "Sum of odd numbers"},
    }
    return EventDraft.model_validate({**fields, **overrides})


class MemorySink:
    """Idempotent per ``event_id`` like ``PostgresEventStore.append``; counts writes."""

    def __init__(self) -> None:
        self.events: dict[UUID, EventEnvelope] = {}
        self.sequences: dict[UUID, int] = {}

    def append(self, d: EventDraft) -> EventEnvelope:
        if d.event_id in self.events:
            existing = self.events[d.event_id]
            if existing.model_dump(exclude={"sequence"}) != d.model_dump():
                raise EventIdConflictError(str(d.event_id))
            return existing
        sequence = self.sequences.get(d.run_id, 0) + 1
        self.sequences[d.run_id] = sequence
        event = EventEnvelope(**dict(d), sequence=sequence)
        self.events[d.event_id] = event
        return event


async def drain(subscription: Subscription) -> list[EventEnvelope]:
    subscription.close()
    return [event async for event in subscription]


def test_redelivered_event_is_persisted_and_published_once() -> None:
    async def scenario() -> None:
        sink = MemorySink()
        bus = ResearchEventBus(sink)
        live = bus.subscribe()
        run_id = uuid4()
        d = draft(run_id)
        first = await bus.publish(d)
        again = await bus.publish(d)
        assert first == again
        assert first.sequence == 1
        assert len(sink.events) == 1
        assert sink.sequences[run_id] == 1
        assert await drain(live) == [first]

    asyncio.run(scenario())


def test_concurrent_redelivery_is_persisted_once() -> None:
    async def scenario() -> None:
        sink = MemorySink()
        bus = ResearchEventBus(sink)
        live = bus.subscribe()
        d = draft(uuid4())
        results = await asyncio.gather(*(bus.publish(d) for _ in range(10)))
        assert all(r == results[0] for r in results)
        assert len(sink.events) == 1
        assert len(await drain(live)) == 1

    asyncio.run(scenario())


def test_fan_out_to_all_subscribers_in_store_order_with_run_filter() -> None:
    async def scenario() -> None:
        bus = ResearchEventBus(MemorySink())
        run_a, run_b = uuid4(), uuid4()
        everything = bus.subscribe()
        orchestrator = bus.subscribe(run_id=run_a)
        published = [await bus.publish(draft(r)) for r in (run_a, run_b, run_a)]
        assert await drain(everything) == published
        only_a = await drain(orchestrator)
        assert [e.run_id for e in only_a] == [run_a, run_a]
        assert [e.sequence for e in only_a] == [1, 2]

    asyncio.run(scenario())


def test_conflicting_redelivery_raises_and_is_not_published() -> None:
    async def scenario() -> None:
        bus = ResearchEventBus(MemorySink())
        live = bus.subscribe()
        d = draft(uuid4())
        stored = await bus.publish(d)
        with pytest.raises(EventIdConflictError):
            await bus.publish(d.model_copy(update={"type": "problem.updated"}))
        assert await drain(live) == [stored]

    asyncio.run(scenario())


def test_slow_subscriber_is_dropped_without_blocking_others() -> None:
    async def scenario() -> None:
        bus = ResearchEventBus(MemorySink())
        slow = bus.subscribe(maxsize=1)
        fast = bus.subscribe()
        run_id = uuid4()
        published = [await bus.publish(draft(run_id)) for _ in range(3)]
        assert await drain(fast) == published
        with pytest.raises(SubscriberOverflowError):
            async for _ in slow:
                pass

    asyncio.run(scenario())


def test_late_subscriber_sees_only_new_events_and_close_ends_iteration() -> None:
    async def scenario() -> None:
        bus = ResearchEventBus(MemorySink())
        run_id = uuid4()
        await bus.publish(draft(run_id))
        late = bus.subscribe()
        second = await bus.publish(draft(run_id))
        bus.close()
        assert [e async for e in late] == [second]

    asyncio.run(scenario())


@pytest.mark.skipif(URL is None, reason="MATHLAB_TEST_DATABASE_URL not set")
def test_redelivery_against_postgres_persists_once() -> None:
    assert URL is not None
    store = PostgresEventStore(URL)
    store.migrate()

    async def scenario() -> None:
        bus = ResearchEventBus(store)
        run_id = uuid4()
        d = draft(run_id)
        await asyncio.gather(*(bus.publish(d) for _ in range(5)))
        assert [e.event_id for e in store.read(run_id)] == [d.event_id]

    asyncio.run(scenario())


def test_subscribing_after_close_ends_immediately() -> None:
    async def scenario() -> None:
        bus = ResearchEventBus(MemorySink())
        bus.close()
        late = bus.subscribe()
        await bus.publish(draft(uuid4()))
        assert [e async for e in late] == []

    asyncio.run(scenario())


def test_sync_append_persists_and_fans_out_once() -> None:
    async def scenario() -> None:
        sink = MemorySink()
        bus = ResearchEventBus(sink)
        live = bus.subscribe()
        d = draft(uuid4())
        first = bus.append(d)
        assert bus.append(d) == first and await bus.publish(d) == first
        assert len(sink.events) == 1
        assert await drain(live) == [first]

    asyncio.run(scenario())


def test_append_from_thread_reaches_subscribers_in_store_order() -> None:
    async def scenario() -> None:
        sink = MemorySink()
        bus = ResearchEventBus(sink)
        run_id = uuid4()
        live = bus.subscribe(run_id=run_id)
        first = await bus.publish(draft(run_id))
        second = await asyncio.to_thread(bus.append_from_thread, draft(run_id))
        assert second.sequence == first.sequence + 1
        assert await drain(live) == [first, second]

    asyncio.run(scenario())


def test_append_from_thread_is_idempotent_per_event_id() -> None:
    async def scenario() -> None:
        bus = ResearchEventBus(MemorySink())
        live = bus.subscribe()
        d = draft(uuid4())
        await bus.publish(d)
        again = await asyncio.to_thread(bus.append_from_thread, d)
        assert again.event_id == d.event_id
        assert len(await drain(live)) == 1  # a redelivery is stored and delivered once

    asyncio.run(scenario())


def test_append_from_thread_stores_before_the_bus_has_a_loop() -> None:
    sink = MemorySink()
    bus = ResearchEventBus(sink)
    stored = bus.append_from_thread(draft(uuid4()))
    assert sink.events == {stored.event_id: stored}


def test_append_from_thread_refuses_to_block_its_own_loop() -> None:
    async def scenario() -> None:
        bus = ResearchEventBus(MemorySink())
        await bus.publish(draft(uuid4()))  # the bus learns its loop
        with pytest.raises(RuntimeError, match="own loop"):
            bus.append_from_thread(draft(uuid4()))

    asyncio.run(scenario())


def test_append_from_thread_propagates_a_store_error() -> None:
    async def scenario() -> None:
        sink = GatedSink()
        sink.release.set()
        bus = ResearchEventBus(sink)
        failing = draft(uuid4())
        sink.failing.add(failing.event_id)
        await bus.publish(draft(uuid4()))
        with pytest.raises(OSError, match="database unavailable"):
            await asyncio.to_thread(bus.append_from_thread, failing)

    asyncio.run(scenario())


def test_run_events_read_the_store_and_append_through_the_bus() -> None:
    async def scenario() -> None:
        sink = MemorySink()
        bus = ResearchEventBus(sink)
        run_id = uuid4()
        live = bus.subscribe(run_id=run_id)
        events = BusRunEvents(StoredReader(sink), bus)
        await bus.publish(draft(run_id))
        stored = await asyncio.to_thread(events.append, draft(run_id))
        assert [e.sequence for e in events.read(run_id)] == [1, 2]
        assert (await drain(live))[-1] == stored

    asyncio.run(scenario())


class StoredReader:
    """``PostgresEventStore.read`` over a ``MemorySink``."""

    def __init__(self, sink: MemorySink) -> None:
        self._sink = sink

    def read(self, run_id: UUID, after_sequence: int = 0) -> list[EventEnvelope]:
        found = [e for e in self._sink.events.values() if e.run_id == run_id]
        return sorted((e for e in found if e.sequence > after_sequence), key=lambda e: e.sequence)


class GatedSink(MemorySink):
    """Blocks the first write until ``release`` is set; ``failing`` event ids raise instead."""

    def __init__(self) -> None:
        super().__init__()
        self.writing = threading.Event()
        self.release = threading.Event()
        self.failing: set[UUID] = set()

    def append(self, d: EventDraft) -> EventEnvelope:
        if not self.writing.is_set():
            self.writing.set()
            self.release.wait(2)
        if d.event_id in self.failing:
            raise OSError("database unavailable")
        return super().append(d)


def test_enqueue_returns_while_the_store_is_blocked_and_keeps_order() -> None:
    async def scenario() -> None:
        sink = GatedSink()
        bus = ResearchEventBus(sink)
        live = bus.subscribe()
        run_id = uuid4()
        drafts = [draft(run_id) for _ in range(3)]
        for d in drafts:
            DeferredSink(bus).append(d)  # returns at once although the first write blocks
        await asyncio.to_thread(sink.writing.wait, 2)
        ticked = await asyncio.wait_for(asyncio.sleep(0, "loop runs"), 0.5)
        assert ticked == "loop runs" and sink.events == {}
        sink.release.set()
        await asyncio.wait_for(bus.flush(run_id), 2)
        stored = [sink.events[d.event_id] for d in drafts]
        assert [e.sequence for e in stored] == [1, 2, 3]
        assert await drain(live) == stored

    asyncio.run(scenario())


def test_publish_does_not_overtake_an_enqueued_draft() -> None:
    async def scenario() -> None:
        sink = GatedSink()
        bus = ResearchEventBus(sink)
        run_id = uuid4()
        queued = draft(run_id)
        bus.enqueue(queued)
        published = asyncio.ensure_future(bus.publish(draft(run_id)))
        await asyncio.to_thread(sink.writing.wait, 2)
        sink.release.set()
        assert (await asyncio.wait_for(published, 2)).sequence == 2
        assert sink.events[queued.event_id].sequence == 1

    asyncio.run(scenario())


def test_a_redelivered_enqueued_draft_is_stored_and_delivered_once() -> None:
    async def scenario() -> None:
        sink = MemorySink()
        bus = ResearchEventBus(sink)
        live = bus.subscribe()
        d = draft(uuid4())
        bus.enqueue(d)
        bus.enqueue(d)
        await bus.flush()
        assert len(sink.events) == 1
        assert await drain(live) == [sink.events[d.event_id]]

    asyncio.run(scenario())


def test_failed_write_drops_later_drafts_of_the_run_and_stops_enqueue() -> None:
    async def scenario() -> None:
        sink = GatedSink()
        sink.writing.set()  # no blocking, only the failure
        bus = ResearchEventBus(sink)
        run_id, other_run = uuid4(), uuid4()
        broken, later, unrelated = draft(run_id), draft(run_id), draft(other_run)
        sink.failing.add(broken.event_id)
        for d in (broken, later, unrelated):
            bus.enqueue(d)
        with pytest.raises(EventWriteError):
            await bus.flush(run_id)
        assert set(sink.events) == {unrelated.event_id}
        with pytest.raises(EventWriteError):
            bus.enqueue(draft(run_id))
        bus.enqueue(draft(other_run))
        await bus.flush(other_run)

    asyncio.run(scenario())


def test_publish_failure_reaches_the_caller_and_does_not_mark_the_run() -> None:
    async def scenario() -> None:
        sink = GatedSink()
        sink.writing.set()
        bus = ResearchEventBus(sink)
        run_id = uuid4()
        broken = draft(run_id)
        sink.failing.add(broken.event_id)
        with pytest.raises(OSError, match="database unavailable"):
            await bus.publish(broken)
        bus.enqueue(draft(run_id))
        await bus.flush(run_id)

    asyncio.run(scenario())


def test_enqueue_rejects_an_invalid_payload_at_once() -> None:
    async def scenario() -> None:
        bus = ResearchEventBus(MemorySink())
        with pytest.raises(ValueError, match="problem_id"):
            bus.enqueue(draft(uuid4(), payload={"title": "missing id"}))
        await bus.flush()

    asyncio.run(scenario())


def test_a_cancelled_publish_does_not_break_the_writer() -> None:
    async def scenario() -> None:
        sink = GatedSink()
        bus = ResearchEventBus(sink)
        run_id = uuid4()
        cancelled = asyncio.ensure_future(bus.publish(draft(run_id)))
        await asyncio.to_thread(sink.writing.wait, 2)
        cancelled.cancel()
        later = draft(run_id)
        bus.enqueue(later)
        sink.release.set()
        await asyncio.wait_for(bus.flush(run_id), 2)
        assert sink.events[later.event_id].sequence == 2

    asyncio.run(scenario())


@pytest.mark.parametrize("writing", [True, False], ids=["during-a-write", "before-first-step"])
def test_cancelling_all_tasks_at_shutdown_still_stores_the_queue(writing: bool) -> None:
    """``asyncio.run`` cancels every task at exit, the writer included (F-00.12)."""

    async def scenario() -> None:
        sink = GatedSink()
        bus = ResearchEventBus(sink)
        run_id = uuid4()
        drafts = [draft(run_id) for _ in range(3)]
        for d in drafts:
            bus.enqueue(d)
        if writing:
            await asyncio.to_thread(sink.writing.wait, 2)
        for task in asyncio.all_tasks() - {asyncio.current_task()}:
            task.cancel()
        await asyncio.sleep(0)
        late = draft(run_id)  # such as the CANCELLED status of an agent
        bus.enqueue(late)
        await asyncio.sleep(0.05)
        sink.release.set()
        await asyncio.wait_for(bus.flush(run_id), 2)
        assert [sink.events[d.event_id].sequence for d in (*drafts, late)] == [1, 2, 3, 4]

    asyncio.run(scenario())


def test_flush_waiting_at_shutdown_returns_when_the_writer_never_started() -> None:
    async def scenario() -> None:
        sink = MemorySink()
        bus = ResearchEventBus(sink)
        d = draft(uuid4())
        bus.enqueue(d)
        for task in asyncio.all_tasks() - {asyncio.current_task()}:
            task.cancel()
        await asyncio.wait_for(bus.flush(d.run_id), 2)
        assert d.event_id in sink.events

    asyncio.run(scenario())


def test_dedup_state_stays_bounded_and_still_drops_a_recent_redelivery() -> None:
    async def scenario() -> None:
        sink = MemorySink()
        bus = ResearchEventBus(sink, dedup_window=8)
        live = bus.subscribe(maxsize=1000)
        drafts = [draft(uuid4()) for _ in range(100)]
        published = [await bus.publish(d) for d in drafts]
        assert len(bus._delivered) == 8
        again = await bus.publish(drafts[-1])
        assert again == published[-1]
        assert await drain(live) == published
        assert len(sink.events) == 100

    asyncio.run(scenario())


def test_dedup_window_must_be_positive() -> None:
    with pytest.raises(ValueError, match="dedup_window"):
        ResearchEventBus(MemorySink(), dedup_window=0)


class SlowSink(MemorySink):
    """Stores slowly and notes how many drafts waited in the bus at each write."""

    def __init__(self, bus_pending: "list[int]", delay: float = 0.002) -> None:
        super().__init__()
        self.observed = bus_pending
        self.bus: ResearchEventBus | None = None
        self.delay = delay
        self.writes: list[UUID] = []

    def append(self, d: EventDraft) -> EventEnvelope:
        time.sleep(self.delay)
        if self.bus is not None:
            self.observed.append(self.bus.pending)
        self.writes.append(d.event_id)
        return super().append(d)


def test_publish_waits_while_the_writer_queue_is_full_and_keeps_order() -> None:
    async def scenario() -> None:
        sink = GatedSink()
        bus = ResearchEventBus(sink, max_pending=2)
        run_id = uuid4()
        queued = [draft(run_id) for _ in range(3)]
        for d in queued:
            bus.enqueue(d)  # a synchronous writer may pass the limit, nothing is lost
        assert bus.pending == 3
        late = draft(run_id)
        published = asyncio.ensure_future(bus.publish(late))
        await asyncio.to_thread(sink.writing.wait, 2)
        await asyncio.sleep(0.05)
        assert not published.done() and late.event_id not in sink.events
        assert bus.pending == 2  # the writer took the first draft and is stuck storing it
        sink.release.set()
        stored = await asyncio.wait_for(published, 2)
        await asyncio.wait_for(bus.flush(run_id), 2)
        assert [sink.events[d.event_id].sequence for d in queued] == [1, 2, 3]
        assert stored.sequence == 4 and sink.events[late.event_id] == stored
        assert len(sink.events) == 4

    asyncio.run(scenario())


def test_concurrent_publishers_never_exceed_the_limit_and_lose_nothing() -> None:
    async def scenario() -> None:
        observed: list[int] = []
        sink = SlowSink(observed)
        bus = ResearchEventBus(sink, max_pending=3)
        sink.bus = bus
        live = bus.subscribe(maxsize=1000)
        run_id = uuid4()
        drafts = [draft(run_id) for _ in range(40)]
        results = await asyncio.wait_for(asyncio.gather(*(bus.publish(d) for d in drafts)), 10)
        assert max(observed) <= 3 and bus.pending == 0
        assert sorted(e.sequence for e in results) == list(range(1, 41))
        assert sorted(sink.writes) == sorted(d.event_id for d in drafts)
        assert len(set(sink.writes)) == 40
        delivered = await drain(live)
        assert [e.sequence for e in delivered] == list(range(1, 41))

    asyncio.run(scenario())


def test_a_writer_that_waits_between_enqueues_stays_within_the_limit() -> None:
    async def scenario() -> None:
        observed: list[int] = []
        sink = SlowSink(observed)
        bus = ResearchEventBus(sink, max_pending=4)
        sink.bus = bus
        run_id = uuid4()
        drafts = [draft(run_id) for _ in range(40)]
        for d in drafts:
            await bus.wait_for_capacity()
            bus.enqueue(d)
        await asyncio.wait_for(bus.flush(run_id), 10)
        assert max(observed) <= 4
        assert [sink.events[d.event_id].sequence for d in drafts] == list(range(1, 41))
        assert sink.writes == [d.event_id for d in drafts]

    asyncio.run(scenario())


def test_wait_for_capacity_returns_at_once_below_the_limit() -> None:
    async def scenario() -> None:
        bus = ResearchEventBus(MemorySink(), max_pending=1)
        await asyncio.wait_for(bus.wait_for_capacity(), 0.5)
        assert bus.pending == 0

    asyncio.run(scenario())


def test_a_cancelled_waiter_leaves_the_queue_working() -> None:
    async def scenario() -> None:
        sink = GatedSink()
        bus = ResearchEventBus(sink, max_pending=1)
        run_id = uuid4()
        first, second = draft(run_id), draft(run_id)
        bus.enqueue(first)
        bus.enqueue(second)
        waiting = asyncio.ensure_future(bus.publish(draft(run_id)))
        await asyncio.to_thread(sink.writing.wait, 2)
        await asyncio.sleep(0.02)
        waiting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiting
        assert bus._room == []
        sink.release.set()
        await asyncio.wait_for(bus.flush(run_id), 2)
        assert sorted(e.sequence for e in sink.events.values()) == [1, 2]
        assert (await asyncio.wait_for(bus.publish(draft(run_id)), 2)).sequence == 3

    asyncio.run(scenario())


def test_max_pending_must_be_positive() -> None:
    with pytest.raises(ValueError, match="max_pending"):
        ResearchEventBus(MemorySink(), max_pending=0)


def test_deferred_sink_waits_for_the_bus() -> None:
    async def scenario() -> None:
        sink = GatedSink()
        bus = ResearchEventBus(sink, max_pending=1)
        deferred = DeferredSink(bus)
        run_id = uuid4()
        deferred.append(draft(run_id))
        deferred.append(draft(run_id))
        waiting = asyncio.ensure_future(deferred.wait_for_capacity())
        await asyncio.to_thread(sink.writing.wait, 2)
        await asyncio.sleep(0.02)
        assert not waiting.done()
        sink.release.set()
        await asyncio.wait_for(waiting, 2)
        await asyncio.wait_for(bus.flush(run_id), 2)

    asyncio.run(scenario())
