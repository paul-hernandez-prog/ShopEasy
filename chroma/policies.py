"""Split the policy markdown files into chunks (one chunk per '## section')."""
import re
from pathlib import Path

POLICY_DIR = Path(__file__).parent / "data" / "policies"


def chunk_policy_file(path: Path) -> list[dict]:
    policy_type = path.stem.split("_")[0]  # shipping_policy.md -> shipping
    text = path.read_text(encoding="utf-8")
    sections = re.split(r"^##\s+", text, flags=re.MULTILINE)[1:]
    chunks = []
    for n, block in enumerate(sections, start=1):
        title, _, body = block.partition("\n")
        title, body = title.strip(), " ".join(body.split())
        chunks.append({
            "id": f"{policy_type}-{n:03d}",
            "document": f"{title}. {body}",
            "metadata": {
                "policy_type": policy_type,
                "source_doc": path.name,
                "section": title,
            },
        })
    return chunks


def load_policy_chunks(policy_dir: Path = POLICY_DIR) -> list[dict]:
    chunks = []
    for path in sorted(policy_dir.glob("*_policy.md")):
        chunks.extend(chunk_policy_file(path))
    return chunks
