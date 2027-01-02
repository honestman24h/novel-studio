#!/usr/bin/env python3
# /// script
# requires-python = ">=3.8"
# dependencies = []
# ///
"""novel_context.py — 长篇中文小说上下文按需打包助手（仅标准库，Python >= 3.8）

用法：
    python3 novel_context.py <书目录> [--chapter N] [--chars 人物1,人物2]
                                      [--keywords 词1,词2] [--budget 15000]
                                      [--recent-budget 9000] [--json]
    uv run --no-project novel_context.py <书目录> [参数同上]
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import novel_check as nc  # noqa: E402


def split_csv(val: str):
    if not val:
        return []
    return [x.strip() for x in re.split(r"[,，、;；\s]+", val) if x.strip()]


def parse_h2_sections(md: str):
    """按 ## 二级标题切分 Markdown，返回 [(title, full_block)]。"""
    clean = nc.strip_comments(md)
    matches = list(re.finditer(r"^##\s+([^\n]+)$", clean, re.M))
    sections = []
    for i, m in enumerate(matches):
        start = m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(clean)
        sections.append((nc.clean_md_inline(m.group(1)), clean[start:end].strip()))
    return sections


def trim_tail(text: str, max_chars: int) -> str:
    """保留文本后半段（适合大章制时衔接上一章尾声）。"""
    if nc.count_chars(text) <= max_chars:
        return text
    paras = [p.strip() for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    kept, acc = [], 0
    for p in reversed(paras):
        n = nc.count_chars(p)
        if kept and acc + n > max_chars:
            break
        kept.append(p)
        acc += n
    kept.reverse()
    return "……（前文已按字数预算省略，以下为本章后段）……\n\n" + "\n\n".join(kept)


def trim_head(text: str, max_chars: int) -> str:
    if nc.count_chars(text) <= max_chars:
        return text
    lines, acc = [], 0
    for line in text.splitlines():
        n = nc.count_chars(line)
        if lines and acc + n > max_chars:
            lines.append("……（后续内容已按预算省略）……")
            break
        lines.append(line)
        acc += n
    return "\n".join(lines)


def format_table(header, rows) -> str:
    if not rows:
        return ""
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join("---" for _ in header) + " |",
    ]
    for r in rows:
        padded = r + [""] * max(0, len(header) - len(r))
        lines.append("| " + " | ".join(padded[:len(header)]) + " |")
    return "\n".join(lines)


def extract_settings_slice(settings_text: str, max_chars: int = 3500) -> str:
    """保留设定要点，超长时优先保留立项卡、文风锚点（标杆样段）与战力/强度对照，避免文风和上限被裁掉。"""
    clean = nc.strip_comments(settings_text or "").strip()
    if not clean or nc.count_chars(clean) <= max_chars:
        return clean
    sections = parse_h2_sections(clean)
    if not sections:
        return trim_head(clean, max_chars)

    def priority(title: str) -> int:
        if any(k in title for k in ("文风", "锚点", "标杆")):
            return 0
        if any(k in title for k in ("战力", "强度", "立项")):
            return 1
        if any(k in title for k in ("冲突", "终局", "规则")):
            return 2
        return 3

    indexed = list(enumerate(sections))
    kept_idx, acc = set(), 0
    for idx, (_, blk) in sorted(indexed, key=lambda x: (priority(x[1][0]), x[0])):
        n = nc.count_chars(blk)
        if kept_idx and acc + n > max_chars:
            continue
        kept_idx.add(idx)
        acc += n
    picked = [blk for idx, (_, blk) in indexed if idx in kept_idx]
    return "\n\n".join(picked) if picked else trim_head(clean, max_chars)


def _extract_bullet_chapter_entries(text: str, target_ch: int):
    """支持无表格的长篇列表/小标题式章纲（如 `- **第 105 章《标题》**：...`）。"""
    near_lines, target_text = [], ""
    pat = re.compile(r"^\s*(?:[-*+]|\d+[.)]|#{3,4})\s*[*_`]*第\s*(\d+)\s*章")
    for raw in text.splitlines():
        m = pat.match(raw)
        if not m:
            continue
        num = int(m.group(1))
        if abs(num - target_ch) <= 2:
            near_lines.append(raw.strip())
        if num == target_ch:
            target_text = nc.clean_md_inline(raw)
    return near_lines, target_text


def extract_outline_slice(outline_text: str, target_ch: int):
    """返回 (展示文本, 目标章文本摘要, 自动识别的出场人物列表)。兼容表格与列表式章纲。"""
    if not outline_text:
        return "", "", []
    clean = nc.strip_comments(outline_text).strip()
    tables = nc.parse_tables(clean)
    ch_table = next((t for t in tables if any("章" in h for h in t["header"])
                     and any("事件" in h or "目标" in h for h in t["header"])), None)

    target_row_text, auto_chars, near_rows = "", [], []
    if ch_table:
        header = ch_table["header"]
        i_ch = next((i for i, h in enumerate(header) if "章" in h), 0)
        i_chars = next((i for i, h in enumerate(header) if "人物" in h or "角色" in h), -1)
        i_pov = next((i for i, h in enumerate(header) if "POV" in h.upper()), -1)
        for row in ch_table["rows"]:
            num = nc.parse_target_chapter(row[i_ch]) if i_ch < len(row) else None
            if num is None:
                continue
            if abs(num - target_ch) <= 2:
                near_rows.append(row)
            if num == target_ch:
                target_row_text = " ".join(nc.clean_md_inline(c) for c in row)
                for idx in (i_chars, i_pov):
                    if 0 <= idx < len(row):
                        auto_chars.extend(split_csv(nc.clean_md_inline(row[idx])))

    bullet_near, bullet_target = ([], "") if near_rows else _extract_bullet_chapter_entries(clean, target_ch)
    if not target_row_text and bullet_target:
        target_row_text = bullet_target

    if nc.count_chars(clean) <= 2500:
        sections = parse_h2_sections(clean)
        non_glossary = [blk for title, blk in sections if "词典" not in title]
        if non_glossary and any("词典" in t for t, _ in sections):
            return "\n\n".join(non_glossary), target_row_text, list(dict.fromkeys(auto_chars))
        return clean, target_row_text, list(dict.fromkeys(auto_chars))

    parts = [blk for title, blk in parse_h2_sections(clean)
             if any(k in title for k in ("主线", "卷", "梗概", "简纲"))]
    if ch_table and near_rows:
        parts.append("## 相关章纲（目标章前后）\n\n" + format_table(ch_table["header"], near_rows))
    elif bullet_near:
        parts.append("## 相关章纲（目标章前后）\n\n" + "\n".join(bullet_near))
    return "\n\n".join(parts), target_row_text, list(dict.fromkeys(auto_chars))


def extract_characters_slice(char_text: str, wanted_names, recent_body: str, target_outline: str = ""):
    """短人物表完整返回；长人物表仅提取出场/相关人物卡（支持目标章纲自动匹配）。"""
    if not char_text:
        return "", {"total": 0, "included": 0}
    clean = nc.strip_comments(char_text).strip()
    sections = [
        (title, blk) for title, blk in parse_h2_sections(clean)
        if not re.search(r"已归档|退场|归档角色", title)
    ]
    if nc.count_chars(clean) <= 2500 or not sections:
        active_text = "\n\n".join(blk for _, blk in sections) if sections else clean
        return active_text, {"total": len(sections), "included": len(sections)}

    def card_names(title: str):
        lead = re.split(r"[·•|]", title)[0].strip()
        # 提取主名与引号/书名号外的真名，兼容「「铁枪」庞啸天」与「周星星」
        no_nick = re.sub(r"[“「][^”」]+[”」]", " ", lead)
        parts = [p.strip() for p in re.split(r"[/（(\s]+", no_nick) if len(p.strip()) >= 2]
        return parts or ([lead] if len(lead) >= 2 else [])

    cards = [(card_names(title), title, blk) for title, blk in sections]
    wanted_set = set(wanted_names)
    selected = [
        (names[0] if names else title, blk) for names, title, blk in cards
        if any((w in title or any(n in w for n in names)) for w in wanted_set)
    ]
    if not selected and target_outline:
        selected = [
            (names[0] if names else title, blk) for names, title, blk in cards
            if any(n in target_outline for n in names)
        ]
    if not selected and recent_body:
        scored = [
            (sum(recent_body.count(n) for n in names), names[0], blk)
            for names, _, blk in cards
            if names and sum(recent_body.count(n) for n in names) >= 2
        ]
        scored.sort(key=lambda x: -x[0])
        selected = [(name, blk) for _, name, blk in scored[:5]]
    if not selected and cards:
        selected = [(cards[0][0][0] if cards[0][0] else cards[0][1], cards[0][2])]

    return "\n\n".join(blk for _, blk in selected), {"total": len(cards), "included": len(selected)}


def extract_foreshadowing_slice(book: Path, target_ch: int):
    """仅保留活跃伏笔，按逾期/临近/主线优先排序。"""
    _, fb_text = nc.read_first(book, *nc.ARCHIVE_PATHS["foreshadowing"], *nc.ARCHIVE_PATHS["outline"])
    if not fb_text:
        return "", {"total": 0, "active": 0}
    active_part = re.split(r"^##\s*已归档", nc.strip_comments(fb_text), maxsplit=1, flags=re.M)[0]
    fb_table = next((t for t in nc.parse_tables(active_part)
                     if "编号" in t["header"] and any("伏笔" in h for h in t["header"])), None)
    if not fb_table:
        return "", {"total": 0, "active": 0}

    header = fb_table["header"]
    i_name = next((i for i, h in enumerate(header) if "伏笔" in h), -1)
    i_plan = next((i for i, h in enumerate(header) if "回收" in h), -1)
    i_imp = next((i for i, h in enumerate(header) if "重要度" in h), -1)
    i_status = next((i for i, h in enumerate(header) if "状态" in h), -1)

    active_rows, total_rows = [], 0
    for row in fb_table["rows"]:
        name = nc.clean_md_inline(row[i_name]) if 0 <= i_name < len(row) else ""
        if not name:
            continue
        total_rows += 1
        status = nc.clean_md_inline(row[i_status]) if 0 <= i_status < len(row) else ""
        if re.search(r"已回收|弃用", status):
            continue
        plan = nc.parse_target_chapter(row[i_plan]) if 0 <= i_plan < len(row) else None
        imp = nc.clean_md_inline(row[i_imp]) if 0 <= i_imp < len(row) else ""
        if plan is not None and target_ch > plan:
            pri = (0, plan)
        elif plan is not None and plan - target_ch <= 10:
            pri = (1, plan)
        elif "主线" in imp:
            pri = (2, plan or 9999)
        else:
            pri = (3, plan or 9999)
        active_rows.append((pri, row))

    active_rows.sort(key=lambda x: x[0])
    chosen = [r for _, r in active_rows[:25]]
    return format_table(header, chosen), {"total": total_rows, "active": len(active_rows)}


def extract_glossary_slice(book: Path, target_ch: int, context_probe: str, keywords):
    """词典条目 <= 20 全带；更多时只取命中上下文/关键词或临近揭示的条目。"""
    tables = nc.collect_glossary_tables(book)
    if not tables:
        return "", {"total": 0, "included": 0}

    header = tables[0]["header"]
    all_rows = []
    for tbl in tables:
        i_term = next((i for i, h in enumerate(tbl["header"]) if "名词" in h or "事实" in h), 0)
        for row in tbl["rows"]:
            if i_term < len(row) and nc.clean_md_inline(row[i_term]):
                all_rows.append((tbl["header"], row))

    if len(all_rows) <= 20:
        return format_table(header, [r for _, r in all_rows]), {"total": len(all_rows), "included": len(all_rows)}

    kw_set = [k for k in keywords if len(k) >= 2]
    chosen = []
    for hdr, row in all_rows:
        i_term = next((i for i, h in enumerate(hdr) if "名词" in h or "事实" in h), 0)
        i_plan = next((i for i, h in enumerate(hdr) if "揭示" in h), -1)
        term = nc.clean_md_inline(row[i_term])
        # 拆解「玄铁兵符 / 寒星匣」「周星星（十六岁）」等复合词条，提取有效子词用于命中
        term_base = re.sub(r"[（(][^）)]*[）)]", "", term)
        sub_terms = [
            t.strip("“”「」《》 ")
            for t in re.split(r"[/／、,，\s]+", term_base)
            if len(t.strip("“”「」《》 ")) >= 2
        ]
        plan_raw = nc.clean_md_inline(row[i_plan]) if 0 <= i_plan < len(row) else ""
        plan = nc.parse_target_chapter(plan_raw) if not re.search(r"已揭示|已兑现|弃用", plan_raw) else None
        row_joined = " ".join(nc.clean_md_inline(c) for c in row)

        hit_probe = any(t in context_probe for t in sub_terms)
        hit_kw = any((k in row_joined or any(t in k for t in sub_terms)) for k in kw_set)
        near_reveal = plan is not None and (plan - target_ch <= 5)
        if hit_probe or hit_kw or near_reveal:
            chosen.append(row)

    return format_table(header, chosen[:25]), {"total": len(all_rows), "included": len(chosen[:25])}


IRREVERSIBLE_STATE_RE = re.compile(r"已毁|砸碎|焚毁|坍塌|已死|伏诛|殉|换防|易主|崩断|不可逆")


def extract_timeline_slice(tl_text: str):
    """短时间线全带；长文件保留倒计时 + 最近 15 条时间线 + 知情人名单 + 不可逆及最近世界状态。"""
    if not tl_text:
        return ""
    clean = nc.strip_comments(tl_text).strip()
    if nc.count_chars(clean) <= 2500:
        return clean

    parts = []
    for title, blk in parse_h2_sections(clean):
        lines = blk.splitlines()
        head, body_lines = lines[0], [l for l in lines[1:] if l.strip()]
        if "时间线" in title:
            countdowns = [l for l in body_lines if "倒计时" in l]
            normals = [l for l in body_lines if "倒计时" not in l]
            parts.append("\n".join([head] + normals[-15:] + countdowns))
        elif "世界状态" in title:
            recent = body_lines[-8:]
            pinned = [l for l in body_lines[:-8] if IRREVERSIBLE_STATE_RE.search(l)]
            parts.append("\n".join([head] + pinned[-10:] + recent))
        else:
            parts.append(blk)
    return "\n\n".join(parts) if parts else trim_tail(clean, 2500)


def load_all_summaries(book: Path):
    """返回 ({章号: (标题行, 摘要文本)}, 卷级梗概列表)。"""
    ch_map, vol_overviews = {}, []
    for sf in nc.collect_summary_files(book):
        text = nc.strip_comments(nc.read_text(sf) or "")
        for title, blk in parse_h2_sections(text):
            if re.search(r"卷.*(梗概|摘要|总结)|本卷", title) and not re.match(r"第\s*\d+\s*章", title):
                vol_overviews.append(blk)
        for m in re.finditer(r"^(##\s*第\s*(\d+)\s*章[^\n]*)\n([\s\S]*?)(?=^##\s|\Z)", text, re.M):
            ch_map[int(m.group(2))] = (m.group(1).strip(), m.group(3).strip())
    return ch_map, vol_overviews


def pack_recent_chapters(chapters, ch_summaries, recent_budget: int):
    """在预算内尽量装入最近 2–3 章全文；超出时自动降级为摘要或后段衔接。"""
    if not chapters:
        return [], set()
    picked, used_nums, acc = [], set(), 0
    for idx, c in enumerate(reversed(chapters[-3:])):
        raw = nc.strip_comments(nc.read_text(c["path"]) or "").strip()
        n = nc.count_chars(raw, exclude_headings=True)
        if idx == 0:
            if n > int(recent_budget * 1.3):
                raw = trim_tail(raw, recent_budget)
                n = nc.count_chars(raw, exclude_headings=True)
            picked.append((c["num"], f"### {c['rel']}（最近正文字数：{n}）\n\n{raw}"))
            used_nums.add(c["num"])
            acc += n
        elif acc + n <= recent_budget:
            picked.append((c["num"], f"### {c['rel']}（正文字数：{n}）\n\n{raw}"))
            used_nums.add(c["num"])
            acc += n
        elif c["num"] in ch_summaries:
            hdr, s_body = ch_summaries[c["num"]]
            picked.append((c["num"], f"### {hdr.lstrip('# ')}（大章预算降级为摘要）\n\n{s_body}"))
            used_nums.add(c["num"])
            acc += nc.count_chars(s_body)

    picked.sort(key=lambda x: x[0])
    return [b for _, b in picked], used_nums


def retrieve_related_summaries(ch_summaries, exclude_nums, keywords, max_chars: int):
    if not ch_summaries or not keywords or max_chars < 300:
        return []
    kws = [k for k in keywords if len(k) >= 2]
    if not kws:
        return []
    scored = []
    for num, (hdr, body) in ch_summaries.items():
        if num in exclude_nums:
            continue
        score = sum(1 for k in kws if k in body or k in hdr)
        if score > 0:
            scored.append((score, num, hdr, body))
    scored.sort(key=lambda x: (-x[0], -x[1]))

    results, acc = [], 0
    for _, _, hdr, body in scored[:6]:
        n = nc.count_chars(body)
        if results and acc + n > max_chars:
            break
        results.append(f"### {hdr.lstrip('# ')}\n\n{body}")
        acc += n
    return results


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    ap = argparse.ArgumentParser(description="长篇中文小说上下文按需打包助手（只读，不改文件）")
    ap.add_argument("book", nargs="?", default=".", help="书目录")
    ap.add_argument("--chapter", type=int, help="目标要写的章号（默认：最新已有章 + 1）")
    ap.add_argument("--chars", default="", help="本章出场人物，逗号分隔（可选，未填自动推断）")
    ap.add_argument("--keywords", default="", help="额外检索关键词，逗号分隔（可选）")
    ap.add_argument("--budget", type=int, default=15000, help="上下文总汉字预算（默认 15000）")
    ap.add_argument("--recent-budget", type=int, default=9000, help="最近正文总字数预算（默认 9000）")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    args = ap.parse_args()

    book = Path(args.book).resolve()
    if not book.is_dir():
        print(f"目录不存在：{book}", file=sys.stderr)
        sys.exit(2)
    if not nc.is_book_dir(book):
        sub_books = nc.discover_books(book)
        if sub_books:
            rels = "、".join(b.relative_to(book).as_posix() for b in sub_books)
            print(f"检测到多书工作区（{rels}），请指定具体书目录", file=sys.stderr)
            sys.exit(2)

    chapters = nc.find_chapters(book)
    latest_num = max((c["num"] for c in chapters), default=0)
    target_ch = args.chapter if args.chapter is not None else (latest_num + 1)
    prior_chapters = [c for c in chapters if c["num"] < target_ch]

    settings_rel, settings_text = nc.read_first(book, *nc.ARCHIVE_PATHS["settings_any"])
    prog_rel, prog_text = nc.read_first(book, *nc.ARCHIVE_PATHS["progress"])
    outline_rel, outline_text = nc.read_first(book, *nc.ARCHIVE_PATHS["outline"])
    char_rel, char_text = nc.read_first(book, *nc.ARCHIVE_PATHS["characters"])
    tl_rel, tl_text = nc.read_first(book, *nc.ARCHIVE_PATHS["timeline"])

    ch_summaries, vol_overviews = load_all_summaries(book)
    recent_body = nc.strip_comments(nc.read_text(prior_chapters[-1]["path"]) or "") if prior_chapters else ""

    outline_slice, target_row_text, auto_chars = extract_outline_slice(outline_text, target_ch)
    wanted_chars = list(dict.fromkeys(split_csv(args.chars) + auto_chars))
    char_slice, char_meta = extract_characters_slice(char_text, wanted_chars, recent_body, target_row_text)
    fb_slice, fb_meta = extract_foreshadowing_slice(book, target_ch)

    all_keywords = list(dict.fromkeys(wanted_chars + split_csv(args.keywords)))
    context_probe = "\n".join([target_row_text, recent_body[:4000], prog_text])
    glossary_slice, glossary_meta = extract_glossary_slice(book, target_ch, context_probe, all_keywords)
    tl_slice = extract_timeline_slice(tl_text)
    recent_blocks, recent_nums = pack_recent_chapters(prior_chapters, ch_summaries, args.recent_budget)

    sections = []
    if settings_text:
        sections.append(("设定与文风锚点", settings_rel, extract_settings_slice(settings_text, 3500)))
    if prog_text:
        sections.append(("当前进度", prog_rel, nc.strip_comments(prog_text).strip()))
    if outline_slice:
        sections.append(("大纲与目标章纲", outline_rel, outline_slice))
    if vol_overviews:
        sections.append(("往卷梗概", "tracking/summaries", "\n\n".join(vol_overviews)))
    if char_slice:
        sections.append(("出场 / 活跃人物卡", char_rel, char_slice))
    if fb_slice:
        sections.append(("待回收活跃伏笔", "foreshadowing", fb_slice))
    if glossary_slice:
        sections.append(("相关设定词典", "glossary", glossary_slice))
    if tl_slice:
        sections.append(("时间线 / 知情人 / 世界状态", tl_rel, tl_slice))
    if recent_blocks:
        sections.append(("最近章节衔接", "chapters", "\n\n".join(recent_blocks)))

    used_chars = sum(nc.count_chars(body) for _, _, body in sections)
    related_sums = retrieve_related_summaries(ch_summaries, recent_nums, all_keywords, max(0, args.budget - used_chars))
    if related_sums:
        sections.append(("命中的相关早期摘要", "summaries", "\n\n".join(related_sums)))
        used_chars += sum(nc.count_chars(b) for b in related_sums)

    meta = {
        "book": str(book),
        "targetChapter": target_ch,
        "totalChars": used_chars,
        "budget": args.budget,
        "overBudget": used_chars > args.budget,
        "characters": char_meta,
        "foreshadowing": fb_meta,
        "glossary": glossary_meta,
        "matchedEarlySummaries": len(related_sums),
    }

    if args.json:
        print(json.dumps({
            "meta": meta,
            "sections": [{"title": t, "source": src, "chars": nc.count_chars(b), "content": b}
                         for t, src, b in sections],
        }, ensure_ascii=False, indent=2))
    else:
        print(f"# 第 {target_ch} 章写作上下文包（{book.name}）\n")
        for title, src, body in sections:
            print(f"## {title}  `[{src}]`\n")
            print(body)
            print()
        print("---")
        status = "预算内" if not meta["overBudget"] else f"略超预算 {args.budget}，可按需调小 --recent-budget 或精简设定"
        print(
            f"> 打包统计：约 {used_chars} 汉字（{status}）；"
            f"人物 {char_meta['included']}/{char_meta['total']}、"
            f"活跃伏笔 {fb_meta['active']}/{fb_meta['total']}、"
            f"词典 {glossary_meta['included']}/{glossary_meta['total']}、"
            f"命中早期摘要 {len(related_sums)} 篇"
        )


if __name__ == "__main__":
    main()
