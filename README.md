# 方寸空间 · Fangcun Spaces

把经常用的小工具放进自己的应用库。静态页可以离线导出；需要保存数据的应用使用本机 SQLite。**不需要 API Key 就能使用基础功能。**

例如，把「服务名称、领取日期、到期日期、状态、备注」变成一张可搜索的表，或做一个有自己界面的专注计时器。两者都可固定到侧栏。

## 5 分钟启动

适用于单用户 Linux 桌面。已测试 Python 3.14、SQLite 和 Chromium。服务端只用 Python 标准库，不需要 pip 安装依赖。可选的 AI 构建器检查 JavaScript 时用到 `/usr/bin/node`。

```bash
git clone https://github.com/Charlie3xtra/fangcun-spaces.git
cd fangcun-spaces
mkdir -p -m 700 private
python3 seed.py      # 可选：只在空库中添加两个示例
python3 server.py    # 保持这个终端运行，Ctrl+C 停止
```

在**同一台机器的图形桌面**打开第二个终端，进入同一目录：

```bash
cd fangcun-spaces
python3 worker.py open
```

启动器用独立 Chromium 配置打开已授权的应用库。直接访问 `http://127.0.0.1:18473/` 可能显示未授权，这是正常的。端口冲突时，在两个终端中都设置 `export PORT=18474`。如需更换数据目录，两个终端都设置相同的 `SPACES_HOME` 绝对路径，建议放在仓库外。

## 日常使用

1. **数据应用**：点击「＋ 新建空间」，选择「数据应用」，填名称及逗号分隔的字段。保存后点击「＋ 记录」，添加一条记录，再用搜索框筛选。应用自带编辑、删除和搜索。
2. **静态页面**：选择「静态页」，在 HTML 栏粘贴可信的自包含网页。打开空间，在「版本与管理」中导出 HTML。示例「专注计时」可直接试用。
3. **改版**：点击「修改」并保存。旧版本可在「版本与管理」中回滚。回滚只恢复界面和字段定义，不恢复删掉的记录。改字段名不会自动迁移旧值。
4. **分享**：生成本机只读副本会复制当时的记录；此后「只同步代码」不会更新副本数据。可撤销链接。这不是公网托管，也不支持多人协作。发布前请检查历史字段中是否还有敏感内容。
5. **定时更新**：在数据应用中设置间隔和更新内容。服务运行时每 20 秒检查任务；指令型任务进入队列，未启用自动构建时需要人工处理。下文的 `schedule` 也可以不经模型直接定期添加指定记录。
6. **删除**：在「版本与管理」输入空间全名确认。空间、版本和分享副本会一起移除，无法在应用内撤销。

## 用 Python 或 Agent 操作

在项目目录执行以下示例。它会创建一个新的阅读空间并写入一条示例记录：

```python
from spaces import call

app = call('create', {'name': '阅读清单', 'kind': 'app', 'fields': ['书名', '状态']})
i = app['id']
call('add', {'id': i, 'data': {'书名': '西游记', '状态': '在读'}})
record = call('get', {'id': i})['rows'][0]
call('update', {'id': i, 'key': record['key'], 'data': {'状态': '已读'}})
print(call('get', {'id': i})['rows'][0]['data'])
```

也可以从标准输入传 JSON：`printf '{}\n' | python3 spaces.py list`。本机 Python 接口有完整权限，只允许可信进程调用。网页使用 `POST /api/<操作名>` 和本机 Bearer 授权；内部构建操作不对网页开放。

| 用途 | 操作 | 参数要点 |
| --- | --- | --- |
| 空间 | `list`、`get`、`create`、`edit`、`pin`、`rollback` | `id` 为目标空间；回滚加 `version` |
| 记录 | `add`、`update`、`remove` | `data` 只接受已声明的字符串字段；修改和删除使用记录 `key` |
| 构建 | `request`、`queue`、`ask`、`answer`、`finish` | 提交 `brief`，编辑时带 `target`；后续使用同一构建 ID |
| 调度 | `schedule`、`unschedule` | `id`、`minutes` 和 `data` 或 `instruction`；取消使用任务 `key` |
| 副本 | `publish`、`view`、`sync`、`revoke` | `view` 使用分享令牌；其他使用原空间 `id` |

自定义数据视图可读取 `window.space.rows`，用 `window.act('add', data)` 向宿主申请写入。宿主会检查动作白名单并要求用户确认。构建格式见 [BUILDER.md](BUILDER.md)。

## 可选：DeepSeek 分析与自动构建

「描述需求」会创建构建任务，并不会自动安装或连接 Hermes。未启用模型时，用 `python3 worker.py pending` 查看任务 ID，可让有本地权限的 Agent 按 [操作指南](AGENT.md) 处理。手动创建空间不需要队列。

在启动 `server.py` 的 Bash 终端设置环境变量，不要把密钥写进仓库：

```bash
read -rsp 'DeepSeek API Key: ' DEEPSEEK_API_KEY; echo
export DEEPSEEK_API_KEY
read -rp '可用的模型 ID: ' SPACES_MODEL
export SPACES_MODEL
# 可选：检查待处理任务并接受调用费用后再启用下一行
# export SPACES_AUTOBUILD=1
python3 server.py
```

分析按钮会发送提示词和最近最多 50 条记录（截断到 24000 字符）给 DeepSeek。后台构建会发送需求、追问和原应用定义。模型调用可能收费，依赖账号权限及模型的 JSON 输出能力；测试不覆盖真实付费调用。不支持自动访问私人连接器或任意网页。

## 测试、备份和安全

```bash
python3 -m unittest discover -v
python3 ui_test.py  # 需 chromium 命令；用临时数据库运行浏览器测试
```

- 默认数据位于 `private/library.db`，各空间逻辑隔离，共享一个 SQLite 数据库。备份时先停服务，再把数据库复制到仓库外的私有目录。恢复时同样先停服务。
- 不要提交 `private/`、密钥、授权页、浏览器配置或包含隐私的截图。不要把服务直接暴露到公网。可操作本机账号的人也能操作应用数据。
- 自定义 HTML 运行在受限 iframe 中，但不是恶意代码的完整隔离环境。只运行可信代码，导出后更应谨慎。
