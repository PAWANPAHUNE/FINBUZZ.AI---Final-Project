"""Temporal version of the job: charge, optionally wait for approval, notify."""

import asyncio
import sys
from datetime import timedelta

from temporalio import activity, workflow
from temporalio.client import Client
from temporalio.common import RetryPolicy
from temporalio.worker import Worker

with workflow.unsafe.imports_passed_through():
    import effects

QUEUE = "e2"


@activity.defn
async def call_provider(key: str, hold: float, fail_times: int) -> str:
    effects.apply(key, fail_times)
    await asyncio.sleep(hold)  # the effect has happened but the step is not yet recorded
    return key


@workflow.defn
class Job:
    def __init__(self) -> None:
        self.approved = False

    @workflow.signal
    def approve(self) -> None:
        self.approved = True

    @workflow.run
    async def run(self, spec: dict) -> str:
        options = {
            "start_to_close_timeout": timedelta(seconds=spec["step_timeout"]),
            "retry_policy": RetryPolicy(initial_interval=timedelta(seconds=0.2)),
        }
        await workflow.execute_activity(
            call_provider,
            args=[f"{spec['id']}:charge", spec["hold"], spec["fail_times"]],
            **options,
        )
        if spec["approval"]:
            await workflow.wait_condition(lambda: self.approved)
        await workflow.execute_activity(
            call_provider, args=[f"{spec['id']}:notify", 0, 0], **options
        )
        return "done"


async def serve(address: str) -> None:
    client = await Client.connect(address)
    async with Worker(client, task_queue=QUEUE, workflows=[Job], activities=[call_provider]):
        print("ready", flush=True)
        await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(serve(sys.argv[1]))
