# 模块化单体迁移计划

## 目标

把当前已工作的 Vue 3 + FastAPI 项目整理成可安装、可测试、可部署的单机模块化工程，保留小程序、K230、API 和 SQLite 数据格式。

## 阶段一：后端包

- [x] 在 `backend/pyproject.toml` 声明 `zhigou` 包、运行依赖和测试依赖；加入包资源 `store_layout.json`。
- [x] 将根目录业务模块迁入 `backend/src/zhigou/{core,domain,infrastructure,cli}`；将现有 API 和路由迁入 `api/`。
- [x] 逐项更新所有导入、路径和命令行入口；安装 `pip install -e backend[dev]`，运行完整 Python 测试并构建 wheel。
- [x] 运行现有数据库升级样本测试，确认 schema version 4 和现有交易行为不变。

## 阶段二：客户端与共享模型

- [x] 将网页引导、路由、业务页面和通用组件归入 `app/`、`features/`、`shared/`，保持页面地址不变。
- [x] 将门店渲染器设为 `shared/store-model/` 的唯一源码，新增同步脚本与一致性检查，保留微信小程序独立导入能力。
- [x] 运行 Vue 单元、生产构建、浏览器端到端和小程序 JavaScript 测试，验证商品图片实际加载。

## 阶段三：运行与交付

- [x] 将进程协调脚本移入 `scripts/`，保留 Windows 一键启动薄包装；更新 README 和三份运行文档。
- [x] 添加 CI，执行后端测试、前端构建、浏览器流程和小程序协议检查。
- [x] 在没有 Flask 与 Werkzeug 的环境运行全套自动化检查；检查没有遗留旧路径、密钥或工作文件进入版本控制。

## 验收

用户、商家和管理员能使用同一 API；现有 SQLite 数据可继续打开；Demo 与真机启动参数保持清晰；无需从小程序目录引用网页代码；所有自动化检查通过。真机设备验收单独记录，不能从模拟测试推断通过。
