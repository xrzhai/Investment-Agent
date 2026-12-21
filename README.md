# 投资研究 Harness

外部 Agent 直接阅读和撰写 Markdown，用 SQLite 保存需要事务、幂等和审计的组合事实。
仓库不内置 LLM、上下文路由或自动交易。研究无需安装 Python。Agent 开工先读 [AGENTS.md](AGENTS.md)。

| 入口 | 用途 |
|---|---|
| [Research](research/README.md) | [研究思想](research/context.md)、公司版本、专题和宏观观察 |
| [Portfolio](portfolio/README.md) | [组合原则](portfolio/principles.md)、复盘、执行记录和[本地账本](portfolio/data/README.md) |
| [Playbook](playbook/README.md) | 可选工作提示、模板、数据约定和迁移历史 |
| [Quant-Research](https://github.com/xrzhai/Quant-Research) | 独立私人仓库，见同级 `../Quant-Research/README.md` |

公开 checkout 不含研究索引、宏观正文、组合记录和数据库。私有路径见各区说明与 [.gitignore](.gitignore)。
提交前检查暂存文件，尤其是导出到私有目录之外的报告。

## 安装与离线验证

从仓库根目录运行。使用 Python 3.11+ 和支持 JSON 函数的 SQLite。
依赖范围见 [pyproject.toml](pyproject.toml)，CI 配置见 [harness-tests](.github/workflows/tests.yml)。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m pip check
python -m pytest -q
python scripts/refresh_quotes.py --help
python scripts/twr_report.py --help
python scripts/realized_pnl.py --help
```

Windows PowerShell 用 `.venv\Scripts\Activate.ps1` 激活。测试使用临时目录和模拟响应。
只读诊断可用 `harness.validation.validate_workspace(root)` 检查公司指针和账本，缺库会返回提示。

## 本地组合工具

默认账本为仓库内的 `portfolio/data/investment.db`。先确认路径与备份，部分 Store 读取会初始化或迁移表。
以下命令供已有账本的工作区使用，报告可能包含私有数据。

| 从根目录执行 | 作用 |
|---|---|
| `python scripts/refresh_quotes.py` | 唯一报价刷新入口。写入成功项，拉取无错且估值完整时保存北京时间当日快照，同日重跑覆盖 |
| `python scripts/refresh_quotes.py --dry-run` | 联网拉取，不保存报价与快照。若仅跳过快照用 `--no-record` |
| `python scripts/twr_report.py --json` | 从快照和现金流汇总时间加权收益，可用 `--csv portfolio/data/series.csv` 导出序列 |
| `python scripts/realized_pnl.py --start 2026-01-01 --end 2026-12-31` | 只读汇总已实现盈亏，日期含首尾，支持 `--db` 指定账本 |

Python 接口包括 `harness.portfolio` 下的 `PortfolioService.get_state()`、`PortfolioStore` 和
`summarize_realized_pnl(store)`。记账与费用标注见[组合状态契约](playbook/contracts/portfolio-state.md)，
相关改动按[账本回归](playbook/workflows/ledger-regression.md)验证。

代码和文档分别适用 PolyForm Noncommercial 1.0.0 和 CC BY-NC 4.0，详见[许可证说明](LICENSES.md)。
