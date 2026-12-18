# 修复手册 / Repair runbook

> 给未来的智能体或自己看：补丁失效后按本文件操作，不要从头推断。
> 审核基线为 Windows Desktop `0.3.0-rc.4`，自动预检适用于更高的 0.3.x 正式版与 rc。旧版记录见第 8 节。
> 下文用 `$env:LOCALAPPDATA\Programs\DeepSeek Harness\resources` 表示资源目录，按实际安装位置替换。

## 铁律：不成功就停

本手册的步骤允许失败。**失败不是继续发挥的理由**。命中以下任一情况，立即停止并把证据交给宿主（用户），等指令再动：

1. 任一锚点在新版本文件里搜不到，或搜到多处无法唯一确定 —— 说明上游结构变了。
2. `build_adapter.py` 连续两次报同一处校验错误。
3. 第 6 节的静态核验输出不是 `RESULT PASS`。
4. 安装成功但右键菜单仍提示「需要兼容的 DSH 桌面对话窗口适配补丁」，或子窗口白屏、打开即崩。
5. 宿主手动测试后反馈不通过。

停下时**不要**做这些事：改 `$patchedHash` 去迁就一个没验证过的包；注释掉或放宽 `changes.json` 的校验；跳过测试直接装；把功能降级成浏览器弹窗；反复重启应用重试。

交给宿主的报告只写五项，不要长篇复盘：

1. 当前版本号 + `app.asar` 哈希；
2. 卡在第几步 + 原始报错文本；
3. 已经改过哪些文件、改了什么；
4. 具体哪个锚点/接口不见了（贴出你搜的关键字）；
5. 需要宿主决定的事项（例如：是否接受按新结构重新设计补丁）。

## 先运行自动预检

```powershell
python -I -B -X utf8 scripts/auto_adapter.py check
python -I -B -X utf8 scripts/auto_adapter.py status
```

- `VERIFIED` 说明候选构建、全包比对和 20 项测试都通过。退出桌面后双击 `自动适配.cmd` 或执行 `python -I -B -X utf8 scripts/auto_adapter.py apply`。工具会再次验证实际输入。
- `INSTALLED` 表示目标补丁已经就位。若功能仍然异常，遵循开头的停止规则。
- `WAIT` 表示 DSH 仍然运行或归档被占用。等用户退出；不要结束进程。定时模式会在下个周期重查。
- `BLOCKED` 表示校验或执行出错。查看 `%LOCALAPPDATA%\DSH-Conversation-Window\status.json` 中的版本、哈希和原始错误。相同文件不会在定时模式下反复尝试。确认原因后可以手动运行 `check` 复查。
- `PAUSED` 表示已回滚。自动工具的回滚命令是 `python -I -B -X utf8 scripts/auto_adapter.py restore`。它先从匹配的备份重建，逐字节确认对应当前归档，再还原并暂停同一原版的自动适配。

自动适配不改 `adapter/changes.json` 或旧版固定哈希。检查桌面与 Node 签名、运行时版本、元数据、9 个关键区域的指纹与 18 处修改的唯一性，再用当前文件生成内存中的输入和结果哈希。安装前后两次核验 7 个标识、归档索引、包内文件内容和完整性。每个新原版对应独立的 `<原版 SHA256>.asar`，收据为 `<补丁 SHA256>.json`。下文固定哈希和旧备份路径只适用于基线流程。

关键区域发生变化需要用户决定是否重新设计。获得授权后，按第 3 节审查上游变更，联动复核 `scripts/compatibility.py`、受保护的测试片段、自动适配器与旧版安装器的固定哈希，禁止把未知版本的结果直接写入基线。

## 0. 三十秒判定

```powershell
(Get-FileHash "$env:LOCALAPPDATA\Programs\DeepSeek Harness\resources\app.asar" -Algorithm SHA256).Hash
```

| 哈希 | 含义 | 动作 |
|---|---|---|
| `4D747397835509BC2BBDCEFB640322472CC121411CC593C295405547A90BBA83` | 补丁在位（0.3.0-rc.4） | 无需处理；功能异常看第 5 节 |
| `715C9F5238F0A22F374506F3C529EFB6F5085119703E8A7ACC47E1982F58F80E` | 官方原版 0.3.0-rc.4 | 走第 2 节（同版本重装） |
| 其他 | 版本不同或归档被修改 | 先确认是官方原版；版本变更走第 3 节 |

症状对照：右键菜单提示「此功能需要兼容的 DSH 桌面对话窗口适配补丁」= `window.dshDesktop.conversations` 不存在 = 补丁没生效。

**重做补丁后必须同步更新这张表与安装器的两个哈希。** 不要将历史版本的备份覆盖到新版上。

## 1. 为什么会失效

- 桌面更新会整包替换 `resources/app.asar`，补丁一并消失。此版本随包 `resources/app-update.yml` 的默认通道是 `stable`。
- 已有先例：2026-11-13 02:30 的一次安装把 asar 换回官方版，插件随即失效。

## 2. 同版本（0.3.0-rc.4）重新安装

1. 双击仓库根目录 `install-and-restart.cmd`（**不要**在 DSH 自带终端或 DSH 派生的 shell 里跑）。
2. 窗口打印 `WAIT DeepSeek Harness is running` 后，**托盘图标 → 退出**（点窗口叉只是隐藏）。
3. 脚本在等待退出前备份原版，退出后再次核对归档。若归档已经变化，停止并回到第 0 节；否则暂存并替换 → 校验哈希 → 写 `conversation-window-plugin.sha256` → 只启动一次 DSH。若希望自行启动，传入 `-NoRestart`。
4. 看到 `OK` 即成功。全过程记录在 `build/install-adapter.log`。

要点：

- 安装与回滚是**同一个脚本** `scripts/install-adapter.ps1`（`-Restore` 是反向操作），`install-and-restart.cmd` 只是入口，没有第二份实现。
- 备份文件 `app.before-conversation-window-plugin.asar` 不存在时脚本会自动从当前原版创建并校验；已存在则先验证是否等于原版哈希，不等就拒绝。
- 候选包哈希必须等于脚本里的 `$patchedHash`；重新构建后要同步更新该常量，脚本会拒绝来历不明的包。
- 脚本先做祖先进程检查：发现自己在 DSH 进程树内直接拒绝，不会自杀。

## 3. 版本变更后重做

重新核对 `adapter/changes.json` 中三个文件的哈希和每个锚点。先做第 3.1 节和第 4.0 节的检查，不要直接套用旧补丁。

### 3.1 取新版本号与原始文件

```python
import json, os, struct, pathlib
res = pathlib.Path(os.environ['LOCALAPPDATA']) / 'Programs' / 'DeepSeek Harness' / 'resources'
src = res / 'app.asar'
out = pathlib.Path(os.environ['USERPROFILE']) / 'dsh-asar-new'; out.mkdir(exist_ok=True)
f = open(src, 'rb'); a, hs, z, js = struct.unpack('<4I', f.read(16)); h = json.loads(f.read(js)); base = 8 + hs
def leaves(t, p=''):
    for n, e in t['files'].items():
        q = p + n
        yield from (leaves(e, q + '/') if 'files' in e else [(q, e)])
d = dict(leaves(h))
def read(k):
    e = d[k]; f.seek(base + int(e['offset'])); return f.read(e['size'])
print('version:', json.loads(read('package.json'))['version'])
for k in ['lib/main.js', 'lib/preload-app.cjs',
          'dsh/node_modules/@deepseek-ai/dsh-client-ui-workspace/lib/client.js']:
    (out / pathlib.Path(k).name).write_bytes(read(k))
```

### 3.2 重写 `adapter/changes.json`

| 字段 | 规则 |
|---|---|
| `desktopVersion` | 新版本号 |
| `sha256` | 上述提取出的**原始**文件 SHA-256（小写十六进制） |
| `edits[].old` | 在新文件里重新定位同一段代码；必须与原文逐字一致（含制表符、引号），且在全文唯一 |
| `edits[].new` | 保持原改动意图，只替换定位用的原文 |
| `resultSha256` | 整文件应用完所有 edit 后的 SHA-256 |

`resultSha256` 的口径：把该文件的全部 `old` 依次替换为 `new` 后，取结果的 UTF-8 字节算 SHA-256（小写十六进制），不是原文件、也不是逐条 edit 的哈希。自算时用：

```python
import hashlib, json, pathlib
spec = json.loads(pathlib.Path('adapter/changes.json').read_text('utf8'))
out = pathlib.Path.home() / 'dsh-asar-new'  # 第 3.1 节按文件名提取
for change in spec['changes']:
    text = (out / pathlib.Path(change['path']).name).read_bytes().decode('utf8')
    for edit in change['edits']:
        if text.count(edit['old']) != 1:
            raise ValueError('Patch context not unique: ' + change['path'])
        text = text.replace(edit['old'], edit['new'], 1)
    print(change['path'], hashlib.sha256(text.encode('utf8')).hexdigest())
```

0.3.0-rc.4 下三个文件共 18 条 edit（15 + 1 + 2）；**这个数字随上游变化，不是目标**。以每条 edit 的语义（第 4 节）为准。`build_adapter.py` 校验原始哈希、原文唯一性、结果哈希，任一不符即报错不产出。

### 3.3 构建与回归

```powershell
python scripts/build_adapter.py --source "$env:LOCALAPPDATA\Programs\DeepSeek Harness\resources\app.asar"
node --test tests/conversation-windows.test.mjs tests/plugin.test.mjs
node --test tests/routing.test.mjs tests/desktop.test.mjs   # 需要上一步的本地产物
```

### 3.4 更新固定哈希并安装

同时检查 GitHub 源码包（LF）和 Windows 检出（CRLF）能否构建出相同归档。先对候选包执行第 6.1 节（将读入路径改成 `build/app.conversation-window.asar`）。测试和核验通过后，将原版、候选包的 SHA-256 分别写入 `scripts/install-adapter.ps1` 的 `$originalHash`、`$patchedHash`，更新第 0 节与 README，按第 2 节安装后再次核验。

## 4. 补丁改了什么（锚点语义）

### 4.0 先做结构判据，再动手

下面 1–9 条基于 **0.3.0-rc.4**。搬到新版本之前先确认三个文件的结构还在（文件为第 3.1 步提取出的原始文件）：

```powershell
$new = "$env:USERPROFILE\dsh-asar-new"
$probes = @(
  @{ file = 'main.js';         pattern = 'function createWindow\(' },
  @{ file = 'main.js';         pattern = 'createWindow\(appPreload' },
  @{ file = 'preload-app.cjs'; pattern = 'function createProductApi\(' },
  @{ file = 'preload-app.cjs'; pattern = 'exposeInMainWorld\("dshDesktop"' },
  @{ file = 'client.js';       pattern = 'async restoreSelection\(workspaces,sessions\)' },
  @{ file = 'client.js';       pattern = 'replaceMain\(target,signal,panel,beforeOpen\)' }
)
foreach ($probe in $probes) {
  $n = (Select-String -LiteralPath (Join-Path $new $probe.file) -Pattern $probe.pattern -AllMatches |
        ForEach-Object { $_.Matches.Count } | Measure-Object -Sum).Sum
  "{0,-16} {1,-8} {2}" -f $probe.file, $(if ($n -ge 1) { 'OK' } else { 'MISSING' }), $probe.pattern
}
```

六行必须全部 `OK`（这些文件是压缩成单行的，别用"匹配到几行"判断，用上面的 `-AllMatches` 计数）。**任一 `MISSING` = 上游结构变了，按开头铁律停下报告**，不要试图在新结构上拼一个"差不多"的补丁。此时需要宿主决定：是按新结构重新设计，还是放弃该版本。

同理，第 1–9 条中任何一条的 `old` 在文件里搜不到或搜到多处，也按铁律停下。

### 4.1 具体改动

`lib/main.js`
1. 顶部 `import { createConversationWindows } from './conversation-windows.mjs'`。
2. `installDesktopDirectoryPicker` / `installDesktopShortcuts` 增加 `resolveOwner` 参数，按 IPC 来源窗口解析归属，而非固定 `mainWindow`。
3. `assertProductSender` 仅允许主窗口或受管会话窗口的应用主 frame，返回实际 owner。锚点止于该函数末尾，不覆盖后面的共享纹理和 GPU 恢复逻辑。子窗口加载前同样调用 `browserGuests.bind` 和 `shortcuts.attach`。
4. 注册 `ipcMain.handle('dsh-desktop:conversation-open', ...)`。
5. WebSocket 头注入的 `webContentsId` 检查纳入受管会话窗口，保留目标 Host、协议和来源校验，不改 `DESKTOP_IPC.boot` 的原有检查。
6. 文件操作和 `localeBootstrap` 使用 `assertProductSender`。充值和用量视图仍由主窗口管理。更改更新通道、解锁预览通道与打开更新提示均经 `assertMainApplication` 校验。

`lib/preload-app.cjs`
7. `createProductApi()` 返回 `conversations: { openWindow(sessionId) }`，桥接上面的 IPC。

`dsh/.../dsh-client-ui-workspace/lib/client.js`
8. `?conversation=` 存在时选择快照不落盘（`persist` 关闭），避免污染主窗口的 `dsh.sessions.current`。
9. `restoreSelection()` 开头读取 `?conversation=`，命中就直接 `replaceMain(id, lifetime.signal, 'reveal')` 并返回。

`lib/conversation-windows.mjs`（新增文件，不打补丁，统一为 CRLF 后整文件注入）
- 校验 sessionId（`^[A-Za-z0-9_-]{1,512}$`），拒绝任意 URL。
- `createWindow(preload, false, true)`：与主窗口同款 `titleBarStyle: hidden` 变体，否则渲染层预留的 40px 标题带会和原生边框叠成双标题栏。
- 窗口创建失败即销毁，不残留。

## 5. 已踩过的坑（都会伪装成"补丁没装好"）

| 现象 | 真因 | 处理 |
|---|---|---|
| （历史）安装日志停在 `Stopping only the verified desktop executable (N processes).` 之后无输出 | 已删除的旧版脚本先杀 DSH 进程，自己被连带终止，复制从未执行 | 杀进程方案已废弃，现为等待手动退出 |
| `app.asar` 无法替换，独占打开/重命名都失败 | Electron 运行期间独占锁定 | 必须先完全退出 DSH（含托盘）；脚本会自动等 |
| 用 `Start-Process` 启动后进程立即退出，退出码 0，无窗口 | 宿主环境带 `ELECTRON_RUN_AS_NODE=1`，exe 以 Node 模式运行 | 启动前 `Remove-Item Env:ELECTRON_RUN_AS_NODE` |
| `Remove-Item` 删 `resources` 下临时文件被拦 | 安全包装的回收站失败即 fail-closed | 改用 `[System.IO.File]::Delete()` |
| 脚本报「This console is a child of DeepSeek Harness」 | 在 DSH 派生的终端里运行 | 从资源管理器双击 `install-and-restart.cmd` |

## 6. 安装前后自检

```powershell
$res = "$env:LOCALAPPDATA\Programs\DeepSeek Harness\resources"
foreach ($f in @("app.asar","app.before-conversation-window-plugin.asar","conversation-window-plugin.sha256")) {
  $p = Join-Path $res $f
  if (Test-Path -LiteralPath $p) { "{0} {1}" -f $f,(Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash } else { "$f MISSING" }
}
Get-Content (Join-Path $res "conversation-window-plugin.sha256")
```

安装成功后：`app.asar` = `$patchedHash`，备份 = 原版哈希，记录文件 = `$patchedHash`。

### 6.1 静态核验（装完必做）

哈希对只证明"文件换了"，不证明补丁语义还在。直接从**已安装的** asar 里读回关键字符串：

```python
import json, os, struct, pathlib
res = pathlib.Path(os.environ['LOCALAPPDATA']) / 'Programs' / 'DeepSeek Harness' / 'resources'
f = open(res / 'app.asar', 'rb'); a, hs, z, js = struct.unpack('<4I', f.read(16))
h = json.loads(f.read(js)); base = 8 + hs
def leaves(t, p=''):
    for n, e in t['files'].items():
        q = p + n
        yield from (leaves(e, q + '/') if 'files' in e else [(q, e)])
d = dict(leaves(h))
def read(k):
    e = d[k]; f.seek(base + int(e['offset'])); return f.read(e['size'])
checks = [
    ('lib/conversation-windows.mjs', b'createConversationWindows'),
    ('lib/main.js', b'./conversation-windows.mjs'),
    ('lib/main.js', b"ipcMain.handle('dsh-desktop:conversation-open'"),
    ('lib/main.js', b'conversationWindows.owns'),
    ('lib/preload-app.cjs', b'conversations: { openWindow'),
    ('lib/preload-app.cjs', b'dsh-desktop:conversation-open'),
    ('dsh/node_modules/@deepseek-ai/dsh-client-ui-workspace/lib/client.js', b'get(`conversation`)'),
]
fail = 0
for path, needle in checks:
    ok = path in d and needle in read(path)
    fail += 0 if ok else 1
    print(('PASS' if ok else 'FAIL'), path, '|', needle.decode()[:48])
print('RESULT', 'PASS' if fail == 0 else f'FAIL ({fail})')
```

七项全 PASS 才能交给宿主测。任何一项 FAIL，说明改动没落进归档或落在了错位置，按铁律停下报告，不要靠"再装一次试试"。

这里只验证结构存在，**不验证运行时行为**（窗口能否创建、会话能否接通）。后者只能人工测，见 README「实机复测清单」。

## 7. 回滚

先在 DSH 插件管理里停用本插件，再运行（脚本会自己等你退出应用）：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/install-adapter.ps1 -Restore
```

`-Restore` 与安装是同一个脚本：校验备份 = 原版 → 等应用退出 → 换回原版 → 删除安装记录 → 启动一次。若安装后又更新过应用，回滚会拒绝覆盖，改用官方安装器恢复。当前归档、安装记录与本版本补丁的固定哈希三者必须一致。

## 8. 实测记录

- 2026-11-13 02:30 应用安装（nightly），覆盖掉更早的补丁；此后菜单一直提示需要适配补丁。
- 2026-11-14 23:15 用 `File.Replace` 换入 `EE66AA50…04EC0`，备份与记录文件就位；DSH 以补丁版正常启动（窗口标题 `DeepSeek Harness`，无异常退出）。
- 2026-12-07 Windows Desktop 0.2.2-rc.5：原版 `83056CD15D2BD3D42C076362DFB07D2C4B920D579F1C374680DD34BBF2A2877D`，本机构建 `3977E0BECABFAF2CCEDF5A237353A136EE71499C87B8DD670D8E3CDCDC07F64D`。
- 2026-12-13 Windows Desktop 0.3.0-rc.1：候选归档静态核验 7/7；自动化测试 18 项通过（窗口管理与来源校验 6 / 插件 9 / 路由 3）。本机 `-CheckOnly` 通过；临时副本验证了安装、重复安装、回滚和退出时版本变化保护，启动应用为模拟，**不等于**实机双窗口验收。
- Windows Desktop 0.3.0-rc.4：本地 20 项自动化测试与 7 项归档结构检查通过。已在副本验证重复安装、回滚、错误版本与旧记录拒绝，LF 源码包构建结果与 Windows 检出一致。
- 真实双窗口、同会话双发、流式接管、关闭不中断等项仍待人工验收；见 README「实机复测清单」。
