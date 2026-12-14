"""Tests for chat-priority access to the shared model generation slot."""

import asyncio
import unittest

from app.chat.engine import _GenerationCoordinator


class GenerationCoordinatorTests(unittest.IsolatedAsyncioTestCase):
    async def test_waiting_chat_takes_priority_over_waiting_maintenance(self):
        coordinator = _GenerationCoordinator()
        active_started = asyncio.Event()
        release_active = asyncio.Event()
        order = []

        async def active_chat():
            async with coordinator.chat_slot():
                order.append("active")
                active_started.set()
                await release_active.wait()

        async def background():
            async with coordinator.maintenance_slot():
                order.append("maintenance")

        async def waiting_chat():
            async with coordinator.chat_slot():
                order.append("chat")

        active_task = asyncio.create_task(active_chat())
        await active_started.wait()

        maintenance_task = asyncio.create_task(background())
        await asyncio.sleep(0)
        chat_task = asyncio.create_task(waiting_chat())
        await asyncio.sleep(0)

        release_active.set()
        await asyncio.gather(
            active_task,
            maintenance_task,
            chat_task,
        )

        self.assertEqual(order, ["active", "chat", "maintenance"])

    async def test_cancelled_chat_waiter_does_not_block_maintenance(self):
        coordinator = _GenerationCoordinator()
        active_started = asyncio.Event()
        release_active = asyncio.Event()
        maintenance_started = asyncio.Event()

        async def active_chat():
            async with coordinator.chat_slot():
                active_started.set()
                await release_active.wait()

        async def waiting_chat():
            async with coordinator.chat_slot():
                self.fail("Cancelled chat waiter must not acquire the slot.")

        async def background():
            async with coordinator.maintenance_slot():
                maintenance_started.set()

        active_task = asyncio.create_task(active_chat())
        await active_started.wait()
        chat_task = asyncio.create_task(waiting_chat())
        await asyncio.sleep(0)
        chat_task.cancel()

        with self.assertRaises(asyncio.CancelledError):
            await chat_task

        release_active.set()
        maintenance_task = asyncio.create_task(background())
        await asyncio.wait_for(maintenance_started.wait(), timeout=1)
        await asyncio.gather(active_task, maintenance_task)

        self.assertEqual(coordinator._chat_waiters, 0)


if __name__ == "__main__":
    unittest.main()
