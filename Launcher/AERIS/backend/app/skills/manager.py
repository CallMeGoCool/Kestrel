"""Safe discovery and activation for local AERIS skills."""
from __future__ import annotations
import json, os, re
from pathlib import Path
from typing import Any
from app.database import get_setting, set_setting
AERIS_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SKILLS_ROOT = AERIS_ROOT / "skills"
ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")
def skills_root() -> Path:
    configured = os.environ.get("AERIS_SKILLS_DIR")
    return (Path(configured).expanduser() if configured else DEFAULT_SKILLS_ROOT).resolve()
def _read_skill(directory: Path, root: Path) -> dict[str, Any] | None:
    try:
        resolved = directory.resolve(strict=True); resolved.relative_to(root)
        manifest_path, instructions_path = resolved / "skill.json", resolved / "SKILL.md"
        if not manifest_path.is_file() or not instructions_path.is_file(): return None
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(manifest, dict): return None
        sid, name = manifest.get("id"), manifest.get("name")
        version, description = manifest.get("version", "0.1.0"), manifest.get("description", "")
        if not isinstance(sid, str) or not ID_PATTERN.fullmatch(sid): return None
        if not isinstance(name, str) or not name.strip() or len(name) > 100: return None
        if not isinstance(version, str) or len(version) > 40: return None
        if not isinstance(description, str) or len(description) > 500: return None
        instructions = instructions_path.read_text(encoding="utf-8")
        if len(instructions) > 200_000: return None
        tags = manifest.get("tags", [])
        if not isinstance(tags, list) or any(not isinstance(tag, str) for tag in tags): tags = []
        return {"id": sid, "name": name.strip(), "version": version, "description": description.strip(), "tags": tags[:20], "instructions": instructions, "path": str(resolved)}
    except (OSError, ValueError, TypeError): return None
def discover_skills(*, root: Path | None = None, path=None) -> list[dict[str, Any]]:
    directory = (root or skills_root()).resolve()
    if not directory.exists(): return []
    enabled = set(get_setting("aeris.skills.enabled", [], path=path) or [])
    result = []
    for child in sorted(directory.iterdir(), key=lambda item: item.name.casefold()):
        skill = _read_skill(child, directory) if child.is_dir() else None
        if skill:
            skill["enabled"] = skill["id"] in enabled; skill["instructions"] = None; result.append(skill)
    return result
def set_skill_enabled(skill_id: str, enabled: bool, *, path=None) -> dict[str, Any] | None:
    if not isinstance(skill_id, str) or not ID_PATTERN.fullmatch(skill_id): return None
    if skill_id not in {item["id"] for item in discover_skills(path=path)}: return None
    current = set(get_setting("aeris.skills.enabled", [], path=path) or [])
    current.add(skill_id) if enabled else current.discard(skill_id)
    set_setting("aeris.skills.enabled", sorted(current), path=path)
    return next(item for item in discover_skills(path=path) if item["id"] == skill_id)
def load_enabled_instructions(skill_ids: list[str] | None = None, *, path=None) -> list[dict[str, str]]:
    enabled = set(get_setting("aeris.skills.enabled", [], path=path) or [])
    if skill_ids is not None: enabled.intersection_update(skill_ids)
    root, loaded = skills_root(), []
    if not root.exists(): return loaded
    for child in sorted(root.iterdir(), key=lambda item: item.name.casefold()):
        skill = _read_skill(child, root) if child.is_dir() else None
        if skill and skill["id"] in enabled: loaded.append({"id": skill["id"], "name": skill["name"], "instructions": skill["instructions"]})
    return loaded
