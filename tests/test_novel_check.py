import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "novel_check.py"
CTX_SCRIPT = ROOT / "scripts" / "novel_context.py"
sys.path.insert(0, str(ROOT / "scripts"))

import novel_check as nc  # noqa: E402


def write_files(base: Path, files: dict):
    for rel, content in files.items():
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")


def run_cli(book: Path, *extra_args):
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), str(book), "--json", *extra_args],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    data = json.loads(proc.stdout) if proc.stdout.strip() else None
    return proc.returncode, data, proc.stderr


class TestHelpers(unittest.TestCase):
    def test_extract_field_handles_bold_and_comments(self):
        md = """
# 设定
- **篇幅档位**：**长篇**
- 单章字数：3000–4000 字 <!-- 留作参考 -->
- 空白字段：<!-- 注释不应匹配 -->
- **当前章节**：第 12 章（草稿）
"""
        self.assertEqual(nc.extract_field(md, "篇幅档位"), "长篇")
        self.assertEqual(nc.extract_field(md, "单章字数"), "3000–4000 字")
        self.assertIsNone(nc.extract_field(md, "空白字段"))
        self.assertEqual(nc.extract_field(md, "当前章节"), "第 12 章（草稿）")

    def test_parse_target_chapter_ranges_and_volumes(self):
        cases = [
            ("第50章", 50),
            ("第50章前后", 50),
            ("第30–50章", 50),
            ("第30-50章", 50),
            ("第2卷第50章", 50),
            ("第2卷（约第40-50章）", 50),
            ("第2卷末尾", None),
            ("第二卷", None),
            ("大结局", None),
            ("30-50", 50),
            ("45", 45),
            ("", None),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(nc.parse_target_chapter(raw), expected)

    def test_count_chars_excludes_headings_and_comments(self):
        text = "# 第001章 标题不算字\n\n<!-- 注释不算字 -->\n正文五个字。\n"
        self.assertEqual(nc.count_chars(text, exclude_headings=True), 5)

    def test_parse_volume_number(self):
        cases = [
            ("第一卷《入城》", 1),
            ("第二卷《暗流》（共 5 卷）", 2),
            ("第十卷", 10),
            ("第十二卷", 12),
            ("第二十三卷", 23),
            ("第 3 卷", 3),
            ("vol-02-南下", 2),
            ("序卷", None),
            ("", None),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(nc.parse_volume_number(raw), expected)


class TestEndToEndCLI(unittest.TestCase):
    def test_short_single_file_book(self):
        with tempfile.TemporaryDirectory() as tmp:
            book = Path(tmp)
            body = "雨下了一整夜，巷口的路灯忽明忽暗，他推开门发现桌上多了一把生锈的钥匙。" * 20
            write_files(book, {
                "archive.md": "# 档案\n- **篇幅档位**：短篇\n",
                "雨夜.md": f"# 雨夜\n\n{body}\n",
            })
            code, data, err = run_cli(book)
            self.assertEqual(code, 0, err)
            self.assertEqual(data["tier"], "short")
            self.assertEqual(len(data["chapters"]), 1)
            self.assertEqual(data["chapters"][0]["name"], "雨夜.md")
            self.assertGreater(data["totalChars"], 500)
            self.assertEqual(data["errors"], [])
            self.assertEqual(data["warnings"], [])

    def test_long_book_draft_split_summaries_glossary_and_bold_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            book = Path(tmp)
            chap_body = "城门在暮色里缓缓合拢，守军提着灯笼巡过箭垛，北风卷起尘沙拍在城砖上。" * 35
            summary_body = "本章主角抵达北城，发现城门提前关闭，从老驿卒口中得知粮道生变，遂决定连夜潜入暗渠查探真相，并留下一枚铜符作为后续联络凭证。"
            write_files(book, {
                "settings.md": (
                    "# 《北城录》设定\n"
                    "- **篇幅档位**：**长篇**\n"
                    "- **单章字数**：1000–1500 字\n"
                ),
                "characters.md": "# 人物\n## 林墨 · 沉稳驿使\n",
                "outline.md": "# 大纲\n## 全书主线\n追查粮道真相。\n",
                "glossary.md": (
                    "# 设定与事实词典\n\n"
                    "| 名词/事实 | 类别 | 首现章 | 读者已知 | 完整真相 | 计划揭示 |\n"
                    "|---|---|---|---|---|---|\n"
                    "| 铜符 | 物品 | 第1章 | 驿站信物 | 军机密令 | 第2章 |\n"
                    "| 黑雾谷 | 地点 | 第1章 | 禁地 | 藏兵谷 | 已揭示(第2章) |\n"
                ),
                "tracking/foreshadowing.md": (
                    "# 伏笔追踪\n\n"
                    "| 编号 | 伏笔 | 埋点章 | 计划回收章 | 重要度 | 状态 |\n"
                    "|---|---|---|---|---|---|\n"
                    "| F001 | 暗渠铁门 | 第1章 | 第2–4章 | 主线 | 待回收 |\n"
                    "| F002 | 失踪驿卒 | 第1章 | 第2卷第10章 | 主线 | 待回收 |\n"
                ),
                "tracking/timeline.md": "# 时间线\n## 主时间线\n- Day1 抵北城（第1章）\n",
                "tracking/progress.md": (
                    "# 进度\n"
                    "- **当前章节**：第 3 章（草稿）\n"
                    "- 草稿待落盘变更：第3章新增密道口设定\n"
                ),
                "tracking/summaries/vol-01.md": (
                    f"# 第一卷摘要\n\n## 第001章 入城\n{summary_body}\n\n"
                    f"## 第002章 暗渠\n{summary_body}\n"
                ),
                "chapters/000-楔子.md": "# 楔子\n\n十年前的一场大雪埋住了北城旧驿。\n",
                "chapters/001-入城.md": f"# 第001章 入城\n\n{chap_body}\n",
                "chapters/002-暗渠.md": f"# 第002章 暗渠\n\n{chap_body}\n",
                "chapters/003-密道.md": f"# 第003章 密道\n\n{chap_body}\n",
            })
            code, data, err = run_cli(book)
            self.assertEqual(code, 0, err)
            # 加粗档位正确识别为长篇（而非按字数误判短篇）
            self.assertEqual(data["tier"], "long")
            self.assertTrue(data["isDraft"])
            self.assertEqual(data["targetChapterChars"], 1000)
            # F001 (第2-4章) 与 F002 (第2卷第10章) 均不应误报逾期
            self.assertEqual(data["errors"], [])
            # 楔子不报短章；第3章草稿不报缺摘要；仅词典「铜符」(计划第2章揭示) 触发逾期警告
            self.assertFalse(any("楔子" in w for w in data["warnings"]))
            self.assertFalse(any("第3章 缺摘要" in w for w in data["warnings"]))
            self.assertTrue(any("词典「铜符」" in w for w in data["warnings"]))
            self.assertTrue(any("草稿态" in i for i in data["infos"]))

            # 转为已定稿后若仍缺第3章摘要，应当正确触发缺摘要警告
            (book / "tracking/progress.md").write_text(
                "# 进度\n- **当前章节**：第 3 章（已定稿）\n", encoding="utf-8"
            )
            code2, data2, _ = run_cli(book)
            self.assertEqual(code2, 0)
            self.assertFalse(data2["isDraft"])
            self.assertTrue(any("第3章 缺摘要" in w for w in data2["warnings"]))

            # 文本模式输出应正常运行且包含关键字段
            proc_txt = subprocess.run(
                [sys.executable, str(SCRIPT), str(book)],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(proc_txt.returncode, 0, proc_txt.stderr)
            self.assertIn("小说体检：", proc_txt.stdout)
            self.assertIn("设定词典：已登记 2 条", proc_txt.stdout)

    def test_main_foreshadowing_overdue(self):
        with tempfile.TemporaryDirectory() as tmp:
            book = Path(tmp)
            body = "长夜未央，灯影摇曳，他在案前翻开了最后一页旧账簿。" * 30
            write_files(book, {
                "settings.md": "# 设定\n- 篇幅档位：中篇\n",
                "characters.md": "# 人物\n",
                "outline.md": "# 大纲\n",
                "tracking/foreshadowing.md": (
                    "| 编号 | 伏笔 | 埋点章 | 计划回收章 | 重要度 | 状态 |\n"
                    "|---|---|---|---|---|---|\n"
                    "| F001 | 青铜钥匙 | 第1章 | 第1–2章 | 主线 | 待回收 |\n"
                ),
                "tracking/progress.md": "# 进度\n- 当前章节：第3章（已定稿）\n",
                "chapters/001-一.md": f"# 第001章 一\n\n{body}\n",
                "chapters/002-二.md": f"# 第002章 二\n\n{body}\n",
                "chapters/003-三.md": f"# 第003章 三\n\n{body}\n",
            })
            code, data, _ = run_cli(book)
            self.assertEqual(code, 1)
            self.assertTrue(any("F001" in e and "主线坑必收" in e for e in data["errors"]))

    def test_chinese_legacy_filenames_compatibility(self):
        with tempfile.TemporaryDirectory() as tmp:
            book = Path(tmp)
            body = "山雨欲来风满楼，古道边茶棚的布幡被吹得猎猎作响。" * 30
            write_files(book, {
                "设定.md": "# 设定\n- 篇幅档位：中篇\n",
                "人物.md": "# 人物\n",
                "大纲.md": "# 大纲\n",
                "追踪/伏笔.md": (
                    "| 编号 | 伏笔 | 埋点章 | 计划回收章 | 重要度 | 状态 |\n"
                    "|---|---|---|---|---|---|\n"
                    "| F001 | 玉佩 | 第1章 | 第10章 | 主线 | 待回收 |\n"
                ),
                "追踪/进度.md": "# 进度\n- 当前章节：第1章（已定稿）\n",
                "追踪/时间线.md": "# 时间线\n",
                "追踪/章节摘要.md": "# 摘要\n## 第1章 茶棚\n足够长的摘要内容。",
                "正文/第001章-茶棚.md": f"# 第001章 茶棚\n\n{body}\n",
            })
            code, data, err = run_cli(book)
            self.assertEqual(code, 0, err)
            self.assertEqual(data["tier"], "medium")
            self.assertEqual(data["errors"], [])
            self.assertEqual(data["warnings"], [])

    def test_templates_are_clean_and_parseable(self):
        # 确保所有模板不含冗余 HTML 注释，且核心表格模板均可被脚本正常解析
        for p in sorted((ROOT / "templates").rglob("*.md")):
            text = p.read_text(encoding="utf-8")
            self.assertNotIn("<!--", text, f"{p.relative_to(ROOT)} 不应包含指导注释")
        for rel in ("templates/outline.md", "templates/glossary.md", "templates/tracking/foreshadowing.md"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            tables = nc.parse_tables(text)
            self.assertGreaterEqual(len(tables), 1, f"{rel} 应包含至少一个有效 Markdown 表格")

    def test_archive_bloat_warning_is_gentle_and_non_blocking(self):
        with tempfile.TemporaryDirectory() as tmp:
            book = Path(tmp)
            body = "秋风扫过青石街，茶铺门帘微微晃动。" * 30
            big_chars = "# 人物\n\n" + "\n\n".join(
                f"## 路人{i} · 临时配角\n- 简介：{'这是一段冗长的人物设定背景描述用于测试膨胀提示。' * 15}"
                for i in range(45)
            )
            many_sums = "# 章节摘要\n\n" + "\n\n".join(
                f"## 第{i:03d}章 标题\n这是一段满五十汉字的章节摘要内容，记录主角在城中调查旧案并发现新线索的经过与后续安排，用于测试单文件摘要超章提示。"
                for i in range(1, 45)
            )
            write_files(book, {
                "settings.md": "# 设定\n- 篇幅档位：长篇\n",
                "characters.md": big_chars,
                "outline.md": "# 大纲\n",
                "tracking/foreshadowing.md": (
                    "| 编号 | 伏笔 | 埋点章 | 计划回收章 | 重要度 | 状态 |\n"
                    "|---|---|---|---|---|---|\n"
                    "| F001 | 线索 | 第1章 | 第100章 | 主线 | 待回收 |\n"
                ),
                "tracking/timeline.md": "# 时间线\n",
                "tracking/progress.md": "# 进度\n- 当前章节：第1章（已定稿）\n",
                "tracking/summaries.md": many_sums,
                "chapters/001-开端.md": f"# 第001章 开端\n\n{body}\n",
            })
            code, data, err = run_cli(book)
            # 膨胀提醒仅为警告，不阻断（退出码 0，errors 为空）
            self.assertEqual(code, 0, err)
            self.assertEqual(data["errors"], [])
            self.assertTrue(any("tracking/summaries.md" in w and "按卷拆" in w for w in data["warnings"]))
            self.assertTrue(any("characters.md" in w and "archive/" in w for w in data["warnings"]))

    def test_volume_subdirs_hybrid_ignored_and_cross_vol_duplicate(self):
        with tempfile.TemporaryDirectory() as tmp:
            book = Path(tmp)
            body = "北风吹过荒驿，马灯在廊下摇晃，远山轮廓隐在雪雾里。" * 30
            sum_body = "本章主角完成北城阶段性调查并从旧驿暗格取得关键信物，确认粮道失守另有隐情，为下一卷南下埋下直接动机与伏笔，同时确立了后续行动路线。"
            write_files(book, {
                "settings.md": "# 设定\n- 篇幅档位：长篇\n",
                "characters.md": "# 人物\n## 林墨 · 驿使\n",
                "outline.md": "# 大纲\n",
                "tracking/foreshadowing.md": (
                    "| 编号 | 伏笔 | 埋点章 | 计划回收章 | 重要度 | 状态 |\n"
                    "|---|---|---|---|---|---|\n"
                    "| F001 | 线索 | 第1章 | 第20章 | 主线 | 待回收 |\n"
                ),
                "tracking/timeline.md": "# 时间线\n",
                "tracking/progress.md": "# 进度\n- 当前章节：第3章（已定稿）\n- 当前卷：第二卷《南下》\n",
                "tracking/summaries/vol-01.md": f"# 第一卷\n\n## 第001章 入城\n{sum_body}\n\n## 第002章 破局\n{sum_body}\n",
                "tracking/summaries/vol-02.md": f"# 第二卷\n\n## 第003章 启程\n{sum_body}\n",
                # 混合布局 + 中文卷目录 + 被忽略的 extras/backup 目录（不应撞号）
                "chapters/000-楔子.md": "# 楔子\n\n十年前的一场大雪。\n",
                "chapters/vol-01/001-入城.md": f"# 第001章 入城\n\n{body}\n",
                "chapters/vol-01/002-破局.md": f"# 第002章 破局\n\n{body}\n",
                "chapters/vol-02-南下/003-启程.md": f"# 第003章 启程\n\n{body}\n",
                "chapters/extras/001-番外.md": f"# 番外\n\n{body}\n",
                "chapters/backup/002-旧稿.md": f"# 旧稿\n\n{body}\n",
            })
            code, data, err = run_cli(book)
            self.assertEqual(code, 0, err)
            self.assertEqual(data["errors"], [])
            self.assertEqual(data["warnings"], [])
            self.assertEqual([c["num"] for c in data["chapters"]], [0, 1, 2, 3])
            self.assertEqual([c["vol"] for c in data["chapters"]], [None, "vol-01", "vol-01", "vol-02-南下"])
            self.assertTrue(any(i.startswith("分卷：") and "vol-01" in i and "vol-02-南下" in i for i in data["infos"]))

            # 跨卷上下文打包应自动衔接 vol-01/002 与 vol-02-南下/003
            proc_ctx = subprocess.run(
                [sys.executable, str(CTX_SCRIPT), str(book), "--json"],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(proc_ctx.returncode, 0, proc_ctx.stderr)
            ctx_payload = json.loads(proc_ctx.stdout)
            self.assertEqual(ctx_payload["meta"]["targetChapter"], 4)
            recent_sec = next(s["content"] for s in ctx_payload["sections"] if s["title"] == "最近章节衔接")
            self.assertIn("chapters/vol-01/002-破局.md", recent_sec)
            self.assertIn("chapters/vol-02-南下/003-启程.md", recent_sec)

            # 制造跨卷重号，错误应携带相对路径定位到两卷
            write_files(book, {"chapters/vol-02-南下/002-撞号.md": f"# 第002章 撞号\n\n{body}\n"})
            code_dup, data_dup, _ = run_cli(book)
            self.assertEqual(code_dup, 1)
            self.assertTrue(any(
                "chapters/vol-01/002-破局.md" in e and "chapters/vol-02-南下/002-撞号.md" in e
                for e in data_dup["errors"]
            ))

    def test_vol2_and_flat_chapter_bloat_warnings(self):
        with tempfile.TemporaryDirectory() as tmp:
            book = Path(tmp)
            body = "秋雨连绵，石阶生苔，灯火映出檐下水滴。" * 30
            sum_body = "本章交代主角离开旧城踏入新地界，从沿途商队口中得知上游水闸异变并结识新同行者，正式开启新阶段主线冲突与深入调查。"
            base_files = {
                "settings.md": "# 设定\n- 篇幅档位：长篇\n",
                "characters.md": "# 人物\n",
                "outline.md": "# 大纲\n",
                "tracking/foreshadowing.md": (
                    "| 编号 | 伏笔 | 埋点章 | 计划回收章 | 重要度 | 状态 |\n"
                    "|---|---|---|---|---|---|\n"
                    "| F001 | 线索 | 第1章 | 第100章 | 主线 | 待回收 |\n"
                ),
                "tracking/timeline.md": "# 时间线\n",
                "tracking/progress.md": "# 进度\n- 当前章节：第3章（已定稿）\n- 当前卷：第一卷《入城》\n",
                "tracking/summaries.md": (
                    f"# 章节摘要\n\n## 第001章 一\n{sum_body}\n\n"
                    f"## 第002章 二\n{sum_body}\n\n## 第003章 三\n{sum_body}\n"
                ),
                "chapters/001-一.md": f"# 第001章 一\n\n{body}\n",
                "chapters/002-二.md": f"# 第002章 二\n\n{body}\n",
                "chapters/003-三.md": f"# 第003章 三\n\n{body}\n",
            }
            write_files(book, base_files)
            # 第一卷扁平不应报警
            code1, data1, err1 = run_cli(book)
            self.assertEqual(code1, 0, err1)
            self.assertEqual(data1["warnings"], [])

            # 进入第二卷且仍全平铺：温和提示 chapters/ 与 summaries.md 按卷拆
            write_files(book, {
                "tracking/progress.md": "# 进度\n- 当前章节：第3章（已定稿）\n- 当前卷：第二卷《南下》\n",
            })
            code2, data2, _ = run_cli(book)
            self.assertEqual(code2, 0)
            self.assertTrue(any("已进入第2卷" in w and "chapters/" in w for w in data2["warnings"]))
            self.assertTrue(any("已进入第2卷" in w and "tracking/summaries.md" in w for w in data2["warnings"]))

            # 新卷启用子目录（混合过渡）+ 拆摘要后，第二卷提醒消失
            write_files(book, {
                "chapters/vol-02/004-四.md": f"# 第004章 四\n\n{body}\n",
                "tracking/summaries/vol-02.md": f"# 第二卷\n\n## 第004章 四\n{sum_body}\n",
                "tracking/progress.md": "# 进度\n- 当前章节：第4章（已定稿）\n- 当前卷：第二卷《南下》\n",
            })
            code3, data3, _ = run_cli(book)
            self.assertEqual(code3, 0)
            self.assertFalse(any("已进入第2卷" in w for w in data3["warnings"]))

        # 未写当前卷但平铺超 40 章时也应触发平铺过多提醒
        with tempfile.TemporaryDirectory() as tmp2:
            book2 = Path(tmp2)
            body = "秋雨连绵，石阶生苔，灯火映出檐下水滴。" * 25
            files = {
                "settings.md": "# 设定\n- 篇幅档位：中篇\n",
                "characters.md": "# 人物\n",
                "outline.md": "# 大纲\n",
                "tracking/foreshadowing.md": (
                    "| 编号 | 伏笔 | 埋点章 | 计划回收章 | 重要度 | 状态 |\n"
                    "|---|---|---|---|---|---|\n"
                    "| F001 | 线索 | 第1章 | 第100章 | 主线 | 待回收 |\n"
                ),
                "tracking/timeline.md": "# 时间线\n",
                "tracking/summaries.md": "# 摘要\n",
                "tracking/progress.md": "# 进度\n- 当前章节：第42章（已定稿）\n",
            }
            for i in range(1, 43):
                files[f"chapters/{i:03d}-章{i}.md"] = f"# 第{i:03d}章\n\n{body}\n"
            write_files(book2, files)
            code4, data4, err4 = run_cli(book2)
            self.assertEqual(code4, 0, err4)
            self.assertTrue(any("chapters/" in w and "42 章" in w and "按卷拆分子目录" in w for w in data4["warnings"]))


class TestNovelContextPack(unittest.TestCase):
    def test_context_pack_slices_large_book_within_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            book = Path(tmp)
            # 构造 25 个角色（远超 2500 字阈值），验证只抽出场角色
            chars_md = "# 人物\n\n## 林墨 · 沉稳驿使\n- 语言指纹：克制短句\n\n## 苏青 · 账房先生\n- 语言指纹：爱算旧账\n\n"
            chars_md += "\n\n".join(
                f"## 路人甲{i} · 无关配角\n- 简介：{'这是不出场配角的详细背景说明与过往经历。' * 10}"
                for i in range(25)
            )
            # 构造 25 条词典，验证只切出命中项与临近揭示项
            glossary_rows = [
                "| 青铜钥匙 | 物品 | 第1章 | 旧钥匙 | 开启北城暗库 | 第55章 |",
                "| 寒霜丹 | 丹药 | 第2章 | 疗伤药 | 含慢性寒毒 | 第13章 |",
            ] + [f"| 杂项词条{i} | 杂项 | 第1章 | 普通物品 | 无特殊 | 第200章 |" for i in range(25)]
            glossary_md = (
                "# 设定与事实词典\n\n"
                "| 名词/事实 | 类别 | 首现章 | 读者已知 | 完整真相 | 计划揭示 |\n"
                "|---|---|---|---|---|---|\n" + "\n".join(glossary_rows) + "\n"
            )
            outline_md = (
                "# 大纲\n\n## 全书主线\n追查北城旧案。\n\n"
                "## 章纲\n\n"
                "| 章 | 标题 | POV | 核心事件 | 目标/阻碍/结果/代价 | 承接上章 | 章尾钩 | 出场人物 |\n"
                "|---|---|---|---|---|---|---|---|\n"
                "| 11 | 夜访 | 林墨 | 核查账册 | 查账 | — | 账页缺失 | 林墨、苏青 |\n"
                "| 12 | 暗库 | 林墨 | 用青铜钥匙探库 | 找证据 | 账页线索 | 铁门反锁 | 林墨、苏青 |\n"
            )
            fb_md = (
                "# 伏笔追踪\n\n"
                "| 编号 | 伏笔 | 埋点章 | 计划回收章 | 重要度 | 状态 |\n"
                "|---|---|---|---|---|---|\n"
                "| F001 | 旧线索 | 第1章 | 第5章 | 支线 | ✅已回收(第5章) |\n"
                "| F002 | 暗库铁门 | 第3章 | 第15章 | 主线 | 待回收 |\n"
            )
            vol1_sum = (
                "# 第一卷摘要\n\n"
                "## 本卷梗概\n第一卷林墨入北城查粮案，结识苏青并发现暗库线索。\n\n"
                "## 第003章 初见青铜钥匙\n林墨在旧驿暗格里拾得青铜钥匙，苏青提醒此物与北城暗库有关，两人约定查清来历。\n\n"
                "## 第010章 大章前奏\n第10章主要交代城防换岗与暗流涌动的局势，林墨确认次日潜入路线。\n\n"
                "## 第011章 夜访账房\n林墨与苏青核对旧账发现缺失三页，锁定暗库方位。\n"
            )
            # 大章制：第 10、11 章每章约 2600 字，设 recent-budget=3200，第 11 章保留全文，第 10 章应降级为摘要
            big_chap = "冷雨打在屋檐上，灯芯啪地爆出一个火花，林墨按住腰间旧刀。" * 100
            write_files(book, {
                "settings.md": "# 《北城录》设定\n- 篇幅档位：长篇\n- 叙事视角（POV）：第三人称单POV（林墨）\n",
                "characters.md": chars_md,
                "outline.md": outline_md,
                "glossary.md": glossary_md,
                "tracking/foreshadowing.md": fb_md,
                "tracking/timeline.md": "# 时间线\n## 主时间线\n- Day1 入北城（第1章）\n",
                "tracking/progress.md": "# 进度\n- 当前章节：第11章（已定稿）\n",
                "tracking/summaries/vol-01.md": vol1_sum,
                "chapters/010-大章前奏.md": f"# 第010章 大章前奏\n\n{big_chap}\n",
                "chapters/011-夜访账房.md": f"# 第011章 夜访账房\n\n{big_chap}\n",
            })

            proc = subprocess.run(
                [sys.executable, str(CTX_SCRIPT), str(book), "--recent-budget", "3200", "--keywords", "青铜钥匙", "--json"],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            meta = payload["meta"]
            sec_map = {s["title"]: s["content"] for s in payload["sections"]}

            # 自动推断目标章为 12（最新章 11 + 1）
            self.assertEqual(meta["targetChapter"], 12)
            # 只切出出场人物（林墨、苏青），过滤掉 25 个无关配角
            self.assertEqual(meta["characters"]["included"], 2)
            self.assertIn("林墨", sec_map["出场 / 活跃人物卡"])
            self.assertIn("苏青", sec_map["出场 / 活跃人物卡"])
            self.assertNotIn("路人甲0", sec_map["出场 / 活跃人物卡"])
            # 过滤掉已回收伏笔 F001，保留活跃 F002
            self.assertEqual(meta["foreshadowing"]["active"], 1)
            self.assertNotIn("F001", sec_map["待回收活跃伏笔"])
            self.assertIn("F002", sec_map["待回收活跃伏笔"])
            # 词典命中「青铜钥匙」与临近揭示「寒霜丹」，跳过 25 个杂项
            self.assertIn("青铜钥匙", sec_map["相关设定词典"])
            self.assertIn("寒霜丹", sec_map["相关设定词典"])
            self.assertNotIn("杂项词条0", sec_map["相关设定词典"])
            # 带上往卷梗概
            self.assertIn("本卷梗概", sec_map["往卷梗概"])
            # 大章制：第 11 章保留正文，第 10 章因预算降级为摘要
            self.assertIn("大章预算降级为摘要", sec_map["最近章节衔接"])
            # 命中早期第 3 章摘要
            self.assertGreaterEqual(meta["matchedEarlySummaries"], 1)
            self.assertIn("初见青铜钥匙", sec_map["命中的相关早期摘要"])

            # 文本模式正常运行
            proc_txt = subprocess.run(
                [sys.executable, str(CTX_SCRIPT), str(book), "--recent-budget", "3200"],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(proc_txt.returncode, 0, proc_txt.stderr)
            self.assertIn("第 12 章写作上下文包", proc_txt.stdout)
            self.assertIn("打包统计：", proc_txt.stdout)


if __name__ == "__main__":
    unittest.main()
