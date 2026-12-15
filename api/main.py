import asyncio
import os
from contextlib import asynccontextmanager
from threading import Event

from dotenv import load_dotenv
from fastapi import FastAPI

load_dotenv()

from api.database import pool
from api.jobs.router import router as jobs_router
from api.kubernetes.controller import run_job_controller_loop
from api.workers.reaper import run_reaper_loop
from api.workers.router import router as workers_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool.open(wait=True)
    stop_event = Event()

    tasks = [
        asyncio.create_task(
            asyncio.to_thread(run_reaper_loop, stop_event, pool)
        ),
    ]

    if os.environ.get("ENABLE_K8S_CONTROLLER", "1") == "1":
        tasks.append(
            asyncio.create_task(
                asyncio.to_thread(run_job_controller_loop, stop_event, pool)
            )
        )

    try:
        yield
    finally:
        stop_event.set()
        await asyncio.gather(*tasks)
        pool.close()


api = FastAPI(lifespan=lifespan)

api.include_router(jobs_router)
api.include_router(workers_router)
