# Powerful6700 Cloud 0.2.0

当前生产为 0.2.0。**2026-12-07 已上线社区快门声市场与独立 R2 音频存储**：应用 `0005_shutter_sounds.sql`，新增私有 R2 桶 `powerful6700-shutter-sounds`（`SHUTTER_SOUNDS`，无 30 天过期规则，与 `REPORTS` 隔离），部署 Worker `5c34b6c1-2dd7-47c8-b996-0b2ee2fa431c`（启用 `SHUTTER_SOUNDS_ENABLED=true`，每日上传限额 200；保持原有每日 1000 份／100 MiB 反馈额度与 `REPORTS` 30 天过期规则）。线上真实 HTTPS 全链路验收通过（1.2s WAV 上传至 R2、下载字节与 SHA-256 一致、ETag 304、收藏与安装计数、上传者撤回后 404 及测试数据/R2 清理归零），证据见主工程 `output/运行/快门声音/生产云端部署-20261207/production-verification.json`；上一线上 Worker 回退版本为 `5e015349-f271-45ed-8d5f-950140ae2cfa`。

2026-12-01 随 0.5.4 同版本修订上线反馈额度与重试提示：每日 1000 份／100 MiB，保留当日既有用量，不删除历史反馈。额度耗尽返回至下一个 UTC 日的 `Retry-After`，管理统计增加 `feedback_budget`；入口速率限制及私有存储、30 天过期规则保持启用。Worker `5e015349-f271-45ed-8d5f-950140ae2cfa`，类型／契约检查及 39 项本地集成测试通过；生产摘要、ZIP 上传和回读、重复去重及测试反馈删除均通过。证据见主工程 `output/运行/应用/054同版本修订发布/cloud-verification.json`。

先开发服务端、再按契约接入客户端的独立子项目。实现安装实例统计、结构化反馈上传／删除／查询、私有ZIP附件、多图流式上传、静态签名更新索引和定时补偿。**历史记录（2026-11-08首次生产部署）：35项本地测试通过，0002／0003迁移完成，Worker版本`837e2e83-472e-496a-8ad6-d5192455e8af`；真实1431字节ZIP上传验收通过。不访问相机或接收固件。**

正式API：<https://powerful6700-api.susukele.com>；[健康检查](https://powerful6700-api.susukele.com/v1/health)。维护者接口仅在`powerful6700-admin.susukele.com`提供，并要求独立读／写凭据。静态能力包 stable 签名索引已配置，本轮回读内容与内嵌清单一致。桌面应用更新另用官网签名清单，两者用途不同。

- [客户端接入文档](docs/客户端接入.md)
- [OpenAPI 3.1](docs/openapi.json)，请求结构来自唯一[JSON Schema](src/contracts/api.schema.json)
- [部署与运维](docs/部署与运维.md)
- [服务端设计](../../docs/轻量服务端设计.md)／[应用结构基线](../../docs/跨平台与插件化方案.md)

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

当前生产已绑定独立Worker／D1／私有R2，启用接收、持久化限额与每小时清理，R2公共访问关闭且30天过期规则已回读；stable sequence=1 已于2026-11-08部署（Worker版本`4889388c-4323-42ab-ac76-c382fd8ae80f`），独立Mac App在线验签下载激活通过；Windows更新客户端尚未接入。额外staging、账单告警、Access及备份恢复演练尚未配置／验收，不把本轮合成验证称为这些能力已完成。本地Bearer读／写管理secret仅供受控维护者使用，绝不放进客户端；生产宜再以Cloudflare Access保护所有管理入口并核对workers.dev等备用地址。

## 已实现与设计的细化

- 首版HTTP仅接受已确认的有限诊断schema；新增独立 ZIP 附件接口，不上传固件或将全部原始记录转换成JSON透传。附件与反馈ID绑定、限制5MiB、记录SHA-256、私有R2保存，删除时与JSON一并清理。另支持最多12张、每张200MiB的图片流式附件，按扩展名限制格式，维护者认证查看／下载。
- 首版更新索引是精确签名payload＋signature＋key_id封装，托管应用／能力包附件地址和摘要；包内部的profile／流程／载荷依赖校验仍由未来客户端实现，服务端不会替代。
- 管理鉴权先使用独立读／分类Bearer凭据，后端每条管理路由仍校验，防止备用域名绕过；不实现用户账号或公开反馈读取。
- 已接收／预留的反馈当日额度**不退款**（即使上传失败或后续删除），这是为并发补偿采取的保守预算，避免反复失败退额绕过上限；第二天新额度自动独立计算。已有同ID重试不重复占额。
- 每小时Cron每次处理至多100条待补偿／到期反馈，优先真实待处理而非重复扫墓碑；高积压时须提高频率或分批任务。R2 Lifecycle 30天已在本次生产部署通过管理API配置并回读；新环境仍须单独设置，应用代码不会自动修改存储策略。
- HTTP不提供服务器状态流、邮件通知、工单回复或任意URL代理，不自行部署新版本。反馈分类仅枚举，不接任意维护者备注。

自有代码沿用项目GPL-3.0-only；依赖版本锁定在`package-lock.json`，许可随各依赖保留。
