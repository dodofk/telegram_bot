"""Experiment queue management with persistence."""

import json
import uuid
from pathlib import Path
from datetime import datetime
from dataclasses import dataclass, asdict
from typing import Optional, Dict, List
from enum import Enum

DATA_DIR = Path(__file__).parent / "data"
DATA_DIR.mkdir(exist_ok=True)
QUEUE_FILE = DATA_DIR / "queue.json"


class JobStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class ExperimentJob:
    id: str
    name: str
    command: str
    status: str
    created_at: str
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    log_file: Optional[str] = None
    pid: Optional[int] = None
    error_message: Optional[str] = None
    workspace: Optional[str] = None  # Working directory

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "ExperimentJob":
        return cls(**data)


class ExperimentQueue:
    """Manages experiment queue with file persistence."""

    def __init__(self):
        self.jobs: Dict[str, ExperimentJob] = {}
        self.running_job: Optional[str] = None
        self.load()

    def load(self):
        """Load queue from disk."""
        if QUEUE_FILE.exists():
            try:
                data = json.loads(QUEUE_FILE.read_text())
                self.jobs = {
                    k: ExperimentJob.from_dict(v)
                    for k, v in data.get("jobs", {}).items()
                }
                self.running_job = data.get("running_job")
            except Exception as e:
                print(f"Failed to load queue: {e}")

    def save(self):
        """Save queue to disk."""
        data = {
            "jobs": {k: v.to_dict() for k, v in self.jobs.items()},
            "running_job": self.running_job
        }
        QUEUE_FILE.write_text(json.dumps(data, indent=2))

    def add_job(self, name: str, command: str, workspace: Optional[str] = None) -> str:
        """Add a new experiment to the queue."""
        job_id = f"exp_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:4]}"

        log_file = DATA_DIR / "logs" / f"{job_id}.log"
        log_file.parent.mkdir(exist_ok=True)

        job = ExperimentJob(
            id=job_id,
            name=name,
            command=command,
            status=JobStatus.PENDING.value,
            created_at=datetime.now().isoformat(),
            log_file=str(log_file),
            workspace=workspace or str(Path.cwd())
        )

        self.jobs[job_id] = job
        self.save()
        return job_id

    def get_next_pending(self) -> Optional[ExperimentJob]:
        """Get next pending job in order."""
        pending = [
            j for j in self.jobs.values()
            if j.status == JobStatus.PENDING.value
        ]
        if not pending:
            return None
        # Sort by creation time
        pending.sort(key=lambda x: x.created_at)
        return pending[0]

    def start_job(self, job_id: str) -> bool:
        """Mark job as running."""
        if job_id not in self.jobs:
            return False

        self.jobs[job_id].status = JobStatus.RUNNING.value
        self.jobs[job_id].started_at = datetime.now().isoformat()
        self.running_job = job_id
        self.save()
        return True

    def complete_job(self, job_id: str, success: bool = True, error: Optional[str] = None):
        """Mark job as completed or failed."""
        if job_id not in self.jobs:
            return

        status = JobStatus.COMPLETED.value if success else JobStatus.FAILED.value
        self.jobs[job_id].status = status
        self.jobs[job_id].completed_at = datetime.now().isoformat()
        if error:
            self.jobs[job_id].error_message = error

        if self.running_job == job_id:
            self.running_job = None

        self.save()

    def cancel_job(self, job_id: str):
        """Mark job as cancelled."""
        if job_id in self.jobs:
            self.jobs[job_id].status = JobStatus.CANCELLED.value
            self.jobs[job_id].completed_at = datetime.now().isoformat()

            if self.running_job == job_id:
                self.running_job = None

            self.save()

    def get_job(self, job_id: str) -> Optional[ExperimentJob]:
        """Get job by ID."""
        return self.jobs.get(job_id)

    def remove_job(self, job_id: str) -> bool:
        """Remove job from queue."""
        if job_id in self.jobs:
            del self.jobs[job_id]
            if self.running_job == job_id:
                self.running_job = None
            self.save()
            return True
        return False

    def clear_completed(self):
        """Remove all completed/failed/cancelled jobs."""
        to_remove = [
            k for k, j in self.jobs.items()
            if j.status in [JobStatus.COMPLETED.value, JobStatus.FAILED.value, JobStatus.CANCELLED.value]
        ]
        for k in to_remove:
            del self.jobs[k]
        self.save()

    def get_status_text(self) -> str:
        """Get formatted status summary."""
        if not self.jobs:
            return "📭 Queue is empty"

        lines = ["📋 Experiment Queue\n"]

        # Running
        if self.running_job and self.running_job in self.jobs:
            job = self.jobs[self.running_job]
            lines.append(f"▶️ **Running:** {job.name}")
            lines.append(f"   `{job.id}`")
            if job.started_at:
                start = datetime.fromisoformat(job.started_at)
                elapsed = datetime.now() - start
                lines.append(f"   ⏱️ {elapsed.seconds // 60}m {elapsed.seconds % 60}s")
            lines.append("")

        # Pending
        pending = [j for j in self.jobs.values() if j.status == JobStatus.PENDING.value]
        if pending:
            lines.append(f"⏳ **Pending ({len(pending)}):**")
            for job in pending[:5]:
                lines.append(f"   • {job.name}")
            if len(pending) > 5:
                lines.append(f"   ... and {len(pending) - 5} more")
            lines.append("")

        # Recent completed
        completed = [
            j for j in self.jobs.values()
            if j.status in [JobStatus.COMPLETED.value, JobStatus.FAILED.value]
        ]
        completed.sort(key=lambda x: x.completed_at or "", reverse=True)

        if completed[:3]:
            lines.append("**Recent:**")
            for job in completed[:3]:
                icon = "✅" if job.status == JobStatus.COMPLETED.value else "❌"
                lines.append(f"   {icon} {job.name}")

        return "\n".join(lines)

    def get_all_jobs(self) -> List[ExperimentJob]:
        """Get all jobs sorted by creation time."""
        return sorted(self.jobs.values(), key=lambda x: x.created_at)
