import json
import shutil
from pathlib import Path

# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata. Nên đọc trước khi viết hai hàm bên dưới.
from harness.proposals import Proposal, parse_proposal, write_candidate_record


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    """Nhận các cụm dev và snapshot v0, trả messages chứa role và content.

    Message cuối có content là chuỗi JSON với 3 khóa split ("dev"), cards và
    config. Card lấy từ các cụm đầu danh sách theo đúng thứ tự nhận vào, tối
    đa min(3, max_cards) và không âm. Mỗi card có key, count (len task_ids) và
    events tóm tắt từ dev (chỉ giữ suite, passed, attempt, failed_tags).
    config ánh xạ đường dẫn tương đối (system_prompt.md, skills/*.md,
    memory.jsonl) sang nội dung của snapshot. Không gửi nội dung test hoặc
    metadata riêng của evaluator. Từ chối cụm ngoài dev
    bằng ValueError. Ví dụ 5 cụm dev với max_cards=9 cho tối đa 3 card.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    if max_cards < 0:
        raise ValueError("max_cards phải >= 0")
    for cluster in clusters:
        if not isinstance(cluster, dict) or cluster.get("split") != "dev":
            raise ValueError("Chỉ chấp nhận cụm thuộc split dev")

    limit = min(3, max_cards)
    cards: list[dict] = []
    for cluster in clusters[:limit]:
        events: list[dict] = []
        for item in cluster.get("evidence", []):
            if item.get("split", "dev") != "dev":
                raise ValueError("Evidence phải thuộc split dev")
            ev = item.get("event", {})
            events.append({
                "suite": ev.get("suite"),
                "passed": ev.get("passed"),
                "attempt": ev.get("attempt"),
                "failed_tags": list(ev.get("failed_tags") or []),
            })
        cards.append({
            "key": cluster["key"],
            "count": len(cluster.get("task_ids", [])),
            "events": events,
        })

    config: dict[str, str] = {}
    prompt_path = config_dir / "system_prompt.md"
    if prompt_path.is_file():
        config["system_prompt.md"] = prompt_path.read_text(encoding="utf-8")
    skills_dir = config_dir / "skills"
    if skills_dir.is_dir():
        for skill_path in sorted(skills_dir.glob("*.md")):
            if skill_path.is_file():
                config[f"skills/{skill_path.name}"] = skill_path.read_text(encoding="utf-8")
    memory_path = config_dir / "memory.jsonl"
    if memory_path.is_file():
        config["memory.jsonl"] = memory_path.read_text(encoding="utf-8")

    payload = {"split": "dev", "cards": cards, "config": config}
    return [
        {
            "role": "system",
            "content": "Analyze the dev failure clusters and propose one targeted configuration improvement.",
        },
        {
            "role": "user",
            "content": json.dumps(payload, ensure_ascii=False),
        },
    ]


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    """Áp Proposal lên bản sao snapshot base_dir và trả đường dẫn out_dir.

    Tạo đúng 1 thay đổi cấu hình, rồi gọi write_candidate_record(out_dir,
    proposal, before, after) với nội dung trước và sau của target_file để ghi
    diff cạnh out_dir và results/candidate.json. edit_prompt và add_skill thay
    hoặc tạo cả tệp, add_memory nối vào cuối memory.jsonl. Không sửa
    state.json: checksum memory do bước release tính lại, sửa ở đây sẽ thành
    tệp đổi thứ hai và bị guard từ chối. Giữ nguyên các tệp khác. Từ chối ghi đè thư mục
    ứng viên, skill trùng và thay đổi rỗng bằng ValueError. Lỗi đọc hoặc ghi
    có thể gây OSError. Ví dụ nối 3 dòng memory chỉ đổi 1 tệp và sinh 1 diff.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    if out_dir.exists():
        raise ValueError(f"Thư mục ứng viên đã tồn tại: {out_dir}")
    if not proposal.content or not proposal.content.strip():
        raise ValueError("Nội dung đề xuất rỗng")

    kind = proposal.change_type
    base_target = base_dir / proposal.target_file
    if kind == "edit_prompt":
        before = base_target.read_text(encoding="utf-8")
        after = proposal.content
        if before.replace("\r\n", "\n") == after.replace("\r\n", "\n"):
            raise ValueError("Thay đổi prompt rỗng")
    elif kind == "add_skill":
        if base_target.exists():
            raise ValueError(f"Skill đã tồn tại: {proposal.target_file}")
        before = ""
        after = proposal.content
    elif kind == "add_memory":
        before = base_target.read_text(encoding="utf-8") if base_target.is_file() else ""
        addition = proposal.content.strip() + "\n"
        prefix = before if (not before or before.endswith("\n")) else before + "\n"
        after = prefix + addition
        if after == before:
            raise ValueError("Thay đổi memory rỗng")
    else:
        raise ValueError(f"Loại thay đổi không hợp lệ: {kind}")

    shutil.copytree(base_dir, out_dir)
    out_target = out_dir / proposal.target_file
    out_target.parent.mkdir(parents=True, exist_ok=True)
    with open(out_target, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(after)

    write_candidate_record(out_dir, proposal, before, after)
    return out_dir
