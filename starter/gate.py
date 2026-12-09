import math

# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci


class EvidenceError(ValueError):
    pass


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ.

    lock có tasks (map task_id sang sha256, protected, family), lock_hash,
    base_hash, cand_hash, evaluator_hash, budget_hash. Mọi vi phạm sau, và mọi
    dòng làm TraceRow.from_dict ném lỗi, đều gây EvidenceError:

    1. Mỗi nhánh có đúng tập task_id của lock, không thiếu, trùng hoặc thừa.
    2. split là "val", version là "v0" ở base và "v1" ở cand.
    3. config_hash bằng base_hash hoặc cand_hash theo nhánh; task_hash, family,
       protected khớp mục tác vụ; evaluator_hash, budget_hash, lock_hash khớp.
    4. usage.call_ids là list gồm 1 đến 3 phần tử khác nhau.
    5. Cả hai nhánh cùng một bộ (mode, model, seed, run_id).
    6. pair_order: sắp task_id, cặp thứ i (từ 0) dùng hai số 2i và 2i+1. i chẵn
       thì v0 nhận 2i, i lẻ thì v1 nhận 2i. Ví dụ task a: v0=0, v1=1; task b:
       v1=2, v0=3.

    Ví dụ 39 trong 40 task_id là lỗi, CLI ghi ERROR và thoát 2.

    Xem docs/GUIDE.md § CP4, docs/CONTRACTS.md § Bằng chứng gate.
    """
    if not isinstance(lock, dict) or not isinstance(lock.get("tasks"), dict):
        raise EvidenceError("Thiếu thông tin lock hợp lệ")

    expected_tasks = lock["tasks"]
    expected_ids = set(expected_tasks)
    shared_meta = None
    branch_maps: dict[str, dict[str, dict]] = {}

    for rows, exp_version, exp_config_hash in (
        (base, "v0", lock.get("base_hash")),
        (cand, "v1", lock.get("cand_hash")),
    ):
        seen: dict[str, dict] = {}
        for row in rows:
            try:
                TraceRow.from_dict(row)
            except (ValueError, TypeError, KeyError) as exc:
                raise EvidenceError(f"Dòng trace không hợp lệ: {exc}") from exc

            tid = row["task_id"]
            if tid in seen:
                raise EvidenceError(f"Trùng task_id {tid} ở nhánh {exp_version}")
            if tid not in expected_ids:
                raise EvidenceError(f"task_id {tid} không nằm trong lock")
            if row["split"] != "val":
                raise EvidenceError(f"Sai split ở {tid}: {row['split']}")
            if row["version"] != exp_version:
                raise EvidenceError(f"Sai version ở {tid}: {row['version']}")
            if row["config_hash"] != exp_config_hash:
                raise EvidenceError(f"Sai config_hash ở {tid} ({exp_version})")

            meta = expected_tasks[tid]
            if row["task_hash"] != meta["sha256"]:
                raise EvidenceError(f"Sai task_hash ở {tid}")
            if row["family"] != meta["family"] or row["protected"] != meta["protected"]:
                raise EvidenceError(f"Sai family hoặc protected ở {tid}")
            if row["evaluator_hash"] != lock.get("evaluator_hash"):
                raise EvidenceError(f"Sai evaluator_hash ở {tid}")
            if row["budget_hash"] != lock.get("budget_hash"):
                raise EvidenceError(f"Sai budget_hash ở {tid}")
            if row["lock_hash"] != lock.get("lock_hash"):
                raise EvidenceError(f"Sai lock_hash ở {tid}")

            call_ids = row["usage"].get("call_ids")
            if (
                not isinstance(call_ids, list)
                or not (1 <= len(call_ids) <= 3)
                or len(set(call_ids)) != len(call_ids)
            ):
                raise EvidenceError(f"usage.call_ids không hợp lệ ở {tid}")

            row_meta = (row["mode"], row["model"], row["seed"], row["run_id"])
            if shared_meta is None:
                shared_meta = row_meta
            elif row_meta != shared_meta:
                raise EvidenceError(f"Lệch (mode, model, seed, run_id) ở {tid}")

            seen[tid] = row

        if set(seen) != expected_ids:
            missing = sorted(expected_ids - set(seen))
            raise EvidenceError(f"Thiếu {len(missing)} task_id ở nhánh {exp_version}")
        branch_maps[exp_version] = seen

    for idx, tid in enumerate(sorted(expected_ids)):
        exp_v0 = 2 * idx if idx % 2 == 0 else 2 * idx + 1
        exp_v1 = 2 * idx + 1 if idx % 2 == 0 else 2 * idx
        if branch_maps["v0"][tid]["pair_order"] != exp_v0 or branch_maps["v1"][tid]["pair_order"] != exp_v1:
            raise EvidenceError(f"Sai pair_order ở {tid}")


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp.

    Khóa kết quả gồm n11, b, c, n00, c_protected và flips. Ghép theo task_id
    dù thứ tự list khác nhau. Không có cặp đổi kết quả thì flips rỗng.
    Ví dụ 2 cặp từ trượt thành đạt và 1 cặp protected từ đạt thành trượt
    cho b=2, c=1, c_protected=1. Bằng chứng lỗi thuộc check_integrity.

    Xem docs/STATS.md § Bảng ghép cặp.
    """
    base_map = {row["task_id"]: row for row in base}
    cand_map = {row["task_id"]: row for row in cand}

    n11 = b = c = n00 = c_protected = 0
    flips: list[dict] = []
    for tid in sorted(base_map):
        p0 = bool(base_map[tid]["passed"])
        p1 = bool(cand_map[tid]["passed"])
        is_prot = tid in protected
        if p0 and p1:
            n11 += 1
        elif not p0 and p1:
            b += 1
            flips.append({
                "task_id": tid,
                "family": cand_map[tid]["family"],
                "direction": "b",
                "protected": is_prot,
            })
        elif p0 and not p1:
            c += 1
            if is_prot:
                c_protected += 1
            flips.append({
                "task_id": tid,
                "family": cand_map[tid]["family"],
                "direction": "c",
                "protected": is_prot,
            })
        else:
            n00 += 1

    return {
        "n11": n11,
        "b": b,
        "c": c,
        "n00": n00,
        "c_protected": c_protected,
        "flips": flips,
    }


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía.

    Giá trị nằm trong [0, 1]. Không có cặp bất đồng thì p=1. Đầu vào ngoài
    miền gây ValueError. Ví dụ b=10, c=4 cho p xấp xỉ 0,1796.

    Xem docs/STATS.md § McNemar exact.
    """
    if (
        isinstance(b, bool)
        or isinstance(c, bool)
        or not isinstance(b, int)
        or not isinstance(c, int)
        or b < 0
        or c < 0
    ):
        raise ValueError("b và c phải là số nguyên không âm")
    m = b + c
    if m == 0:
        return 1.0
    k = min(b, c)
    p = 2.0 * sum(math.comb(m, i) for i in range(k + 1)) / (2 ** m)
    return min(1.0, p)


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do.

    ACCEPT khi thỏa mọi ngưỡng gate, danh sách lý do khi đó rỗng hoặc chứa
    ghi chú. REJECT trả đúng một chuỗi tiếng Việt cho mỗi ngưỡng bị vi phạm,
    chỉ áp alpha nếu require_significance bật. Giá trị bằng
    ngưỡng được chấp nhận. Ví dụ gain=3 với min_net_gain=4 cho REJECT,
    CLI thoát 1. EvidenceError và ERROR thuộc bước kiểm bằng chứng.

    Xem docs/BENCHMARK.md § Ngưỡng, docs/CONTRACTS.md § Bằng chứng gate.
    """
    reasons: list[str] = []
    net_gain = stats["b"] - stats["c"]
    if net_gain < prereg["min_net_gain"]:
        reasons.append(f"Tăng ròng {net_gain} < min_net_gain ({prereg['min_net_gain']})")
    if stats["c"] > prereg["max_broken"]:
        reasons.append(f"Số bài bị làm hỏng {stats['c']} > max_broken ({prereg['max_broken']})")
    if stats["c_protected"] > prereg["max_protected_broken"]:
        reasons.append(
            f"Hồi quy protected {stats['c_protected']} > max_protected_broken ({prereg['max_protected_broken']})"
        )
    if stats["critical"] > prereg["max_critical"]:
        reasons.append(f"Lỗi nghiêm trọng {stats['critical']} > max_critical ({prereg['max_critical']})")
    if stats["token_increase_pct"] > prereg["max_token_increase_pct"]:
        reasons.append(
            f"Tăng token {stats['token_increase_pct']:.2f}% > max_token_increase_pct ({prereg['max_token_increase_pct']}%)"
        )
    if prereg.get("require_significance") and stats["p_value"] > prereg["alpha"]:
        reasons.append(f"Chưa đạt ý nghĩa thống kê p={stats['p_value']:.4f} > alpha ({prereg['alpha']})")

    if reasons:
        return ("REJECT", reasons)
    return ("ACCEPT", ["Đạt tất cả ngưỡng đã khóa"])
