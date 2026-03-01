"""Job monitoring and notification system."""

import os
import re
import asyncio
import subprocess
from pathlib import Path
from datetime import datetime
from typing import Optional

from experiment_queue import ExperimentQueue, JobStatus


class JobMonitor:
    """Monitors running experiments and sends notifications."""

    def __init__(self, queue: ExperimentQueue):
        self.queue = queue
        self.monitors = {}  # job_id -> task

    async def monitor_job(
        self,
        chat_id: int,
        job_id: str,
        process: subprocess.Popen,
        log_fh,
        bot
    ):
        """Monitor a job and send updates."""
        job = self.queue.jobs.get(job_id)
        if not job:
            return

        last_progress_update = datetime.now()
        progress_interval = 120  # Seconds between progress updates

        metrics_history = []

        while process.poll() is None:
            await asyncio.sleep(10)

            # Check for progress update
            elapsed = (datetime.now() - last_progress_update).seconds
            if elapsed > progress_interval:
                try:
                    update_text = self._build_progress_update(job, metrics_history)
                    if update_text:
                        await bot.send_message(
                            chat_id=chat_id,
                            text=update_text,
                            parse_mode="Markdown"
                        )
                except Exception as e:
                    print(f"Failed to send progress update: {e}")

                last_progress_update = datetime.now()

        # Job finished
        return_code = process.returncode
        log_fh.close()

        success = return_code == 0
        error_msg = None if success else f"Exit code: {return_code}"

        self.queue.complete_job(job_id, success=success, error=error_msg)

        # Send completion notification
        await self._send_completion(bot, chat_id, job, success)

    def _build_progress_update(self, job, metrics_history: list) -> Optional[str]:
        """Build progress update message from logs."""
        if not Path(job.log_file).exists():
            return None

        try:
            # Read last 30 lines
            result = subprocess.run(
                ["tail", "-n", "30", job.log_file],
                capture_output=True,
                text=True,
                timeout=5
            )
            logs = result.stdout

            # Extract metrics
            metrics = []

            # Common DL training patterns
            patterns = [
                (r'epoch[=:\s]*(\d+)[/\\]?(\d*)', 'Epoch'),
                (r'loss[=:\s]*([\d.]+)', 'Loss'),
                (r'accuracy[=:\s]*([\d.]+)', 'Acc'),
                (r'lr[=:\s]*([\d.e-]+)', 'LR'),
                (r'step[=:\s]*(\d+)', 'Step'),
                (r'iter[=:\s]*(\d+)', 'Iter'),
            ]

            for line in logs.split("\n")[-15:]:
                for pattern, label in patterns:
                    matches = re.findall(pattern, line.lower())
                    if matches:
                        value = matches[-1]
                        if isinstance(value, tuple):
                            value = value[0]
                        metrics.append(f"{label}: {value}")

            if metrics:
                # Remove duplicates while preserving order
                seen = set()
                unique_metrics = []
                for m in metrics:
                    key = m.split(":")[0]
                    if key not in seen:
                        seen.add(key)
                        unique_metrics.append(m)

                # Calculate runtime
                if job.started_at:
                    start = datetime.fromisoformat(job.started_at)
                    elapsed = datetime.now() - start
                    runtime = f"{elapsed.seconds // 3600}h {(elapsed.seconds // 60) % 60}m"
                else:
                    runtime = "unknown"

                return (
                    f"📊 **{job.name}**\n"
                    f"⏱️ Runtime: {runtime}\n"
                    f"📈 {', '.join(unique_metrics[:5])}"
                )

        except Exception as e:
            print(f"Error building progress update: {e}")

        return None

    async def _send_completion(self, bot, chat_id: int, job, success: bool):
        """Send job completion notification."""
        icon = "✅" if success else "❌"
        status = "completed" if success else "failed"

        # Calculate duration
        duration = self._format_duration(job)

        message = (
            f"{icon} **Experiment {status}**\n\n"
            f"📝 {job.name}\n"
            f"🆔 `{job.id}`\n"
            f"⏱️ Duration: {duration}\n"
        )

        if job.error_message and not success:
            message += f"❌ Error: {job.error_message[:100]}\n"

        message += f"\n📄 `/logs {job.id}`"

        try:
            await bot.send_message(
                chat_id=chat_id,
                text=message,
                parse_mode="Markdown"
            )
        except Exception as e:
            print(f"Failed to send completion: {e}")

        # Check for next job
        next_job = self.queue.get_next_pending()
        if next_job:
            try:
                await bot.send_message(
                    chat_id=chat_id,
                    text=f"⏭️ Next in queue: {next_job.name}\nUse /next to start",
                    parse_mode="Markdown"
                )
            except:
                pass

    def _format_duration(self, job) -> str:
        """Format job duration."""
        if not job.started_at:
            return "N/A"

        start = datetime.fromisoformat(job.started_at)
        end = datetime.fromisoformat(job.completed_at) if job.completed_at else datetime.now()
        delta = end - start

        hours = int(delta.total_seconds() // 3600)
        minutes = int((delta.total_seconds() % 3600) // 60)
        seconds = int(delta.total_seconds() % 60)

        if hours > 0:
            return f"{hours}h {minutes}m"
        elif minutes > 0:
            return f"{minutes}m {seconds}s"
        else:
            return f"{seconds}s"

    def stop_monitoring(self, job_id: str):
        """Stop monitoring a job."""
        if job_id in self.monitors:
            self.monitors[job_id].cancel()
            del self.monitors[job_id]
