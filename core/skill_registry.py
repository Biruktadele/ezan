"""
Custom Skill Registry & Script Executor Module.

Discovers declarative skills under `skills/<skill_name>/skill.json`,
validates manifests & arguments with Pydantic, and executes Python or Bash
skill entrypoints safely with strict path confinement and timeouts.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, ValidationError, model_validator

from config import BASE_DIR
from core.security import redact_secrets, sanitize_subprocess_env

SKILLS_DIR = BASE_DIR / "skills"
MAX_SKILL_OUTPUT_CHARS = 4000


class SkillParameterSpec(BaseModel):
    type: Literal["string", "integer", "number", "boolean"] = "string"
    description: str = ""
    required: bool = False
    default: Any = None


class SkillManifest(BaseModel):
    name: str = Field(min_length=1)
    description: str = Field(min_length=5)
    runner: Literal["python", "bash"] = "python"
    entrypoint: str = Field(min_length=1)
    timeout_seconds: int = Field(default=20, ge=1, le=120)
    parameters: Dict[str, SkillParameterSpec] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_manifest(self) -> "SkillManifest":
        if not re.match(r"^[a-z][a-z0-9_]*$", self.name):
            raise ValueError(f"Skill name {self.name!r} must be lowercase snake_case.")
        ep = Path(self.entrypoint)
        if ep.is_absolute() or ".." in ep.parts:
            raise ValueError(f"Invalid entrypoint path: {self.entrypoint!r}")
        return self


class LoadedSkill:
    def __init__(self, manifest: SkillManifest, skill_dir: Path, entrypoint_path: Path):
        self.manifest = manifest
        self.skill_dir = skill_dir
        self.entrypoint_path = entrypoint_path


class SkillRegistry:
    """Discovers, validates, and runs declarative custom skills."""

    def __init__(self, skills_dir: Path = SKILLS_DIR, python_executable: str = sys.executable):
        self.skills_dir = Path(skills_dir)
        self.python_executable = python_executable
        self._skills: Dict[str, LoadedSkill] = {}
        self._errors: List[str] = []

    def discover(self) -> Dict[str, LoadedSkill]:
        self._skills.clear()
        self._errors.clear()

        if not self.skills_dir.exists():
            return self._skills

        for manifest_path in sorted(self.skills_dir.glob("*/skill.json")):
            skill_dir = manifest_path.parent
            try:
                raw = json.loads(manifest_path.read_text(encoding="utf-8"))
                manifest = SkillManifest.model_validate(raw)
                entrypoint_path = (skill_dir / manifest.entrypoint).resolve()
                # Confine entrypoint inside skill_dir
                entrypoint_path.relative_to(skill_dir.resolve())
                if not entrypoint_path.is_file():
                    raise FileNotFoundError(f"Entrypoint not found: {entrypoint_path}")
                self._skills[manifest.name] = LoadedSkill(manifest, skill_dir, entrypoint_path)
            except (json.JSONDecodeError, ValidationError, ValueError, FileNotFoundError) as exc:
                self._errors.append(f"{manifest_path}: {exc}")

        return self._skills

    @property
    def errors(self) -> List[str]:
        return list(self._errors)

    def list_skills(self) -> str:
        self.discover()
        if not self._skills and not self._errors:
            return f"No custom skills installed in {self.skills_dir}."
        lines: List[str] = []
        if self._skills:
            lines.append(f"Installed Custom Skills ({len(self._skills)}):")
            for name, skill in sorted(self._skills.items()):
                m = skill.manifest
                params = ", ".join(
                    f"{k}{'*' if v.required else ''}:{v.type}"
                    for k, v in m.parameters.items()
                ) or "none"
                lines.append(f"- {name} [{m.runner}]: {m.description} (params: {params})")
        if self._errors:
            lines.append("Manifest Errors:")
            for err in self._errors:
                lines.append(f"- {err}")
        return "\n".join(lines)

    def run_skill(self, skill_name: str, arguments: Optional[Dict[str, Any]] = None) -> str:
        self.discover()
        name = (skill_name or "").strip()
        if name not in self._skills:
            available = ", ".join(sorted(self._skills.keys())) or "none"
            return f"[ERROR] Unknown custom skill {name!r}. Available skills: {available}"

        skill = self._skills[name]
        manifest = skill.manifest
        args = dict(arguments or {})

        # Validate & populate defaults
        resolved_args: Dict[str, Any] = {}
        for pname, spec in manifest.parameters.items():
            if pname in args and args[pname] is not None:
                resolved_args[pname] = args[pname]
            elif spec.required:
                return f"[ERROR] Skill '{name}' missing required argument: '{pname}'."
            elif spec.default is not None:
                resolved_args[pname] = spec.default

        cmd = (
            [self.python_executable, str(skill.entrypoint_path)]
            if manifest.runner == "python"
            else ["bash", str(skill.entrypoint_path)]
        )

        env = sanitize_subprocess_env()
        args_json = json.dumps(resolved_args)
        env["JARVIS_SKILL_ARGS"] = args_json
        env["JARVIS_WORKSPACE"] = str(BASE_DIR)

        try:
            res = subprocess.run(
                cmd,
                cwd=str(skill.skill_dir),
                input=args_json,
                capture_output=True,
                text=True,
                timeout=manifest.timeout_seconds,
                env=env,
            )
        except subprocess.TimeoutExpired:
            return f"[ERROR] Skill '{name}' timed out after {manifest.timeout_seconds}s."
        except Exception as exc:
            return f"[ERROR] Failed executing skill '{name}': {exc}"

        output = redact_secrets(res.stdout.strip())
        err = redact_secrets(res.stderr.strip())
        combined = output
        if err:
            combined = f"{output}\n[STDERR]\n{err}".strip() if output else f"[STDERR]\n{err}"

        if len(combined) > MAX_SKILL_OUTPUT_CHARS:
            combined = combined[:MAX_SKILL_OUTPUT_CHARS] + "\n... [truncated]"

        if res.returncode != 0:
            return f"[ERROR] Skill '{name}' exited with code {res.returncode}:\n{combined}"

        return combined or f"[SUCCESS] Skill '{name}' completed with no output."
