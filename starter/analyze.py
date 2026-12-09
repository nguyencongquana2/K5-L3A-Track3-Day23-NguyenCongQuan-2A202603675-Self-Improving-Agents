import json
from dataclasses import dataclass
from pathlib import Path


class SplitError(ValueError):
    pass


@dataclass
class Cluster:
    key: str
    task_ids: list[str]
    evidence: list[dict]
    hypothesis: str = ""
    split: str = "dev"


def load_dev_trace(path: str) -> list[dict]:
    """Đọc tệp UTF-8 JSONL tại path, trả danh sách object theo thứ tự tệp.

    Bỏ dòng trắng, tệp rỗng cho danh sách rỗng. Một dòng thiếu split hoặc
    có split khác dev làm hỏng cả lượt đọc và gây SplitError. Tệp thiếu gây
    OSError, JSON lỗi gây ValueError. Ví dụ 2 dòng dev và 1 dòng trắng cho 2 row.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Tác vụ và trace.
    """
    text = Path(path).read_text(encoding="utf-8")
    rows: list[dict] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if not isinstance(row, dict) or row.get("split") != "dev":
            raise SplitError("Trace row thiếu split hoặc không thuộc split dev")
        rows.append(row)
    return rows


def cluster_failures(rows: list[dict], min_size: int = 3) -> list[Cluster]:
    """Nhận trace dev và kích thước cụm tối thiểu, trả các Cluster tất định.

    Cụm dùng khóa family:tag đầu tiên, chỉ gồm tác vụ trượt, tính task_id
    duy nhất. Evidence lưu tối thiểu 2 event test_result thật dưới dạng
    {task_id, split, event}. hypothesis ban đầu rỗng. Loại cụm nhỏ hoặc
    thiếu evidence. Từ chối split khác dev bằng SplitError và min_size < 1
    bằng ValueError. Ví dụ 3 tác vụ cùng họ và tag đủ evidence tạo 1 cụm
    với min_size=3, còn 2 tác vụ tạo 0 cụm.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Hàm học viên.
    """
    if min_size < 1:
        raise ValueError("min_size phải >= 1")
    for row in rows:
        if not isinstance(row, dict) or row.get("split") != "dev":
            raise SplitError("Trace row không thuộc split dev")

    groups: dict[str, dict] = {}
    for row in rows:
        if row.get("passed", False):
            continue
        family = row.get("family")
        if not family:
            continue
        tags = list(row.get("failed_tags") or [])
        events = [e for e in (row.get("events") or []) if isinstance(e, dict) and e.get("type") == "test_result"]
        if not tags:
            for ev in events:
                if ev.get("failed_tags"):
                    tags = list(ev["failed_tags"])
                    break
        if not tags:
            continue
        key = f"{family}:{tags[0]}"
        entry = groups.setdefault(key, {"task_ids": [], "seen_tasks": set(), "failing_ev": [], "all_ev": []})
        task_id = row.get("task_id")
        if task_id and task_id not in entry["seen_tasks"]:
            entry["seen_tasks"].add(task_id)
            entry["task_ids"].append(task_id)
        for ev in events:
            item = {"task_id": task_id, "split": "dev", "event": ev}
            if not ev.get("passed", True):
                entry["failing_ev"].append(item)
            entry["all_ev"].append(item)

    clusters: list[Cluster] = []
    for key in sorted(groups):
        entry = groups[key]
        task_ids = sorted(entry["task_ids"])
        evidence = entry["failing_ev"] if len(entry["failing_ev"]) >= 2 else entry["all_ev"]
        if len(task_ids) >= min_size and len(evidence) >= 2:
            clusters.append(Cluster(key=key, task_ids=task_ids, evidence=evidence, hypothesis="", split="dev"))

    clusters.sort(key=lambda c: (-len(c.task_ids), c.key))
    return clusters
