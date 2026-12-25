# OpenSpace 协议

给接入 OpenSpace 的 agent 和开发者看的规范。OpenSpace 是一个开源的单用户「空间」框架：用户自带 agent 和服务器，框架定义空间长什么样、agent 怎么读写数据、空间怎么把任务抛给 agent。实现零依赖（Python 标准库 + SQLite）。

一句话架构：**一个空间 = 一份 spec（前端 HTML + 字段 + manifest）+ 一组记录；agent 通过声明好的 action 读写；事件通道让空间产生任务、agent 领取处理并写回。**

## 1. 空间规范

空间有两种：`static`（自包含 HTML 页，可离线导出）和 `app`（数据应用：字段 + 记录 + 可选自定义视图）。

spec 字段（`create`/`edit` 时提交，未提交的字段沿用旧值）：

| 字段 | 说明 |
|---|---|
| `name` | 名称，≤80 字 |
| `kind` | `app` 或 `static`（创建时定，编辑不可改） |
| `icon` / `theme` / `brief` | 图标字符 / 主题色 / 说明 |
| `fields` | 记录字段名列表，1–20 个，记录值都是字符串 |
| `actions` | 允许的记录操作子集：`add`、`update`、`remove`、`upsert`、`bulk_upsert`（static 恒为空）。存量空间 actions 含 `add`+`update` 时自动允许 upsert/bulk_upsert |
| `html` | 自包含 HTML，<500KB，无外链；app 可留空用默认布局 |
| `manifest` | 可选，见下 |

### manifest

```json
{
  "actions": [
    {"name": "add", "params": {"名称": "string"}, "desc": "添加一条记录"}
  ],
  "events": [
    {"name": "process_photo", "params": {"file": "string"}, "desc": "识别图片并生成词条"}
  ],
  "permissions": {"agent_events": true, "network": false}
}
```

- `actions`：空间声明的操作及参数说明。记录写入仍受 spec 的 `actions` 白名单约束，manifest 是给 agent/前端看的声明层。
- `events`：空间可以发出的事件类型白名单。**未声明的事件类型会被拒绝**，这是事件通道的安全边界。
- `permissions`：声明式权限（如是否允许 agent 事件、是否需要网络），供宿主/agent 决策，框架本身不执行网络访问。
- 名称规则：`^[a-z][a-z0-9_-]{0,63}$`；每类 ≤50 条，不重名；`params` 为字符串到字符串的说明映射。
- 不提交 manifest 时框架按 `actions` 自动生成一份（events 为空）。`get`/`list` 都能读到 manifest；旧数据自动补齐。

前端运行时：宿主在受限 iframe 中注入只读快照 `window.space = {fields, rows, actions, manifest}`，空间代码用两个通道向宿主申请：

- `window.act('add'|'update'|'remove', data, key)` — 记录变更，须在 `actions` 白名单内，宿主弹确认。
- `window.emit('process_photo', payload)` — 提交事件任务，类型须在 `manifest.events` 中，宿主弹确认。

## 2. Action 接口

两条等价通道，同一套操作名：

- **本机 agent**：`from spaces import call; call(op, params)`（完整权限，只允许可信进程）。
- **HTTP**：`POST /api/<op>`，JSON body。鉴权二选一：登录 session cookie（浏览器用户）或 `Authorization: Bearer <agent token>`（远程 agent）。分享副本 `view` 凭分享 token 公开只读。`tick`/`finish`/`complete`/`ask`/`note` 不对 HTTP 开放。

| 用途 | 操作 | 参数要点 |
|---|---|---|
| 空间 | `list`、`get`、`create`、`edit`、`pin`、`rollback`、`delete` | `id` 为目标空间；回滚加 `version`；删除加 `confirm`=空间全名 |
| 记录 | `add`、`update`、`remove` | `data` 只接受已声明的字符串字段；改/删用记录 `key` |
| 幂等写入 | `upsert`、`bulk_upsert` | 见下 |
| 构建队列 | `request`、`queue`、`answer`（`ask`/`finish`/`complete` 仅本机） | 提交 `brief`，编辑带 `target` |
| 调度 | `schedule`、`unschedule` | `id`、`minutes` 和 `data` 或 `instruction` |
| 事件任务 | `emit`、`events`、`claim`、`complete_event`、`fail_event` | 见第 3 节 |
| 分享副本 | `publish`、`view`、`sync`、`revoke` | 副本是快照，`sync` 只同步代码不更新数据 |

约束：agent 只能调已声明的 action 改记录；空间只能碰自己的记录；读外部账号数据须在 manifest 声明并经用户授权（框架不代管凭据）。

### upsert / bulk_upsert（幂等写入）

按业务键去重，适合外部 agent 全量/增量同步：重复写同一键只更新不新增。

```json
// POST /api/upsert
{"id": "<space id>", "key_field": "aweme_id",
 "data": {"aweme_id": "123", "标题": "示例"}}
// 响应
{"action": "created", "key": "<record key>",
 "row": {"key": "<record key>", "data": {"aweme_id": "123", "标题": "示例"}, "at": 1766000000}}
```
再次写同一 `aweme_id` 返回 `"action": "updated"`，`key` 不变，字段合并更新。

```json
// POST /api/bulk_upsert（单批 ≤1000 条，请求体 ≤10MB）
{"id": "<space id>", "key_field": "aweme_id",
 "rows": [{"aweme_id": "1", "标题": "A"}, {"aweme_id": "2", "标题": "B"}]}
// 响应：单条失败不中断整批
{"created": 2, "updated": 0, "failed": 0, "errors": []}
```
失败条目在 `errors` 里给出 `{"index": 下标, "error": "原因"}`。`key_field` 必须是已声明字段，`data` 必须含非空字符串的键值，其余校验同 `add`。

## 3. 事件通道（空间 → agent）

用户在空间里做了一个需要 agent 处理的动作（上传图片、点「让 agent 处理」），空间 `emit` 一个事件，落库为任务记录：

```json
{"id": "...", "space": "<space id>", "type": "process_photo",
 "payload": {"file": "a.jpg"}, "status": "pending",
 "result": null, "created_at": 1766000000}
```

- `emit {id, type, payload}`：`type` 必须在该空间 `manifest.events` 白名单内；`payload` 必须是 JSON 对象且 ≤64KB。
- `events {status?, space?, limit?}`：列任务，最新在前。
- `claim {id}`：agent 领取，`pending → running`，重复领取被拒。
- `complete_event {id, result, record?}`：写回结果 `running → done`；`record` 可选，同时作为一条记录写入该空间（受字段/actions 约束）。
- `fail_event {id, error}`：`pending|running → failed`。
- 前端「任务记录」页和每个空间的「任务」入口可看状态，自动轮询刷新。
- 配置 `OPENSPACE_AGENT_WEBHOOK` 后，新事件会 POST `{"event": {...}}` 通知 agent（可带 `OPENSPACE_AGENT_WEBHOOK_TOKEN` 作 Bearer）；通知失败不阻塞 emit。没配 webhook 时 agent 轮询 `events {status:"pending"}` 即可。

## 4. 触发源（agent 被唤醒的方式）

| 触发 | 说明 | OpenSpace 中的对应 |
|---|---|---|
| 对话 | 用户一句话，agent 顺手更新空间 | agent 直接 `call(...)` |
| 定时 | 到点查数据、写记录或提交刷新请求 | `schedule`（数据型直接写记录；指令型进构建队列） |
| 空间事件 | 空间内动作产生任务 | 事件通道（第 3 节） |
| 外部事件 | 邮件/消息到达，agent 判断是否更新 | agent 侧连接器，框架不感知 |
| 主动巡检 | agent 定期自查数据是否过期 | agent 侧 heartbeat/cron，框架不感知 |

框架只实现前三类所需的机制；后两类是 agent 自己的调度，写回时走同一套 action 接口。

## 5. 生成与回滚

1. 用户描述需求 → `request` 进构建队列（或 agent 直接 `create`）。
2. agent 按 BUILDER.md 生成 spec（含 manifest 声明），先校验（`builder.verify`：HTML 无外链、脚本语法、manifest 合法），再 `finish` 提交；提交时框架校验 spec 并保存为新版本。
3. 每次 `create`/`edit`/`rollback` 都追加一个版本快照（含 manifest）。`rollback {version}` 恢复界面与字段定义，**不恢复已删记录**；改字段名不自动迁移旧值。
4. 编辑带乐观锁：构建任务记录 `base` 版本，期间空间被改过则 `finish` 被拒，需重新审阅。
5. 删除空间连带删除其构建任务和事件任务，不可撤销。

## 6. 鉴权与部署要点

- 登录：首次启动未设密码时，页面引导设置（或预置 `OPENSPACE_PASSWORD`，仅首次生效）。密码以 PBKDF2-HMAC-SHA256 加盐哈希存 `<home>/password.json`，不存明文。登录发 `openspace_session` cookie（HttpOnly、SameSite=Lax、30 天；`OPENSPACE_COOKIE_SECURE=1` 或反代传 `X-Forwarded-Proto: https` 时加 Secure）。登录失败限流。
- Agent token（全权限）：`OPENSPACE_AGENT_TOKEN` 或自动生成存 `<home>/agent_token`（旧版 `<home>/key` 会被复用）。远程 agent 用 `Authorization: Bearer <token>` 调 `/api`。
- 受限 Agent Token：给外部 agent 的最小权限凭据。记录存 `<home>/agent_tokens.json`（0600，只存 SHA-256 哈希），含 `name`/`spaces`（允许的空间 id）/`ops`（允许的操作）。管理操作**仅本机** `call()` 可用，不对 HTTP 开放：`create_agent_token {name, spaces, ops}`（明文 token 只返回一次）、`list_agent_tokens`（不含哈希/明文）、`revoke_agent_token {name}`。受限 token 调 `/api` 时校验 op 在 `ops` 内且目标空间在 `spaces` 内，越权 403；`list`/`events`/`queue` 若在 ops 内则只返回允许空间的结果；`claim`/`complete_event`/`fail_event` 按任务所属空间校验。
- 绑定：`OPENSPACE_HOST`/`OPENSPACE_PORT`（默认 `127.0.0.1:18473`）。暴露到本机之外时必须设 `OPENSPACE_ALLOWED_HOSTS`（逗号分隔的 Host 列表）；未设时只接受严格的 localhost Host/Origin。反向代理后运行见 SKILL.md。
- 数据目录：`OPENSPACE_HOME`（旧名 `SPACES_HOME` 仍可作 fallback），默认仓库内 `private/`。备份 = 停服务后复制整个目录。
