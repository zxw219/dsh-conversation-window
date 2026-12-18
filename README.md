# DSH Conversation Window / 独立对话窗口

> **实验版 / Experimental · 非官方 · 尚未完成原生双窗口端到端验收**
>
> 由 **Cordis 插件和 Windows 桌面适配补丁** 共同提供原生窗口。
> 不提供应用安装包或预编译 ASAR。不要在未备份的生产环境中使用。

在左侧对话列表右键某条对话，选择「在新窗口中打开」。设计目标是创建可以独立移动、缩放、最小化和关闭的系统窗口，复用原有对话页面、会话 ID、历史和后台运行状态。主窗口保持当前页面。

## DSH 更新后怎么恢复窗口

**0.2.0 新增独立的本地适配工具。** 如果右键仍能打开新窗口，无需重装。已有 0.1.1 菜单插件的用户可以直接使用仓库根目录的工具。

1. 保存工作，从托盘完全退出 DSH。
2. 双击 [自动适配.cmd](自动适配.cmd)。它在本机读取版本、构建补丁、运行测试，并在通过校验后安装。
3. 出现 `INSTALLED` 后，自行打开 DSH。出现 `WAIT` 表示仍在运行或文件被占用。出现 `BLOCKED` 请保留报错，按 [修复手册](docs/REPAIR.md) 排查。

工具不会强退或启动 DSH。首次使用需有 Python 3.10+。自动适配使用 DSH 随附的 Node.js。默认安装位置为 `%LOCALAPPDATA%\Programs\DeepSeek Harness`。

### 只检查、查看结果及回滚

在仓库根目录运行。检查时可以照常使用 DSH。回滚前请先退出 DSH。

```powershell
python -I -B -X utf8 scripts/auto_adapter.py check
python -I -B -X utf8 scripts/auto_adapter.py status
python -I -B -X utf8 scripts/auto_adapter.py restore
```

`check` 在临时目录完成构建和测试，不改安装目录。`status` 显示上次检查记录。`restore` 只恢复与当前补丁逐字节对应的原版，并暂停这个版本的自动修复。双击入口可以主动重新安装。自定义位置可在命令末尾加 `--resources "D:\路径\DeepSeek Harness\resources"`。

### 可选的定时检查，默认关闭

仅使用双击入口不会创建计划任务。主动启用后，Windows 在当前用户登录期间每 5 分钟运行一次检查。程序文件无变化时只检查文件信息。若更新后你仍在使用 DSH，会等到完全退出后的下一次检查才安装。需要立即使用时，退出后直接双击入口即可。

```powershell
# 查询开关，不做修改
powershell -NoProfile -File scripts/schedule.ps1
# 仅在确定要定时检查时启用
powershell -NoProfile -File scripts/schedule.ps1 -Action Enable
# 移除本工具创建的计划任务
powershell -NoProfile -File scripts/schedule.ps1 -Action Disable
```

定时检查面向默认 Windows 安装和 desktop 配置，需要保留此仓库与 Python。移动仓库前先关闭计划任务。任务不会重新启用已从配置移除的插件。检查结果、按原版哈希分开的备份与安装记录保存在 `%LOCALAPPDATA%\DSH-Conversation-Window`。每个新版本的备份约占一份原始归档的空间。不要上传这些文件。

## 兼容性与边界

- 审核基线为 Windows Desktop **0.3.0-rc.4**，原版归档的 SHA-256 为 `715C9F5238F0A22F374506F3C529EFB6F5085119703E8A7ACC47E1982F58F80E`。
- 更高的 0.3.x 正式版或 rc 版仅在稳定通道、发行方签名与程序版本符合要求、关键代码保持一致且全部测试通过时自动适配。跨系列更新、未知同版文件、锚点缺失或重复均需人工复核。无法保证未来版本均能适配。
- 签名检查针对桌面和 Node 可执行文件。ASAR 的内部完整性校验不能独立证明官方来源，请仅使用可信渠道安装的 DSH。修改安装资源可能影响自动更新及官方支持。
- 原生双窗口、快捷键与真实会话仍需实机验收。未适配 macOS 和 Linux。

## 首次安装与固定版本备用流程

首次安装需要同时安装第 3 步的 Cordis 插件。桌面补丁可用上面的双击入口安装。以下第 1、2 步只供需要手动构建审核基线 rc.4 的用户使用，需要 Python 3.10+ 和 Node.js 22+。

### 1. 本机构建桌面适配

从**未修改的原始**应用归档构建，不会覆盖源文件或启动应用：

```powershell
python scripts/build_adapter.py --source "C:\path\to\DeepSeek Harness\resources\app.asar"
```

输出到被 Git 忽略的 `build/`，含完整本地应用归档和路由测试用的本地文件，**不得上传**。

固定版本安装器只接受两种输入：官方原版归档，或它自己装出来的补丁归档。哈希对不上的（被别的工具改过、或版本已更新）一律拒绝，先用官方安装器恢复。

### 2. 安装桌面适配

双击仓库根目录的 `install-and-restart.cmd`。执行步骤如下。

1. 校验候选包哈希与原版备份；
2. 打印 `WAIT`，等你从托盘退出 DSH（`app.asar` 在应用运行期间被独占锁定，脚本不杀进程）；
3. 退出后再次核对归档，若已自动更新则停止；否则替换归档 → 复核哈希 → 写安装记录 → 只启动一次应用。

全过程写入 `build/install-adapter.log`。命令行等价形式：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/install-adapter.ps1
# 只校验，不改安装目录：
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/install-adapter.ps1 -CheckOnly
```

如果希望安装完成后自行启动 DSH，请加 `-NoRestart`。非默认安装位置用 `-Resources "C:\path\to\DeepSeek Harness\resources"`。

**桌面端更新替换 `app.asar` 后，补丁会失效**。判定、重装与版本变更重做流程见 [`docs/REPAIR.md`](docs/REPAIR.md)。

### 3. 安装 Cordis 插件

在 DSH 中请智能体使用插件管理器安装**克隆后的仓库绝对路径**：

> 请通过 plugin_manager 的 install_bundle 安装我本机的 dsh-conversation-window 仓库目录，并检查 application/warnings 和实际右键菜单。

这不是在 shell 中运行的命令。不要手动编辑个人 profile 配置。不需要 npm 安装脚本或第三方依赖。仓库发布本身不会自动安装插件。

## 固定版本备用流程的回滚

使用双击工具安装的用户请执行前文的 `restore`。如果使用固定版本安装器，请加 `-Restore`（同样会等你从托盘退出 DSH，完成后启动一次）：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/install-adapter.ps1 -Restore
```

或在 `install-and-restart.cmd` 后追加 `-Restore`。回滚要求当前归档、安装记录与本版补丁哈希一致；若应用之后又更新过，脚本拒绝覆盖并提示改用官方安装器。备份文件不会自动删除。

## 原理与安全边界

1. 插件的菜单回调捕获**右键目标 ID**，不会读取主窗口当前选中 ID。
2. 预加载桥只发送 `sessionId`；主进程检查调用窗口归属和主 frame，校验 ID 格式后自行构造内部地址，不接受任意 URL。
3. 窗口管理器沿用现有窗口工厂；将受控子窗口加入现有 Host 认证路径，使用同一个后台。
4. 内部 `?conversation=` 启动参数优先于持久化的主窗口选择，调用现有会话导航/数据层。不存在的会话走原有错误提示，不创建空白替代会话。
5. 插件不调用 prompt、cancel 或 resume；打开和加载不发起生成。关闭只释放该窗口的资源，不关闭 Host。

**多窗口使用提示**

- 子窗口不会改写主窗口选中的对话。同一会话的草稿由宿主共享，请避免在两窗同时编辑同一条草稿，关窗前请先确认未发送的附件。
- 充值和用量页面、更新通道设置及 Windows 标题栏菜单请在主窗口操作。
- 与 [Chat Shell 0.5.3](https://github.com/zxw219/dsh-chat-shell) 一起使用时，独立窗口默认显示指定对话，即使主窗口停留在 Chat 模式。

**注意：**主进程做的是 ID 格式和窗口来源校验，访问权限仍由原有会话数据层负责；真实权限错误路径尚未做端到端测试。

## 实际验证与待验收

Windows Desktop 0.3.0-rc.4：本机已用原版归档构建候选补丁，**20/20 自动化测试通过**（窗口管理与来源校验 6、插件 9、路由 3、桌面权限 2），候选归档静态核验 7/7 通过。GitHub CI 只运行其中不依赖本地归档的 15 项 Node 测试。另有 13 项本地 Python 测试覆盖兼容性、替换与回滚，包括模拟升级。已在临时副本验证安装和回滚。原生双窗口行为仍待实机验收。

2026-11-14 补记：适配补丁已在 Windows Desktop 0.2.2-rc.3 上实际写入（`app.asar` = `EE66AA50…04EC0`，原版备份与安装记录就位），应用以补丁版正常启动；**真实双窗口与模型生成验收仍未完成**。写入过程与排障细节见 [`docs/REPAIR.md`](docs/REPAIR.md)。

自动化测试：

```powershell
node --test tests/conversation-windows.test.mjs tests/plugin.test.mjs
# 先运行上面的 Python 构建，才会存在路由测试所需的本地输出：
node --test tests/routing.test.mjs tests/desktop.test.mjs
python -B -m unittest discover -s tests -p "test_*.py" -v
```

覆盖目标：右键 B 与当前 A 隔离、ID/来源拒绝、局部关闭清理、失败加载清理、深链接优先级、不创建替代对话、非持久化选择，以及插件缺桥/错误通知。它们使用 mock 或提取的实际路由代码，**不等于真实模型生成和原生窗口验收**。

实机复测清单（当前均未完成）：

- [ ] 主窗口显示 A，右键 B，新窗口显示 B，主窗口仍为 A。
- [ ] 两窗口显示 B，从任一窗口各发送一条消息，两边记录一致；后台每条输入只执行一次。
- [ ] B 正在回复时开新窗口，能够接上当前流式内容。
- [ ] 回复中关闭子窗口，主窗口继续收到生成，不触发中断。
- [ ] 重新连接/重复打开不重复运行任务，原有队列和中断规则不变。
- [ ] 无效或无权 ID 走原有错误提示；外部来源不能调用窗口 IPC。
- [ ] 系统窗口移动、缩放、最小化、关闭正常。

## 相关插件

[DSH 经典 Agent 模式按钮](https://github.com/zxw219/dsh-classic-agent-button)：在 Windows 版 DSH 桌面端顶部「编辑」右侧添加按钮，单击从 DS Bot 切换到经典 Agent 模式。需要启用 DS Bot，具体适配版本见该仓库说明。

两个插件可按需分别安装、独立更新，互不依赖。
## 仓库内容

- `AGENTS.md`：给智能体的入口，指向下面的修复手册与硬规则。
- `client.js`、`index.js`、`cordis.patch.yml`、`locale/`、`icon.svg`：原创插件。
- `adapter/conversation-windows.mjs`：窗口生命周期与 ID 校验。
- `adapter/changes.json`：最小版本固定差异，**不含完整上游编译产物**。
- `scripts/build_adapter.py`：从本机原始归档构建补丁包。
- `scripts/auto_adapter.py` 管理本地构建、校验、安装和回滚，`scripts/compatibility.py` 与 `scripts/verify_adapter.py` 检查兼容性和归档。
- `scripts/install-adapter.ps1` 是固定版本安装器（`-Restore` 反向操作）。
- `install-and-restart.cmd`：入口，等价于运行上面的脚本。
- `docs/REPAIR.md`：补丁失效后的判定、重装与版本升级重做流程，含已踩过的坑。
- `tests/`：自动化测试。

原创部分采用 MIT；上游差异的来源和许可声明见 THIRD_PARTY_NOTICES.md。本项目不隶属于 DeepSeek，也不代表官方支持。
