# 🤖 Telegram Research Bot

Mobile interface for managing deep learning experiments with AI agent integration.

## Features

- **📱 Mobile Control** - Manage experiments from your phone via Telegram
- **🤖 AI Agent** - Natural language commands interpreted by Claude Code/Codex
- **💬 AI Chat Mode** - Full conversations with AI for debugging, advice, analysis
- **↩️ Reply Context** - Reply to any bot message to ask AI about it
- **📋 Experiment Templates** - Save complex commands, run with quick overrides
- **📋 Experiment Queue** - Queue multiple experiments, auto-run sequence
- **📊 Progress Updates** - Automatic training metrics notifications
- **📦 Checkpoint Management** - Smart batch delete, keep only what you need
- **📅 Schedule Experiments** - Run experiments at specific times automatically
- **🔔 Resource Alerts** - Auto-detect GPU idle, disk full, stuck jobs
- **🎮 Full Remote Control** - Start, stop, monitor experiments remotely

## Architecture

```
┌─────────────┐      Telegram       ┌─────────────────────────────┐
│  Your Phone │ ◄──────────────────►│  Bot Server (ashlee_docker) │
└─────────────┘                     │  ┌─────────┐ ┌──────────┐   │
                                    │  │Telegram │ │Experiment│   │
                                    │  │  Bot    │ │  Queue   │   │
                                    │  └────┬────┘ └────┬─────┘   │
                                    │       └───────────┘         │
                                    │              │              │
                                    │         ┌────┴────┐         │
                                    │         │Monitor  │         │
                                    │         │+ AI     │         │
                                    │         └────┬────┘         │
                                    │              │              │
                                    │         ┌────┴────┐         │
                                    │         │ Your DL │         │
                                    │         │   Jobs  │         │
                                    │         └─────────┘         │
                                    └─────────────────────────────┘
```

## Telegram Bot Setup (One-time)

Before deploying, you need to create a Telegram bot and get your bot token.

### Step 1: Create Bot with BotFather

1. **Open Telegram** on your phone or desktop
2. **Search for** `@BotFather` (the official bot for creating bots)
3. **Start a chat** and send: `/newbot`
4. **Choose a name** for your bot (e.g., "My Research Bot")
5. **Choose a username** ending in `bot` (e.g., `myresearch_ashlee_bot`)

BotFather will reply with:
```
Done! Congratulations on your new bot.
Use this token to access the HTTP API:
123456789:ABCdefGHIjklMNOpqrSTUvwxyz
```

**Save this token!** You'll need it during setup.

### Step 2: Get Your Chat ID (Optional, for security)

To ensure only you can control the bot, find your Telegram user ID:

1. Search for `@userinfobot` on Telegram
2. Start the bot
3. It will reply with your user info:
   ```
   @your_username
   Id: 123456789
   First: Your
   Last: Name
   ```

Save the **Id** number. You can configure the bot to only respond to your ID.

---

## Quick Setup

### 1. Copy to Server

```bash
# On your local machine, copy to the server
rsync -avz /Users/dodofk/Research/tg_research_bot/ ashlee_docker:/root/tg_research_bot/

# SSH to server
ssh ashlee_docker
```

### 2. Setup Bot

```bash
cd /root/tg_research_bot
chmod +x setup.sh start.sh install_service.sh
./setup.sh
```

When prompted, paste the **bot token** you got from BotFather (Step 1 above).

The token will be saved to `data/config.json`.

### 3. Start Bot

**Option A: Run manually**
```bash
./start.sh
```

**Option B: Run as service (auto-start on boot)**
```bash
sudo ./install_service.sh
sudo systemctl start tg-research-bot
```

### 4. Configure Claude Code (Optional but Recommended)

For AI interpretation of natural language commands, install Claude Code:

```bash
npm install -g @anthropic-ai/claude-code
```

The bot works without it using keyword fallback, but AI makes it much smarter.

## Usage

### Telegram Commands

| Command | Description |
|---------|-------------|
| `/start` | Show welcome message |
| `/queue` | View experiment queue |
| `/status` | System status (GPU, disk, running jobs) |
| `/run <cmd>` | Add experiment to queue |
| `/next` | Start next pending experiment |
| `/stop` | Stop current experiment |
| `/logs [id]` | View logs |
| `/checkpoints` | **Manage model checkpoints** 📦 |
| `/schedule` | **Schedule experiments** 📅 |
| `/template` | **Experiment templates** 📋 |
| `/env` | **Configure Python environment** 🔧 |
| `/chat` | **Enter AI chat mode** - full conversation with context |
| `/exit` | Exit chat mode |
| `/ai <query>` | Quick AI query (one-off) |
| `/monitor [on/off]` | Resource alerts (GPU idle, disk full, stuck jobs) |

### Finding Your Bot on Telegram

After setup, search for your bot's **username** (the one you chose ending in `bot`, e.g., `@myresearch_ashlee_bot`) in Telegram:

1. Open Telegram on your phone
2. Tap the search icon 🔍
3. Type your bot username (e.g., `@myresearch_ashlee_bot`)
4. Tap on your bot
5. Press **Start** or send `/start`

You'll see the welcome message and can begin controlling your experiments!

**Pin the chat** to your home screen for quick access.

### Natural Language Examples

Just type what you want:

- "Run baseline training for 100 epochs"
- "Train with batch size 32"
- "What's the status?"
- "Check GPU usage"
- "Stop the current job"
- "Show me the logs"

The AI agent will interpret and suggest actions with confirmation buttons.

### 💬 AI Chat Mode

For in-depth discussions, use `/chat` to enter conversation mode:

```
/chat
```

**In chat mode, you can:**

- **Debug errors:** "My loss is NaN, what's wrong?"
- **Get advice:** "What learning rate should I use for a 100M parameter transformer?"
- **Analyze results:** "The model is overfitting, suggest regularization"
- **Discuss architecture:** "Should I use LayerNorm or RMSNorm?"
- **Review logs:** "Look at these errors and help me fix them"

**Chat features:**
- Remembers conversation context (last 10 messages)
- Knows current experiment status, GPU usage, and recent logs
- Can suggest commands you can queue with one tap
- Exit anytime with `/exit` or the button

**Example chat session:**
```
User: /chat
Bot: 💬 Chat mode activated...

User: My training loss stopped decreasing at epoch 50
Bot: This could be due to learning rate being too high or the
     model converging. Try:
     1. Reduce LR by 10x
     2. Add learning rate scheduling
     3. Check for gradient clipping

User: What's a good scheduler for this?
Bot: Use cosine annealing with warmup. For your case:
     ```python
     torch.optim.lr_scheduler.CosineAnnealingWarmRestarts(optimizer, T_0=10)
     ```
     [➕ Queue This] [❌ Exit Chat]

User: /exit
Bot: 👋 Exited chat mode.
```

### ↩️ Reply to Messages (Context-Aware Analysis)

You can **reply to any bot message** to ask the AI about it:

**How to reply:**
1. Long-press (or right-click) on any bot message
2. Tap "Reply" 📎
3. Type your question
4. Send

**Example use cases:**

```
Bot: 📊 **baseline training**
     ⏱️ Runtime: 45m
     📈 Epoch: 15/100, Loss: 0.234

[User replies]: Why is loss decreasing so slowly?

Bot: 🤔 Analyzing with AI...
     Based on the training progress, possible reasons:
     1. Learning rate might be too low
     2. Model could be underfitting
     3. Data augmentation might be too aggressive

     Try: `python train.py --lr 5e-4`
     [➕ Queue This] [💬 Continue Chat]
```

**Works with:**
- `/status` output → "Is this GPU utilization normal?"
- `/logs` output → "What does this error mean?"
- Progress updates → "Should I stop this early?"
- Queue status → "Which one should I run first?"

The AI automatically sees the message you're replying to and analyzes it in context!

### 🔔 Resource Monitoring Alerts

Automatically get notified about important issues without constantly checking:

```
/monitor on   # Enable alerts (auto-enabled when starting experiments)
/monitor off  # Disable alerts
/monitor      # Check status
```

**What you'll be alerted about:**

| Alert | Trigger | What to do |
|-------|---------|------------|
| 🎮 **GPU Idle** | Utilization <20% for 5+ min | Check if job crashed or is data-starved |
| 🚨 **GPU Memory** | Memory usage >95% | Risk of OOM - reduce batch size or clear cache |
| 💾 **Disk Full** | Disk usage >90% | Clean up logs, checkpoints, or old experiments |
| ⏸️ **Stuck Job** | No log output for 10+ min | Check /logs, use /stop if hung |

**Alert Features:**
- 30-minute cooldown between same alerts (prevents spam)
- Checks every 60 seconds
- Auto-enabled when you start an experiment
- Works even when you're not actively using the bot

**Example alert:**
```
⚠️ GPU Idle Alert

Utilization: 12% for 6 minutes

Your GPU has been idle. Check if:
• Experiment crashed
• Data loading is bottleneck
• Job finished without notification
```

### 📦 Checkpoint Management

Manage your model checkpoints without SSH:

```
/checkpoints              # List all checkpoints
/checkpoints summary     # Show summary stats
/checkpoints best        # Search for best checkpoints
/checkpoints epoch_10    # Search specific pattern
```

**Batch Delete with Smart Strategies:**

```
/checkpoints delete smart              # Preview deletion
/checkpoints delete smart confirm      # Actually delete
```

**Available Strategies:**

| Strategy | What it keeps | Use case |
|----------|---------------|----------|
| `smart` | Best, final, + 2 most recent | General cleanup |
| `final_only` | Only final/best checkpoints | Pre-deployment |
| `keep_epochs 10,20,50` | Specific epochs + best/final | Selective keep |
| `all_except_last N` | Only N most recent | Quick cleanup |

**Example workflow:**

```
/checkpoints                    # See all checkpoints (20GB!)
/checkpoints delete smart       # Preview: will delete 15 files, free 12GB
[Confirm with button]           # Or: /checkpoints delete smart confirm
/checkpoints summary            # Verify cleanup worked
```

**What gets deleted:**
- Intermediate epochs (keep final + best)
- Duplicate checkpoints
- Old checkpoints when keeping only last N

**Auto-detected checkpoint types:**
- ⭐ **Best** - filenames with "best", "optimal"
- 🏁 **Final** - filenames with "final", "last", "latest"
- **Epoch N** - extracted from "epoch_10", "epoch-20", etc.

### 📅 Scheduled Experiments

Schedule experiments to run at specific times:

```
/schedule                          # Show pending scheduled jobs
/schedule 2am python train.py      # Run at 2 AM
/schedule in 30 min python eval.py # Run in 30 minutes
/schedule tomorrow 9am bash run.sh # Run tomorrow at 9 AM
/schedule 14:00 python train.py --lr 1e-4
```

**Supported time formats:**

| Format | Example | Description |
|--------|---------|-------------|
| Simple time | `2am`, `2:30pm`, `14:00` | Today or tomorrow if passed |
| Relative | `in 30 min`, `in 2 hours` | From now |
| Tomorrow | `tomorrow 9am` | Specific time tomorrow |
| ISO format | `2024-03-01 14:00` | Exact date/time |

**Managing scheduled jobs:**

```
/schedule list                     # Show all jobs (pending + completed)
/schedule cancel sched_20240301    # Cancel a specific job
```

**How it works:**
- Scheduled jobs are saved to disk (`data/scheduled_jobs.json`)
- Bot checks every minute for jobs to run
- At scheduled time, job is added to the experiment queue
- You get a notification when the job starts
- Use `/next` to start it if queue is empty

**Example - Overnight training:**

```
# 6 PM: Schedule training for tonight
/schedule 11pm python train.py --epochs 100 --batch 32

# 11 PM: Bot automatically queues the job
Bot: ✅ Job scheduled at 23:00 (in 5 hours)
...
Bot: ⏳ Scheduled job "python train.py..." added to queue

# Next morning: Check results
/status
/logs
```

### 📋 Experiment Templates

Save complex commands and run them with quick overrides:

**Save a template:**
```bash
# Simple save
/template save slue_rqvae "uv run --no-sync --active python scripts/phase0_prep/build_slue_rqvae_id_map.py --no-streaming --output_id_map outputs/indices/slue_rqvae/id_map.json --rqvae_checkpoint ./rqvae_final.pt"

# With category
/template save slue_rqvae@prep "uv run python prep.py --input {input} --output {output}"

# With variables (use {varname} syntax)
/template save train "python train.py --lr {lr:1e-4} --epochs {epochs:100} --device {device:cuda}"
```

**Run a template:**
```bash
/template run slue_rqvae                    # Run as-is
/template run train --epochs 50             # Override one param
/template run train --device cpu --lr 5e-5  # Override multiple
/template run slue_rqvae --rqvae_checkpoint ./new_checkpoint.pt
```

**Template features:**
- **Categories** - Organize with `@category`: `prep@data`, `train@experiments`
- **Variables** - Use `{varname}` for substitution, `{varname:default}` for defaults
- **Auto-detection** - Bot suggests common overrides (--device, --batch_size, --lr, etc.)
- **Quick access** - List, search, filter by category

**Manage templates:**
```bash
/template                          # List all templates
/template show slue_rqvae         # View template details
/template cat prep                # Show only 'prep' category
/template search slue             # Search by name/command
/template delete slue_rqvae       # Remove template
/template categories              # List all categories
```

**Example workflow for multi-phase experiments:**

```bash
# Phase 1: Save data prep template
/template save slue_prep@data "uv run --no-sync python scripts/prep_slue.py --output {output:./data} --split {split:train}"

# Phase 2: Save training template
/template save slue_train@train "uv run --no-sync python train.py --config {config:baseline.yaml} --lr {lr:1e-4} --epochs {epochs:100}"

# Phase 3: Save eval template
/template save slue_eval@eval "uv run --no-sync python eval.py --checkpoint {checkpoint} --output {output:results.json}"

# Run the pipeline:
/template run slue_prep --split train
/template run slue_prep --split dev
/template run slue_train --config transformer.yaml --epochs 200
/template run slue_eval --checkpoint ./checkpoints/best.pt
```

### 🔧 Environment Configuration

Configure which Python environment to use for experiments:

**Quick Setup:**
```bash
/env uv                          # Use uv run --active
/env venv .venv                  # Use virtualenv
/env conda myenv                 # Use conda environment
/env set source /path/activate   # Custom activation
```

**Check current config:**
```bash
/env                             # Show current environment
/env test                        # Preview command format
```

**How it works:**
- The activation command is prepended to all experiment commands
- Examples:
  - `source .venv/bin/activate && python train.py`
  - `uv run --active python train.py`
  - `conda activate myenv && python train.py`
- Stored in `data/env_config.json`
- You can also inline it: `/run uv run python train.py`

### Typical Workflow

1. **Queue experiments from phone:**
   ```
   /run python train.py --config baseline.yaml
   /run python train.py --config improved.yaml
   ```

2. **Start the queue:**
   ```
   /next
   ```

3. **Receive progress updates** every 2 minutes with metrics

4. **Get notified when done**, then start next with `/next`

### Experiment Queue

- Jobs are persisted to disk (`data/queue.json`)
- Logs saved to `data/logs/`
- Auto-resume after bot restart
- Queue survives reboots

## File Structure

```
tg_research_bot/
├── bot.py                 # Main Telegram bot
├── experiment_queue.py    # Queue management
├── ai_agent.py           # Claude Code integration
├── monitor.py            # Job progress monitoring
├── resource_monitor.py   # Resource alerts (GPU, disk, etc.)
├── checkpoint_manager.py # Checkpoint management
├── scheduler.py          # Job scheduling
├── template_manager.py   # Experiment templates
├── requirements.txt      # Python dependencies
├── setup.sh             # Setup script
├── start.sh             # Start script
├── install_service.sh   # Systemd service installer
├── README.md            # This file
└── data/                # Runtime data
    ├── config.json      # Bot token
    ├── queue.json       # Experiment queue
    ├── scheduled_jobs.json  # Scheduled experiments
    └── logs/            # Experiment logs
```

## Security Notes

- Bot runs as the user who installed it
- Commands execute with that user's permissions
- No shell escape protection - be careful what you run
- Consider running in a container for isolation

## Troubleshooting

**Bot not responding:**
```bash
sudo journalctl -u tg-research-bot -f
```

**Check queue:**
```bash
cat /root/tg_research_bot/data/queue.json | python3 -m json.tool
```

**View logs:**
```bash
ls -la /root/tg_research_bot/data/logs/
tail -f /root/tg_research_bot/data/logs/exp_*.log
```

**Restart service:**
```bash
sudo systemctl restart tg-research-bot
```

## Advanced: Multiple Workspaces

To manage experiments in different directories, set `workspace` when adding jobs. Modify `bot.py` to support directory selection via buttons.

## Alternative: Environment Variable for Token

Instead of interactive setup, you can set the token as an environment variable:

```bash
# Add to ~/.bashrc or ~/.zshrc
export TELEGRAM_BOT_TOKEN="123456789:ABCdefGHIjklMNOpqrSTUxyz"

# Then run
./start.sh
```

## Quick Reference

### Complete Setup Flow

```
1. Telegram → @BotFather → /newbot → get token

2. Local machine:
   rsync -avz tg_research_bot/ ashlee_docker:/root/tg_research_bot/

3. Server:
   ssh ashlee_docker
   cd /root/tg_research_bot
   ./setup.sh  # paste token
   sudo ./install_service.sh
   sudo systemctl start tg-research-bot

4. Telegram → Search @your_bot → Start chatting!
```

### Daily Usage

```
/queue              # See what's running/pending
/run python train.py --epochs 100   # Add experiment
/next               # Start next in queue (auto-enables monitoring)
/monitor            # Check/adjust resource alerts
/checkpoints        # Manage checkpoints
/checkpoints delete smart   # Cleanup old checkpoints
/schedule 2am python train.py   # Schedule for later
/template save exp1 "uv run python train.py --epochs {epochs:100}"  # Save template
/template run exp1 --epochs 200  # Run with override
/chat               # Talk to AI about issues
/stop               # Kill current job if needed
```

### Bot Management

```bash
# Check if running
sudo systemctl status tg-research-bot

# View logs
sudo journalctl -u tg-research-bot -f

# Update bot code
rsync -avz tg_research_bot/ ashlee_docker:/root/tg_research_bot/
ssh ashlee_docker "sudo systemctl restart tg-research-bot"
```
