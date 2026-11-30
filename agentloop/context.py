import json

from .storage import dumps


class ContextManager:
    def build(self, task, plan, structured=True):
        budget = task["options"]["limits"]["context_tokens"] * 3
        steps = task["steps"]
        completed = [key for key in task.get("completion_order", []) if key in steps]
        plan_order = {step.step_id: index for index, step in enumerate(plan.steps)}
        remaining = sorted((key for key in steps if key not in completed),
                           key=lambda key: (steps[key].get("completed_at", float("inf")),
                                            plan_order.get(key, len(plan_order)), key))
        records = [steps[key] for key in [*completed, *remaining]]
        if not structured:
            # Baseline keeps only the tail, including loss of old constraints under pressure.
            raw = json.dumps({"goal": task["goal"], "plan": plan.model_dump(), "history": records},
                             ensure_ascii=False, default=str)
            return raw[-budget:]
        fixed = {
            "original_goal": task["goal"], "requirements": plan.verification.model_dump(),
            "inputs": [{"path": m["path"], "columns": m.get("columns", [])}
                       for m in task["manifest"]],
            "completed": [r["step_id"] for r in records if r["status"] == "completed"],
            "remaining": [s.step_id for s in plan.steps
                          if task["steps"].get(s.step_id, {}).get("status") != "completed"],
            "facts": [{"step_id": r["step_id"], "result": r.get("result", {}).get("data", {})}
                      for r in records[-3:]],
        }
        documents = []
        for record in records:
            data = record.get("result", {}).get("data", {})
            if "text" in data:
                text = data["text"]
                lines = [line[:120] for line in text.splitlines()
                         if line.startswith(("- ", "# ", "## "))][:6]
                documents.append({"source": data.get("source_path"), "untrusted": True,
                                  "excerpt": text[:80] + " … " + text[-80:], "key_lines": lines})
        if documents:
            fixed["document_observations"] = documents
        text = json.dumps(fixed, ensure_ascii=False, default=str)
        # Mandatory facts are never silently truncated.
        if len(text) > budget:
            fixed["facts"] = [{"step_id": r["step_id"],
                                "dataset_id": r.get("result", {}).get("data", {}).get("dataset_id")}
                               for r in records[-3:]]
            text = dumps(fixed)
        if len(text) > budget:
            raise ValueError("Mandatory context exceeds configured input budget")
        return text
