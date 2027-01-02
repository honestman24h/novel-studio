#!/usr/bin/env python3
# /// script
# requires-python = ">=3.8"
# dependencies = []
# ///
"""novel_check.py — 通用中文小说项目体检（仅标准库，Python >= 3.8）

用法：
    python3 novel_check.py [书目录] [--tier short|medium|long] [--json]
    python3 novel_check.py [项目目录] --list [--json]
    uv run --no-project novel_check.py [书目录] [--tier short|medium|long] [--json]

退出码：0 = 无错误（可能有警告）；1 = 有错误；2 = 参数/目录问题
"""
import argparse
import json
import re
import sys
from pathlib import Path

CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
COMMENT = re.compile(r"<!--[\s\S]*?-->")
HEADING_LINE = re.compile(r"^\s*#+\s+.*$", re.M)
TIER_NAMES = {"short": "短篇", "medium": "中篇", "long": "长篇"}

ARCHIVE_PATHS = {
    "settings": ("settings.md", "设定.md"),
    "settings_any": ("settings.md", "设定.md", "archive.md", "档案.md"),
    "characters": ("characters.md", "人物.md"),
    "outline": ("outline.md", "大纲.md"),
    "outline_any": ("outline.md", "大纲.md", "archive.md", "档案.md"),
    "glossary": ("glossary.md", "词典.md", "设定词典.md"),
    "foreshadowing": ("tracking/foreshadowing.md", "追踪/伏笔.md"),
    "timeline": ("tracking/timeline.md", "追踪/时间线.md"),
    "progress": ("tracking/progress.md", "追踪/进度.md"),
    "summaries_file": ("tracking/summaries.md", "追踪/章节摘要.md"),
    "summaries_dir": ("tracking/summaries", "追踪/章节摘要"),
}

KNOWN_ARCHIVE_NAMES = {
    "settings.md", "设定.md", "characters.md", "人物.md",
    "outline.md", "大纲.md", "glossary.md", "词典.md", "设定词典.md",
    "ideas.md", "灵感.md", "archive.md", "档案.md",
    "readme.md", "license.md", "agents.md", "claude.md", "changelog.md", "contributing.md",
}
BOOK_MARKER_FILES = (
    "settings.md", "设定.md", "outline.md", "大纲.md",
    "archive.md", "档案.md", "characters.md", "人物.md",
)
BOOK_MARKER_DIRS = ("chapters", "正文", "tracking", "追踪")
IGNORED_WORKSPACE_SUBDIRS = {
    ".git", ".hg", ".svn", ".venv", "venv", "node_modules", "__pycache__",
    "archive", "backup", "drafts", "extras", "scripts", "templates", "references", "tests",
    "归档", "备份", "草稿", "番外",
}
SINGLE_STORY_PREFERRED = {
    "story.md", "正文.md", "novel.md", "manuscript.md", "text.md", "draft.md",
}
SPECIAL_CHAPTER_RE = re.compile(r"(楔子|序章|序幕|引子|尾声|番外|后记)")
IGNORED_CHAPTER_SUBDIRS = {
    "archive", "backup", "drafts", "extras",
    "番外", "归档", "备份", "草稿",
}
EXTRA_CHAPTER_SUBDIRS = ("extras", "番外")
CN_DIGITS = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
ARCHIVE_BLOAT_CHARS = 12000
SUMMARY_SINGLE_FILE_MAX_CHAPTERS = 40
FLAT_CHAPTER_DIR_MAX = 40


def strip_comments(text: str) -> str:
    return COMMENT.sub("", text)


def strip_headings(text: str) -> str:
    return HEADING_LINE.sub("", text)


def count_chars(text: str, *, exclude_headings: bool = False) -> int:
    clean = strip_comments(text)
    if exclude_headings:
        clean = strip_headings(clean)
    return len(CJK.findall(clean))


def read_text(path: Path):
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return None


def read_first(book: Path, *rels):
    """按序读取首个存在的文件，返回 (相对路径, 内容)；不存在则返回 (None, '')。"""
    for rel in rels:
        p = book / rel
        if p.is_file():
            return rel, read_text(p) or ""
    return None, ""


def clean_md_inline(s: str) -> str:
    """去除常见行内 Markdown 强调/代码标记，便于解析字段值。"""
    return re.sub(r"[*_`~]", "", s).strip()


def extract_field(text: str, field_name: str):
    """从 Markdown 列表/键值行中提取指定字段值，忽略注释、加粗与括号标注（如「（可选）」）。"""
    if not text:
        return None
    for raw in strip_comments(text).splitlines():
        line = re.sub(r"^\s*[-*+]\s*", "", raw).strip()
        if not line:
            continue
        cleaned = clean_md_inline(line)
        m = re.match(
            rf"^{re.escape(field_name)}(?:\s*[（(][^）)\n]{{1,12}}[）)])?\s*[：:]\s*(.*)$",
            cleaned,
        )
        if m:
            val = m.group(1).strip()
            if val:
                return val
    return None


def parse_target_chapter(s):
    """解析计划回收/揭示章号：支持范围（取上界）、卷+章、单章与纯数字。
    仅指定卷（如「第2卷末尾」）或文字描述返回 None。
    """
    text = clean_md_inline(strip_comments(str(s or "")))
    if not text:
        return None
    m_range = re.findall(r"第?\s*(\d+)\s*[-–—~～至到]\s*第?\s*(\d+)\s*章", text)
    if m_range:
        return int(m_range[-1][1])
    m_ch = re.findall(r"第?\s*(\d+)\s*章", text)
    if m_ch:
        return int(m_ch[-1])
    if "卷" in text:
        return None
    m_num_range = re.findall(r"(\d+)\s*[-–—~～至到]\s*(\d+)", text)
    if m_num_range:
        return int(m_num_range[-1][1])
    m_plain = re.fullmatch(r"[约大约近左右前后\s]*(\d+)[左右前后\s]*", text)
    if m_plain:
        return int(m_plain.group(1))
    return None


def parse_tables(md: str):
    """解析 Markdown 表格，返回 [{header: [...], rows: [[...]]}]。"""
    tables, cur = [], None
    for line in strip_comments(md).splitlines():
        t = line.strip()
        if t.startswith("|") and t.endswith("|"):
            cells = [c.strip() for c in t[1:-1].split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
                continue
            if cur is None:
                cur = {"header": cells, "rows": []}
                tables.append(cur)
            else:
                cur["rows"].append(cells)
        else:
            cur = None
    return tables


def collect_glossary_tables(book: Path):
    """收集独立 glossary.md 与 outline.md 内嵌的设定词典表。"""
    tables = []
    for rel in (*ARCHIVE_PATHS["glossary"], *ARCHIVE_PATHS["outline"]):
        text = read_text(book / rel)
        if not text:
            continue
        for tbl in parse_tables(text):
            if any(("名词" in h or "事实" in h) for h in tbl["header"]) and any("揭示" in h for h in tbl["header"]):
                tables.append(tbl)
    return tables


def collect_summary_files(book: Path):
    """收集章节摘要文件：兼容单文件 tracking/summaries.md 与按卷目录 tracking/summaries/*.md。"""
    files = []
    for rel in ARCHIVE_PATHS["summaries_file"]:
        p = book / rel
        if p.is_file():
            files.append(p)
    for rel_dir in ARCHIVE_PATHS["summaries_dir"]:
        d = book / rel_dir
        if d.is_dir():
            files.extend(sorted(d.glob("*.md")))
    return files


def parse_volume_number(s):
    """解析卷号：支持「第二卷」「第2卷」「vol-02」等，无法识别返回 None。"""
    text = clean_md_inline(strip_comments(str(s or "")))
    if not text:
        return None
    m = re.search(r"第\s*(\d+)\s*卷|vol[-_\s]*(\d+)", text, re.I)
    if m:
        return int(m.group(1) or m.group(2))
    m_cn = re.search(r"第\s*([一二两三四五六七八九十零]+)\s*卷", text)
    if m_cn:
        cn = m_cn.group(1)
        if "十" not in cn:
            val = 0
            for ch in cn:
                val = val * 10 + CN_DIGITS.get(ch, 0)
            return val or None
        left, _, right = cn.partition("十")
        tens = CN_DIGITS.get(left, 1) if left else 1
        ones = CN_DIGITS.get(right, 0) if right else 0
        return tens * 10 + ones
    return None


def _chapter_candidates(base_dir: Path, allow_subdirs: bool):
    """列出章节候选文件：根目录 *.md +（可选）一层非忽略子目录下的 *.md。"""
    items = [(f, None) for f in sorted(base_dir.glob("*.md"))]
    if allow_subdirs:
        for child in sorted(base_dir.iterdir()):
            if not child.is_dir():
                continue
            if child.name.startswith(".") or child.name.lower() in IGNORED_CHAPTER_SUBDIRS:
                continue
            for f in sorted(child.glob("*.md")):
                items.append((f, child.name))
    return items


def find_chapters(book: Path):
    """查找章节文件：支持扁平 chapters/*.md、按卷子目录 chapters/vol-01/*.md 及混合布局，兼容短篇单正文文件。"""
    for sub in ("chapters", "正文", "."):
        d = book / sub
        if not d.is_dir():
            continue
        files = []
        for f, vol in _chapter_candidates(d, allow_subdirs=(sub != ".")):
            m = re.search(r"第(\d+)章", f.name) or re.match(r"^(\d+)[-_.\s]", f.name)
            if m:
                files.append({
                    "path": f,
                    "rel": f.relative_to(book).as_posix(),
                    "vol": vol,
                    "num": int(m.group(1)),
                    "name": f.name,
                    "single_file": False,
                })
        if files:
            return sorted(files, key=lambda c: (c["num"], c["rel"]))

    for sub in ("chapters", "正文"):
        d = book / sub
        if not d.is_dir():
            continue
        cands = [
            (f, vol) for f, vol in _chapter_candidates(d, allow_subdirs=True)
            if f.name.lower() not in KNOWN_ARCHIVE_NAMES
        ]
        if cands:
            return [{
                "path": f,
                "rel": f.relative_to(book).as_posix(),
                "vol": vol,
                "num": idx,
                "name": f.name,
                "single_file": len(cands) == 1,
            } for idx, (f, vol) in enumerate(cands, start=1)]

    root_cands = [
        f for f in sorted(book.glob("*.md"))
        if f.name.lower() not in KNOWN_ARCHIVE_NAMES
    ]
    preferred = [f for f in root_cands if f.name.lower() in SINGLE_STORY_PREFERRED]
    chosen = preferred[:1] if preferred else (root_cands if len(root_cands) == 1 else [])
    if chosen:
        f = chosen[0]
        return [{
            "path": f,
            "rel": f.name,
            "vol": None,
            "num": 1,
            "name": f.name,
            "single_file": True,
        }]
    return []


def find_extras(book: Path):
    """查找独立番外文件（chapters/extras/、chapters/番外/、正文/extras/、正文/番外/ 及根下 extras/、番外/），不占正文章号。"""
    seen = set()
    extras = []
    search_bases = [book / "chapters", book / "正文", book]
    for base in search_bases:
        if not base.is_dir():
            continue
        for sub_name in EXTRA_CHAPTER_SUBDIRS:
            d = base / sub_name
            if not d.is_dir():
                continue
            for f in sorted(d.glob("*.md")):
                if f.name.lower() in KNOWN_ARCHIVE_NAMES:
                    continue
                resolved = f.resolve()
                if resolved in seen:
                    continue
                seen.add(resolved)
                extras.append({
                    "path": f,
                    "rel": f.relative_to(book).as_posix(),
                    "vol": sub_name,
                    "num": 0,
                    "name": f.name,
                    "single_file": False,
                    "is_extra": True,
                })
    return extras


def is_book_dir(d: Path) -> bool:
    """判断目录本身是否为小说书目录（兼容单书根目录与子目录，避免把 README/AGENTS 误判为书）。"""
    if not d.is_dir():
        return False
    if any((d / name).is_file() for name in BOOK_MARKER_FILES):
        return True
    if any((d / sub).is_dir() for sub in BOOK_MARKER_DIRS):
        return True
    return False


def discover_books(root: Path):
    """发现工作区下的小说书目录：支持单书根目录（返回 [root]）与多书子目录（扫描一层）。"""
    if is_book_dir(root):
        return [root]
    found = []
    if root.is_dir():
        for child in sorted(root.iterdir()):
            if not child.is_dir():
                continue
            if child.name.startswith(".") or child.name.lower() in IGNORED_WORKSPACE_SUBDIRS:
                continue
            if is_book_dir(child):
                found.append(child)
    return found


def summarize_book_status(book: Path, root: Path):
    """提取单部小说的断点恢复摘要，供 --list 快速展示。"""
    chapters = find_chapters(book)
    extras = find_extras(book)
    total = sum(count_chars(read_text(c["path"]) or "", exclude_headings=True) for c in chapters)
    extra_total = sum(count_chars(read_text(e["path"]) or "", exclude_headings=True) for e in extras)
    tier, _ = detect_tier(book, total, None)
    _, prog = read_first(book, *ARCHIVE_PATHS["progress"])
    ch_field = extract_field(prog, "当前章节") if prog else None
    cur_vol = extract_field(prog, "当前卷") if prog else None
    next_step = extract_field(prog, "下一步") if prog else None
    draft_pending = extract_field(prog, "草稿待落盘变更") if prog else None
    updated = extract_field(prog, "最近更新") if prog else None
    rel = "." if book.resolve() == root.resolve() else book.relative_to(root).as_posix()
    latest_ch = max((c["num"] for c in chapters), default=0)
    is_draft = bool(ch_field and re.search(r"草稿", ch_field))
    return {
        "name": book.name,
        "path": rel,
        "absPath": str(book),
        "tier": tier,
        "tierName": TIER_NAMES[tier],
        "chapterCount": len(chapters),
        "latestChapter": latest_ch,
        "totalChars": total,
        "extraCount": len(extras),
        "extraTotalChars": extra_total,
        "currentChapter": ch_field,
        "currentVolume": cur_vol,
        "isDraft": is_draft,
        "hasPendingDraft": bool(draft_pending and draft_pending not in ("无", "无。", "暂无", "-")),
        "nextStep": next_step,
        "updatedAt": updated,
    }


def detect_tier(book: Path, total: int, flag):
    if flag:
        return flag, "命令行指定"
    for name in ARCHIVE_PATHS["settings_any"]:
        settings = read_text(book / name)
        if not settings:
            continue
        val = extract_field(settings, "篇幅档位")
        if val:
            m = re.search(r"(短篇|中篇|长篇)", val)
            if m:
                return {"短篇": "short", "中篇": "medium", "长篇": "long"}[m.group(1)], name
    tier = "short" if total <= 30000 else "medium" if total <= 100000 else "long"
    return tier, f"按累计字数推断（{total} 字）"


def detect_target_chapter_range(book: Path):
    """从 settings.md 读取目标单章字数区间 (min_chars, max_chars)。"""
    def parse_num(num_s: str, unit: str) -> int:
        v = float(num_s)
        return int(v * 10000) if unit == "万" else int(v * 1000) if unit == "千" else int(v)

    for name in ARCHIVE_PATHS["settings_any"]:
        settings = read_text(book / name)
        if not settings:
            continue
        val = extract_field(settings, "单章字数")
        if not val:
            tier_line = extract_field(settings, "篇幅档位") or ""
            m_inline = re.search(r"单章字数\s*[：:约]?\s*([^\n；;]+)", tier_line)
            val = m_inline.group(1) if m_inline else None
        if not val:
            continue
        # 仅解析主句（忽略括号内的开篇例外说明，如「开篇前三章约3000起」）
        main_val = re.sub(r"[（(][^）)]*[）)]", "", val)
        valid = [
            n for n in (
                parse_num(num_s, unit)
                for num_s, unit in re.findall(r"(\d+(?:\.\d+)?)\s*([万千])?", main_val)
            )
            if n >= 200
        ]
        if not valid:
            valid = [
                n for n in (
                    parse_num(num_s, unit)
                    for num_s, unit in re.findall(r"(\d+(?:\.\d+)?)\s*([万千])?", val)
                )
                if n >= 200
            ]
        if valid:
            return min(valid), max(valid)
    return None, None


def detect_target_chapter_chars(book: Path):
    """从 settings.md 读取目标单章字数下限（如 3000-4000 返回 3000）。"""
    return detect_target_chapter_range(book)[0]


META_LEAK_RE = re.compile(
    r"(?:整整一卷|这一卷|本卷|上一章|下一章|前几章|后几章|伏笔|人设崩|立人设|主线剧情|高光时刻|闭环|穿帮)"
)
AI_CLICHE_RE = re.compile(
    r"(?:与此同时|值得一提的是|这一刻[他她它][^。！？\n]{0,8}终于明白|空气仿佛凝固)"
)
CORNER_TAG_RE = re.compile(r"「[^」\n]{1,24}」")
MD_BOLD_RE = re.compile(r"\*\*[^*\n]{1,40}\*\*")
MD_HR_RE = re.compile(r"^\s*(?:-{3,}|={3,}|\*{3,})\s*$", re.M)
DIALOGUE_RE = re.compile(r"“([^”\n]+)”|「([^」\n]+)」")


def parse_style_rules(settings_text: str):
    """从 settings.md 解析标点约定与避雷/禁词规则（忽略「仅保留/允许」等例外括号）。"""
    rules = {
        "quote_style": None,
        "banned_global": [],
        "banned_dialogue": [],
        "controlled_words": [],
    }
    if not settings_text:
        return rules

    punct = extract_field(settings_text, "标点约定") or ""
    if ("“”" in punct or "弯引号" in punct) and "「」" not in punct and "直角" not in punct:
        rules["quote_style"] = "curly"
    elif ("「」" in punct or "直角" in punct) and "“”" not in punct and "弯引号" not in punct:
        rules["quote_style"] = "corner"

    ban_raw = (
        extract_field(settings_text, "避雷 / 禁词")
        or extract_field(settings_text, "避雷/禁词")
        or extract_field(settings_text, "禁词")
        or ""
    )
    if not ban_raw:
        return rules

    for clause in re.split(r"[；;。]", ban_raw):
        c = clause.strip()
        if not c:
            continue
        # 剔除「（仅保留…）」「（除…外）」等白名单说明括号，保留「（如“灵气”…）」示例
        c_clean = re.sub(r"[（(]\s*(?:仅保留|只保留|保留|允许|可用|除[^）)]*外)[^）)]*[）)]", "", c)
        quoted = re.findall(r"“([^”]+)”|「([^」]+)」|`([^`]+)`", c_clean)
        tokens = []
        for grp in quoted:
            raw_tok = next((x for x in grp if x), "")
            for part in re.split(r"[/／、,，\s]+", raw_tok.strip()):
                tok = part.strip()
                if tok and len(tok) <= 8:
                    tokens.append(tok)
        if not tokens:
            continue
        if re.search(r"禁用|严禁|忌用|不得|勿用|禁词", c_clean):
            target = rules["banned_dialogue"] if "对话" in c_clean else rules["banned_global"]
            for t in tokens:
                if t not in target:
                    target.append(t)
        elif re.search(r"控制|少用|减少", c_clean):
            for t in tokens:
                if t not in rules["controlled_words"]:
                    rules["controlled_words"].append(t)
    return rules


def check_prose_hygiene(chapters, settings_text: str):
    """正文格式与文风漂移体检（只产出汇总型温和警告，不阻断退出码）。"""
    warnings = []
    summary = {}
    if not chapters:
        return warnings, summary

    rules = parse_style_rules(settings_text)
    md_leak_hits = []
    corner_hits = []
    exclam_hits = []
    meta_hits = []
    cliche_total = 0
    cliche_chaps = []
    ban_global_hits = {}
    ban_dialogue_hits = {}
    ctrl_burst_hits = {}

    for c in chapters:
        raw = read_text(c["path"]) or ""
        disp = f"{c['vol']}/{c['name']}" if c.get("vol") else c["name"]
        body_no_head = strip_headings(raw)
        n_chars = count_chars(raw, exclude_headings=True)

        # 1. Markdown 装饰符 / 注释泄漏
        leaks = []
        if "<!--" in body_no_head:
            leaks.append("HTML注释")
        if MD_BOLD_RE.search(body_no_head):
            leaks.append("**加粗**")
        if MD_HR_RE.search(body_no_head):
            leaks.append("分隔线")
        if leaks:
            md_leak_hits.append((disp, "+".join(leaks)))

        body = strip_comments(body_no_head)

        # 2. 标点约定一致性（弯引号项目混用「」贴标签）
        if rules["quote_style"] == "curly":
            n_corner = len(CORNER_TAG_RE.findall(body))
            if n_corner >= 3:
                corner_hits.append((n_corner, disp))

        # 3. 感叹号密度与咆哮标点
        if n_chars >= 800:
            n_ex = body.count("！") + body.count("!")
            density = n_ex * 1000.0 / n_chars
            n_roar = body.count("！！") + body.count("？！") + body.count("!?") + body.count("!!")
            if density >= 15.0 or n_roar >= 5:
                exclam_hits.append((density, n_ex, n_roar, disp))

        # 4. 破第四壁元叙事词
        m_meta = META_LEAK_RE.findall(body)
        if m_meta:
            meta_hits.append((disp, "、".join(dict.fromkeys(m_meta))))

        # 5. 高频 AI 模板句
        m_cli = AI_CLICHE_RE.findall(body)
        if m_cli:
            cliche_total += len(m_cli)
            cliche_chaps.append((len(m_cli), disp))

        # 6. settings.md 显式禁词与控频词
        for tok in rules["banned_global"]:
            cnt = body.count(tok)
            if cnt:
                ban_global_hits.setdefault(tok, []).append((cnt, disp))

        if rules["banned_dialogue"]:
            dialogues = [g1 or g2 for g1, g2 in DIALOGUE_RE.findall(body)]
            if dialogues:
                joined_d = "\n".join(dialogues)
                for tok in rules["banned_dialogue"]:
                    cnt = joined_d.count(tok)
                    if cnt:
                        ban_dialogue_hits.setdefault(tok, []).append((cnt, disp))

        if rules["controlled_words"] and n_chars >= 800:
            for tok in rules["controlled_words"]:
                cnt = body.count(tok)
                if cnt >= 6 or (cnt >= 3 and (cnt * 1000.0 / n_chars) >= 3.0):
                    ctrl_burst_hits.setdefault(tok, []).append((cnt, disp))

    if md_leak_hits:
        top = "、".join(f"{d}({k})" for d, k in md_leak_hits[:5])
        warnings.append(f"正文格式泄漏（{len(md_leak_hits)} 章含装饰符/注释）：{top}")
        summary["formatLeaks"] = len(md_leak_hits)

    if corner_hits:
        total_c = sum(n for n, _ in corner_hits)
        if total_c >= 5:
            corner_hits.sort(reverse=True)
            top = "、".join(f"{d}({n}处)" for n, d in corner_hits[:5])
            warnings.append(
                f"标点与 settings.md 弯引号约定冲突：共 {len(corner_hits)} 章出现 {total_c} 处「」直角引号（最多：{top}）"
            )
            summary["cornerQuoteConflicts"] = total_c

    if exclam_hits:
        exclam_hits.sort(reverse=True)
        top = "、".join(f"{d}({n}个/{dens:.1f}‰)" for dens, n, _, d in exclam_hits[:5])
        warnings.append(f"情绪标点偏密（{len(exclam_hits)} 章感叹号≥15‰或密集！！/？！）：{top}")
        summary["denseExclamationChapters"] = len(exclam_hits)

    if meta_hits:
        top = "、".join(f"{d}[{w}]" for d, w in meta_hits[:5])
        warnings.append(f"疑似破第四壁元叙事词（{len(meta_hits)} 章）：{top}")
        summary["metaLeaks"] = len(meta_hits)

    if cliche_total >= 3 or any(n >= 2 for n, _ in cliche_chaps):
        cliche_chaps.sort(reverse=True)
        top = "、".join(f"{d}({n}处)" for n, d in cliche_chaps[:5])
        warnings.append(f"AI 模板转折/升华套话偏多（共 {cliche_total} 处）：{top}")
        summary["aiCliches"] = cliche_total

    if ban_global_hits:
        parts = [f"「{t}」({sum(n for n, _ in hs)}处/{hs[0][1]})" for t, hs in list(ban_global_hits.items())[:5]]
        warnings.append("命中 settings.md 禁用词：" + "、".join(parts))
        summary["bannedGlobalHits"] = {t: sum(n for n, _ in hs) for t, hs in ban_global_hits.items()}

    if ban_dialogue_hits:
        parts = [f"「{t}」({sum(n for n, _ in hs)}处/{hs[0][1]})" for t, hs in list(ban_dialogue_hits.items())[:5]]
        warnings.append("角色对话命中 settings.md 禁用标签：" + "、".join(parts))
        summary["bannedDialogueHits"] = {t: sum(n for n, _ in hs) for t, hs in ban_dialogue_hits.items()}

    if ctrl_burst_hits:
        parts = []
        for t, hs in list(ctrl_burst_hits.items())[:5]:
            hs_sorted = sorted(hs, reverse=True)
            parts.append(f"「{t}」({len(hs)}章超频，最高{hs_sorted[0][1]} {hs_sorted[0][0]}次)")
        warnings.append("settings.md 控频词单章聚集：" + "、".join(parts))
        summary["controlledWordBursts"] = {t: len(hs) for t, hs in ctrl_burst_hits.items()}

    return warnings, summary


def check_archive_bloat(book: Path, chapters=None, current_vol=None):
    """活跃档案或平铺章节目录偏胖（或进入第 2 卷）时给出温和的分卷/拆档提示（仅警告，不阻断）。"""
    tips = []
    if current_vol is None:
        _, prog = read_first(book, *ARCHIVE_PATHS["progress"])
        current_vol = parse_volume_number(extract_field(prog, "当前卷")) if prog else None
    if chapters is None:
        chapters = find_chapters(book)

    has_split_summaries = any(
        (book / d).is_dir() and any((book / d).glob("*.md"))
        for d in ARCHIVE_PATHS["summaries_dir"]
    )
    for rel in ARCHIVE_PATHS["summaries_file"]:
        p = book / rel
        if not p.is_file():
            continue
        text = read_text(p) or ""
        n_chars = count_chars(text)
        n_chs = len(re.findall(r"^##\s*第\s*\d+\s*章", strip_comments(text), re.M))
        if n_chars > ARCHIVE_BLOAT_CHARS or n_chs > SUMMARY_SINGLE_FILE_MAX_CHAPTERS:
            tips.append(
                f"「{rel}」体量偏大（约 {n_chars} 字 / {n_chs} 章），"
                "可按卷拆到 tracking/summaries/vol-01.md 等以减轻上下文负担"
            )
        elif current_vol is not None and current_vol >= 2 and not has_split_summaries and n_chs > 0:
            tips.append(
                f"已进入第{current_vol}卷，「{rel}」可按卷拆到 tracking/summaries/vol-01.md 等以减轻上下文负担"
            )

    flat_chapters = [
        c for c in chapters
        if not c.get("single_file") and c.get("vol") is None and c["rel"].startswith(("chapters/", "正文/"))
    ]
    has_vol_dirs = any(c.get("vol") for c in chapters)
    if flat_chapters:
        ch_root = "正文/" if flat_chapters[0]["rel"].startswith("正文/") else "chapters/"
        if len(flat_chapters) > FLAT_CHAPTER_DIR_MAX:
            tips.append(
                f"「{ch_root}」根目录平铺已达 {len(flat_chapters)} 章，"
                "可按卷拆分子目录（如 chapters/vol-01/、chapters/vol-02/），保持全书章号连续"
            )
        elif current_vol is not None and current_vol >= 2 and len(flat_chapters) >= 2 and not has_vol_dirs:
            tips.append(
                f"已进入第{current_vol}卷，「{ch_root}」仍全平铺（{len(flat_chapters)} 章），"
                "可顺手按卷拆分子目录（如 chapters/vol-01/、chapters/vol-02/），保持全书章号连续"
            )

    file_hints = [
        (ARCHIVE_PATHS["outline"], "可将设定词典迁至 glossary.md 或把往卷章纲移入 archive/"),
        (ARCHIVE_PATHS["characters"], "卷末可将退场配角迁到 archive/characters-retired.md"),
        (ARCHIVE_PATHS["foreshadowing"], "卷末可将已完结伏笔迁到 tracking/archive/foreshadowing-done.md"),
        (ARCHIVE_PATHS["timeline"], "卷末可将往卷记录和旧秘密迁到 tracking/archive/"),
        (ARCHIVE_PATHS["glossary"], "写新章前可用 scripts/novel_context.py 按需切片读取"),
    ]
    for rels, hint in file_hints:
        rel, text = read_first(book, *rels)
        if rel:
            n_chars = count_chars(text)
            if n_chars > ARCHIVE_BLOAT_CHARS:
                tips.append(f"「{rel}」已达约 {n_chars} 字，{hint}")
    return tips


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="通用中文小说项目体检（只报告，不改文件）")
    ap.add_argument("book", nargs="?", default=".", help="书目录（或配合 --list 指定多书工作区）")
    ap.add_argument("--tier", choices=["short", "medium", "long"], help="篇幅档位（默认自动检测）")
    ap.add_argument("--list", action="store_true", help="扫描并列出工作区下的小说目录与断点恢复进度")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    args = ap.parse_args()

    book = Path(args.book).resolve()
    if not book.is_dir():
        print(f"目录不存在：{book}", file=sys.stderr)
        sys.exit(2)

    if args.list:
        books = discover_books(book)
        mode = "single" if (len(books) == 1 and books[0].resolve() == book) else ("multi" if books else "empty")
        items = [summarize_book_status(b, book) for b in books]
        if args.json:
            print(json.dumps({"root": str(book), "mode": mode, "books": items}, ensure_ascii=False, indent=2))
        else:
            print(f"== 小说工作区扫描：{book}（{mode} / {len(items)} 部）==")
            if not items:
                print("  未发现小说目录（当前目录无设定/大纲/章节档案，一层子目录亦未命中）")
            for it in items:
                status = it["currentChapter"] or f"第{it['latestChapter']}章"
                draft_tag = " [草稿待收口]" if it["isDraft"] or it["hasPendingDraft"] else ""
                extra_tag = f" + {it['extraCount']}番外({it['extraTotalChars']}字)" if it.get("extraCount") else ""
                print(
                    f"  - {it['path']}  [{it['tierName']}]  {it['chapterCount']}章 / {it['totalChars']}字{extra_tag}"
                    f"  进度：{status}{draft_tag}"
                )
                if it["nextStep"]:
                    print(f"      下一步：{it['nextStep']}")
        sys.exit(0)

    # 若指定目录本身不是书目录，但一层子目录存在小说目录，提示多书工作区用法而非误报缺档
    if not is_book_dir(book):
        sub_books = discover_books(book)
        if sub_books:
            rels = [b.relative_to(book).as_posix() for b in sub_books]
            msg = f"检测到多书工作区（共 {len(rels)} 部：{'、'.join(rels)}），请指定具体书目录或加 --list 查看各书进度"
            if args.json:
                print(json.dumps({"root": str(book), "mode": "multi", "books": rels, "error": msg}, ensure_ascii=False, indent=2))
            else:
                print(msg, file=sys.stderr)
            sys.exit(2)

    errors, warnings, infos = [], [], []
    chapters = find_chapters(book)
    total = 0
    stats = []
    for c in chapters:
        n = count_chars(read_text(c["path"]) or "", exclude_headings=True)
        total += n
        stats.append({**c, "chars": n})
    max_num = max((c["num"] for c in chapters), default=0)
    tier, tier_source = detect_tier(book, total, args.tier)
    target_ch_chars, target_ch_max = detect_target_chapter_range(book)
    _, settings_text = read_first(book, *ARCHIVE_PATHS["settings_any"])

    # 1. 字数统计与异常短章/过长章
    infos.append(f"档位：{TIER_NAMES[tier]}（{tier_source}）")
    extras = find_extras(book)
    extra_stats = [
        {**e, "chars": count_chars(read_text(e["path"]) or "", exclude_headings=True)}
        for e in extras
    ]
    extra_total = sum(e["chars"] for e in extra_stats)
    is_single = len(chapters) == 1 and chapters[0].get("single_file")
    if is_single:
        infos.append(f"正文文件：{chapters[0]['rel']}；累计汉字：{total}")
    else:
        infos.append(f"章节数：{len(chapters)}；累计汉字：{total}")
    if extra_stats:
        infos.append(f"番外：{len(extra_stats)} 篇 / {extra_total} 字（独立于正文章号）")
    if stats and not is_single:
        if any(c.get("vol") for c in stats):
            vol_stats = {}
            for c in stats:
                k = c["vol"] or "（根目录）"
                cnt, chars = vol_stats.get(k, (0, 0))
                vol_stats[k] = (cnt + 1, chars + c["chars"])
            infos.append("分卷：" + "、".join(f"{k}（{cnt} 章 / {chars} 字）" for k, (cnt, chars) in vol_stats.items()))
        lens = [c["chars"] for c in stats]
        avg = round(total / len(stats))
        if target_ch_chars and target_ch_max and target_ch_max > target_ch_chars:
            target_hint = f"（目标单章 {target_ch_chars}–{target_ch_max}）"
        elif target_ch_chars:
            target_hint = f"（目标单章下限 {target_ch_chars}）"
        else:
            target_hint = ""
        infos.append(f"单章字数：最短 {min(lens)} / 最长 {max(lens)} / 平均 {avg}{target_hint}")
        overlong_hits = []
        for c in stats:
            if SPECIAL_CHAPTER_RE.search(c["name"]) or c["num"] == 0:
                continue
            disp = f"{c['vol']}/{c['name']}" if c.get("vol") else c["name"]
            if target_ch_chars:
                if c["chars"] < target_ch_chars * 0.5:
                    warnings.append(
                        f"「{disp}」仅 {c['chars']} 字，不足目标单章字数（{target_ch_chars}）一半，疑似未写完或偏短"
                    )
                elif target_ch_max and c["chars"] > max(target_ch_max * 1.8, target_ch_chars * 2.2):
                    overlong_hits.append((c["chars"], disp))
            elif len(stats) >= 2 and c["chars"] < avg * 0.5:
                warnings.append(f"「{disp}」仅 {c['chars']} 字，不足平均一半，疑似未写完或水章")
        if overlong_hits:
            overlong_hits.sort(reverse=True)
            top = "、".join(f"{d}({n}字)" for n, d in overlong_hits[:5])
            warnings.append(
                f"单章明显超长（{len(overlong_hits)} 章超目标上限 {target_ch_max} 的 1.8 倍，疑似注水或可拆章）：{top}"
            )
    elif not stats:
        warnings.append("未找到章节或正文文件（chapters/ 或 正文/ 下的 NNN-*.md / 第NNN章*.md，支持按卷子目录）")

    # 2. 档案齐全度
    def has_any(rels):
        return any((book / r).exists() for r in rels)

    summary_files = collect_summary_files(book)
    has_summaries = bool(summary_files)
    required = {
        "short": [ARCHIVE_PATHS["settings_any"], ARCHIVE_PATHS["outline_any"]],
        "medium": [
            ARCHIVE_PATHS["settings"], ARCHIVE_PATHS["characters"],
            ARCHIVE_PATHS["outline"], ARCHIVE_PATHS["foreshadowing"], ARCHIVE_PATHS["progress"],
        ],
        "long": [
            ARCHIVE_PATHS["settings"], ARCHIVE_PATHS["characters"],
            ARCHIVE_PATHS["outline"], ARCHIVE_PATHS["foreshadowing"],
            ARCHIVE_PATHS["timeline"], ARCHIVE_PATHS["progress"],
        ],
    }[tier]
    for group in required:
        if not has_any(group):
            errors.append(f"缺少必备档案：{group[0]}")
    if tier == "long" and not has_summaries:
        errors.append("缺少必备档案：tracking/summaries.md（或 tracking/summaries/*.md）")
    if tier == "medium":
        if not has_any(ARCHIVE_PATHS["timeline"]):
            warnings.append("中篇建议建立 tracking/timeline.md")
        if not has_summaries:
            warnings.append("中篇建议建立 tracking/summaries.md")

    # 3. 章节编号
    if chapters and not is_single:
        seen = {}
        for c in chapters:
            if c["num"] in seen:
                errors.append(f"章号重复：第{c['num']}章（{seen[c['num']]} 与 {c['rel']}）")
            else:
                seen[c["num"]] = c["rel"]
        positive_nums = [n for n in seen if n > 0]
        if positive_nums:
            missing = [i for i in range(1, max(positive_nums) + 1) if i not in seen]
            if missing:
                warnings.append("章号断档：" + "、".join(f"第{n}章" for n in missing) + "（有意留空可忽略）")

    # 4. 伏笔表
    _, fb_text = read_first(book, *ARCHIVE_PATHS["foreshadowing"], *ARCHIVE_PATHS["outline"])
    fb_table = next((t for t in parse_tables(fb_text)
                     if "编号" in t["header"] and any("伏笔" in h for h in t["header"])), None)
    fb_open = fb_overdue = 0
    if fb_table:
        header = fb_table["header"]

        def col(name):
            return next((i for i, h in enumerate(header) if name in h), -1)

        i_id, i_name, i_plant, i_plan, i_imp, i_status = (
            col("编号"), col("伏笔"), col("埋点"), col("回收"), col("重要度"), col("状态"))
        for row in fb_table["rows"]:
            def cell(i):
                return clean_md_inline(row[i]) if 0 <= i < len(row) else ""
            fid, name, status = cell(i_id) or "?", cell(i_name), cell(i_status)
            if not name:
                warnings.append(f"伏笔 {fid}：内容为空")
                continue
            if re.search(r"已回收|弃用", status):
                continue
            fb_open += 1
            if not cell(i_plant):
                warnings.append(f"伏笔 {fid}：缺埋点章")
            if not cell(i_imp):
                warnings.append(f"伏笔 {fid}：缺重要度")
            plan = parse_target_chapter(cell(i_plan))
            if plan is not None and max_num > plan:
                fb_overdue += 1
                msg = f"伏笔 {fid}「{name}」计划第{plan}章前回收，现已写到第{max_num}章仍待回收"
                if "主线" in cell(i_imp):
                    errors.append(msg + "（主线坑必收）")
                else:
                    warnings.append(msg)
        infos.append(f"伏笔：待回收 {fb_open} 条，其中逾期 {fb_overdue} 条")
    elif tier != "short":
        warnings.append("未找到伏笔表（tracking/foreshadowing.md 或大纲中的编号表）")

    # 5. 设定与事实词典
    glossary_tables = collect_glossary_tables(book)
    g_total = g_overdue = 0
    for tbl in glossary_tables:
        header = tbl["header"]
        i_term = next((i for i, h in enumerate(header) if "名词" in h or "事实" in h), -1)
        i_known = next((i for i, h in enumerate(header) if "已知" in h), -1)
        i_truth = next((i for i, h in enumerate(header) if "真相" in h), -1)
        i_plan = next((i for i, h in enumerate(header) if "揭示" in h), -1)
        for row in tbl["rows"]:
            def gcell(i):
                return clean_md_inline(row[i]) if 0 <= i < len(row) else ""
            term = gcell(i_term)
            if not term:
                continue
            g_total += 1
            plan_raw = gcell(i_plan)
            if re.search(r"已揭示|已兑现|弃用|公开|无需", plan_raw):
                continue
            plan = parse_target_chapter(plan_raw)
            known, truth = gcell(i_known), gcell(i_truth)
            if plan is not None and max_num > plan and truth and known != truth:
                g_overdue += 1
                warnings.append(
                    f"词典「{term}」计划第{plan}章前揭示，现已写到第{max_num}章，"
                    "请确认是否已兑现并更新「读者已知」或标记「已揭示/弃用」"
                )
    if glossary_tables:
        infos.append(f"设定词典：已登记 {g_total} 条，其中待揭示逾期 {g_overdue} 条")

    # 6. 进度同步与草稿态识别
    _, prog = read_first(book, *ARCHIVE_PATHS["progress"])
    prog_num = None
    is_draft = False
    if prog and chapters:
        ch_field = extract_field(prog, "当前章节")
        if ch_field:
            m = re.search(r"第?\s*(\d+)\s*章", ch_field)
            if m:
                prog_num = int(m.group(1))
                is_draft = bool(re.search(r"草稿", ch_field))
                if prog_num != max_num:
                    warnings.append(f"进度档写「第{prog_num}章」，实际最新为第{max_num}章，进度未同步")
            elif not is_single:
                warnings.append("进度档「当前章节」未识别到章号，请按「第 N 章（草稿/已定稿）」填写")
        elif not is_single:
            warnings.append("进度档未填写「当前章节」")

    # 7. 长篇章节摘要覆盖（宽容当前草稿章）
    if tier == "long" and has_summaries:
        covered = {}
        for sf in summary_files:
            sum_text = read_text(sf) or ""
            for m in re.finditer(r"^##\s*第\s*(\d+)\s*章[^\n]*\n([\s\S]*?)(?=^##\s|\Z)", sum_text, re.M):
                ch_n = int(m.group(1))
                covered[ch_n] = max(covered.get(ch_n, 0), count_chars(m.group(2)))
        for c in chapters:
            if c["num"] <= 0:
                continue
            n = covered.get(c["num"])
            if n is None:
                if is_draft and prog_num == c["num"]:
                    infos.append(f"第{c['num']}章为草稿态，定稿后再补正式摘要与长期档案")
                else:
                    warnings.append(f"第{c['num']}章 缺摘要")
            elif n < 50:
                warnings.append(f"第{c['num']}章 摘要过短（{n} 字），疑似占位")

    # 8. 活跃档案与分卷提醒
    current_vol = parse_volume_number(extract_field(prog, "当前卷")) if prog else None
    warnings.extend(check_archive_bloat(book, chapters=chapters, current_vol=current_vol))

    # 9. 正文与番外格式/文风漂移体检（温和警告，不阻断退出码）
    style_warnings, style_summary = check_prose_hygiene(chapters + extras, settings_text)
    warnings.extend(style_warnings)

    # 输出
    if args.json:
        print(json.dumps({
            "book": str(book),
            "tier": tier,
            "totalChars": total,
            "extraTotalChars": extra_total,
            "targetChapterChars": target_ch_chars,
            "targetChapterMaxChars": target_ch_max,
            "isDraft": is_draft,
            "chapters": [
                {"rel": c["rel"], "vol": c.get("vol"), "num": c["num"], "name": c["name"], "chars": c["chars"]}
                for c in stats
            ],
            "extras": [
                {"rel": e["rel"], "name": e["name"], "chars": e["chars"]}
                for e in extra_stats
            ],
            "styleChecks": style_summary,
            "errors": errors,
            "warnings": warnings,
            "infos": infos,
        }, ensure_ascii=False, indent=2))
    else:
        print(f"== 小说体检：{book} ==")
        for i in infos:
            print("  " + i)
        if stats:
            print("-- 各章字数 --")
            for c in stats:
                label = c["rel"] if c.get("single_file") else f"第{c['num']:03d}章"
                disp = f"{c['vol']}/{c['name']}" if c.get("vol") else c["name"]
                print(f"  {label}  {c['chars']} 字  {disp}")
        if extra_stats:
            print("-- 番外字数 --")
            for e in extra_stats:
                print(f"  番外  {e['chars']} 字  {e['rel']}")
        print(f"-- 结果：{len(errors)} 错误 / {len(warnings)} 警告 --")
        for e in errors:
            print("  ❌ " + e)
        for w in warnings:
            print("  ⚠️  " + w)
        if not errors and not warnings:
            print("  ✅ 全部通过")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
