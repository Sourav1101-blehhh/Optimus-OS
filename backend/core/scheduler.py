"""
scheduler.py — Optimus Proactive Automation Daemon v5.0
=========================================================
Spin up persistently on server init. Queries a persistent state matrix
('data/cron_jobs.json') every 60 seconds to execute automated system evaluation
checks, routine tasks, and push unprompted alerts downstream to the client interface.
"""
import asyncio
import json
import logging
import os
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

logger = logging.getLogger("OptimusScheduler")

class ProactiveScheduler:
    def __init__(self):
        self.scheduler = AsyncIOScheduler()
        self.jobs_file = os.path.join(os.path.dirname(__file__), "..", "..", "data", "cron_jobs.json")
        # Ensure data directory exists
        os.makedirs(os.path.dirname(self.jobs_file), exist_ok=True)
        self._init_jobs_file()
        self._broadcast_fn = None
        self._listeners_fn = None
        # Jobs added in code (not from cron_jobs.json) that sync must keep.
        self._protected_ids = {"proactive_email_check"}

    def register_broadcast_fn(self, fn, listeners_fn=None):
        """Called once from main.py after all modules are loaded."""
        self._broadcast_fn = fn
        self._listeners_fn = listeners_fn

    def has_listeners(self) -> bool:
        return bool(self._listeners_fn and self._listeners_fn())

    async def broadcast(self, payload: dict) -> None:
        if self._broadcast_fn:
            await self._broadcast_fn(payload)

    def _init_jobs_file(self):
        if not os.path.exists(self.jobs_file):
            default_jobs = [
                {
                    "id": "system_health_check",
                    "interval_seconds": 3600,
                    "action": "system_vitals",
                    "enabled": True
                }
            ]
            with open(self.jobs_file, "w") as f:
                json.dump(default_jobs, f, indent=4)

    async def _execute_job(self, job_def: dict):
        """
        Dynamically executes a plugin based on cron definitions.
        If it yields an alert, broadcasts it to all active websockets.
        """
        if not job_def.get("enabled", False):
            return

        action = job_def.get("action")
        logger.info(f"Proactive Scheduler: Executing routine task '{job_def.get('id')}' -> plugin: {action}")
        
        import backend.core.plugin_manager
        plugin_manager = backend.core.plugin_manager.plugin_manager
        
        try:
            # Scheduled jobs are never pre-approved: anything that needs the
            # user's OK just reports back that it is waiting for approval.
            result = await plugin_manager.execute_async(
                action, {"command": "Proactive automated check", "query": "", "proactive": True}
            )
            
            # If the result suggests a critical state (e.g. CPU > 90%), we push an unprompted alert.
            if isinstance(result, str) and result.startswith("__PROACTIVE_ALERT__:"):
                alert_message = result[len("__PROACTIVE_ALERT__:"):]
                payload = {
                    "type": "chat",
                    "data": f"[PROACTIVE ALERT] Routine '{job_def.get('id')}' executed.\n\n{alert_message}"
                }
                await self.broadcast(payload)
                
        except Exception as e:
            logger.error(f"Proactive job '{job_def.get('id')}' failed: {e}")

    def sync_jobs_from_disk(self):
        """Reads cron_jobs.json and syncs them into APScheduler."""
        try:
            with open(self.jobs_file, "r") as f:
                jobs = json.load(f)
                
            active_ids = set()
            for job in jobs:
                if job.get("enabled", False):
                    job_id = job.get("id")
                    active_ids.add(job_id)
                    
                    existing = self.scheduler.get_job(job_id)
                    new_seconds = job.get("interval_seconds", 60)
                    
                    if not existing:
                        # Create wrapper inside a helper to capture current job
                        def make_wrapper(j):
                            async def wrapper():
                                await self._execute_job(j)
                            return wrapper
                            
                        self.scheduler.add_job(
                            make_wrapper(job),
                            trigger=IntervalTrigger(seconds=new_seconds),
                            id=job_id
                        )
                    else:
                        if hasattr(existing.trigger, "interval") and existing.trigger.interval.total_seconds() != new_seconds:
                            self.scheduler.reschedule_job(job_id, trigger=IntervalTrigger(seconds=new_seconds))

            # Remove jobs that are no longer active
            for job_obj in list(self.scheduler.get_jobs()):
                if job_obj.id not in active_ids and job_obj.id not in self._protected_ids:
                    self.scheduler.remove_job(job_obj.id)
                    
            logger.info(f"Proactive Scheduler synchronized {len(self.scheduler.get_jobs())} active routines.")
        except Exception as e:
            logger.error(f"Failed to sync jobs from disk: {e}")

    async def poll_matrix_loop(self):
        """Background task that checks the JSON matrix for changes every 60s."""
        while True:
            self.sync_jobs_from_disk()
            await asyncio.sleep(60)

    def start(self):
        self.scheduler.start()
        self.sync_jobs_from_disk()
        try:
            asyncio.get_running_loop().create_task(self.poll_matrix_loop(), name="scheduler_poll")
        except RuntimeError:
            pass

optimus_scheduler = ProactiveScheduler()
