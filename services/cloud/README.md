# PowerBox / Powerful6700 Cloud 0.3.0

网页事件、反馈与管理汇总见 `src/telemetry/web.ts` 和 `src/admin/web-dashboard.ts`。迁移脚本从 `0001` 按顺序运行至 `0007`。随附配置仅供本地使用。

- [客户端接入文档](docs/客户端接入.md)
- [OpenAPI 3.1](docs/openapi.json)，请求结构来自唯一[JSON Schema](src/contracts/api.schema.json)
- [部署与运维](docs/部署与运维.md)
- [服务端设计](../../legacy/powerful6700/docs/轻量服务端设计.md)／[应用结构基线](../../legacy/powerful6700/docs/跨平台与插件化方案.md)

## 本地运行

Node 22.15+（本次使用22.22.1）、npm。运行前不用登录Cloudflare，以下命令不会创建远程资源（开发入口只监听127.0.0.1:8794）：

```sh
npm ci --ignore-scripts
npm run check
npm test
npm run build
npm run migration:local
npm run dev
```

本地开发使用固定版本Miniflare，数据按工作区隔离，保存在操作系统缓存目录；`POWERFUL6700_LOCAL_STATE`可指定其他本地目录。不要同时启动多个使用同一数据目录的进程。首次启动会应用迁移，后续校验已应用文件的摘要，远程迁移仍由Wrangler管理。

配置在`wrangler.jsonc`，生产／预览公网地址默认关闭，统计与反馈接收也默认关闭；`npm run build`仅dry-run。首次开发要在被忽略的`.dev.vars`配置随机密钥、再显式启用本地接收，见部署文档。模拟测试自行使用虚构密钥和合成数据，不读取维护者凭据。Wrangler匿名工具遥测已在配置中关闭。

## 代码职责

| 位置 | 职责 |
|---|---|
| `src/index.ts` | 固定路由、Origin检查、受控错误，无正文日志 |
| `src/contracts/` | 唯一请求schema、严格JSON解析、密码学及HTTP边界 |
| `src/telemetry/` | 实例HMAC、同意字段、日去重、删除墓碑 |
| `src/feedback/` | 精确字节幂等、私有R2、pending／ready／删除状态 |
| `src/shutter_sounds/` | 社区快门声严格 WAV 校验、独立 R2 音频存储（`SHUTTER_SOUNDS`）、公开列表／下载、安装与收藏计数、上传者撤回 |
| `src/updates/`、`updates/catalog.json` | 静态签名索引，独立于DB／日志，未配可信签名不伪造“暂无更新” |
| `src/admin/` | 分角色凭据校验、分页、分类、审计、统计 |
| `src/jobs/` | pending补偿、过期及删除重试、保留期清理 |
| `migrations/` | D1表、索引及原子预算／去重触发器 |
| `scripts/local.mjs` | 离线开发、持久化模拟存储、本地迁移；不读取Cloudflare凭据 |
| `scripts/contracts.mjs` | 从运行schema生成OpenAPI，`check`拒绝过期文档 |
| `scripts/sign-index.mjs` | 离线Ed25519签名工具，不生成密钥、不联网或部署 |
| `tests/` | Miniflare真实本地D1／R2接口及故障、并发、权限测试 |

## 已实现与设计的细化

- 首版HTTP仅接受已确认的有限诊断schema；新增独立 ZIP 附件接口，不上传固件或将全部原始记录转换成JSON透传。附件与反馈ID绑定、限制5MiB、记录SHA-256、私有R2保存，删除时与JSON一并清理。另支持最多12张、每张200MiB的图片流式附件，按扩展名限制格式，维护者认证查看／下载。
- 首版更新索引是精确签名payload＋signature＋key_id封装，托管应用／能力包附件地址和摘要；包内部的profile／流程／载荷依赖校验仍由未来客户端实现，服务端不会替代。
- 管理鉴权先使用独立读／分类Bearer凭据，后端每条管理路由仍校验，防止备用域名绕过；不实现用户账号或公开反馈读取。
- 已接收／预留的反馈当日额度**不退款**（即使上传失败或后续删除），这是为并发补偿采取的保守预算，避免反复失败退额绕过上限；第二天新额度自动独立计算。已有同ID重试不重复占额。
- 每小时Cron每次处理至多100条待补偿／到期反馈，优先真实待处理而非重复扫墓碑；高积压时须提高频率或分批任务。R2 Lifecycle 30天已在本次生产部署通过管理API配置并回读；新环境仍须单独设置，应用代码不会自动修改存储策略。
- HTTP不提供服务器状态流、邮件通知、工单回复或任意URL代理，不自行部署新版本。反馈分类仅枚举，不接任意维护者备注。

自有代码沿用项目GPL-3.0-only；依赖版本锁定在`package-lock.json`，许可随各依赖保留。
