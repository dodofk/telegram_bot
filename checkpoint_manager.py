"""Checkpoint management for model files."""

import os
import re
from pathlib import Path
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass
from datetime import datetime


@dataclass
class CheckpointInfo:
    """Information about a checkpoint file."""
    path: Path
    name: str
    size_mb: float
    modified_time: datetime
    epoch: Optional[int] = None
    step: Optional[int] = None
    is_best: bool = False
    is_final: bool = False

    def to_dict(self) -> dict:
        return {
            "path": str(self.path),
            "name": self.name,
            "size_mb": round(self.size_mb, 2),
            "modified": self.modified_time.isoformat(),
            "epoch": self.epoch,
            "step": self.step,
            "is_best": self.is_best,
            "is_final": self.is_final,
        }


class CheckpointManager:
    """Manage model checkpoints with smart filtering and batch operations."""

    # Common checkpoint patterns
    CKPT_PATTERNS = [
        r".*epoch[_-]?(\d+).*\.(pt|pth|ckpt|safetensors)$",
        r".*step[_-]?(\d+).*\.(pt|pth|ckpt|safetensors)$",
        r".*checkpoint[_-]?(\d+).*\.(pt|pth|ckpt|safetensors)$",
        r".*model[_-]?(\d+).*\.(pt|pth|ckpt|safetensors)$",
        r"best.*\.(pt|pth|ckpt|safetensors)$",
        r"final.*\.(pt|pth|ckpt|safetensors)$",
        r"last.*\.(pt|pth|ckpt|safetensors)$",
        r".*\.(pt|pth|ckpt|safetensors)$",  # Generic match last
    ]

    def __init__(self, search_paths: Optional[List[str]] = None):
        """Initialize with search paths."""
        self.search_paths = search_paths or [
            ".",
            "./checkpoints",
            "./ckpt",
            "./models",
            "./outputs",
            "./experiments",
        ]

    def find_checkpoints(self, pattern: Optional[str] = None) -> List[CheckpointInfo]:
        """Find all checkpoint files."""
        checkpoints = []
        seen = set()

        for base_path in self.search_paths:
            path = Path(base_path)
            if not path.exists():
                continue

            # Search for checkpoint files
            for ext in ["*.pt", "*.pth", "*.ckpt", "*.safetensors"]:
                for file_path in path.rglob(ext):
                    if file_path in seen:
                        continue
                    seen.add(file_path)

                    # Apply custom pattern filter if provided
                    if pattern and not re.search(pattern, file_path.name, re.IGNORECASE):
                        continue

                    info = self._parse_checkpoint(file_path)
                    checkpoints.append(info)

        # Sort by modification time (newest first)
        checkpoints.sort(key=lambda x: x.modified_time, reverse=True)
        return checkpoints

    def _parse_checkpoint(self, file_path: Path) -> CheckpointInfo:
        """Parse checkpoint file metadata."""
        name = file_path.name
        stat = file_path.stat()
        size_mb = stat.st_size / (1024 * 1024)
        modified = datetime.fromtimestamp(stat.st_mtime)

        # Extract epoch/step from filename
        epoch = None
        step = None
        is_best = False
        is_final = False

        # Try to extract epoch
        epoch_match = re.search(r"epoch[_-]?(\d+)", name, re.IGNORECASE)
        if epoch_match:
            epoch = int(epoch_match.group(1))

        # Try to extract step
        step_match = re.search(r"step[_-]?(\d+)", name, re.IGNORECASE)
        if step_match:
            step = int(step_match.group(1))

        # Check if best checkpoint
        if re.search(r"\b(best|optimal|top)\b", name, re.IGNORECASE):
            is_best = True

        # Check if final checkpoint
        if re.search(r"\b(final|last|latest)\b", name, re.IGNORECASE):
            is_final = True

        return CheckpointInfo(
            path=file_path,
            name=name,
            size_mb=size_mb,
            modified_time=modified,
            epoch=epoch,
            step=step,
            is_best=is_best,
            is_final=is_final,
        )

    def get_summary(self) -> Dict:
        """Get summary statistics of checkpoints."""
        checkpoints = self.find_checkpoints()

        if not checkpoints:
            return {"count": 0, "total_size_mb": 0, "by_directory": {}}

        total_size = sum(cp.size_mb for cp in checkpoints)

        # Group by directory
        by_dir = {}
        for cp in checkpoints:
            dir_name = str(cp.path.parent)
            if dir_name not in by_dir:
                by_dir[dir_name] = {"count": 0, "size_mb": 0}
            by_dir[dir_name]["count"] += 1
            by_dir[dir_name]["size_mb"] += cp.size_mb

        return {
            "count": len(checkpoints),
            "total_size_mb": round(total_size, 2),
            "total_size_gb": round(total_size / 1024, 2),
            "by_directory": {
                k: {"count": v["count"], "size_mb": round(v["size_mb"], 2)}
                for k, v in by_dir.items()
            },
            "best_checkpoints": [
                cp.name for cp in checkpoints if cp.is_best
            ],
            "final_checkpoints": [
                cp.name for cp in checkpoints if cp.is_final
            ],
        }

    def delete_checkpoints(
        self,
        strategy: str = "smart",
        keep_epochs: Optional[List[int]] = None,
        keep_last_n: int = 2,
        dry_run: bool = True,
    ) -> Tuple[List[str], float]:
        """
        Delete checkpoints based on strategy.

        Strategies:
        - "smart": Keep best, final, and keep_last_n most recent
        - "keep_epochs": Keep specific epochs + best/final
        - "all_except_last": Delete all except last N
        - "older_than": Delete checkpoints older than N days

        Returns: (deleted_files, freed_space_mb)
        """
        checkpoints = self.find_checkpoints()
        if not checkpoints:
            return [], 0.0

        to_delete = []
        to_keep = []

        if strategy == "smart":
            # Keep best, final, and last N
            kept_count = 0
            for cp in checkpoints:
                if cp.is_best or cp.is_final:
                    to_keep.append(cp)
                elif kept_count < keep_last_n:
                    to_keep.append(cp)
                    kept_count += 1
                else:
                    to_delete.append(cp)

        elif strategy == "keep_epochs" and keep_epochs:
            # Keep specific epochs, best, final
            for cp in checkpoints:
                if cp.is_best or cp.is_final:
                    to_keep.append(cp)
                elif cp.epoch in keep_epochs:
                    to_keep.append(cp)
                else:
                    to_delete.append(cp)

        elif strategy == "all_except_last":
            # Keep only last N
            to_keep = checkpoints[:keep_last_n]
            to_delete = checkpoints[keep_last_n:]

        elif strategy == "final_only":
            # Keep only final/best checkpoints
            for cp in checkpoints:
                if cp.is_best or cp.is_final:
                    to_keep.append(cp)
                else:
                    to_delete.append(cp)

        else:
            return [], 0.0

        # Calculate space to be freed
        freed_space = sum(cp.size_mb for cp in to_delete)

        if dry_run:
            return [cp.name for cp in to_delete], freed_space

        # Actually delete files
        deleted = []
        for cp in to_delete:
            try:
                os.remove(cp.path)
                deleted.append(cp.name)
            except Exception as e:
                print(f"Failed to delete {cp.path}: {e}")

        return deleted, freed_space

    def format_checkpoint_list(
        self,
        checkpoints: List[CheckpointInfo],
        max_items: int = 20,
        show_details: bool = True,
    ) -> str:
        """Format checkpoint list for display."""
        if not checkpoints:
            return "No checkpoints found."

        lines = [f"📦 **Checkpoints ({len(checkpoints)} total)**\n"]

        total_size = sum(cp.size_mb for cp in checkpoints)
        lines.append(f"💾 Total size: {total_size:.1f} MB ({total_size/1024:.2f} GB)\n")

        # Show checkpoints
        for i, cp in enumerate(checkpoints[:max_items], 1):
            tags = []
            if cp.is_best:
                tags.append("⭐")
            if cp.is_final:
                tags.append("🏁")
            if cp.epoch is not None:
                tags.append(f"E{cp.epoch}")

            tag_str = " ".join(tags)
            if tag_str:
                tag_str = f" {tag_str}"

            if show_details:
                lines.append(
                    f"{i}. `{cp.name}`{tag_str}\n"
                    f"   📁 `{cp.path.parent}`\n"
                    f"   💾 {cp.size_mb:.1f} MB | 📅 {cp.modified_time.strftime('%m-%d %H:%M')}"
                )
            else:
                lines.append(f"{i}. `{cp.name}`{tag_str} ({cp.size_mb:.1f} MB)")

        if len(checkpoints) > max_items:
            lines.append(f"\n... and {len(checkpoints) - max_items} more")

        return "\n".join(lines)

    def get_deletion_preview(
        self,
        strategy: str,
        keep_epochs: Optional[List[int]] = None,
        keep_last_n: int = 2,
    ) -> str:
        """Get a preview of what would be deleted."""
        to_delete, freed = self.delete_checkpoints(
            strategy=strategy,
            keep_epochs=keep_epochs,
            keep_last_n=keep_last_n,
            dry_run=True,
        )

        if not to_delete:
            return "✅ No checkpoints to delete with current strategy."

        lines = [
            f"🗑️ **Deletion Preview ({strategy})**\n",
            f"Files to delete: {len(to_delete)}",
            f"Space to free: {freed:.1f} MB ({freed/1024:.2f} GB)\n",
            "Files that will be **KEPT**:",
        ]

        # Show what will be kept
        all_checkpoints = self.find_checkpoints()
        kept_names = {cp.name for cp in all_checkpoints} - set(to_delete)

        for cp in all_checkpoints:
            if cp.name in kept_names:
                tags = []
                if cp.is_best:
                    tags.append("⭐best")
                if cp.is_final:
                    tags.append("🏁final")
                if cp.epoch is not None:
                    tags.append(f"epoch{cp.epoch}")

                tag_str = f" ({', '.join(tags)})" if tags else ""
                lines.append(f"  ✅ `{cp.name}`{tag_str}")

        lines.append("\nFiles that will be **DELETED**:")
        for name in to_delete[:10]:
            lines.append(f"  🗑️ `{name}`")

        if len(to_delete) > 10:
            lines.append(f"  ... and {len(to_delete) - 10} more")

        lines.append(f"\n⚠️ Use `/checkpoints delete {strategy} confirm` to actually delete.")

        return "\n".join(lines)
