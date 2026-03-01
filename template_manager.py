"""Template management for experiment commands."""

import json
import re
import shlex
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, asdict

DATA_DIR = Path(__file__).parent / "data"
DATA_DIR.mkdir(exist_ok=True)
TEMPLATES_FILE = DATA_DIR / "templates.json"


@dataclass
class Template:
    """An experiment template."""
    name: str
    command: str
    description: str = ""
    category: str = "general"  # e.g., "prep", "train", "eval", "data"
    variables: Dict[str, str] = None  # {var_name: default_value}
    created_at: str = ""

    def __post_init__(self):
        if self.variables is None:
            self.variables = {}
        if not self.created_at:
            from datetime import datetime
            self.created_at = datetime.now().isoformat()

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Template":
        return cls(**data)

    def render(self, overrides: Dict[str, str] = None) -> str:
        """Render template with variable substitutions."""
        command = self.command

        # Apply default variables first
        for var_name, default_value in self.variables.items():
            placeholder = f"{{{var_name}}}"
            if placeholder in command:
                command = command.replace(placeholder, default_value)

        # Apply overrides
        if overrides:
            for var_name, value in overrides.items():
                # Replace both {var} and --var value patterns
                placeholder = f"{{{var_name}}}"
                if placeholder in command:
                    command = command.replace(placeholder, value)

                # Also try to replace --varname value patterns
                # This allows: --device cuda -> --device cpu
                pattern = rf"(--{re.escape(var_name)}\s+)(\S+)"
                command = re.sub(pattern, rf"\g<1>{value}", command)

                # And --varname=value patterns
                pattern = rf"(--{re.escape(var_name)}=)(\S+)"
                command = re.sub(pattern, rf"\g<1>{value}", command)

        return command


class TemplateManager:
    """Manage experiment templates."""

    def __init__(self):
        self.templates: Dict[str, Template] = {}
        self.load()

    def load(self):
        """Load templates from disk."""
        if TEMPLATES_FILE.exists():
            try:
                data = json.loads(TEMPLATES_FILE.read_text())
                self.templates = {
                    k: Template.from_dict(v)
                    for k, v in data.get("templates", {}).items()
                }
            except Exception as e:
                print(f"Failed to load templates: {e}")

    def save(self):
        """Save templates to disk."""
        try:
            data = {
                "templates": {k: v.to_dict() for k, v in self.templates.items()}
            }
            TEMPLATES_FILE.write_text(json.dumps(data, indent=2))
        except Exception as e:
            print(f"Failed to save templates: {e}")

    def add_template(
        self,
        name: str,
        command: str,
        description: str = "",
        category: str = "general",
        extract_vars: bool = True
    ) -> Template:
        """Add a new template."""
        variables = {}

        if extract_vars:
            # Auto-extract variables from {varname} syntax
            var_matches = re.findall(r"\{(\w+)(?::([^}]+))?\}", command)
            for var_match in var_matches:
                var_name = var_match[0]
                default_value = var_match[1] if len(var_match) > 1 and var_match[1] else ""
                variables[var_name] = default_value

        template = Template(
            name=name,
            command=command,
            description=description,
            category=category,
            variables=variables
        )

        self.templates[name] = template
        self.save()
        return template

    def get_template(self, name: str) -> Optional[Template]:
        """Get a template by name."""
        return self.templates.get(name)

    def delete_template(self, name: str) -> bool:
        """Delete a template."""
        if name in self.templates:
            del self.templates[name]
            self.save()
            return True
        return False

    def list_templates(self, category: Optional[str] = None) -> List[Template]:
        """List all templates, optionally filtered by category."""
        templates = list(self.templates.values())
        if category:
            templates = [t for t in templates if t.category == category]
        # Sort by category then name
        templates.sort(key=lambda x: (x.category, x.name))
        return templates

    def get_categories(self) -> List[str]:
        """Get all unique categories."""
        categories = set(t.category for t in self.templates.values())
        return sorted(list(categories))

    def render_template(self, name: str, overrides: Dict[str, str] = None) -> Optional[str]:
        """Render a template with optional overrides."""
        template = self.get_template(name)
        if not template:
            return None
        return template.render(overrides)

    def parse_overrides(self, args: List[str]) -> Dict[str, str]:
        """Parse override arguments like --key value or key=value."""
        overrides = {}
        i = 0
        while i < len(args):
            arg = args[i]

            # Handle --key value
            if arg.startswith("--"):
                key = arg[2:]  # Remove --
                if i + 1 < len(args) and not args[i + 1].startswith("--"):
                    overrides[key] = args[i + 1]
                    i += 2
                else:
                    # Flag style --key (treat as True)
                    overrides[key] = "true"
                    i += 1
            # Handle key=value
            elif "=" in arg:
                key, value = arg.split("=", 1)
                overrides[key] = value
                i += 1
            else:
                i += 1

        return overrides

    def format_template_list(self, templates: List[Template]) -> str:
        """Format template list for display."""
        if not templates:
            return "📋 No templates saved.\n\nUse `/template save <name> <command>` to create one."

        lines = ["📋 **Experiment Templates**\n"]

        current_category = None
        for t in templates:
            if t.category != current_category:
                current_category = t.category
                lines.append(f"\n**{current_category.upper()}**")

            desc = f" - {t.description}" if t.description else ""
            var_info = ""
            if t.variables:
                var_list = ", ".join(f"{k}={v}" for k, v in t.variables.items() if v)
                if var_list:
                    var_info = f"\n   📝 vars: {var_list}"

            lines.append(f"• `{t.name}`{desc}{var_info}")

        lines.append("\n\n**Usage:** `/template run <name> [overrides]`")
        lines.append("Example: `/template run slue_rqvae --device cpu`")

        return "\n".join(lines)

    def format_template_detail(self, template: Template) -> str:
        """Format detailed template info."""
        lines = [
            f"📋 **Template: {template.name}**\n",
            f"**Category:** {template.category}",
        ]

        if template.description:
            lines.append(f"**Description:** {template.description}")

        lines.append(f"\n**Command:**\n```\n{template.command}\n```")

        if template.variables:
            lines.append("\n**Variables (with defaults):**")
            for var, default in template.variables.items():
                default_str = f" = {default}" if default else " (no default)"
                lines.append(f"  • `{var}`{default_str}")

        lines.append("\n**Run:**")
        lines.append(f"`/template run {template.name}`")
        if template.variables:
            lines.append(f"`/template run {template.name} --varname value`")

        return "\n".join(lines)

    def suggest_variables(self, command: str) -> List[Tuple[str, str]]:
        """Suggest common variables based on command patterns."""
        suggestions = []

        # Common patterns to detect
        patterns = [
            (r"--device\s+(\S+)", "device", "cuda/cpu"),
            (r"--batch[_-]?size\s+(\d+)", "batch_size", "batch size"),
            (r"--lr\s+([\d.e-]+)", "lr", "learning rate"),
            (r"--epochs?\s+(\d+)", "epochs", "number of epochs"),
            (r"--checkpoint[s]?\s+(\S+)", "checkpoint", "checkpoint path"),
            (r"--output[s]?\s+(\S+)", "output", "output path"),
            (r"--config\s+(\S+)", "config", "config file"),
            (r"--model[_-]?name\s+(\S+)", "model_name", "model name"),
            (r"--seed\s+(\d+)", "seed", "random seed"),
        ]

        for pattern, var_name, description in patterns:
            match = re.search(pattern, command, re.IGNORECASE)
            if match:
                current_value = match.group(1)
                suggestions.append((var_name, current_value, description))

        return suggestions


# Global instance
template_manager = TemplateManager()
