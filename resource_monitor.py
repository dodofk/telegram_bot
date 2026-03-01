"""Resource monitoring and alerting system."""

import asyncio
import subprocess
import logging
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional, Dict, List
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class AlertConfig:
    """Configuration for resource alerts."""
    # GPU thresholds
    gpu_idle_threshold: int = 20  # Alert if GPU util < this% for idle_duration
    gpu_idle_duration: int = 300  # Seconds of low util before alerting
    gpu_memory_threshold: int = 95  # Alert if GPU memory > this%

    # Disk thresholds
    disk_full_threshold: int = 90  # Alert if disk usage > this%

    # Job thresholds
    stuck_job_threshold: int = 600  # Alert if no log output for this many seconds

    # Alert cooldowns (prevent spam)
    alert_cooldown: int = 1800  # Don't repeat same alert for 30 minutes


class ResourceMonitor:
    """Monitors system resources and sends alerts."""

    def __init__(self, bot, chat_id: int, config: Optional[AlertConfig] = None):
        self.bot = bot
        self.chat_id = chat_id
        self.config = config or AlertConfig()

        # Track state for alerts
        self.last_alert_time: Dict[str, datetime] = {}
        self.gpu_idle_since: Optional[datetime] = None
        self.last_log_size: Dict[str, int] = {}
        self.last_log_mtime: Dict[str, float] = {}

        self.running = False
        self.task: Optional[asyncio.Task] = None

    async def start(self):
        """Start the monitoring loop."""
        if self.running:
            return

        self.running = True
        self.task = asyncio.create_task(self._monitor_loop())
        logger.info("Resource monitor started")

    async def stop(self):
        """Stop the monitoring loop."""
        self.running = False
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
        logger.info("Resource monitor stopped")

    async def _monitor_loop(self):
        """Main monitoring loop."""
        while self.running:
            try:
                await self._check_resources()
            except Exception as e:
                logger.error(f"Error in resource monitor: {e}")

            # Check every 60 seconds
            await asyncio.sleep(60)

    async def _check_resources(self):
        """Check all resources and send alerts if needed."""
        await self._check_gpu()
        await self._check_disk()
        await self._check_jobs()

    async def _check_gpu(self):
        """Check GPU status."""
        try:
            result = subprocess.run(
                ["nvidia-smi",
                 "--query-gpu=utilization.gpu,memory.used,memory.total",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=5
            )

            if result.returncode != 0:
                return

            lines = result.stdout.strip().split("\n")
            for i, line in enumerate(lines):
                parts = [p.strip() for p in line.split(",")]
                if len(parts) >= 3:
                    util = int(parts[0])
                    mem_used = int(parts[1])
                    mem_total = int(parts[2])
                    mem_percent = (mem_used / mem_total) * 100

                    # Check GPU idle
                    if util < self.config.gpu_idle_threshold:
                        if self.gpu_idle_since is None:
                            self.gpu_idle_since = datetime.now()
                        else:
                            idle_duration = (datetime.now() - self.gpu_idle_since).seconds
                            if idle_duration >= self.config.gpu_idle_duration:
                                await self._send_alert(
                                    "gpu_idle",
                                    f"⚠️ **GPU {i} Idle Alert**\n\n"
                                    f"Utilization: {util}% for {idle_duration//60} minutes\n\n"
                                    f"Your GPU has been idle. Check if:\n"
                                    f"• Experiment crashed\n"
                                    f"• Data loading is bottleneck\n"
                                    f"• Job finished without notification"
                                )
                    else:
                        self.gpu_idle_since = None

                    # Check GPU memory
                    if mem_percent > self.config.gpu_memory_threshold:
                        await self._send_alert(
                            f"gpu_memory_{i}",
                            f"🚨 **GPU {i} Memory Alert**\n\n"
                            f"Memory: {mem_used}/{mem_total} MB ({mem_percent:.1f}%)\n\n"
                            f"Risk of OOM! Consider:\n"
                            f"• Reducing batch size\n"
                            f"• Using gradient accumulation\n"
                            f"• Clearing cache with `torch.cuda.empty_cache()`"
                        )

        except Exception as e:
            logger.error(f"GPU check failed: {e}")

    async def _check_disk(self):
        """Check disk space."""
        try:
            result = subprocess.run(
                ["df", "-h", "."],
                capture_output=True, text=True
            )

            lines = result.stdout.strip().split("\n")
            if len(lines) >= 2:
                parts = lines[1].split()
                if len(parts) >= 5:
                    usage_percent = int(parts[4].replace('%', ''))
                    available = parts[3]

                    if usage_percent > self.config.disk_full_threshold:
                        await self._send_alert(
                            "disk_full",
                            f"💾 **Disk Space Alert**\n\n"
                            f"Usage: {usage_percent}%\n"
                            f"Available: {available}\n\n"
                            f"Risk of running out of space! Consider:\n"
                            f"• Clearing old logs: `rm data/logs/exp_*.log`\n"
                            f"• Removing old checkpoints\n"
                            f"• Use /queue to see completed experiments"
                        )

        except Exception as e:
            logger.error(f"Disk check failed: {e}")

    async def _check_jobs(self):
        """Check if running jobs are making progress."""
        from experiment_queue import ExperimentQueue

        queue = ExperimentQueue()
        if not queue.running_job:
            return

        job = queue.jobs.get(queue.running_job)
        if not job or not job.log_file:
            return

        log_path = Path(job.log_file)
        if not log_path.exists():
            return

        try:
            current_size = log_path.stat().st_size
            current_mtime = log_path.stat().st_mtime

            job_id = job.id

            # Check if log has grown
            if job_id in self.last_log_size:
                last_size = self.last_log_size[job_id]
                last_mtime = self.last_log_mtime[job_id]

                if current_size == last_size:
                    # Log hasn't grown
                    time_since_change = datetime.now().timestamp() - last_mtime
                    if time_since_change > self.config.stuck_job_threshold:
                        await self._send_alert(
                            f"stuck_job_{job_id}",
                            f"⏸️ **Possible Stuck Job**\n\n"
                            f"Job: {job.name}\n"
                            f"No output for {int(time_since_change//60)} minutes\n\n"
                            f"Possible causes:\n"
                            f"• Job is hanging\n"
                            f"• I/O bottleneck\n"
                            f"• Infinite loop\n\n"
                            f"Use /logs to check, /stop to terminate if needed."
                        )

            self.last_log_size[job_id] = current_size
            self.last_log_mtime[job_id] = current_mtime

        except Exception as e:
            logger.error(f"Job check failed: {e}")

    async def _send_alert(self, alert_key: str, message: str):
        """Send an alert if not in cooldown."""
        now = datetime.now()

        # Check cooldown
        if alert_key in self.last_alert_time:
            time_since_last = (now - self.last_alert_time[alert_key]).seconds
            if time_since_last < self.config.alert_cooldown:
                return  # Still in cooldown

        # Send alert
        try:
            await self.bot.send_message(
                chat_id=self.chat_id,
                text=message,
                parse_mode="Markdown"
            )
            self.last_alert_time[alert_key] = now
            logger.info(f"Alert sent: {alert_key}")
        except Exception as e:
            logger.error(f"Failed to send alert: {e}")


class ResourceMonitorManager:
    """Manages resource monitors for multiple chats."""

    def __init__(self):
        self.monitors: Dict[int, ResourceMonitor] = {}

    def start_monitor(self, chat_id: int, bot):
        """Start monitoring for a chat."""
        if chat_id in self.monitors:
            return

        monitor = ResourceMonitor(bot, chat_id)
        asyncio.create_task(monitor.start())
        self.monitors[chat_id] = monitor

    def stop_monitor(self, chat_id: int):
        """Stop monitoring for a chat."""
        if chat_id in self.monitors:
            asyncio.create_task(self.monitors[chat_id].stop())
            del self.monitors[chat_id]

    def stop_all(self):
        """Stop all monitors."""
        for chat_id in list(self.monitors.keys()):
            self.stop_monitor(chat_id)


# Global manager instance
monitor_manager = ResourceMonitorManager()
