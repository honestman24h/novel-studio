# novel-studio · 中文小说写作助手

面向**短篇 / 中篇 / 长篇中文小说**的通用 Agent Skill，不绑定特定目录或平台，适配任何支持 [Agent Skills 规范](https://agentskills.io/specification) 的助手。

## 目录结构

```
novel-studio/
├── SKILL.md                  技能入口：档位、目录约定、工作流与红线
├── references/
│   ├── craft.md              写作技法、去 AI 味、连贯性八项与审稿格式
│   ├── examples.md           语感改写对照样本
│   └── memory.md             档案裁剪、填写规则、两阶段更新、超长篇拆档与吃书联动
├── templates/                极简可复制档案骨架（无冗余注释）
│   ├── settings.md           立项卡 + 文风锚点 + 世界观与战力
│   ├── characters.md         人设卡 + 语言指纹 + 当前状态
│   ├── outline.md            全书主线 + 卷纲/章纲 + 词典
│   ├── glossary.md           独立设定与事实词典（50 章+推荐）
│   ├── ideas.md              灵感本（未采用点子）
│   └── tracking/
│       ├── foreshadowing.md  伏笔表
│       ├── timeline.md       时间线 + 知情人名单 + 世界状态
│       ├── progress.md       进度与草稿待落盘变更
│       └── summaries.md      章节摘要（进第 2 卷或 40 章+可拆为 summaries/vol-*.md）
├── scripts/
│   ├── novel_check.py        项目体检脚本（Python ≥3.8，零依赖，支持 uv run）
│   └── novel_context.py      长篇上下文按需打包脚本（50 章+可选，Python ≥3.8）
└── tests/
    └── test_novel_check.py   单元测试（标准库 unittest）
```

## 安装与使用

将本仓库放到技能目录（如 `~/.agents/skills/novel-studio`、`<项目>/.agents/skills/novel-studio` 或 `~/.pi/agent/skills/novel-studio`），直接对助手说「开新书」「写第 N 章」「续写」「润色」「改设定」「审稿 / 查伏笔」即可。详细工作流与规则见 [SKILL.md](SKILL.md)。

支持**一项目一书**（当前目录即书目录，直接放 `settings.md`、`chapters/` 等）与**一项目多书**（按 `<书名>/` 分目录各管一部），任意新会话均可自动发现书目录并从 `tracking/progress.md` 无缝恢复断点。

## Python 辅助脚本（只读，零依赖）

兼容英文默认命名、中文旧名（`设定.md`、`追踪/`、`正文/`）、单书根目录、多书子目录、短篇单正文文件、按卷章节子目录（`chapters/vol-01/*.md` 及混合布局）、独立 `glossary.md` 与分卷 `tracking/summaries/*.md`。可用 `python3` / `python` / `uv run --no-project` 运行：

```sh
# 发现工作区内的单书 / 多书目录与断点进度（默认检查当前目录 .）
python3 scripts/novel_check.py [项目目录] --list [--json]

# 项目体检（退出码：0 无错误 / 1 有错误 / 2 参数或目录问题）
python3 scripts/novel_check.py [书目录] [--tier short|medium|long] [--json]

# 长篇上下文按需打包（50 章+档案偏胖时使用）
python3 scripts/novel_context.py [书目录] [--chapter N] [--chars 人物1,人物2] [--keywords 词1,词2] [--budget 15000]
```

`novel_check.py` 检查项：
- 纯正文汉字数、分卷汇总、异常短章与明显超长章（自动跳过楔子/序章，独立统计 `chapters/extras/` 或 `chapters/番外/` 番外篇数与字数且不干扰正文章号）
- 按档位核对必备档案、跨卷章节重号与断号
- 伏笔字段完整性与逾期（支持范围/卷号，**主线逾期报错**）及词典「计划揭示」逾期
- 长篇摘要覆盖率（兼容分卷，宽容当前草稿章）与进度同步
- 活跃档案与分卷温和提醒（进入第 2 卷未分卷、平铺超 40 章或活跃档案超 ~1.2 万字时提示拆分）
- 正文与番外格式/文风漂移体检（装饰符/注释泄漏、标点约定混用、感叹号/咆哮标点过密、破第四壁元词、`settings.md` 禁词/对话禁词/控频词超频）

### 运行测试

```sh
python3 -m unittest discover -s tests -v
```

## 许可

采用 [MIT License](LICENSE)。
