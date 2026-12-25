# OpenSpace

开源的单用户「空间」框架：把经常用的小工具做成带界面的小应用，钉在侧边栏，数据存在自己的 SQLite 里，agent 能读写、能被空间里的动作唤醒处理任务。

**自带 agent、自带服务器**：框架只定义规范和运行时（见 [PROTOCOL.md](PROTOCOL.md)），你用什么 agent（Hermes、自己写的脚本、任何能调 Python/HTTP 的东西）、部署在哪台机器上，都由你决定。零依赖，服务端只用 Python 标准库，不需要 API Key 就能用基础功能。

例如，把「服务名称、领取日期、到期日期、状态」变成一张可搜索的表；或做一个拍照学单词的空间——上传图片触发事件任务，agent 识别后把词条写回空间。

## 快速启动

需要 Python 3（已测试 3.12+、SQLite）。可选的 AI 构建器检查 JavaScript 时用到 `/usr/bin/node`。

```bash
git clone https://github.com/Charlie3xtra/openspace.git
cd openspace
mkdir -p -m 700 private
python3 seed.py      # 可选：只在空库中添加两个示例
python3 server.py    # 保持这个终端运行，Ctrl+C 停止
```

打开 `http://127.0.0.1:18473/`，**首次访问会引导设置登录密码**（至少 8 位），之后每次用密码登录。也可以预置密码，仅首次启动生效：

```bash
OPENSPACE_PASSWORD='换成强密码' python3 server.py
```

密码以 PBKDF2 加盐哈希存 `private/password.json`，不存明文。忘记密码：停服务，删掉该文件，重启后重新设置。

## 部署到任意服务器

本机、VPS、家里小主机都行。环境变量：

| 变量 | 说明 | 默认 |
|---|---|---|
| `OPENSPACE_HOST` | 绑定地址 | `127.0.0.1` |
| `OPENSPACE_PORT`（或 `PORT`） | 绑定端口 | `18473` |
| `OPENSPACE_ALLOWED_HOSTS` | 允许的 Host 列表，逗号分隔。**暴露到本机之外必须设**（填对外域名） | 未设=只接受 localhost |
| `OPENSPACE_HOME` | 数据目录（旧名 `SPACES_HOME` 兼容） | 仓库内 `private/` |
| `OPENSPACE_PASSWORD` | 初始密码，仅首次启动生效 | — |
| `OPENSPACE_AGENT_TOKEN` | 远程 agent 调 `/api` 的 Bearer token | 自动生成存 `private/agent_token` |
| `OPENSPACE_COOKIE_SECURE` | `1` 时 session cookie 强制 Secure | 反代传 `X-Forwarded-Proto: https` 时自动 |
| `OPENSPACE_AGENT_WEBHOOK` | 新事件任务时 POST 通知 agent 的地址 | — |

公网访问请走 HTTPS 反向代理（Caddy/Nginx 示例、systemd unit、Docker 说明见 [SKILL.md](SKILL.md)），不要裸 HTTP 暴露登录页。

## 移动端（主打）

OpenSpace 是移动优先的 PWA，不需要应用商店：

1. 手机浏览器打开你的 OpenSpace 地址（需 HTTPS，或本机 localhost），登录。
2. 浏览器菜单 →「添加到主屏幕 / 安装应用」。之后桌面上就有 OpenSpace 图标，全屏打开，和原生 App 一样。
3. 手机上是底部导航（空间 / 任务 / 构建 / 我的），卡片列表、44px 以上触摸目标、安全区适配；桌面浏览器则自动切换为侧边栏布局。
4. Service worker 只缓存应用外壳（页面、图标、manifest），API 数据不缓存，离线能打开界面但看不到最新数据。

后续可选（现在不引入构建链）：用 Capacitor 或 TWA 把同一套前端打成原生壳上架，代码不用重写。

改密码：登录后「我的 → 修改密码」（桌面在侧边栏），改完其他设备会被登出。忘了密码：在服务器上删掉数据目录里的 `password.json` 后重启，重新设置。

## 日常使用

1. **数据应用**：点击「＋ 新建空间」，选择「数据应用」，填名称及逗号分隔的字段。保存后点击「＋ 记录」添加记录，用搜索框筛选；自带编辑、删除、搜索。
2. **静态页面**：选择「静态页」，粘贴可信的自包含网页，可在「版本与管理」中导出 HTML 离线使用。
3. **改版**：点击「修改」保存；旧版本可在「版本与管理」回滚（只恢复界面和字段定义，不恢复删掉的记录；改字段名不自动迁移旧值）。
4. **任务**：空间内触发的事件任务在侧边栏「任务记录」和每个空间的「任务」里看状态，自动刷新。
5. **分享**：生成只读副本会复制当时的记录；「只同步代码」不更新副本数据；链接可撤销。持链接者可读，发布前检查敏感内容。
6. **定时更新**：数据应用可设置间隔与更新内容；指令型任务进入构建队列，数据型直接定期添加记录。
7. **删除**：在「版本与管理」输入空间全名确认，连同版本、副本、任务一起移除，不可撤销。

## Agent 接入

同机 agent 直接用 Python 接口：

```python
from spaces import call

app = call('create', {'name': '阅读清单', 'kind': 'app', 'fields': ['书名', '状态']})
i = app['id']
call('add', {'id': i, 'data': {'书名': '西游记', '状态': '在读'}})
print(call('get', {'id': i})['rows'][0]['data'])
```

远程 agent 用 HTTP + agent token：`POST /api/<操作名>`，`Authorization: Bearer <token>`。也可以从标准输入传 JSON：`printf '{}\n' | python3 spaces.py list`。本机 Python 接口有完整权限，只允许可信进程调用；`tick`/`finish`/`complete`/`ask`/`note` 不对 HTTP 开放。

| 用途 | 操作 | 参数要点 |
|---|---|---|
| 空间 | `list`、`get`、`create`、`edit`、`pin`、`rollback`、`delete` | `id` 为目标空间；回滚加 `version` |
| 记录 | `add`、`update`、`remove`、`upsert`、`bulk_upsert` | `data` 只接受已声明的字符串字段；改/删用记录 `key`；upsert 按 `key_field` 幂等去重，bulk 单批 ≤1000 条，返回 created/updated/failed 计数 |
| 构建 | `request`、`queue`、`ask`、`answer`、`finish` | 提交 `brief`，编辑带 `target` |
| 调度 | `schedule`、`unschedule` | `id`、`minutes` 和 `data` 或 `instruction` |
| 事件任务 | `emit`、`events`、`claim`、`complete_event`、`fail_event` | 见下 |
| 副本 | `publish`、`view`、`sync`、`revoke` | `view` 使用分享令牌 |

给 agent 的完整接入说明在 [SKILL.md](SKILL.md)，协议规范在 [PROTOCOL.md](PROTOCOL.md)，生成空间的格式约束在 [BUILDER.md](BUILDER.md)，本机 agent 操作指南在 [AGENT.md](AGENT.md)。

## 事件通道（空间 → agent）

空间在 manifest 里声明它能发出的事件类型，页面里用 `window.emit` 提交任务，agent 领取处理后写回：

```python
# 建空间时声明
call('create', {'name': '照片学英语', 'kind': 'app', 'fields': ['单词', '释义'],
                'manifest': {'events': [{'name': 'process_photo', 'desc': '识别图片生成词条'}],
                             'permissions': {'agent_events': True}}})
# 空间 HTML 里：window.emit('process_photo', {file: 'a.jpg'})
# agent 侧处理：
for t in call('events', {'status': 'pending'}):
    call('claim', {'id': t['id']})
    call('complete_event', {'id': t['id'], 'result': {'words': ['cat']},
                            'record': {'单词': 'cat', '释义': '猫'}})
```

未在 manifest 声明的事件类型会被拒绝；payload 须为 JSON 对象且 ≤64KB。设 `OPENSPACE_AGENT_WEBHOOK` 后新任务会 POST 通知 agent，失败不阻塞；不设则 agent 轮询 `events`。

自定义数据视图可读 `window.space.rows`/`window.space.manifest`，用 `window.act('add', data)` 申请写入，用 `window.emit(type, payload)` 提交任务；宿主都会检查白名单并要求用户确认。

## 可选：模型分析与自动构建

「描述需求」会创建构建任务，不会自动连接任何 agent。未启用模型时，用 `python3 worker.py pending` 查看任务 ID，让有本地权限的 agent 按 [AGENT.md](AGENT.md) 处理；`python3 worker.py events` 列待处理事件任务；`python3 worker.py open` 在本机打开登录页。

启用 DeepSeek 分析/自动构建（在启动 `server.py` 的终端设置，不要把密钥写进仓库）：

```bash
read -rsp 'DeepSeek API Key: ' DEEPSEEK_API_KEY; echo
export DEEPSEEK_API_KEY
read -rp '可用的模型 ID: ' OPENSPACE_MODEL
export OPENSPACE_MODEL
# 可选：检查待处理任务并接受调用费用后再启用下一行
# export OPENSPACE_AUTOBUILD=1
python3 server.py
```

（旧变量名 `SPACES_MODEL`/`SPACES_AUTOBUILD`/`SPACES_HOME` 仍作 fallback。）分析按钮会发送提示词和最近最多 50 条记录（截断到 24000 字符）；模型调用可能收费。测试不覆盖真实付费调用。

## 测试、备份和安全

```bash
python3 -m unittest discover -v
python3 ui_test.py  # 需 chromium 命令；用临时数据库运行浏览器测试
```

- 数据在 `private/`（`library.db`、密码哈希、session、agent token）。备份时先停服务，再复制整个目录到私有位置；恢复同样先停服务。
- 不要提交 `private/`、密钥或包含隐私的截图。单用户设计：能登录或持有全权限 agent token 的人能操作全部数据；给外部 agent 请用受限 token（本机 `create_agent_token` 签发，限定空间与操作，见 PROTOCOL.md）。
- 自定义 HTML 运行在受限 iframe 中，但不是恶意代码的完整隔离环境。只运行可信代码，导出后更应谨慎。
