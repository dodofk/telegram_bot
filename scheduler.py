"""Job scheduling for delayed experiment execution."""

import asyncio
import json
import logging
import re
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional, Dict, List
from dataclasses import dataclass, asdict

logger = logging.getLogger(__name__)

DATA_DIR = Path(__file__).parent / "data"
DATA_DIR.mkdir(exist_ok=True)
SCHEDULE_FILE = DATA_DIR / "scheduled_jobs.json"


@dataclass
class ScheduledJob:
    """A scheduled experiment job."""
    id: str
    name: str
    command: str
    scheduled_time: datetime
    created_at: datetime
    status: str  # "pending", "running", "completed", "cancelled"
    executed_at: Optional[datetime] = None
    error_message: Optional[str] = None

    def to_dict(self) -> dict:
        data = asdict(self)
        # Convert datetime to ISO format
        for key in ["scheduled_time", "created_at", "executed_at"]:
            if data[key]:
                data[key] = data[key].isoformat() if isinstance(data[key], datetime) else data[key]
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "ScheduledJob":
        # Parse ISO format back to datetime
        for key in ["scheduled_time", "created_at", "executed_at"]:
            if data.get(key):
                if isinstance(data[key], str):
                    data[key] = datetime.fromisoformat(data[key])
        return cls(**data)


class JobScheduler:
    """Schedule experiments to run at specific times."""

    def __init__(self, queue_manager):
        """Initialize with queue manager for execution."""
        self.queue = queue_manager
        self.scheduled_jobs: Dict[str, ScheduledJob] = {}
        self.running = False
        self.task: Optional[asyncio.Task] = None
        self.load()

    def load(self):
        """Load scheduled jobs from disk."""
        if SCHEDULE_FILE.exists():
            try:
                data = json.loads(SCHEDULE_FILE.read_text())
                self.scheduled_jobs = {
                    k: ScheduledJob.from_dict(v)
                    for k, v in data.get("jobs", {}).items()
                }
            except Exception as e:
                logger.error(f"Failed to load scheduled jobs: {e}")

    def save(self):
        """Save scheduled jobs to disk."""
        try:
            data = {
                "jobs": {k: v.to_dict() for k, v in self.scheduled_jobs.items()}
            }
            SCHEDULE_FILE.write_text(json.dumps(data, indent=2))
        except Exception as e:
            logger.error(f"Failed to save scheduled jobs: {e}")

    async def start(self):
        """Start the scheduler loop."""
        if self.running:
            return

        self.running = True
        self.task = asyncio.create_task(self._scheduler_loop())
        logger.info("Job scheduler started")

    async def stop(self):
        """Stop the scheduler loop."""
        self.running = False
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
        logger.info("Job scheduler stopped")

    async def _scheduler_loop(self):
        """Main scheduler loop - check every minute."""
        while self.running:
            try:
                await self._check_and_run_jobs()
            except Exception as e:
                logger.error(f"Error in scheduler loop: {e}")

            await asyncio.sleep(60)  # Check every minute

    async def _check_and_run_jobs(self):
        """Check for jobs that should run now."""
        now = datetime.now()

        for job_id, job in list(self.scheduled_jobs.items()):
            if job.status != "pending":
                continue

            if job.scheduled_time <= now:
                # Time to run this job
                logger.info(f"Executing scheduled job: {job.name}")

                # Add to experiment queue
                from experiment_queue import ExperimentQueue
                queue = ExperimentQueue()
                queue.add_job(job.name, job.command)

                job.status = "completed"
                job.executed_at = now
                self.save()

    def schedule_job(
        self,
        name: str,
        command: str,
        schedule_time: datetime,
    ) -> str:
        """Schedule a new job."""
        job_id = f"sched_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

        job = ScheduledJob(
            id=job_id,
            name=name,
            command=command,
            scheduled_time=schedule_time,
            created_at=datetime.now(),
            status="pending",
        )

        self.scheduled_jobs[job_id] = job
        self.save()

        # Start scheduler if not running
        if not self.running:
            asyncio.create_task(self.start())

        return job_id

    def cancel_job(self, job_id: str) -> bool:
        """Cancel a scheduled job."""
        if job_id in self.scheduled_jobs:
            if self.scheduled_jobs[job_id].status == "pending":
                self.scheduled_jobs[job_id].status = "cancelled"
                self.save()
                return True
        return False

    def get_pending_jobs(self) -> List[ScheduledJob]:
        """Get all pending jobs sorted by scheduled time."""
        pending = [
            job for job in self.scheduled_jobs.values()
            if job.status == "pending"
        ]
        pending.sort(key=lambda x: x.scheduled_time)
        return pending

    def get_all_jobs(self) -> List[ScheduledJob]:
        """Get all jobs sorted by creation time."""
        jobs = list(self.scheduled_jobs.values())
        jobs.sort(key=lambda x: x.created_at, reverse=True)
        return jobs

    @staticmethod
    def parse_time(time_str: str) -> Optional[datetime]:
        """
        Parse various time formats into datetime.

        Supported formats:
        - "2am", "14:00", "2:00pm"
        - "in 30 minutes", "in 2 hours"
        - "tomorrow 9am"
        - "2024-03-01 14:00"
        """
        now = datetime.now()
        time_str = time_str.strip().lower()

        # Try "in X minutes/hours"
        relative_match = re.match(
            r'in\s+(\d+)\s+(minute|minutes|min|hour|hours|hr|hrs)',
            time_str
        )
        if relative_match:
            amount = int(relative_match.group(1))
            unit = relative_match.group(2)
            if unit in ['minute', 'minutes', 'min']:
                return now + timedelta(minutes=amount)
            else:
                return now + timedelta(hours=amount)

        # Try "tomorrow TIME"
        if time_str.startswith('tomorrow'):
            time_part = time_str.replace('tomorrow', '').strip()
            tomorrow = now + timedelta(days=1)
            parsed_time = JobScheduler._parse_time_only(time_part)
            if parsed_time:
                return tomorrow.replace(
                    hour=parsed_time.hour,
                    minute=parsed_time.minute,
                    second=0,
                    microsecond=0
                )

        # Try ISO format
        try:
            return datetime.fromisoformat(time_str)
        except ValueError:
            pass

        # Try time only (assumes today, or tomorrow if time already passed)
        parsed_time = JobScheduler._parse_time_only(time_str)
        if parsed_time:
            scheduled = now.replace(
                hour=parsed_time.hour,
                minute=parsed_time.minute,
                second=0,
                microsecond=0
            )
            # If time already passed today, schedule for tomorrow
            if scheduled <= now:
                scheduled += timedelta(days=1)
            return scheduled

        return None

    @staticmethod
    def _parse_time_only(time_str: str) -> Optional[datetime]:
        """Parse time-only strings like '2am', '14:00', '2:30pm'."""
        time_str = time_str.strip().lower()

        # Remove spaces
        time_str = time_str.replace(' ', '')

        # Try 12-hour format: 2am, 2:30pm
        match = re.match(r'(\d{1,2})(:(\d{2}))?(am|pm)', time_str)
        if match:
            hour = int(match.group(1))
            minute = int(match.group(3)) if match.group(3) else 0
            period = match.group(4)

            if period == 'pm' and hour != 12:
                hour += 12
            elif period == 'am' and hour == 12:
                hour = 0

            try:
                return datetime.now().replace(hour=hour, minute=minute)
            except ValueError:
                pass

        # Try 24-hour format: 14:00, 9:30
        match = re.match(r'(\d{1,2}):(\d{2})', time_str)
        if match:
            hour = int(match.group(1))
            minute = int(match.group(2))
            try:
                return datetime.now().replace(hour=hour, minute=minute)
            except ValueError:
                pass

        return None

    def format_schedule_list(self, jobs: List[ScheduledJob], max_items: int = 10) -> str:
        """Format scheduled jobs for display."""
        if not jobs:
            return "📅 No scheduled jobs."

        lines = [f"📅 **Scheduled Jobs ({len(jobs)})**\n"]

        for i, job in enumerate(jobs[:max_items], 1):
            status_emoji = {
                "pending": "⏳",
                "running": "▶️",
                "completed": "✅",
                "cancelled": "❌",
            }.get(job.status, "❓")

            time_str = job.scheduled_time.strftime("%m-%d %H:%M")
            time_until = self._format_time_until(job.scheduled_time)

            lines.append(
                f"{i}. {status_emoji} **{job.name}**\n"
                f"   📅 {time_str} ({time_until})\n"
                f"   🔧 `{job.command[:50]}{'...' if len(job.command) > 50 else ''}`"
            )

        if len(jobs) > max_items:
            lines.append(f"\n... and {len(jobs) - max_items} more")

        return "\n".join(lines)

    @staticmethod
    def _format_time_until(scheduled: datetime) -> str:
        """Format time until scheduled execution."""
        now = datetime.now()
        diff = scheduled - now

        if diff.total_seconds() < 0:
            return "overdue"

        days = diff.days
        hours, remainder = divmod(diff.seconds, 3600)
        minutes = remainder // 60

        if days > 0:
            return f"in {days}d {hours}h"
        elif hours > 0:
            return f"in {hours}h {minutes}m"
        else:
            return f"in {minutes}m"


# Global scheduler instance (initialized in main)
scheduler: Optional[JobScheduler] = None


def init_scheduler(queue_manager):
    """Initialize the global scheduler."""
    global scheduler
    scheduler = JobScheduler(queue_manager)
    return scheduler
