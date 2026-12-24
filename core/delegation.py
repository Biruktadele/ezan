"""
Subagent Orchestration & Task Delegation Module.

Allows JARVIS to decompose multi-step requests and delegate specialized subtasks
to focused worker profiles (research, code, system) in parallel threads, then
aggregate clean, human-readable results without exposing raw internal payloads.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable, Dict, List, Optional

ALLOWED_ROLES = ("research", "code", "system")


class TaskDelegator:
    """Lightweight in-process orchestrator for specialized JARVIS sub-workers."""

    def __init__(self, tools_executor: Callable[[str, Dict[str, Any]], str], max_workers: int = 3):
        self._exec = tools_executor
        self.max_workers = max(1, min(int(max_workers or 3), 4))

    def _run_worker(self, role: str, task: str, target: str = "") -> Dict[str, Any]:
        role_norm = (role or "research").strip().lower()
        task_clean = (task or "").strip()
        target_clean = (target or "").strip()

        if role_norm not in ALLOWED_ROLES:
            return {
                "role": role_norm,
                "task": task_clean,
                "ok": False,
                "output": f"Unsupported worker role '{role_norm}'. Allowed: {', '.join(ALLOWED_ROLES)}.",
            }

        try:
            if role_norm == "research":
                query = target_clean or task_clean
                out = self._exec("web_search", {"query": query, "max_results": 4})
                return {"role": "research", "task": task_clean, "ok": True, "output": out}

            if role_norm == "code":
                review_target = target_clean or "."
                mode = "file" if (target_clean and "." in target_clean.split("/")[-1]) else "diff"
                out = self._exec("review_code", {"target_path": review_target, "mode": mode})
                return {"role": "code", "task": task_clean, "ok": True, "output": out}

            # role_norm == "system"
            sys_out = self._exec("get_system_status", {})
            win_out = self._exec("list_open_windows", {})
            combined = f"{sys_out}\n\n{win_out}".strip()
            return {"role": "system", "task": task_clean, "ok": True, "output": combined}
        except Exception as exc:
            return {"role": role_norm, "task": task_clean, "ok": False, "output": f"Worker error: {exc}"}

    def delegate(self, role: str, task: str, target: str = "") -> str:
        """Delegate a single specialized task to a worker profile."""
        res = self._run_worker(role=role, task=task, target=target)
        status = "Completed" if res["ok"] else "Failed"
        return f"### Sub-Worker Result ({res['role'].title()} · {status})\n{res['output']}"

    def run_workflow(self, subtasks: List[Dict[str, Any]]) -> str:
        """Execute multiple independent subtasks in parallel and return a merged report."""
        if not subtasks:
            return "No subtasks provided for workflow delegation."

        ordered: List[Optional[Dict[str, Any]]] = [None] * len(subtasks)
        with ThreadPoolExecutor(max_workers=min(self.max_workers, len(subtasks))) as pool:
            future_to_idx = {
                pool.submit(
                    self._run_worker,
                    str(st.get("role", "research")),
                    str(st.get("task", "")),
                    str(st.get("target", "")),
                ): idx
                for idx, st in enumerate(subtasks)
            }
            for fut in as_completed(future_to_idx):
                ordered[future_to_idx[fut]] = fut.result()

        sections: List[str] = ["Delegated Workflow Report:"]
        for idx, res in enumerate(ordered, start=1):
            if res is None:
                continue
            status = "Completed" if res["ok"] else "Failed"
            header = f"{idx}. **{res['role'].title()} Worker** ({status})"
            if res.get("task"):
                header += f" — {res['task']}"
            sections.append(f"{header}\n{res['output']}")
        return "\n\n".join(sections)
