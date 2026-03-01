"""AI Agent integration for interpreting natural language requests."""

import os
import json
import subprocess
from pathlib import Path
from typing import Dict, Any


class AIAgent:
    """Interface to Claude Code / Codex for intelligent command generation."""

    COMMON_PATTERNS = {
        "train": ["train", "training", "fit", "learn"],
        "eval": ["eval", "test", "evaluate", "inference", "predict"],
        "status": ["status", "running", "queue", "what's up", "progress"],
        "stop": ["stop", "kill", "cancel", "terminate", "abort"],
        "logs": ["log", "output", "result", "show me", "view"],
        "gpu": ["gpu", "nvidia", "cuda", "memory", "utilization"],
        "disk": ["disk", "space", "storage", "free"],
    }

    @staticmethod
    async def interpret_request(user_text: str) -> Dict[str, Any]:
        """
        Interpret natural language request using AI or fallback.
        Returns dict with: action, command, description, name
        """
        # Try AI first
        ai_result = await AIAgent._try_claude(user_text)
        if ai_result:
            return ai_result

        # Fallback to pattern matching
        return AIAgent._fallback_interpret(user_text)

    @staticmethod
    async def _try_claude(user_text: str) -> Dict[str, Any]:
        """Try to use Claude Code for interpretation."""
        # Check if claude is available
        try:
            result = subprocess.run(
                ["which", "claude"],
                capture_output=True,
                timeout=2
            )
            if result.returncode != 0:
                return None
        except:
            return None

        # Get workspace context
        workspace = Path.cwd()
        scripts = []
        configs = []

        try:
            for f in sorted(workspace.glob("*.py"))[:10]:
                scripts.append(f.name)
            for f in sorted(workspace.glob("*.yaml")) + sorted(workspace.glob("*.yml"))[:5]:
                configs.append(f.name)
        except:
            pass

        prompt = f'''Interpret this request and respond with ONLY valid JSON:

Request: "{user_text}"

Context:
- Current directory: {workspace}
- Python scripts: {", ".join(scripts) or "none found"}
- Configs: {", ".join(configs) or "none found"}

Respond with JSON:
{{
  "action": "run_experiment|check_status|view_logs|stop_job|queue_job|general_query",
  "command": "actual shell command or empty",
  "description": "human-readable summary",
  "name": "short experiment name"
}}

Examples:
- "train baseline" -> {{"action":"run_experiment","command":"python train.py","description":"Run training script","name":"baseline"}}
- "check gpu" -> {{"action":"general_query","command":"nvidia-smi","description":"Check GPU status","name":"gpu_check"}}
- "what's running" -> {{"action":"check_status","command":"","description":"Check experiment status","name":""}}'''

        try:
            result = subprocess.run(
                ["claude", "-p", prompt],
                capture_output=True,
                text=True,
                timeout=15
            )

            if result.returncode == 0:
                response = result.stdout.strip()

                # Extract JSON
                if "```json" in response:
                    response = response.split("```json")[1].split("```")[0]
                elif "```" in response:
                    response = response.split("```")[1].split("```")[0]

                parsed = json.loads(response.strip())

                # Validate
                if "action" in parsed and "description" in parsed:
                    return {
                        "action": parsed.get("action", "general_query"),
                        "command": parsed.get("command", ""),
                        "description": parsed.get("description", "AI interpretation"),
                        "name": parsed.get("name", user_text[:30])
                    }
        except Exception as e:
            print(f"AI interpretation failed: {e}")

        return None

    @staticmethod
    def _fallback_interpret(text: str) -> Dict[str, Any]:
        """Simple keyword-based fallback."""
        text_lower = text.lower()

        # Check patterns
        for intent, keywords in AIAgent.COMMON_PATTERNS.items():
            if any(kw in text_lower for kw in keywords):
                if intent == "train":
                    return AIAgent._build_train_command(text)
                elif intent == "eval":
                    return AIAgent._build_eval_command(text)
                elif intent == "status":
                    return {
                        "action": "check_status",
                        "command": "",
                        "description": "Check experiment status",
                        "name": ""
                    }
                elif intent == "stop":
                    return {
                        "action": "stop_job",
                        "command": "",
                        "description": "Stop current experiment",
                        "name": ""
                    }
                elif intent == "logs":
                    return {
                        "action": "view_logs",
                        "command": "",
                        "description": "View experiment logs",
                        "name": ""
                    }
                elif intent == "gpu":
                    return {
                        "action": "general_query",
                        "command": "nvidia-smi",
                        "description": "Check GPU status",
                        "name": "gpu_check"
                    }
                elif intent == "disk":
                    return {
                        "action": "general_query",
                        "command": "df -h",
                        "description": "Check disk usage",
                        "name": "disk_check"
                    }

        # Default: assume it's a command
        return {
            "action": "run_experiment",
            "command": text,
            "description": f"Run: {text[:50]}",
            "name": text[:30]
        }

    @staticmethod
    def _build_train_command(text: str) -> Dict[str, Any]:
        """Build training command from natural language."""
        text_lower = text.lower()

        # Extract epochs
        epochs = None
        for kw in ["epoch", "epochs", "for ", "train for"]:
            if kw in text_lower:
                import re
                numbers = re.findall(r'(\d+)\s*(?:epoch|epochs)', text_lower)
                if numbers:
                    epochs = int(numbers[0])
                    break

        # Extract batch size
        batch_size = None
        if "batch" in text_lower:
            import re
            numbers = re.findall(r'(?:batch size|bs|batch)\s*(?:of|size|=|\s)(\d+)', text_lower)
            if numbers:
                batch_size = int(numbers[0])

        # Build command
        cmd_parts = ["python train.py"]

        if epochs:
            cmd_parts.append(f"--epochs {epochs}")
        if batch_size:
            cmd_parts.append(f"--batch_size {batch_size}")

        command = " ".join(cmd_parts)

        return {
            "action": "run_experiment",
            "command": command,
            "description": f"Training: {epochs or 'default'} epochs, batch {batch_size or 'default'}",
            "name": "training"
        }

    @staticmethod
    def _build_eval_command(text: str) -> Dict[str, Any]:
        """Build evaluation command from natural language."""
        text_lower = text.lower()

        # Check for eval script
        if Path("eval.py").exists():
            cmd = "python eval.py"
        elif Path("test.py").exists():
            cmd = "python test.py"
        else:
            cmd = "python -m pytest"

        return {
            "action": "run_experiment",
            "command": cmd,
            "description": "Run evaluation/testing",
            "name": "evaluation"
        }

    @staticmethod
    async def chat_response(user_message: str, context_history: list, exp_context: str, reply_context: dict = None) -> str:
        """
        Have a conversational exchange with the AI.
        Returns the AI's response text.
        """
        # Try Claude Code first
        claude_response = await AIAgent._try_claude_chat(user_message, context_history, exp_context, reply_context)
        if claude_response:
            return claude_response

        # Fallback responses
        return AIAgent._fallback_chat_response(user_message, exp_context, reply_context)

    @staticmethod
    async def _try_claude_chat(user_message: str, context_history: list, exp_context: str, reply_context: dict = None) -> str:
        """Try to use Claude Code for conversational response."""
        # Check if claude is available
        try:
            result = subprocess.run(
                ["which", "claude"],
                capture_output=True,
                timeout=2
            )
            if result.returncode != 0:
                return None
        except:
            return None

        # Build conversation history
        history_text = ""
        for msg in context_history[-6:]:  # Last 6 messages
            role = "User" if msg["role"] == "user" else "Assistant"
            history_text += f"{role}: {msg['content']}\n\n"

        # Get workspace files for context
        workspace = Path.cwd()
        try:
            files = [f.name for f in workspace.iterdir() if f.is_file()][:20]
            file_list = ", ".join(files)
        except:
            file_list = "N/A"

        # Build reply context section if available
        reply_section = ""
        if reply_context:
            reply_section = f"""
**User is replying to this previous message:**
From: {reply_context.get('from', 'Unknown')}
Content: ```
{reply_context.get('text', '[no text]')}
```

The user's question refers to the above message. Analyze it and respond accordingly.
"""

        prompt = f'''You are an AI research assistant helping with deep learning experiments.
You have access to the server and can provide advice, debugging help, analysis, and suggestions.

**Current Experiment Context:**
```
{exp_context}
```

**Workspace files:** {file_list}

**Conversation History:**
{history_text}
{reply_section}
**User's Question:** {user_message}

Provide a helpful, concise response. You can:
- Analyze errors and suggest fixes
- Recommend hyperparameters
- Explain ML concepts
- Suggest debugging steps
- Review code concepts (but you can't see full file contents unless shared)
- Provide training tips and best practices

Respond conversationally. Use markdown formatting. Be practical and actionable.'''

        try:
            result = subprocess.run(
                ["claude", "-p", prompt],
                capture_output=True,
                text=True,
                timeout=30
            )

            if result.returncode == 0:
                response = result.stdout.strip()
                return response
        except Exception as e:
            print(f"Claude chat failed: {e}")

        return None

    @staticmethod
    def _fallback_chat_response(user_message: str, exp_context: str, reply_context: dict = None) -> str:
        """Fallback response when AI is unavailable."""
        user_lower = user_message.lower()

        # If replying to a message, acknowledge it
        if reply_context:
            replied_text = reply_context.get('text', '')

            # Check for common patterns in the replied message
            if 'gpu' in replied_text.lower() or 'cuda' in replied_text.lower():
                return """**GPU Status Analysis:**

Based on the GPU info you shared:

- **High utilization (>90%)**: Good, GPU is working hard
- **Low utilization (<50%)**: Check if data loading is bottleneck
- **High memory usage**: Consider reducing batch size
- **Low memory usage**: You can increase batch size for better throughput

Want me to suggest optimizations for your specific case?"""

            if 'loss' in replied_text.lower() or 'epoch' in replied_text.lower():
                return """**Training Progress Analysis:**

Looking at your training metrics:

1. If loss is **decreasing steadily**: Good! Keep going
2. If loss **plateaued**: Try reducing LR by 5-10x
3. If loss is **spiky**: Reduce batch size or increase gradient accumulation
4. If loss went **NaN/Inf**: LR too high, reduce immediately

What specifically are you seeing?"""

            if 'error' in replied_text.lower() or 'traceback' in replied_text.lower() or 'exception' in replied_text.lower():
                return """**Error Analysis:**

I see you shared an error message. Common fixes:

1. **File not found**: Check path, use absolute paths
2. **CUDA out of memory**: Reduce batch size, clear cache
3. **Shape mismatch**: Check tensor dimensions match
4. **Device mismatch**: Ensure all tensors on same device (cuda/cpu)
5. **Import error**: Check if package installed in venv

Can you paste the specific error line?"""

            # Generic reply response
            return f"""I see you're asking about this previous message:
```
{replied_text[:500]}
```

I'm currently in fallback mode (Claude Code not available). For detailed analysis, please install Claude Code:
```
npm install -g @anthropic-ai/claude-code
```

Or you can ask me a specific question about:
• Loss troubleshooting
• Learning rates
• Memory issues
• Debugging errors"""

        # Simple pattern matching for common questions
        if any(kw in user_lower for kw in ["loss", "not decreasing", "high loss", "stuck"]):
            return """**Loss Troubleshooting Tips:**

1. **Check learning rate** - Try reducing by 10x (e.g., 1e-3 → 1e-4)
2. **Verify data** - Check for NaNs, normalization issues
3. **Gradient clipping** - `torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)`
4. **Check for dead ReLUs** - Switch to GELU or LeakyReLU
5. **Batch size** - Try smaller batches for stability

Run `/status` to check current training. Send me the last few log lines for specific help!"""

        elif any(kw in user_lower for kw in ["lr", "learning rate", "optimizer"]):
            return """**Learning Rate Guidelines:**

- **Transformers:** 1e-5 to 5e-5 (AdamW)
- **CNNs:** 1e-3 to 1e-4 (SGD with momentum or Adam)
- **RNNs/LSTMs:** 1e-3 (RMSprop or Adam)
- **Fine-tuning:** 10-100x smaller than pre-training LR

**Schedulers to try:**
- Cosine annealing with warmup
- ReduceLROnPlateau (patience=5)
- OneCycleLR

Want me to suggest specific values for your model?"""

        elif any(kw in user_lower for kw in ["memory", "oom", "cuda out of", "gpu"]):
            return """**Memory Issues:**

1. **Reduce batch size** (most effective)
2. **Use gradient accumulation:**
   ```python
   for i, batch in enumerate(loader):
       loss = model(batch) / accum_steps
       loss.backward()
       if (i + 1) % accum_steps == 0:
           optimizer.step()
           optimizer.zero_grad()
   ```
3. **Mixed precision:** `torch.cuda.amp.autocast()`
4. **Smaller model** or gradient checkpointing
5. **Clear cache:** `torch.cuda.empty_cache()`

Current GPU status:
```
{exp_context[:500]}
```""".format(exp_context=exp_context)

        elif any(kw in user_lower for kw in ["debug", "error", "fail", "exception", "traceback"]):
            return """**Debugging Steps:**

1. **Check logs** - Use `/logs` to see recent output
2. **Reproducible error** - Can you trigger it consistently?
3. **Isolate the issue** - Does it happen with smaller data?
4. **Check shapes** - Print tensor shapes before the error
5. **Device issues** - Ensure tensors are on same device

Send me the error message or log snippet and I'll help analyze!"""

        elif any(kw in user_lower for kw in ["hyperparameter", "tune", "grid search", "optimal"]):
            return """**Hyperparameter Search Strategy:**

1. **Start coarse** - Wide ranges first
2. **Bayesian optimization** - Use `optuna` or `ray[tune]`
3. **Key parameters to tune:**
   - Learning rate (most important)
   - Batch size
   - Dropout rate
   - Weight decay
   - Model depth/width

4. **Quick experiments first** - Few epochs to find promising ranges
5. **Track everything** - Use wandb or tensorboard

Want me to queue some experiments with different hyperparameters?"""

        else:
            return f"""I'm here to help with your experiments!

Current context:
```
{exp_context[:400]}
```

I can help with:
• Debugging errors and analyzing logs
• Suggesting hyperparameters
• Explaining ML concepts
• Reviewing training strategies
• Memory optimization

What specifically would you like to discuss?"""
