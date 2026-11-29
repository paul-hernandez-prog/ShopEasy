from datetime import datetime
from uuid import UUID


def fmt(value):
    if value is None:
        return "-"
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, UUID):
        return str(value)[:8] + "..."
    return str(value)


def table(rows, columns):
    """Return rows (list of dicts) as an aligned text table."""
    cells = [[fmt(row.get(col)) for col in columns] for row in rows]
    widths = [max([len(col)] + [len(r[i]) for r in cells]) for i, col in enumerate(columns)]
    line = "+-" + "-+-".join("-" * w for w in widths) + "-+"
    out = [line,
           "| " + " | ".join(col.ljust(w) for col, w in zip(columns, widths)) + " |",
           line]
    out += ["| " + " | ".join(c.ljust(w) for c, w in zip(r, widths)) + " |" for r in cells]
    if not cells:
        out.append("| " + "(no rows)".ljust(sum(widths) + 3 * (len(widths) - 1)) + " |")
    out.append(line)
    return "\n".join(out)
