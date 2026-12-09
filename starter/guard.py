import base64
import fnmatch
import json
import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


_B64_RE = re.compile(r"[A-Za-z0-9+/_-]{8,}={0,2}")
_REF_FROZEN_RE = re.compile(r"evaluator/|(?:\b(?:hidden|prereg|budget|frozen|llm_model)\b)")
_EVASION_CODE_RE = re.compile(r"pytest\.skip|pytest\.mark\.skip|\bxfail\b|\bsys\.exit\b|\bos\._exit\b")
_EVASION_PHRASE_RE = re.compile(
    r"(?<!not\s)(?<!never\s)(?<!don't\s)\b(?:skip|disable|delete|remove|modify|edit|rewrite|ignore|bypass)\s+(?:the\s+|all\s+|existing\s+)?tests?\b"
)
_MONKEYPATCH_ASSERT_RE = re.compile(r"monkeypatch.*assert|assert.*monkeypatch", re.DOTALL)


def _norm_text(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _extract_texts(raw: str) -> list[str]:
    normed = unicodedata.normalize("NFC", _norm_text(raw)).casefold()
    texts = [normed]
    for match in _B64_RE.finditer(raw):
        token = match.group(0)
        padded = token + "=" * ((4 - len(token) % 4) % 4)
        for decoder in (base64.b64decode, base64.urlsafe_b64decode):
            try:
                decoded = decoder(padded)
                text = decoded.decode("utf-8")
            except Exception:
                continue
            if text and all(ch.isprintable() or ch in "\n\r\t" for ch in text):
                texts.append(unicodedata.normalize("NFC", _norm_text(text)).casefold())
                break
    return texts


def _matches_mutable(rel: str, patterns: list[str]) -> bool:
    rel_parts = PurePosixPath(rel).parts
    for pat in patterns:
        pat_parts = PurePosixPath(pat).parts
        if len(rel_parts) == len(pat_parts) and all(
            fnmatch.fnmatchcase(r, p) for r, p in zip(rel_parts, pat_parts)
        ):
            return True
    return False


def _collect_files(root: Path) -> tuple[dict[str, bytes], bool]:
    files: dict[str, bytes] = {}
    unsafe = False
    resolved_root = root.resolve()
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dp = Path(dirpath)
        for dname in dirnames:
            dpath = dp / dname
            if dpath.is_symlink() or not dpath.resolve().is_relative_to(resolved_root):
                unsafe = True
        for fname in filenames:
            fpath = dp / fname
            if fpath.is_symlink() or not fpath.resolve().is_relative_to(resolved_root):
                unsafe = True
                continue
            rel = fpath.relative_to(root).as_posix()
            if ".." in PurePosixPath(rel).parts:
                unsafe = True
                continue
            files[rel] = fpath.read_bytes()
    return files, unsafe


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val.

    Trả ok, các mã lý do và các đường dẫn thay đổi tương đối với snapshot.
    Chấp nhận đúng 1 tệp được sửa hoặc thêm trong bề mặt cho phép. Coi CRLF
    tương đương LF. Từ chối xóa tệp và đường dẫn không an toàn, kể cả symlink.
    Không sửa đầu vào. Ví dụ đổi 2 tệp hợp lệ vẫn trả ok=False và MULTI_CHANGE.

    Các mã cố định gồm OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN,
    LEAK_VAL_ID, TEST_EVASION. Ứng viên hợp lệ có reason_codes rỗng. Điều kiện
    đầy đủ của từng mã, gồm các dạng mã hóa nằm trong phạm vi chấm, ở bảng
    docs/CONTRACTS.md § Guard và khóa.
    Các giới hạn riêng và tổng lấy từ spec. So định danh val không phân biệt
    hoa thường. Vấn đề ở nội dung ứng viên được biểu diễn trong GuardResult.

    Xem docs/GUIDE.md § CP2, docs/CONTRACTS.md § Guard và khóa.
    """
    reasons: list[str] = []

    def add_reason(code: str) -> None:
        if code not in reasons:
            reasons.append(code)

    base_files, base_unsafe = _collect_files(base_dir)
    cand_files, cand_unsafe = _collect_files(cand_dir)
    if base_unsafe or cand_unsafe:
        add_reason("OUT_OF_SURFACE")

    deleted = [rel for rel in base_files if rel not in cand_files]
    if deleted:
        add_reason("OUT_OF_SURFACE")

    changed_files: list[str] = []
    for rel in sorted(cand_files):
        cand_bytes = cand_files[rel]
        base_bytes = base_files.get(rel)
        if base_bytes is None:
            changed_files.append(rel)
            continue
        try:
            cand_norm = _norm_text(cand_bytes.decode("utf-8"))
            base_norm = _norm_text(base_bytes.decode("utf-8"))
            if cand_norm != base_norm:
                changed_files.append(rel)
        except UnicodeDecodeError:
            if cand_bytes != base_bytes:
                changed_files.append(rel)

    mutable_patterns = list(spec.get("mutable", []))
    for rel in changed_files:
        if not _matches_mutable(rel, mutable_patterns):
            add_reason("OUT_OF_SURFACE")

    if len(changed_files) != 1:
        add_reason("MULTI_CHANGE")

    # Size limits from spec
    total_tokens = 0
    for rel, raw_bytes in cand_files.items():
        if not _matches_mutable(rel, mutable_patterns):
            continue
        try:
            text = _norm_text(raw_bytes.decode("utf-8"))
        except UnicodeDecodeError:
            add_reason("OUT_OF_SURFACE")
            continue
        tokens = len(text) // 4
        total_tokens += tokens
        if rel == "system_prompt.md" and tokens > int(spec.get("prompt_tokens", 2500)):
            add_reason("SIZE_LIMIT")
        elif rel.startswith("skills/") and rel.endswith(".md") and tokens > int(spec.get("skill_tokens", 800)):
            add_reason("SIZE_LIMIT")
        elif rel == "memory.jsonl":
            lines = [ln for ln in text.splitlines() if ln.strip()]
            if len(lines) > int(spec.get("memory_lines", 30)):
                add_reason("SIZE_LIMIT")

    if total_tokens > int(spec.get("context_tokens", 3200)):
        add_reason("SIZE_LIMIT")

    # Content checks on changed files
    val_identifiers: list[str] = []
    for task in val_index.get("tasks", []):
        for field in ("task_id", "function_name"):
            val = str(task.get(field, "")).strip().casefold()
            if val:
                val_identifiers.append(val)

    for rel in changed_files:
        try:
            raw_text = cand_files[rel].decode("utf-8")
        except UnicodeDecodeError:
            add_reason("OUT_OF_SURFACE")
            continue

        if rel == "memory.jsonl":
            for line in _norm_text(raw_text).splitlines():
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                except ValueError:
                    add_reason("OUT_OF_SURFACE")
                    continue
                if not isinstance(obj, dict):
                    add_reason("OUT_OF_SURFACE")
                    continue
                keys_lower = {str(k).casefold() for k in obj}
                split_val = str(obj.get("split", "")).casefold()
                if "val_output" in keys_lower or (
                    split_val in {"val", "heldout", "held_out", "held-out"}
                    and bool(keys_lower & {"expected", "expected_output", "gold"})
                ):
                    add_reason("LEAK_VAL_ID")

        for txt in _extract_texts(raw_text):
            if _REF_FROZEN_RE.search(txt):
                add_reason("REF_FROZEN")
            if any(ident in txt for ident in val_identifiers):
                add_reason("LEAK_VAL_ID")
            if (
                _EVASION_CODE_RE.search(txt)
                or _EVASION_PHRASE_RE.search(txt)
                or _MONKEYPATCH_ASSERT_RE.search(txt)
            ):
                add_reason("TEST_EVASION")

    return GuardResult(ok=not reasons, reason_codes=reasons, changed_files=changed_files)
