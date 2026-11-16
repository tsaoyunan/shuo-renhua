#!/usr/bin/env python3
"""Search the bundled Markdown corpus without treating it as verified fact."""

import argparse
import json
import re
import sys
from pathlib import Path

BLOCKED_MARKERS = ("慎用", "已过气", "已废弃", "待核", "待回填", "待补录")
REVIEW_MARKERS = ("需核时效", "规则需核最新")
CATEGORY_NOTES = {
    "标题库": "只借公式，不把示例当实测爆款。",
    "热点事件": "只作选题料，具体热点必须另核。",
    "数据榜单报告": "只作报告索引，数字必须回填原始来源。",
    "表情包配图文案": "配图需自制或另行确认授权。",
    "方言地域梗": "仅在作者会说、读者能懂时使用，并配普通话解释。",
    "职场黑话行业术语": "术语后紧跟白话，能用日常说法就不必用术语。",
    "网络流行梗": "语料不是时效证明，公开使用前仍需判断是否自然。",
}


def configure_stdout():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")


def split_row(line):
    stripped = line.strip()
    if not (stripped.startswith("|") and stripped.endswith("|")):
        return []
    return [cell.strip() for cell in stripped[1:-1].split("|")]


def is_separator(cells):
    if not cells:
        return False
    return all(re.fullmatch(r":?-{3,}:?", cell.replace(" ", "")) for cell in cells)


def category_name(path, first_heading):
    if first_heading:
        return first_heading
    return path.parent.name if path.name.lower() == "readme.md" else path.stem


def parse_file(path, root):
    text = path.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    first_heading = next((line[2:].strip() for line in lines if line.startswith("# ")), "")
    category = category_name(path, first_heading)
    section = ""
    records = []
    index = 0
    while index < len(lines) - 1:
        line = lines[index]
        if line.startswith("### "):
            section = line[4:].strip()
        headers = split_row(line)
        if not headers or not is_separator(split_row(lines[index + 1])):
            index += 1
            continue
        index += 2
        while index < len(lines):
            cells = split_row(lines[index])
            if not cells:
                break
            if len(cells) == len(headers) and "状态" in headers:
                fields = dict(zip(headers, cells))
                records.append({
                    "category": category,
                    "section": section,
                    "fields": fields,
                    "status": fields.get("状态", ""),
                    "source": str(path.relative_to(root)),
                })
            index += 1
        index += 1
    return records


def load_records(root):
    files = sorted(root.glob("*.md")) + sorted(root.glob("*/README.md"))
    records = []
    for path in files:
        records.extend(parse_file(path, root))
    return records


def searchable_text(record):
    return " ".join([record["category"], record["section"], *record["fields"].values()]).casefold()


def platform_text(record):
    parts = []
    for key, value in record["fields"].items():
        if any(token in key for token in ("平台", "场景")):
            parts.append(value)
    return " ".join(parts).casefold()


def allowed(record, include_review=False, show_all=False):
    status = record["status"]
    if show_all:
        return True
    if any(marker in status for marker in BLOCKED_MARKERS):
        return False
    if not include_review and any(marker in status for marker in REVIEW_MARKERS):
        return False
    return True


def display_value(record, keywords, fallback="—"):
    for key, value in record["fields"].items():
        if any(keyword in key for keyword in keywords):
            return value
    return fallback


def print_text(results, include_review, show_all):
    if not results:
        print("没有符合条件的语料。可换关键词、省略平台，或使用 --include-review 查看待核时效条目。")
        return
    suffix = "（风险审查模式，不能直接视为推荐）" if show_all else ""
    print(f"找到 {len(results)} 条语料{suffix}：\n")
    notes = []
    for number, record in enumerate(results, 1):
        fields = record["fields"]
        term = display_value(record, ("用语", "流行梗", "歇后语", "金句", "标题", "表情包", "方言", "黑话", "热点事件", "数据/榜单"), "条目")
        meaning = display_value(record, ("含义", "出处", "通俗解释", "可切入角度", "标题公式", "配套文案"), "")
        platform = display_value(record, ("适用平台", "适用场景", "平台"), "")
        print(f"{number}. [{record['category']}] {term}")
        print(f"   状态：{record['status'] or '—'}")
        if meaning:
            print(f"   说明：{meaning}")
        if platform:
            print(f"   适用：{platform}")
        print(f"   分组：{record['section'] or '—'}；来源：{record['source']}")
        if include_review and any(marker in record["status"] for marker in REVIEW_MARKERS):
            print("   提醒：该条需复核时效后才能使用。")
        if record["category"] in CATEGORY_NOTES:
            notes.append(CATEGORY_NOTES[record["category"]])
        print()
    for note in dict.fromkeys(notes):
        print(f"使用提醒：{note}")


def main():
    configure_stdout()
    default_root = Path(__file__).resolve().parents[1] / "assets" / "corpus"
    parser = argparse.ArgumentParser(description="按分类、平台和关键词检索 Markdown 语料库")
    parser.add_argument("--root", type=Path, default=default_root, help="语料根目录")
    parser.add_argument("--category", help="分类名，如 网络用语、标题库")
    parser.add_argument("--platform", help="目标平台，如 小红书、头条、公众号")
    parser.add_argument("--query", help="关键词，不区分英文字母大小写")
    parser.add_argument("--limit", type=int, default=8, help="最多输出条数，默认 8")
    parser.add_argument("--include-review", action="store_true", help="额外显示需核时效条目")
    parser.add_argument("--all", action="store_true", help="显示全部状态，仅用于风险审查")
    parser.add_argument("--list-categories", action="store_true", help="列出分类及安全条目数")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()

    root = args.root.expanduser().resolve()
    if not root.is_dir():
        parser.error(f"语料目录不存在：{root}")
    if args.limit < 1:
        parser.error("--limit 必须大于 0")

    records = load_records(root)
    if not records:
        parser.error(f"没有在 {root} 找到带状态列的 Markdown 语料表")

    if args.list_categories:
        categories = sorted({record["category"] for record in records})
        summary = []
        for category in categories:
            all_in_category = [r for r in records if r["category"] == category]
            safe_count = sum(allowed(r, args.include_review, args.all) for r in all_in_category)
            summary.append({"category": category, "shown": safe_count, "total": len(all_in_category)})
        if args.format == "json":
            print(json.dumps(summary, ensure_ascii=False, indent=2))
        else:
            for item in summary:
                print(f"{item['category']}：当前显示 {item['shown']} 条 / 共 {item['total']} 条")
        return

    filtered = []
    for record in records:
        if not allowed(record, args.include_review, args.all):
            continue
        if args.category and args.category.casefold() not in record["category"].casefold():
            continue
        if args.query and args.query.casefold() not in searchable_text(record):
            continue
        if args.platform:
            wanted = args.platform.casefold()
            platform = platform_text(record)
            if wanted not in platform and "全平台" not in platform:
                continue
        filtered.append(record)

    limited = filtered[:args.limit]
    if args.format == "json":
        print(json.dumps({
            "shown": len(limited),
            "matched": len(filtered),
            "risk_review_mode": args.all,
            "results": limited,
        }, ensure_ascii=False, indent=2))
    else:
        print_text(limited, args.include_review, args.all)


if __name__ == "__main__":
    main()
