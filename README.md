# Codex Meter · 用量面板

在本机看 Codex 额度还剩多少、哪段会话用得最多，以及每次模型调用的 Token 明细。提供中文界面、按周期汇总和 CSV 导出。

**Windows · Python 3.12–3.14 · [MIT](LICENSE) · [完整使用说明](使用说明.md)**

![Codex Meter 实时概览，展示合成的额度、用量趋势和会话排行](docs/overview.png)

*上图使用虚构数据演示界面。*

## 快速开始

1. 安装 [Python for Windows](https://www.python.org/downloads/windows/)，建议选择 3.14 以直接读取压缩归档。已有 3.12 或 3.13 也可使用。
2. 从本页 **Code → Download ZIP** 下载并完整解压，或用 Git 克隆。
3. 双击 **`start.cmd`**。默认在浏览器打开 `http://127.0.0.1:17863/`。初次启动需要一点时间建立索引。

也可在解压后的目录中运行以下命令。

```powershell
python -I -B -X utf8 .\server.py --open
```

读取本机记录需要在这台设备上使用过 Codex。使用账户额度和账户历史需要已登录的 [Codex CLI](https://github.com/openai/codex)，且所用版本和账户支持相应接口。没有 CLI 时仍可查看已有日志及其中的额度快照。此项目由社区独立开发。

## 能看到什么

| 页面 | 适合回答的问题 |
| --- | --- |
| 实时概览 | 今天用了多少？缓存命中率是多少？什么时候重置？ |
| 额度周期 | 本期各会话分别消耗多少 Token？合并子代理后各占多少？ |
| 用量明细 | 哪一次调用消耗最高？其中有多少是推理输出？ |
| 账户历史 | 账户累计用量和按日峰值是多少？ |
| 全球榜单 | 多种 AI 工具、用户、模型和应用的公开用量如何？ |

**计量口径**　总量 = 未缓存输入 + 缓存输入 + 常规输出 + 推理输出。缓存和推理均只计算一次。面板约每 2 秒检查一次日志，按已写入的调用更新。

**额度估算**　账户接口给出周期、已用比例及重置时间。满额和剩余 Token 由本机记录按比例估计，模型、缓存、其他设备和任务结构会影响结果。账户历史和本机用量的统计范围不同，请分开查看。

**公开榜单**　个人和工具榜来自 [Tokscale](https://tokscale.ai/leaderboard)，只覆盖公开参与者。模型和应用榜根据 [OpenRouter 排名](https://openrouter.ai/rankings) 和 [应用统计](https://openrouter.ai/apps) 整理，按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 标注来源、排序并转换显示单位。上游页面或接口变化时榜单可能暂时不可用。本机参考位置只比较本机 Codex 记录，其他工具不会自动计入。

## 隐私和网络

- 默认读取 `~/.codex`，可用 `CODEX_HOME` 指定目录。索引存放在 `%LOCALAPPDATA%\CodexMeter`，保存时间、Token、模型和会话标识等计量信息。日志中的对话正文和会话名不会写入计量索引。
- 会话名默认可见。分享屏幕前可点「隐藏名称」。即便隐藏了名称，导出的明细仍可能包含完整会话 ID。请勿将原始日志、缓存或 CSV 附在公开 Issue 中。
- 服务仅监听 IPv4 回环地址，本机其他进程也可能访问。请在可信的个人电脑上使用，不要转发端口。可在右上角问号菜单里停止服务。
- 额度和历史通过本机 Codex CLI 的账户接口读取。打开全球榜单时会请求第三方公开数据，可能发送所选工具标识、日期和页码。关键字搜索和本机用量对比在设备上完成，不向榜单提交个人用量。

## 归档支持与开发

使用 Python 3.12 或 3.13 时，如有 `.jsonl.zst` 归档且缺少解码器，可在虚拟环境内安装可选依赖。普通 `.jsonl` 只需标准库。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install zstandard
.\.venv\Scripts\python.exe -I -B -X utf8 .\server.py --open
```

运行离线测试。测试数据均为构造样本，无需 Codex 账户。

```powershell
python -I -B -X utf8 -m unittest discover -s tests -v
```

可选图形启动器使用 Windows 自带的 .NET Framework C# 编译器。在允许执行本地脚本的 PowerShell 中运行 `.\launcher\build.ps1`，生成的程序要和 `server.py` 放在一起。它寻找已安装的 Python 3.12–3.14，使用虚拟环境时请运行上面的 Python 命令。

## English

Codex Meter is a local, Chinese-language dashboard for Codex token usage, quota cycles, per-session costs in tokens and public AI leaderboards. Run `python -I -B -X utf8 server.py --open` with Python 3.12–3.14 on Windows. Local logs work independently of the signed-in CLI. Remaining token counts are estimates. Personal usage stays out of leaderboard requests. The [MIT license](LICENSE) covers the project code. External data is subject to its respective providers’ terms.
