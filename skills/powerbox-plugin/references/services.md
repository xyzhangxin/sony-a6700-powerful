# Host 服务、菜单与按键

## 可复用的只读示例

选择[服务观察工程](../assets/service-check/plugin.json)，按 [构建步骤](workflow.md) 运行。它使用真实的 [Host ABI](../assets/include/pb_app.h)、[菜单 ABI](../assets/include/pb_menu_hub.h) 和 [中文策略](../assets/include/pb_look_name_policy.h)，不发布服务、注册回调、修改设置或读取照片。每次手动运行重新查询，把下表各位相加写入主阶段 `detail`。

| 数值 | 含义 |
|---:|---|
| 1 | 宿主提供 service_query |
| 2 | pb.menu_hub v2 存在，版本字段及两个回调均符合预期 |
| 4 | pb.phase.checkpoint v1 查询成功 |
| 8 | pb.clook.registry v1 存在 |
| 16 | pb.look_names.zh.v1 明确返回开启枚举 |
| 32 | pb.fl23.runtime v1 返回非空 |

ARM64 入口模拟没有总线，五次结果均为 0。观察 `phase=main` 对应记录。STOP 没有采样，0 不表示总线消失。位 16 缺失可能是策略关闭、服务缺失或无法查询。位 32 不能证明 FL23 实际发布或实拍有效。

## 服务契约

`service_query(name,min_version)` 返回可满足最低版本的接口或空值。拿到结构体后仍要核对结构版本、代次、必须的函数指针和就绪条件。用户未装提供者、开机早于提供者、提供者关闭、重复启动及重新加载都要覆盖。服务记录在宿主启动时清空。`service_register(name,version,iface)` 需要非空名称及接口，普通槽位 16 个，内部名称缓冲 32 字节。同名注册会更新接口与版本。没有通用注销回调。新服务用自己的短命名空间，避免覆盖现有项。禁止让服务指针、回调、ctx 或字符串指向即将释放的代码、栈帧或临时缓冲。

| 名称 | 契约、使用者和限制 |
|---|---|
| pb.phase.checkpoint v1 | 宿主专用，不能自己注册。只在当前阶段的执行线程、匹配的 host 上记录检查点。用于定位在哪一步中断，不代表步骤完成。特殊查询入口可能不出现在普通服务列表 |
| pb.menu_hub v2 | 宿主完整挂载原生模型后发布。快门声和外观消费者查询。缺失可能是模型尚未就绪、安全模式或菜单隔离。它只提供文本客户注册和注销 |
| pb.clook.registry v1 | 宿主的外观注册表。按 owner、selector、cp_mode、revision、dmm_generation、活跃与可见标志区分，详见[媒体篇](media.md) |
| pb.fl23.runtime v1 | FL23 的运行信息。Cine EI 会结合 generation、owned_base、ap_published 和实际目标是否匹配做判断。不能把非空当作获得写入权 |
| pb.look_names.zh.v1 v1 | 值为不透明 ON/OFF 枚举。用 pb_look_names_enabled(h) 判断，不解引用，展示时查询。消费者不持有可卸载提供者的代码指针 |
| pb.fl23.names.v1 v1 | 可选刷新接口含 boot、ctx、sync、read。由发布原厂菜单且生命周期固定的 FL23 持有。刷新后回读布局、完整和缩略名称、验证与回滚计数 |
| pb.custom_sound.runtime v1、pb.csnd.diagnostics v1 | 由声音插件提供。诊断结构有 version、word_count、boot_generation、words；校验后按版本解释。私有数据布局不等于通用音频 API |
| pb.clook.field.menu v1、pb.clook.field v3 | 条件编译的不同候选接口，分别检查实际构建。ready/bind/unbind 管理客户，客户有 enter/input/readback/leave。不能只查到名字就混用两版布局 |

## 菜单文字和行显示是两件事

**行归属判断**。先找目标包在该版本适配中声明和实际发布的页面、行及其资源，再确认回调的拥有者、原有客户和释放时机。总线没有动态分配原厂行 ID 的公共接口。仅看到空槽、未显示的行或查到文本服务都不能认领一行。缺少明确归属时保留模拟展示，列出需要补齐的菜单适配，不抢用原厂或其他插件的行。

**源码**。`register_text_client(row_id,title_res,value_res,radio_text,main_text,ctx)` 绑定已有行。radio_text 收到叶节点标识和 ctx，main_text 收到标题资源、值资源和 ctx。不要把两种回调的入参都解释为选项序号。v2 处理复用控件的残留文字。返回文案要覆盖控件使用期，渲染路径避免耗时工作。

- row_id 为 0 或 PB 自有行会被拒绝（-22）。相同行且 ctx 或回调不同为 -16。同一客户可更新资源。四个外部客户槽用尽为 -12。注销找不到行返回 -2。只注销已确认归本实例且注册成功的行，释放上下文前先结束回调使用。
- 原厂菜单末行显示由 `PB_BASE_NATIVE_MENU_READY` 与 `DATA | NATIVE_READY` 声明控制。校验私有模型的页面范围、页 ID、末行索引和行 ID 后按运行结果切换计数。启动失败时不提前暴露入口。注册文本不会自动创建页面。服务观察工程不请求这些声明。
- **实机**。快门声历史验收跨父页、原厂选槽弹窗、取消返回及相邻行，能发现滚动后复用控件残留。中文名称开关需要同时查父页、叶节点、缩略文案和热停结果。

## 控件导航和快捷键

**机身交互**。PBC 高级设置和功能管理使用原生七行列表。覆盖第 7→8 项、翻页、尾项、空列表、短列表、重排后焦点、同名不同 ID、确认框取消和返回。验证当前选择与实际插件 ID 一致。面板按键不能用作全局事件源。

**我的菜单**。原厂 MenuModel 就绪后再核对组、槽和行顺序。初次挂载可见不能推断冷启后保留。覆盖移动、删除一项、删除整页、全部删除和冷启。尊重机主手动删除的项目。原厂视频快捷键与面板按键是两套机制，见[设置观察](settings.md)。

实现索引：pb_loader_core.c 的 pb_svc_register/query、pb_menu_bridge.h、pb_menu_ready.h、pb_menu_panel_core.h、pb_app_custom_sound.c、pb_app_fl23_names.c、pb_app_cine_ei_release.c、pb_clook_field_host.h。

## 离线服务测试

从解压后的开发包根目录运行[本地测试](../assets/service-check/test_host.c)。`OUT` 指向已创建的独立测试输出目录。这是本机 C 测试，不会访问相机。

```sh
clang -std=c11 -Wall -Wextra -Werror -Iassets/include assets/service-check/test_host.c -o "$OUT/test_host"
"$OUT/test_host"
```

同一实例依次模拟无总线、无提供方、版本不匹配、缺注销回调、菜单可用且中文关闭、中文开启、提供方退出。预期 `detail` 为 0、1、1、1、3、19、1。任何意外注册或注销都会触发断言。可替换查询函数和期望值测试自有服务。真实宿主的调用时序仍需单独验证。
