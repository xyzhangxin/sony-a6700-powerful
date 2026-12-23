# PowerBox 网页控制台

[首页](index.html)和 [portal.js](portal.js) 提供扫描、连接、下载及开发者入口。[Wi-Fi 引导](wifi-guide.js) 使用已公开的相机菜单画面。[在线页面](online/index.html)与 [app.js](online/app.js) 管理已连接的相机。[反馈](web-report.js)与[市场请求路由](market-worker.js)对应[云服务](../services/cloud/)。

在此目录运行 `python3 -m http.server 8080 --bind 127.0.0.1` 可预览静态布局。页面包含线上服务地址，预览时请留意网络请求。相机连接、服务绑定、下载、发布目录、市场样片和已签名内容依赖对应运行环境，单独启动文件服务器不能完成这些操作。仓库保留发布页面、前端脚本与公开引导图片。机身自带页面位于 [core/web](../core/web/)。
