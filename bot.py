#!/usr/bin/env python3
"""
Telegram Bot for Remote AI Experiment Control
Mobile interface to manage deep learning experiments with AI agent integration.
"""

import os
import sys
import json
import asyncio
import logging
import subprocess
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, Any, List

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

from experiment_queue import ExperimentQueue, JobStatus
from ai_agent import AIAgent
from monitor import JobMonitor
from resource_monitor import ResourceMonitor, ResourceMonitorManager, AlertConfig
from checkpoint_manager import CheckpointManager
from scheduler import init_scheduler, JobScheduler
from template_manager import template_manager

# Setup logging
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Data directory
DATA_DIR = Path(__file__).parent / "data"
DATA_DIR.mkdir(exist_ok=True)

# Environment configuration
ENV_CONFIG_FILE = DATA_DIR / "env_config.json"

def load_env_config():
    """Load environment configuration."""
    if ENV_CONFIG_FILE.exists():
        try:
            return json.loads(ENV_CONFIG_FILE.read_text())
        except:
            pass
    return {
        "activate_cmd": "",  # e.g., "source .venv/bin/activate && " or "uv run --active "
        "default_python": "python3",
        "working_dir": str(Path.cwd())
    }

def save_env_config(config):
    """Save environment configuration."""
    ENV_CONFIG_FILE.write_text(json.dumps(config, indent=2))

def get_command_with_env(command: str) -> str:
    """Prepend environment activation to command if configured."""
    config = load_env_config()
    activate_cmd = config.get("activate_cmd", "")

    if activate_cmd and not command.startswith("uv ") and not command.startswith("conda "):
        # Don't double-activate if command already has uv/conda
        return activate_cmd + command
    return command

# Global instances
queue = ExperimentQueue()
monitor = JobMonitor(queue)
resource_monitor_mgr = ResourceMonitorManager()

# Chat mode storage: user_id -> bool (in chat mode)
chat_modes = {}

# Conversation context: user_id -> list of messages
conversation_context = {}

# Resource monitoring enabled per chat
resource_monitoring_enabled = {}


# ============== Command Handlers ==============

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Send welcome message."""
    welcome_text = """🤖 **AI Experiment Controller**

Control your DL experiments from anywhere!

**Commands:**
/queue - View experiment queue
/status - System status
/run `<cmd>` - Add experiment
/next - Start next experiment
/stop - Stop current job
/logs [id] - View logs
/checkpoints - **Manage checkpoints** 📦
/schedule - **Schedule experiments** 📅
/chat - **Talk to AI agent** 💬
/ai `<query>` - Quick AI query
/monitor - **Resource alerts** 🔔

**Or just tell me what to do:
• "Run baseline training"
• "Check GPU usage"
• "What's the status?"

💡 **Tip:** Use /monitor to enable alerts for GPU idle, disk full, stuck jobs
"""
    await update.message.reply_text(welcome_text, parse_mode="Markdown")



async def queue_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show experiment queue."""
    status = queue.get_status_text()

    keyboard = [
        [InlineKeyboardButton("▶️ Run Next", callback_data="run_next")],
        [InlineKeyboardButton("🔄 Refresh", callback_data="refresh_status")],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await update.message.reply_text(
        status, parse_mode="Markdown", reply_markup=reply_markup
    )


async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show detailed status."""
    # GPU info
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total",
             "--format=csv,noheader"],
            capture_output=True, text=True, timeout=5
        )
        gpu_lines = []
        for i, line in enumerate(result.stdout.strip().split("\n")):
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 4:
                gpu_lines.append(f"🎮 GPU {i}: {parts[1]} util, {parts[2]}/{parts[3]} mem")
        gpu_text = "\n".join(gpu_lines) if gpu_lines else "🎮 GPU: n/a"
    except:
        gpu_text = "🎮 GPU: not available"

    # Running job
    if queue.running_job:
        job = queue.jobs[queue.running_job]
        job_text = f"▶️ **Running:** {job.name}\n   PID: {job.pid or 'N/A'}"
    else:
        job_text = "⏸️ No experiment running"

    # Disk usage
    try:
        df = subprocess.run(["df", "-h", "."], capture_output=True, text=True)
        disk_line = df.stdout.strip().split("\n")[1]
        disk_parts = disk_line.split()
        disk_text = f"💾 Disk: {disk_parts[3]} free ({disk_parts[4]} used)"
    except:
        disk_text = "💾 Disk: unknown"

    status_text = f"{gpu_text}\n\n{job_text}\n\n{disk_text}\n\n{queue.get_status_text()}"
    await update.message.reply_text(status_text, parse_mode="Markdown")


async def run_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Add experiment to queue."""
    if not context.args:
        await update.message.reply_text(
            "Usage: /run `<command>`\n\n"
            "Examples:\n"
            "• `/run python train.py --epochs 100`\n"
            "• `/run bash scripts/train.sh`\n"
            "• `/run baseline with batch 32` (AI will interpret)"
        )
        return

    command = " ".join(context.args)

    # Check if it looks like a command or natural language
    is_command = any(command.startswith(x) for x in ["python", "bash", "sh", "./", "cd", "uv"])

    if not is_command:
        await update.message.reply_text("🤔 Interpreting with AI...")
        interpretation = await AIAgent.interpret_request(command)

        if interpretation["action"] == "run_experiment":
            name = interpretation.get("name", command[:30])
            actual_cmd = interpretation.get("command", command)
        else:
            name = command[:30]
            actual_cmd = command
    else:
        name = command[:30]
        actual_cmd = command

    job_id = queue.add_job(name, actual_cmd)

    await update.message.reply_text(
        f"✅ **Added to queue**\n\n"
        f"📝 {name}\n"
        f"🔧 `{actual_cmd}`\n"
        f"🆔 `{job_id}`",
        parse_mode="Markdown"
    )


async def next_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Start next pending experiment."""
    if queue.running_job:
        await update.message.reply_text(
            f"⚠️ Already running: {queue.jobs[queue.running_job].name}\n/stop to interrupt"
        )
        return

    next_job = queue.get_next_pending()
    if not next_job:
        await update.message.reply_text("📭 Queue is empty")
        return

    await update.message.reply_text(f"🚀 Starting: {next_job.name}")

    try:
        log_path = Path(next_job.log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_fh = open(next_job.log_file, "w")

        # Apply environment activation if configured
        full_command = get_command_with_env(next_job.command)

        # Log the actual command being run
        env_config = load_env_config()
        if env_config.get("activate_cmd"):
            logger.info(f"Running with env: {full_command}")

        process = subprocess.Popen(
            full_command,
            shell=True,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            cwd=os.getcwd(),
            preexec_fn=os.setsid  # Create new process group
        )

        queue.jobs[next_job.id].pid = process.pid
        queue.start_job(next_job.id)

        await update.message.reply_text(
            f"✅ Started\n\n"
            f"📝 {next_job.name}\n"
            f"🔢 PID: {process.pid}",
            parse_mode="Markdown"
        )

        # Start monitoring
        asyncio.create_task(monitor.monitor_job(
            update.effective_chat.id, next_job.id, process, log_fh,
            context.bot
        ))

        # Auto-enable resource monitoring if not already enabled
        chat_id = update.effective_chat.id
        if not resource_monitoring_enabled.get(chat_id, False):
            resource_monitoring_enabled[chat_id] = True
            resource_monitor_mgr.start_monitor(chat_id, context.bot)
            await update.message.reply_text(
                "🔔 Auto-enabled resource monitoring for this job.\n"
                "Use `/monitor off` to disable alerts."
            )

    except Exception as e:
        logger.error(f"Failed to start job: {e}")
        queue.complete_job(next_job.id, success=False, error=str(e))
        await update.message.reply_text(f"❌ Failed: {e}")


async def stop_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Stop current experiment."""
    if not queue.running_job:
        await update.message.reply_text("No experiment running")
        return

    job = queue.jobs[queue.running_job]

    if job.pid:
        try:
            # Kill process group
            os.killpg(os.getpgid(job.pid), 15)  # SIGTERM
            await asyncio.sleep(2)

            # Check if still alive
            try:
                os.kill(job.pid, 0)
                os.killpg(os.getpgid(job.pid), 9)  # SIGKILL
            except ProcessLookupError:
                pass  # Already dead

            queue.complete_job(job.id, success=False, error="Stopped by user")
            await update.message.reply_text(f"🛑 Stopped: {job.name}")

        except Exception as e:
            await update.message.reply_text(f"Error: {e}")
    else:
        await update.message.reply_text("No PID found")


async def logs_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """View logs for a job."""
    job_id = context.args[0] if context.args else queue.running_job

    if not job_id:
        await update.message.reply_text("Usage: /logs [job_id]")
        return

    if job_id not in queue.jobs:
        await update.message.reply_text(f"Job {job_id} not found")
        return

    job = queue.jobs[job_id]

    if not Path(job.log_file).exists():
        await update.message.reply_text("No log file yet")
        return

    try:
        result = subprocess.run(
            ["tail", "-n", "40", job.log_file],
            capture_output=True, text=True
        )
        logs = result.stdout.strip()

        # Truncate if too long
        if len(logs) > 3500:
            logs = "..." + logs[-3500:]

        await update.message.reply_text(
            f"📄 **{job.name}**\n\n```\n{logs}\n```",
            parse_mode="Markdown"
        )
    except Exception as e:
        await update.message.reply_text(f"Error: {e}")


async def ai_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Direct AI query."""
    if not context.args:
        await update.message.reply_text(
            "Usage: /ai `<question>`\n\n"
            "Ask the AI for help with experiments."
        )
        return

    query = " ".join(context.args)
    await update.message.reply_text("🤔 Thinking...")

    interpretation = await AIAgent.interpret_request(query)

    response = f"""🤖 **AI Response**

**Action:** {interpretation['action']}
**Description:** {interpretation['description']}"""

    if interpretation.get('command'):
        response += f"\n**Command:** `{interpretation['command']}`"

    keyboard = []
    if interpretation['action'] == 'run_experiment' and interpretation.get('command'):
        cmd = interpretation['command']
        name = interpretation.get('name', cmd[:30])
        keyboard.append([InlineKeyboardButton(
            "➕ Queue This", callback_data=f"queue:{cmd}:{name}"
        )])

    reply_markup = InlineKeyboardMarkup(keyboard) if keyboard else None

    await update.message.reply_text(
        response, parse_mode="Markdown", reply_markup=reply_markup
    )


async def env_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Configure environment settings for experiment execution."""
    args = context.args
    config = load_env_config()

    if not args:
        # Show current config
        activate_cmd = config.get("activate_cmd", "") or "(not set - using system default)"
        working_dir = config.get("working_dir", str(Path.cwd()))

        keyboard = [
            [InlineKeyboardButton("🔧 Set Activation", callback_data="env_set_activate")],
            [InlineKeyboardButton("📁 Set Working Dir", callback_data="env_set_workdir")],
            [InlineKeyboardButton("🗑️ Clear Config", callback_data="env_clear")],
        ]

        await update.message.reply_text(
            f"🔧 **Environment Configuration**\n\n"
            f"**Activation Command:**\n`{activate_cmd}`\n\n"
            f"**Working Directory:**\n`{working_dir}`\n\n"
            f"This command is prepended to all experiment commands.\n\n"
            f"**Examples:**\n"
            f"• `source .venv/bin/activate && `\n"
            f"• `conda activate myenv && `\n"
            f"• `uv run --active `\n\n"
            f"Use `/env set <command>` to configure.",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return

    subcommand = args[0].lower()

    if subcommand == "set" and len(args) >= 2:
        # Set activation command (everything after "set")
        activate_cmd = " ".join(args[1:])

        # Ensure it ends with a separator if not already
        if activate_cmd and not (activate_cmd.endswith("&& ") or activate_cmd.endswith("; ")):
            if not activate_cmd.endswith("&&"):
                activate_cmd += " && "
            else:
                activate_cmd += " "

        config["activate_cmd"] = activate_cmd
        save_env_config(config)

        await update.message.reply_text(
            f"✅ **Environment configured**\n\n"
            f"Activation: `{activate_cmd}`\n\n"
            f"All future commands will run with this environment.\n\n"
            f"**Test it:**\n"
            f"`/run python -c \"import sys; print(sys.executable)\"`",
            parse_mode="Markdown"
        )
        return

    if subcommand == "uv":
        # Quick shortcut for uv
        config["activate_cmd"] = "uv run --active "
        save_env_config(config)

        await update.message.reply_text(
            "✅ **Environment set to `uv run --active`**\n\n"
            "All commands will run with:\n"
            "`uv run --active <your_command>`\n\n"
            "Make sure you're in a directory with a `pyproject.toml` or `.venv`.",
            parse_mode="Markdown"
        )
        return

    if subcommand == "venv" and len(args) >= 2:
        # Set venv path
        venv_path = args[1]
        config["activate_cmd"] = f"source {venv_path}/bin/activate && "
        save_env_config(config)

        await update.message.reply_text(
            f"✅ **Environment set to venv**\n\n"
            f"Activation: `source {venv_path}/bin/activate &&`\n\n"
            f"All commands will run with this virtual environment.",
            parse_mode="Markdown"
        )
        return

    if subcommand == "conda" and len(args) >= 2:
        # Set conda environment
        env_name = args[1]
        config["activate_cmd"] = f"conda activate {env_name} && "
        save_env_config(config)

        await update.message.reply_text(
            f"✅ **Environment set to conda**\n\n"
            f"Activation: `conda activate {env_name} &&`\n\n"
            f"All commands will run with this conda environment.",
            parse_mode="Markdown"
        )
        return

    if subcommand == "clear":
        config["activate_cmd"] = ""
        save_env_config(config)

        await update.message.reply_text(
            "✅ **Environment configuration cleared**\n\n"
            "Commands will now run with system default Python.",
            parse_mode="Markdown"
        )
        return

    if subcommand == "test":
        # Test the environment
        test_cmd = get_command_with_env("python -c \"import sys; print('Python:', sys.executable); print('Version:', sys.version[:50])\"")

        await update.message.reply_text(
            f"🧪 **Testing environment**\n\n"
            f"Command that will be run:\n"
            f"```\n{test_cmd}\n```\n\n"
            f"Use `/run python -c \"import sys; print(sys.executable)\"` to actually test.",
            parse_mode="Markdown"
        )
        return

    # Unknown subcommand - show help
    await update.message.reply_text(
        "🔧 **Environment Configuration**\n\n"
        "Configure how experiments are executed:\n\n"
        "**Quick Setup:**\n"
        "`/env uv` - Use `uv run --active`\n"
        "`/env venv .venv` - Use virtualenv at .venv\n"
        "`/env conda myenv` - Use conda environment\n\n"
        "**Custom:**\n"
        "`/env set source /path/to/activate && `\n"
        "`/env set export MY_VAR=value && `\n\n"
        "**Management:**\n"
        "`/env` - Show current config\n"
        "`/env test` - Preview command\n"
        "`/env clear` - Remove config\n\n"
        "The activation command is prepended to all experiment commands.",
        parse_mode="Markdown"
    )


async def monitor_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Enable/disable resource monitoring alerts."""
    chat_id = update.effective_chat.id
    user_id = update.effective_user.id

    # Check if user provided on/off argument
    args = context.args
    if args and args[0].lower() in ['on', 'enable', 'start']:
        resource_monitoring_enabled[chat_id] = True
        resource_monitor_mgr.start_monitor(chat_id, context.bot)

        await update.message.reply_text(
            "🔔 **Resource Monitoring Enabled**\n\n"
            "You'll receive alerts for:\n"
            "• GPU idle for >5 minutes\n"
            "• GPU memory >95%\n"
            "• Disk space >90%\n"
            "• Jobs stuck (no output for >10 min)\n\n"
            "Use `/monitor off` to disable.",
            parse_mode="Markdown"
        )
        return

    elif args and args[0].lower() in ['off', 'disable', 'stop']:
        resource_monitoring_enabled[chat_id] = False
        resource_monitor_mgr.stop_monitor(chat_id)

        await update.message.reply_text(
            "🔕 **Resource Monitoring Disabled**\n\n"
            "No more resource alerts.\n"
            "Use `/monitor on` to re-enable.",
            parse_mode="Markdown"
        )
        return

    # Show current status
    is_enabled = resource_monitoring_enabled.get(chat_id, False)

    keyboard = [
        [InlineKeyboardButton(
            "🔔 Enable Alerts" if not is_enabled else "🔕 Disable Alerts",
            callback_data="monitor_toggle"
        )],
    ]

    status = "✅ Enabled" if is_enabled else "❌ Disabled"
    await update.message.reply_text(
        f"**Resource Monitoring: {status}**\n\n"
        "When enabled, you'll get automatic alerts for:\n\n"
        "🎮 **GPU Alerts**\n"
        "• Idle GPU (utilization <20% for 5+ min)\n"
        "• High memory usage (>95%)\n\n"
        "💾 **Disk Alerts**\n"
        "• Disk space >90% full\n\n"
        "⏱️ **Job Alerts**\n"
        "• Stuck jobs (no output for 10+ min)\n\n"
        "Alerts have a 30-minute cooldown to prevent spam.",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def checkpoints_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Manage model checkpoints."""
    args = context.args
    cm = CheckpointManager()

    # Handle delete subcommand
    if args and args[0].lower() == "delete":
        if len(args) < 2:
            await update.message.reply_text(
                "Usage: `/checkpoints delete <strategy>`\n\n"
                "Strategies:\n"
                "• `smart` - Keep best, final, and 2 most recent\n"
                "• `keep_epochs 10,20,50` - Keep specific epochs + best/final\n"
                "• `final_only` - Keep only final/best checkpoints\n"
                "• `all_except_last N` - Keep only N most recent\n\n"
                "Add `confirm` at the end to actually delete.",
                parse_mode="Markdown"
            )
            return

        strategy = args[1].lower()
        keep_epochs = None
        keep_last_n = 2
        confirm = False

        # Parse additional arguments
        for arg in args[2:]:
            if arg.lower() == "confirm":
                confirm = True
            elif arg.startswith("keep_epochs"):
                # Extract epochs from format like "10,20,30"
                epoch_str = arg.replace("keep_epochs", "").strip(" =")
                try:
                    keep_epochs = [int(e.strip()) for e in epoch_str.split(",")]
                except:
                    pass
            elif arg.startswith("keep_last"):
                try:
                    keep_last_n = int(arg.split()[-1])
                except:
                    pass

        # Show preview first
        if not confirm:
            preview = cm.get_deletion_preview(
                strategy=strategy,
                keep_epochs=keep_epochs,
                keep_last_n=keep_last_n
            )

            keyboard = [
                [InlineKeyboardButton(
                    "🗑️ Confirm Delete",
                    callback_data=f"ckpt_delete:{strategy}:{','.join(map(str, keep_epochs)) if keep_epochs else ''}:{keep_last_n}"
                )],
                [InlineKeyboardButton("❌ Cancel", callback_data="cancel")],
            ]

            await update.message.reply_text(
                preview,
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
            return

        # Actually delete
        deleted, freed = cm.delete_checkpoints(
            strategy=strategy,
            keep_epochs=keep_epochs,
            keep_last_n=keep_last_n,
            dry_run=False
        )

        await update.message.reply_text(
            f"✅ **Deleted {len(deleted)} checkpoints**\n\n"
            f"Freed: {freed:.1f} MB ({freed/1024:.2f} GB)\n\n"
            f"Deleted files:\n" +
            "\n".join(f"🗑️ `{d}`" for d in deleted[:10]) +
            (f"\n... and {len(deleted) - 10} more" if len(deleted) > 10 else ""),
            parse_mode="Markdown"
        )
        return

    # Handle summary subcommand
    if args and args[0].lower() == "summary":
        summary = cm.get_summary()

        if summary["count"] == 0:
            await update.message.reply_text("📦 No checkpoints found.")
            return

        lines = [
            "📦 **Checkpoint Summary**\n",
            f"Total checkpoints: {summary['count']}",
            f"Total size: {summary['total_size_mb']:.1f} MB ({summary['total_size_gb']:.2f} GB)\n",
            "**By Directory:**",
        ]

        for dir_path, info in summary["by_directory"].items():
            lines.append(f"  📁 `{dir_path}`: {info['count']} files ({info['size_mb']:.1f} MB)")

        if summary["best_checkpoints"]:
            lines.append(f"\n⭐ Best checkpoints: {len(summary['best_checkpoints'])}")

        if summary["final_checkpoints"]:
            lines.append(f"🏁 Final checkpoints: {len(summary['final_checkpoints'])}")

        await update.message.reply_text("\n".join(lines), parse_mode="Markdown")
        return

    # Default: list checkpoints
    pattern = args[0] if args else None
    checkpoints = cm.find_checkpoints(pattern=pattern)

    if not checkpoints:
        await update.message.reply_text(
            "📦 No checkpoints found.\n\n"
            "Searched in: ./, ./checkpoints, ./ckpt, ./models, ./outputs\n\n"
            "You can search with a pattern:\n"
            "`/checkpoints best` - find best checkpoints\n"
            "`/checkpoints epoch_10` - find epoch 10 checkpoints"
        )
        return

    # Show checkpoint list with buttons
    text = cm.format_checkpoint_list(checkpoints[:20])

    keyboard = [
        [InlineKeyboardButton("📊 Summary", callback_data="ckpt_summary")],
        [InlineKeyboardButton("🗑️ Cleanup", callback_data="ckpt_cleanup")],
    ]

    await update.message.reply_text(
        text,
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def schedule_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Schedule experiments for later execution."""
    from scheduler import scheduler

    args = context.args

    if not args:
        # Show scheduled jobs
        if scheduler:
            pending = scheduler.get_pending_jobs()
            text = scheduler.format_schedule_list(pending)
        else:
            text = "📅 No scheduled jobs.\n\nScheduler not initialized."

        await update.message.reply_text(
            text + "\n\n**Usage:**\n"
            "`/schedule 2am python train.py`\n"
            "`/schedule in 30 min python eval.py`\n"
            "`/schedule tomorrow 9am bash run.sh`\n\n"
            "Use `/schedule list` to see all jobs, `/schedule cancel <id>` to cancel.",
            parse_mode="Markdown"
        )
        return

    # Handle list subcommand
    if args[0].lower() in ["list", "jobs", "all"]:
        if scheduler:
            all_jobs = scheduler.get_all_jobs()
            text = scheduler.format_schedule_list(all_jobs)
        else:
            text = "📅 Scheduler not initialized."
        await update.message.reply_text(text, parse_mode="Markdown")
        return

    # Handle cancel subcommand
    if args[0].lower() == "cancel":
        if len(args) < 2:
            await update.message.reply_text(
                "Usage: `/schedule cancel <job_id>`\n\n"
                "Use `/schedule list` to see job IDs."
            )
            return

        job_id = args[1]
        if scheduler and scheduler.cancel_job(job_id):
            await update.message.reply_text(f"✅ Cancelled job: `{job_id}`", parse_mode="Markdown")
        else:
            await update.message.reply_text(f"❌ Could not cancel job: `{job_id}`", parse_mode="Markdown")
        return

    # Parse schedule time and command
    # Format: /schedule <time> <command>
    # Examples:
    # /schedule 2am python train.py
    # /schedule in 30 min python eval.py
    # /schedule tomorrow 9am bash run.sh

    # Try to find where the command starts (after the time)
    time_parts = []
    command_parts = []
    found_time = False

    for i, arg in enumerate(args):
        if not found_time:
            # Try parsing accumulated time parts
            test_time = " ".join(time_parts + [arg])
            parsed = JobScheduler.parse_time(test_time) if hasattr(JobScheduler, 'parse_time') else None

            if parsed or arg.lower() in ["tomorrow", "in"]:
                time_parts.append(arg)
            else:
                # This might be the start of the command
                # Check if we have a valid time parsed so far
                if time_parts:
                    time_str = " ".join(time_parts)
                    parsed = JobScheduler.parse_time(time_str)
                    if parsed:
                        found_time = True
                        command_parts = args[i:]
                        break
                # If no valid time, assume command starts here
                command_parts = args[i:]
                break
        else:
            command_parts.append(arg)

    # Try one more time with accumulated time parts
    if not found_time and time_parts:
        time_str = " ".join(time_parts)
        parsed = JobScheduler.parse_time(time_str)
        if parsed:
            found_time = True

    if not command_parts:
        await update.message.reply_text(
            "❌ Could not parse command.\n\n"
            "Usage: `/schedule <time> <command>`\n\n"
            "Examples:\n"
            "• `/schedule 2am python train.py`\n"
            "• `/schedule in 30 min python eval.py`\n"
            "• `/schedule tomorrow 9am bash run.sh`\n"
            "• `/schedule 14:00 python train.py --lr 1e-4`"
        )
        return

    # Parse the time
    time_str = " ".join(time_parts) if time_parts else args[0]
    scheduled_time = JobScheduler.parse_time(time_str)

    if not scheduled_time:
        await update.message.reply_text(
            f"❌ Could not parse time: `{time_str}`\n\n"
            "Supported formats:\n"
            "• `2am`, `2:30pm`, `14:00`\n"
            "• `in 30 minutes`, `in 2 hours`\n"
            "• `tomorrow 9am`\n"
            "• `2024-03-01 14:00`"
        )
        return

    command = " ".join(command_parts)
    name = command[:40]

    if scheduler:
        job_id = scheduler.schedule_job(name, command, scheduled_time)
        time_until = JobScheduler._format_time_until(scheduled_time)

        await update.message.reply_text(
            f"✅ **Job Scheduled**\n\n"
            f"📝 {name}\n"
            f"📅 {scheduled_time.strftime('%Y-%m-%d %H:%M')} ({time_until})\n"
            f"🆔 `{job_id}`\n\n"
            f"The job will be added to the queue at the scheduled time.",
            parse_mode="Markdown"
        )
    else:
        await update.message.reply_text("❌ Scheduler not initialized.")


async def template_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Manage experiment templates."""
    args = context.args

    if not args:
        # List all templates
        templates = template_manager.list_templates()
        text = template_manager.format_template_list(templates)

        keyboard = [
            [InlineKeyboardButton("➕ Quick Save", callback_data="template_quick_save")],
            [InlineKeyboardButton("📂 By Category", callback_data="template_categories")],
        ]

        await update.message.reply_text(
            text,
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return

    subcommand = args[0].lower()

    # Handle: /template save <name> <command...>
    if subcommand == "save" and len(args) >= 3:
        name = args[1]
        command = " ".join(args[2:])

        # Extract category if specified with @category
        category = "general"
        if "@" in name:
            name, category = name.rsplit("@", 1)

        template = template_manager.add_template(
            name=name,
            command=command,
            category=category
        )

        # Show variable suggestions
        suggestions = template_manager.suggest_variables(command)

        lines = [
            f"✅ **Template saved: `{name}`**",
            f"**Category:** {category}\n",
            f"**Command:**\n```\n{command[:200]}{'...' if len(command) > 200 else ''}\n```"
        ]

        if template.variables:
            lines.append(f"\n**Detected variables:**")
            for var, default in template.variables.items():
                lines.append(f"  • `{var}` = `{default}`" if default else f"  • `{var}`")

        if suggestions:
            lines.append(f"\n💡 **You can override these when running:**")
            for var_name, current_val, desc in suggestions[:5]:
                lines.append(f"  • `{var_name}` ({desc})")

        lines.append(f"\n**Run it:** `/template run {name}`")
        lines.append(f"**With override:** `/template run {name} --device cpu`")

        keyboard = [
            [InlineKeyboardButton(f"▶️ Run {name}", callback_data=f"template_run:{name}")],
            [InlineKeyboardButton("📝 Edit", callback_data=f"template_edit:{name}")],
        ]

        await update.message.reply_text(
            "\n".join(lines),
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return

    # Handle: /template run <name> [overrides...]
    if subcommand == "run" and len(args) >= 2:
        name = args[1]
        template = template_manager.get_template(name)

        if not template:
            await update.message.reply_text(
                f"❌ Template `{name}` not found.\n\n"
                f"Use `/template` to see available templates."
            )
            return

        # Parse overrides from remaining args
        overrides = template_manager.parse_overrides(args[2:])

        # Render the command
        rendered_command = template_manager.render_template(name, overrides)

        # Show preview
        lines = [
            f"📋 **Template: `{name}`**\n",
            f"**Rendered command:**\n```\n{rendered_command[:400]}{'...' if len(rendered_command) > 400 else ''}\n```"
        ]

        if overrides:
            lines.append(f"\n**Applied overrides:**")
            for key, value in overrides.items():
                lines.append(f"  • `{key}` = `{value}`")

        keyboard = [
            [InlineKeyboardButton("➕ Queue It", callback_data=f"template_queue:{name}:{json.dumps(overrides)}")],
            [InlineKeyboardButton("✏️ Edit Overrides", callback_data=f"template_edit_run:{name}")],
        ]

        await update.message.reply_text(
            "\n".join(lines),
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return

    # Handle: /template show <name>
    if subcommand in ["show", "view", "info"] and len(args) >= 2:
        name = args[1]
        template = template_manager.get_template(name)

        if not template:
            await update.message.reply_text(f"❌ Template `{name}` not found.")
            return

        text = template_manager.format_template_detail(template)

        keyboard = [
            [InlineKeyboardButton("▶️ Run", callback_data=f"template_run:{name}")],
            [InlineKeyboardButton("🗑️ Delete", callback_data=f"template_delete:{name}")],
        ]

        await update.message.reply_text(
            text,
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return

    # Handle: /template delete <name>
    if subcommand == "delete" and len(args) >= 2:
        name = args[1]

        if template_manager.delete_template(name):
            await update.message.reply_text(f"✅ Template `{name}` deleted.")
        else:
            await update.message.reply_text(f"❌ Template `{name}` not found.")
        return

    # Handle: /template cat <category>
    if subcommand in ["cat", "category"] and len(args) >= 2:
        category = args[1]
        templates = template_manager.list_templates(category=category)

        if not templates:
            await update.message.reply_text(f"📂 No templates in category `{category}`.")
            return

        text = f"📂 **Templates in `{category}`:**\n\n"
        for t in templates:
            desc = f" - {t.description}" if t.description else ""
            text += f"• `{t.name}`{desc}\n"

        await update.message.reply_text(text, parse_mode="Markdown")
        return

    # Handle: /template categories
    if subcommand == "categories":
        categories = template_manager.get_categories()

        if not categories:
            await update.message.reply_text("📂 No categories yet. Templates default to 'general'.")
            return

        lines = ["📂 **Template Categories:**\n"]
        for cat in categories:
            count = len([t for t in template_manager.templates.values() if t.category == cat])
            lines.append(f"• `{cat}` ({count} templates)")

        lines.append(f"\n**Use:** `/template cat <category>` to filter")

        await update.message.reply_text("\n".join(lines), parse_mode="Markdown")
        return

    # Handle: /template search <query>
    if subcommand == "search" and len(args) >= 2:
        query = args[1].lower()
        matches = []

        for name, template in template_manager.templates.items():
            if (query in name.lower() or
                query in template.command.lower() or
                query in template.description.lower()):
                matches.append(template)

        if not matches:
            await update.message.reply_text(f"🔍 No templates matching `{query}`.")
            return

        text = f"🔍 **Search results for `{query}`:**\n\n"
        for t in matches:
            text += f"• `{t.name}` ({t.category})\n"

        await update.message.reply_text(text, parse_mode="Markdown")
        return

    # Unknown subcommand - show help
    await update.message.reply_text(
        "📋 **Template Commands:**\n\n"
        "**Save:**\n"
        "`/template save <name> <command>`\n"
        "`/template save prep@data python prep.py --input {input} --output {output}`\n\n"
        "**Run:**\n"
        "`/template run <name>`\n"
        "`/template run <name> --device cpu --batch_size 16`\n\n"
        "**Manage:**\n"
        "`/template` - List all\n"
        "`/template show <name>` - View details\n"
        "`/template delete <name>` - Delete\n"
        "`/template cat <category>` - Filter by category\n"
        "`/template search <query>` - Search templates\n\n"
        "**Tips:**\n"
        "• Use `{varname}` for variables with defaults\n"
        "• Use `{varname:default}` for variables with defaults\n"
        "• Override with `--varname value` when running",
        parse_mode="Markdown"
    )


async def chat_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Enter AI chat mode for conversational interaction."""
    user_id = update.effective_user.id
    chat_modes[user_id] = True

    # Initialize conversation context
    if user_id not in conversation_context:
        conversation_context[user_id] = []

    welcome_msg = """💬 **AI Chat Mode Activated**

You can now have a conversation with me. I'll remember context from previous messages.

**Things you can ask:**
• "Why is my training loss not decreasing?"
• "Help me debug this error" (send logs)
• "What's a good learning rate for transformers?"
• "Analyze my experiment results"
• "Suggest hyperparameters for my model"

**To exit:** Type `/exit` or use the button below.

_What would you like to discuss?_"""

    keyboard = [[InlineKeyboardButton("❌ Exit Chat", callback_data="exit_chat")]]

    await update.message.reply_text(
        welcome_msg,
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def exit_chat_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Exit AI chat mode."""
    user_id = update.effective_user.id
    chat_modes[user_id] = False
    conversation_context[user_id] = []  # Clear context

    await update.message.reply_text(
        "👋 **Exited chat mode.**\n\nBack to command mode. Use /chat to talk again.",
        parse_mode="Markdown"
    )


async def handle_chat_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle messages when in chat mode."""
    user_id = update.effective_user.id
    text = update.message.text

    # Check for exit command
    if text == "/exit":
        await exit_chat_command(update, context)
        return

    # Show typing indicator
    await update.message.chat.send_action(action="typing")

    # Get conversation context
    context_history = conversation_context.get(user_id, [])

    # Get current experiment info for context
    exp_context = _get_experiment_context()

    # Check if this is a reply to a previous message (for context)
    reply_context = None
    if update.message.reply_to_message:
        replied_msg = update.message.reply_to_message
        reply_context = {
            "text": replied_msg.text or "[non-text message]",
            "from": replied_msg.from_user.username or replied_msg.from_user.first_name or "Bot",
            "date": replied_msg.date.isoformat() if replied_msg.date else None
        }

    # Send to AI for conversational response (with reply context if available)
    response = await AIAgent.chat_response(text, context_history, exp_context, reply_context)

    # Update context (keep last 10 messages)
    context_history.append({"role": "user", "content": text})
    context_history.append({"role": "assistant", "content": response})
    conversation_context[user_id] = context_history[-10:]

    # Add action buttons based on content
    keyboard = []
    if "run" in response.lower() or "command" in response.lower():
        # Try to extract command from response
        import re
        code_blocks = re.findall(r'`{3}(?:bash)?\n?(.*?)`{3}', response, re.DOTALL)
        inline_code = re.findall(r'`([^`]+)`', response)

        if code_blocks:
            cmd = code_blocks[0].strip()
            keyboard.append([InlineKeyboardButton("➕ Queue This", callback_data=f"queue:{cmd}:{cmd[:30]}")])
        elif inline_code:
            # Find code that looks like a command
            for code in inline_code:
                if any(code.startswith(x) for x in ["python", "bash", "./", "uv"]):
                    keyboard.append([InlineKeyboardButton("➕ Queue This", callback_data=f"queue:{code}:{code[:30]}")])
                    break

    keyboard.append([InlineKeyboardButton("❌ Exit Chat", callback_data="exit_chat")])

    await update.message.reply_text(
        response,
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(keyboard) if keyboard else InlineKeyboardMarkup([[InlineKeyboardButton("❌ Exit Chat", callback_data="exit_chat")]])
    )


def _get_experiment_context() -> str:
    """Get current experiment context for AI."""
    context_parts = []

    # Running job info
    if queue.running_job:
        job = queue.jobs[queue.running_job]
        context_parts.append(f"Currently running: {job.name} (PID: {job.pid})")
        context_parts.append(f"Command: {job.command}")

        # Try to get recent log lines
        try:
            if Path(job.log_file).exists():
                result = subprocess.run(
                    ["tail", "-n", "20", job.log_file],
                    capture_output=True, text=True, timeout=2
                )
                if result.stdout:
                    context_parts.append("\nRecent logs:")
                    context_parts.append(result.stdout[-500:])  # Last 500 chars
        except:
            pass
    else:
        context_parts.append("No experiment currently running.")

    # Queue status
    pending = [j for j in queue.jobs.values() if j.status == "pending"]
    if pending:
        context_parts.append(f"\nPending experiments: {len(pending)}")
        for job in pending[:3]:
            context_parts.append(f"  - {job.name}")

    # GPU info
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total",
             "--format=csv,noheader"],
            capture_output=True, text=True, timeout=2
        )
        if result.stdout:
            context_parts.append(f"\nGPU Status: {result.stdout.strip()}")
    except:
        pass

    return "\n".join(context_parts)


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle natural language messages."""
    user_id = update.effective_user.id
    text = update.message.text

    if text.startswith("/"):
        return

    # Check if in chat mode
    if chat_modes.get(user_id, False):
        await handle_chat_message(update, context)
        return

    # Check if this is a reply to a bot message - if so, enter chat mode automatically
    if update.message.reply_to_message and update.message.reply_to_message.from_user.is_bot:
        await update.message.reply_text("🤔 Analyzing with AI...")

        # Build reply context
        reply_context = {
            "text": update.message.reply_to_message.text or "[non-text message]",
            "from": "Bot",
            "date": update.message.reply_to_message.date.isoformat() if update.message.reply_to_message.date else None
        }

        # Get experiment context
        exp_context = _get_experiment_context()

        # Get AI response with reply context
        response = await AIAgent.chat_response(text, [], exp_context, reply_context)

        # Add action buttons
        keyboard = []
        import re
        code_blocks = re.findall(r'`{3}(?:bash)?\n?(.*?)`{3}', response, re.DOTALL)
        inline_code = re.findall(r'`([^`]+)`', response)

        if code_blocks:
            cmd = code_blocks[0].strip()
            keyboard.append([InlineKeyboardButton("➕ Queue This", callback_data=f"queue:{cmd}:{cmd[:30]}")])
        elif inline_code:
            for code in inline_code:
                if any(code.startswith(x) for x in ["python", "bash", "./", "uv"]):
                    keyboard.append([InlineKeyboardButton("➕ Queue This", callback_data=f"queue:{code}:{code[:30]}")])
                    break

        keyboard.append([InlineKeyboardButton("💬 Continue Chat", callback_data="enter_chat")])

        await update.message.reply_text(
            response,
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return

    # Normal command interpretation mode
    await update.message.reply_text("🤔 Interpreting...")

    interpretation = await AIAgent.interpret_request(text)

    if interpretation['action'] == 'check_status':
        await status_command(update, context)
    elif interpretation['action'] == 'view_logs':
        await logs_command(update, context)
    elif interpretation['action'] == 'stop_job':
        await stop_command(update, context)
    elif interpretation['action'] in ['run_experiment', 'queue_job']:
        name = interpretation.get('name', text[:30])
        cmd = interpretation.get('command', text)

        keyboard = [
            [InlineKeyboardButton("➕ Queue", callback_data=f"queue:{cmd}:{name}")],
            [InlineKeyboardButton("▶️ Run Now", callback_data=f"run:{cmd}:{name}")],
            [InlineKeyboardButton("❌ Cancel", callback_data="cancel")],
        ]

        await update.message.reply_text(
            f"🤖 **Interpreted:**\n\n"
            f"{interpretation['description']}\n\n"
            f"`{cmd}`",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
    else:
        # Suggest chat mode for unclear requests
        keyboard = [
            [InlineKeyboardButton("💬 Chat with AI", callback_data="enter_chat")],
        ]
        await update.message.reply_text(
            f"🤖 I understood: {interpretation['description']}\n\n"
            f"Not sure what action to take? Use /chat to talk with the AI directly.",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle button callbacks."""
    query = update.callback_query
    await query.answer()

    data = query.data

    if data == "run_next":
        await next_command(update, context)
    elif data == "refresh_status":
        await status_command(update, context)
    elif data == "cancel":
        await query.edit_message_text("❌ Cancelled")
    elif data == "monitor_toggle":
        chat_id = update.effective_chat.id
        is_enabled = resource_monitoring_enabled.get(chat_id, False)

        if is_enabled:
            resource_monitoring_enabled[chat_id] = False
            resource_monitor_mgr.stop_monitor(chat_id)
            await query.edit_message_text(
                "🔕 **Resource Monitoring Disabled**\n\n"
                "No more resource alerts.\n"
                "Use `/monitor on` to re-enable.",
                parse_mode="Markdown"
            )
        else:
            resource_monitoring_enabled[chat_id] = True
            resource_monitor_mgr.start_monitor(chat_id, context.bot)
            await query.edit_message_text(
                "🔔 **Resource Monitoring Enabled**\n\n"
                "You'll receive alerts for:\n"
                "• GPU idle for >5 minutes\n"
                "• GPU memory >95%\n"
                "• Disk space >90%\n"
                "• Jobs stuck (no output for >10 min)\n\n"
                "Use `/monitor off` to disable.",
                parse_mode="Markdown"
            )
    elif data == "env_set_activate":
        await query.edit_message_text(
            "🔧 **Set Environment Activation**\n\n"
            "Send the activation command:\n\n"
            "Examples:\n"
            "• `source .venv/bin/activate && `\n"
            "• `conda activate myenv && `\n"
            "• `uv run --active `\n\n"
            "Use `/env set <command>` to set it.",
            parse_mode="Markdown"
        )
    elif data == "env_set_workdir":
        await query.edit_message_text(
            "📁 **Set Working Directory**\n\n"
            "Use `/env set_workdir /path/to/dir`\n\n"
            "This will change the directory where experiments run.",
            parse_mode="Markdown"
        )
    elif data == "env_clear":
        config = load_env_config()
        config["activate_cmd"] = ""
        save_env_config(config)
        await query.edit_message_text(
            "✅ **Environment configuration cleared**\n\n"
            "Commands will now run with system default.",
            parse_mode="Markdown"
        )
    elif data == "enter_chat":
        await chat_command(update, context)
    elif data == "exit_chat":
        user_id = update.effective_user.id
        chat_modes[user_id] = False
        conversation_context[user_id] = []
        await query.edit_message_text("👋 Exited chat mode. Use /chat to talk again.")
    elif data.startswith("queue:"):
        parts = data.split(":", 2)
        if len(parts) >= 3:
            cmd, name = parts[1], parts[2]
            job_id = queue.add_job(name, cmd)
            await query.edit_message_text(
                f"✅ Queued: {name}\nID: `{job_id}`", parse_mode="Markdown"
            )
    elif data.startswith("run:"):
        parts = data.split(":", 2)
        if len(parts) >= 3:
            context.args = parts[1:]
            await run_command(update, context)
    elif data == "ckpt_summary":
        await query.edit_message_text("📊 Generating summary...")
        cm = CheckpointManager()
        summary = cm.get_summary()

        if summary["count"] == 0:
            await query.edit_message_text("📦 No checkpoints found.")
            return

        lines = [
            "📦 **Checkpoint Summary**\n",
            f"Total checkpoints: {summary['count']}",
            f"Total size: {summary['total_size_mb']:.1f} MB ({summary['total_size_gb']:.2f} GB)\n",
            "**By Directory:**",
        ]

        for dir_path, info in summary["by_directory"].items():
            lines.append(f"  📁 `{dir_path}`: {info['count']} files ({info['size_mb']:.1f} MB)")

        if summary["best_checkpoints"]:
            lines.append(f"\n⭐ Best checkpoints: {', '.join(summary['best_checkpoints'][:3])}")

        if summary["final_checkpoints"]:
            lines.append(f"🏁 Final checkpoints: {', '.join(summary['final_checkpoints'][:3])}")

        keyboard = [
            [InlineKeyboardButton("🗑️ Cleanup", callback_data="ckpt_cleanup")],
            [InlineKeyboardButton("📋 List All", callback_data="ckpt_list")],
        ]

        await query.edit_message_text(
            "\n".join(lines),
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif data == "ckpt_list":
        cm = CheckpointManager()
        checkpoints = cm.find_checkpoints()
        text = cm.format_checkpoint_list(checkpoints[:20])

        keyboard = [
            [InlineKeyboardButton("📊 Summary", callback_data="ckpt_summary")],
            [InlineKeyboardButton("🗑️ Cleanup", callback_data="ckpt_cleanup")],
        ]

        await query.edit_message_text(
            text,
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif data == "ckpt_cleanup":
        # Show cleanup options
        keyboard = [
            [InlineKeyboardButton("🧠 Smart Cleanup", callback_data="ckpt_delete:smart::2")],
            [InlineKeyboardButton("🏁 Keep Final Only", callback_data="ckpt_delete:final_only::0")],
            [InlineKeyboardButton("📋 List First", callback_data="ckpt_list")],
            [InlineKeyboardButton("❌ Cancel", callback_data="cancel")],
        ]

        await query.edit_message_text(
            "🗑️ **Checkpoint Cleanup**\n\n"
            "Choose a cleanup strategy:\n\n"
            "🧠 **Smart** - Keep best, final, and 2 most recent\n"
            "🏁 **Final Only** - Keep only final/best checkpoints\n\n"
            "⚠️ You'll see a preview before actual deletion.",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif data.startswith("ckpt_delete:"):
        parts = data.split(":")
        if len(parts) >= 4:
            strategy = parts[1]
            epochs_str = parts[2]
            keep_last_n = int(parts[3]) if parts[3] else 2

            keep_epochs = None
            if epochs_str:
                try:
                    keep_epochs = [int(e) for e in epochs_str.split(",") if e]
                except:
                    pass

            cm = CheckpointManager()

            # Show preview
            preview = cm.get_deletion_preview(
                strategy=strategy,
                keep_epochs=keep_epochs,
                keep_last_n=keep_last_n
            )

            keyboard = [
                [InlineKeyboardButton(
                    "✅ Confirm Delete",
                    callback_data=f"ckpt_confirm:{strategy}:{epochs_str}:{keep_last_n}"
                )],
                [InlineKeyboardButton("❌ Cancel", callback_data="ckpt_cleanup")],
            ]

            await query.edit_message_text(
                preview,
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )

    elif data.startswith("ckpt_confirm:"):
        parts = data.split(":")
        if len(parts) >= 4:
            strategy = parts[1]
            epochs_str = parts[2]
            keep_last_n = int(parts[3]) if parts[3] else 2

            keep_epochs = None
            if epochs_str:
                try:
                    keep_epochs = [int(e) for e in epochs_str.split(",") if e]
                except:
                    pass

            cm = CheckpointManager()
            deleted, freed = cm.delete_checkpoints(
                strategy=strategy,
                keep_epochs=keep_epochs,
                keep_last_n=keep_last_n,
                dry_run=False
            )

            await query.edit_message_text(
                f"✅ **Deleted {len(deleted)} checkpoints**\n\n"
                f"Freed: {freed:.1f} MB ({freed/1024:.2f} GB)\n\n"
                f"Deleted files:\n" +
                "\n".join(f"🗑️ `{d}`" for d in deleted[:10]) +
                (f"\n... and {len(deleted) - 10} more" if len(deleted) > 10 else "") +
                "\n\nUse /checkpoints to see remaining checkpoints.",
                parse_mode="Markdown"
            )

    # Template callbacks
    elif data == "template_quick_save":
        await query.edit_message_text(
            "📋 **Quick Save Template**\n\n"
            "Send me the template in this format:\n\n"
            "```\n"
            "name: prep_slue\n"
            "category: prep\n"
            "command: uv run --no-sync python prep.py --input {input} --output {output}\n"
            "```\n\n"
            "Or use: `/template save name@category command`",
            parse_mode="Markdown"
        )

    elif data == "template_categories":
        categories = template_manager.get_categories()
        if not categories:
            await query.edit_message_text("📂 No categories yet.")
            return

        keyboard = []
        for cat in categories:
            count = len([t for t in template_manager.templates.values() if t.category == cat])
            keyboard.append([InlineKeyboardButton(f"{cat} ({count})", callback_data=f"template_cat:{cat}")])

        await query.edit_message_text(
            "📂 **Select Category:**",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif data.startswith("template_cat:"):
        category = data.split(":", 1)[1]
        templates = template_manager.list_templates(category=category)

        text = f"📂 **Category: `{category}`**\n\n"
        for t in templates:
            text += f"• `{t.name}`\n"

        keyboard = [
            [InlineKeyboardButton("🔙 All Categories", callback_data="template_categories")],
        ]

        await query.edit_message_text(text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(keyboard))

    elif data.startswith("template_run:"):
        name = data.split(":", 1)[1]
        template = template_manager.get_template(name)

        if not template:
            await query.edit_message_text(f"❌ Template `{name}` not found.")
            return

        # Render without overrides
        rendered = template_manager.render_template(name, {})

        keyboard = [
            [InlineKeyboardButton("➕ Queue It", callback_data=f"template_queue:{name}:{json.dumps({})}")],
            [InlineKeyboardButton("✏️ Add Overrides", callback_data=f"template_edit_run:{name}")],
        ]

        await query.edit_message_text(
            f"📋 **Template: `{name}`**\n\n"
            f"```\n{rendered[:400]}{'...' if len(rendered) > 400 else ''}\n```\n\n"
            f"Ready to queue?",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif data.startswith("template_queue:"):
        parts = data.split(":", 2)
        if len(parts) >= 2:
            name = parts[1]
            overrides = json.loads(parts[2]) if len(parts) > 2 and parts[2] else {}

            rendered = template_manager.render_template(name, overrides)

            # Add to queue
            job_id = queue.add_job(f"template:{name}", rendered)

            await query.edit_message_text(
                f"✅ **Queued from template `{name}`**\n\n"
                f"🆔 `{job_id}`\n\n"
                f"Use `/next` to start it.",
                parse_mode="Markdown"
            )

    elif data.startswith("template_delete:"):
        name = data.split(":", 1)[1]

        keyboard = [
            [InlineKeyboardButton("✅ Confirm Delete", callback_data=f"template_delete_confirm:{name}")],
            [InlineKeyboardButton("❌ Cancel", callback_data="cancel")],
        ]

        await query.edit_message_text(
            f"🗑️ **Delete template `{name}`?**\n\n"
            f"This cannot be undone.",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif data.startswith("template_delete_confirm:"):
        name = data.split(":", 1)[1]

        if template_manager.delete_template(name):
            await query.edit_message_text(f"✅ Template `{name}` deleted.")
        else:
            await query.edit_message_text(f"❌ Template `{name}` not found.")

    elif data.startswith("template_edit_run:"):
        name = data.split(":", 1)[1]
        template = template_manager.get_template(name)

        if not template:
            await query.edit_message_text(f"❌ Template `{name}` not found.")
            return

        # Show available variables
        text = f"✏️ **Override Template: `{name}`**\n\n"
        text += "Send overrides as:\n"
        text += "```\n"
        text += f"/template run {name} --device cpu --batch_size 16\n"
        text += "```\n\n"

        if template.variables:
            text += "**Available variables:**\n"
            for var, default in template.variables.items():
                text += f"• `{var}`" + (f" = `{default}`" if default else "") + "\n"

        await query.edit_message_text(text, parse_mode="Markdown")


# ============== Main ==============

def main():
    """Start the bot."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN")

    if not token:
        config_file = DATA_DIR / "config.json"
        if config_file.exists():
            config = json.loads(config_file.read_text())
            token = config.get("token")

    if not token:
        print("Error: TELEGRAM_BOT_TOKEN not set")
        print(f"Set env var or create {DATA_DIR}/config.json with {{'token': '...'}}")
        sys.exit(1)

    # Build application
    app = Application.builder().token(token).build()

    # Initialize scheduler
    from scheduler import init_scheduler
    init_scheduler(queue)

    # Handlers
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("queue", queue_command))
    app.add_handler(CommandHandler("status", status_command))
    app.add_handler(CommandHandler("run", run_command))
    app.add_handler(CommandHandler("next", next_command))
    app.add_handler(CommandHandler("stop", stop_command))
    app.add_handler(CommandHandler("logs", logs_command))
    app.add_handler(CommandHandler("checkpoints", checkpoints_command))
    app.add_handler(CommandHandler("schedule", schedule_command))
    app.add_handler(CommandHandler("template", template_command))
    app.add_handler(CommandHandler("env", env_command))
    app.add_handler(CommandHandler("ai", ai_command))
    app.add_handler(CommandHandler("monitor", monitor_command))
    app.add_handler(CommandHandler("chat", chat_command))
    app.add_handler(CommandHandler("exit", exit_chat_command))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    print("🤖 Bot starting...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
