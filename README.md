# 智购视界 · Vue 3 + FastAPI

当前默认网页已重构为前后端分离：Vue 3 前端、FastAPI 后端，根据普通用户、商家、管理员账号显示不同首页与导航。

- **无硬件演示**：双击 `start_demo.cmd`。
- **真实设备**：双击 `start_competition.cmd`；串口可用 `start_competition.cmd --serial-port COM5` 指定。
- **网页入口**：http://127.0.0.1:5173 ，**接口文档**：http://127.0.0.1:8000/docs 。
- **停止**：启动窗口按 Ctrl+C，或双击 `stop_fullstack.cmd`。
- 首次安装：`.venv\Scripts\python.exe -m pip install -r backend/requirements.txt`，然后进入 `frontend` 执行 `npm ci`。
- 继续使用对应数据库中的已有账号。管理员在“账号与角色”创建商家；公开注册只创建普通用户。

详细架构、角色页面表、启动和迁移方法见 [前后端分离说明](docs/FrontendBackendSeparation.md)。

---

以下为历史 Flask 版本说明，旧端口和 PowerShell 启动方法仅用于回退，不适用于以上新版默认入口。

# 智购视界 · 智能超市

## 识别商品自动加入当前账号购物车

网页和小程序使用同一账号、同一后端地址时共享购物车。真机识别前，在购物车页点击 **连接识别购物车**；显示“已绑定当前账号”后，将商品移出镜头再放入，稳定识别事件会自动加购。结束使用时点击 **释放设备**，其他账号即可连接。普通轮询和登录不会抢走其他用户的设备绑定；服务重启后需要重新连接。未绑定时识别事件不会写入演示账号。

- 真机：运行 `start_competition.cmd`，默认访问 `http://127.0.0.1:5000/`，使用 `smart_cart.db`。串口不是默认端口时运行 `./start_competition.ps1 -SerialPort COM5`（按实际端口替换）。
- 无硬件 Demo：运行 `start_demo.cmd`，访问 `http://127.0.0.1:5001/`，通过模拟器或商品目录加购，使用 `supermarket_demo.db`。
- 演示数据接真机：先停止占用串口的后端，再运行 `.venv\Scripts\python.exe run_demo.py --port 5001 --hardware`；如需手机连接，加上 `--host 0.0.0.0`，小程序配置电脑局域网地址及同一端口。

两种数据库中的账号和购物车互相独立。持续停留在画面中的同一件商品不会每帧重复加购；再次识别需要移出后重新放入。看到识别框只代表设备检测到物体，还需稳定识别、商品标签匹配以及串口上报成功。

新电脑首次运行后，通过 `python manage_accounts.py --bootstrap --database smart_cart.db` 创建本机管理员（Demo 改用 `supermarket_demo.db`）。密码只保存在被忽略的 `.local-admin-*.txt` 文件中，不随仓库分发。

2026-09-21 更新：双击 `start_demo.cmd` 后打开 http://127.0.0.1:5001/demo ，查看完整演示、37 种商品地图关联与 20 篇知识资料。修复说明和演示步骤见 [DemoFixes-20260921](docs/DemoFixes-20260921.md)。

新增：内置知识库检索推荐、RAG 对比演示、任意方向货架与地图模块、原生小程序商家工作台。

快速演示：双击 `start_demo.cmd`，打开 `http://127.0.0.1:5000/demo/rag`。完整步骤见 [智能超市演示手册](docs/SupermarketDemo.md)。

## 原有视觉购物功能

这是一个 CanMV YOLOv8 + Windows Flask + SQLite + 微信小程序的智能购物车演示系统。CanMV 负责摄像头检测和 LCD 显示，电脑端接收稳定扫描事件、查询价格、保存购物车和订单；浏览器与微信小程序负责画面、计价、手动减删和结算。

## 架构与数据流

1. CanMV `PipeLine` 从摄像头取得图像。
2. `ObjectDetectionApp` 使用 YOLOv8 模型推理、后处理，并在 LCD 上绘制检测框、类别和置信度。
3. 每帧从 `res[1]` 的 COCO 类别索引计数，只保留 32 种已配置的 COCO 购物商品。
4. `SnapshotStabilizer` 要求识别结果连续 6 帧一致。当前 `scan-event` 模式只在商品稳定出现或数量增加时发送唯一事件，例如 `{"type":"scan_event","label":"apple","event_id":"..."}`；商品移出镜头只会解除本地扫描锁，不会删除购物车商品。
5. K230 同一条 USB 串口还会发送心跳 JSON 和 Base64 JPEG 预览 JSON；Flask 的串口线程按消息类型分流处理。`SCIMG/1` 仅作为兼容协议保留。
6. `CartRuntime` 对 `event_id` 去重后把商品持久加入 SQLite。用户从网页或微信小程序手动减一、移除或结算，商品离开镜头不会改变已购数量。
7. 可选 WiFi 视频与 USB 识别链路相互独立。当前 WiFi 视频使用 K230 到电脑 TCP `8765`，USB 仍负责心跳和扫描权威；没有配置或播放失败时自动回退到已有 USB 串口 JPEG 预览。

## 项目文件

| 文件 | 作用 |
| --- | --- |
| `app.py` | Flask 路由、扫描事件/兼容快照校验、串口读取线程和购物状态机 |
| `database.py` | SQLite 表结构、默认商品、权威快照同步、金额和订单结算 |
| `device/main.py` | CanMV YOLOv8 检测、显示、稳定计数和串口输出的唯一维护源，部署到开发板 `/sdcard/main.py` |
| `templates/index.html` | 浏览器工作台 HTML |
| `static/app.js` | 工作台状态轮询、商品模拟器、清空和结算交互 |
| `static/style.css` | 工作台样式 |
| `wxapp/` | 可导入微信开发者工具的原生小程序，包含购物车、订单和设置页 |
| `docs/wechat-mini-program-setup.md` | 局域网、视频、小程序导入和真机验收步骤 |
| `tests/` | Flask、数据库、串口、稳定器和浏览器回归测试 |
| `requirements.txt` | Windows 主机端 Python 依赖 |
| `smart_cart.db` | 运行时 SQLite 数据库，已被 `.gitignore` 忽略 |
| `start_competition.cmd` | 比赛现场一键自检、启动后端并打开商家后台 |
| `stop_competition.cmd` | 校验后安全停止当前项目后端 |

## Windows 主机安装与测试

首次进入项目时，在项目根目录打开 PowerShell 并准备虚拟环境：

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

真实设备联机时，进入当前项目目录并运行一键启动器：

```powershell
cd "E:\wulian_p\j-k"
.\start_competition.ps1
```

也可以直接双击根目录的 `start_competition.cmd`。启动器会检查 Python 与依赖、项目写入权限、COM3、DeepSeek 配置、局域网 IP、5000/8765 端口和 `/api/state` 健康状态；检查通过后在后台启动 Flask，并打开商家后台。COM3 暂时未连接时只会警告，后端仍会启动并等待设备重连。项目内 `.venv` 不可用时，启动器会自动尝试本机 `D:\tools\Python311\python.exe` 和 `PATH` 中的 Python。

只执行环境检查、不启动服务：

```powershell
.\start_competition.ps1 -CheckOnly
```

停止服务时运行 `.\stop_competition.ps1` 或双击 `stop_competition.cmd`。停止脚本只有在 `/api/state` 返回的 `server.app_path` 与当前项目一致时才会结束进程，不会误停其他占用 5000 端口的程序。运行日志保存在 `work\backend-*.stdout.log` 和 `work\backend-*.stderr.log`。

完整 Task 7 回归验证命令如下：

```powershell
.venv\Scripts\python.exe -m pytest tests -v --basetemp=work\pytest-camera-catalog -p no:cacheprovider
.venv\Scripts\python.exe -m compileall app.py camera_frames.py database.py device\main.py
git diff --check
```

Flask 启动后在浏览器打开 [http://127.0.0.1:5000](http://127.0.0.1:5000)。

微信小程序与 WiFi 视频的完整操作见 [`docs/wechat-mini-program-setup.md`](docs/wechat-mini-program-setup.md)。电脑局域网地址可用 `ipconfig` 查询；小程序不能使用自己的 `127.0.0.1` 访问电脑。

`VIDEO_STREAM_URL` 仍可接入已验证的 HTTP MJPEG 地址，作为兼容回退路径。当前 K230 真机方案不依赖它：应在 `/sdcard/wifi_config.py` 中设置电脑的私有局域网 IPv4 和 `VIDEO_PORT = 8765`，再由 K230 主动连接电脑端 TCP 视频接收器。

```powershell
$env:VIDEO_PORT = "8765"
```

不要把猜测的网络 API 写进 `/sdcard/main.py`；完整的 TCP 视频、WiFi 配置和硬件门禁见
[`docs/k230-wifi-video-deployment.md`](docs/k230-wifi-video-deployment.md)。

## 串口设置

连接 CanMV 后，可以在 Windows PowerShell 查询串口：

```powershell
Get-CimInstance Win32_SerialPort | Select-Object DeviceID, Name, Description
```

也可以打开“设备管理器”，查看“端口 (COM 和 LPT)”下的 USB Serial 设备。把实际端口写入当前 PowerShell 会话：

```powershell
$env:SERIAL_PORT = "COM5"
$env:SERIAL_BAUDRATE = "115200"
python app.py
```

`SERIAL_BAUDRATE` 必须和设备端串口设置一致；当前脚本通过 USB 标准输出发送 JSON Lines 和 Base64 JPEG 预览 JSON，默认主机波特率为 115200。若不设置 `SERIAL_PORT`，主机程序会尝试发现并连接可见的串口。

启动 Flask 前，先在 CanMV IDE 临时运行仓库里的 `device/main.py`，确认 LCD、YOLO、摄像头预览和终端都没有 traceback。真机验证通过后，再把完整脚本保存为开发板上的 `/sdcard/main.py`，重启 K230，并确认没有点击 IDE Run 时也能自行启动检测。随后关闭 CanMV IDE、串口监视器和其他占用端口的窗口，释放实际的 `COMx`。Windows 串口通常是独占的；CanMV IDE 还开着时，Flask 可能得到“Access is denied”或端口忙，因而收不到设备数据。

## CanMV 模型与烧录

将用户设备所需的 CanMV `libs` 目录和 YOLOv8 运行库放到开发板文件系统中，使以下导入可用：`libs/PipeLine.py`、`libs/AIBase.py`、`libs/AI2D.py` 和 `libs/Utils.py`，并确保 `nncase_runtime`、`ulab`、`aidemo` 是设备固件提供的模块。模型默认路径为：

```text
/sdcard/examples/kmodel/yolov8n_224.kmodel
```

如果模型放在其他位置，修改 `device/main.py` 中的 `kmodel_path`。设备验证和比赛运行分为两个明确阶段。

### A. IDE 临时验证

1. 在 CanMV IDE 中打开 `device/main.py`，连接开发板并点击 Run。
2. 只用这个阶段确认模型能够加载、摄像头检测正常、LCD 能显示检测框和标签。
3. 此时脚本由 IDE 临时托管；点击 Stop、断开连接或关闭 IDE 都可能终止脚本。不要期待 IDE 停止后脚本继续运行，也不要在这个阶段让 Flask 争用同一个串口。

### B. 比赛独立运行

1. 将完整设备脚本复制或烧录到开发板，保存为：

```text
/sdcard/main.py
```

2. 确认 `libs` 和模型位于上述路径，然后停止 IDE 的临时运行并重启或重新上电开发板。
3. 不要点击 IDE Run；直接观察 LCD，确认重启后检测画面和检测框会自动出现。只有这一步成功，才说明 `/sdcard/main.py` 已进入独立启动流程。
4. 关闭 CanMV IDE 和串口监视器，确认 COM 端口已释放，再在 PowerShell 中启动 Flask。独立运行的设备会继续检测，并通过 USB 输出心跳、商品快照和相机预览帧。

### C. 自适应预览版部署顺序

下面的顺序用于部署当前自适应预览版本，比赛前不要跳步：

1. 在 CanMV IDE 中临时运行 `device/main.py`，确认 LCD、YOLO 和摄像头都正常，并且终端没有 traceback。
2. 把已经验证过的完整脚本保存为开发板上的 `/sdcard/main.py`。
3. 重启 K230，不点击 IDE Run，确认 LCD 能自行进入识别画面。
4. 关闭 CanMV IDE 和所有串口监视器，释放 USB COM 端口。
5. 在 PowerShell 中设置实际的 `SERIAL_PORT` 和 `SERIAL_BAUDRATE=115200`，然后运行 `python app.py`。
6. 浏览器打开 `http://127.0.0.1:5000`，先确认页面显示“设备在线”、最近一次心跳不超过 6 秒，并出现 `480 x 360` 预览画面，再开始扫描商品。

设备脚本保留了原始 `ObjectDetectionApp`、模型设置、YOLOv8 后处理、LCD 绘制和清理流程。本项目的比赛部署只支持 `/sdcard/main.py` 作为开机脚本目标；如果某个固件版本不能从这个路径启动，先按开发板文档修复启动配置，再回到本流程验收，不要把未验证的其他入口当作等效部署。

## 相机预览协议

当前版本默认使用可兼容 K230 USB CDC 的 `json-base64` 预览协议。每帧是一个完整 JSON 行，JPEG 内容放在 `image` 字段中：

```json
{"type":"camera_frame","encoding":"jpeg-base64","byte_length":1234,"checksum":123456,"width":480,"height":360,"image":"..."}
```

- `encoding` 固定为 `jpeg-base64`；主机收到后会还原并校验 JPEG。
- `byte_length` 是还原后的 JPEG 字节长度，`checksum` 是 JPEG 全部字节求和后按 `0xFFFFFFFF` 截断得到的校验值。
- 主机端只接受带 JPEG 起止标记、总长度在 4 字节到 128 KiB 之间的帧；设备端与电脑端使用相同上限。
- 设备使用三个独立摄像通道：通道 0 负责 LCD，通道 2 保持已验证的 `224 x 224 RGBP888` AI 识别输入，通道 1 单独输出 `480 x 360 RGB888` 网页预览。
- 设备默认每 `1000` 毫秒尝试发送一帧，目标约为 `1 FPS`；JSON-Base64 和 USB 吞吐会决定实际 FPS，页面应以 `camera.fps` 为准。JPEG 质量从 `60` 开始，并根据上一帧编码和 USB 写入耗时在 `50-75` 之间自适应调整。
- 心跳每 `2000` 毫秒发送一次；主机在 6 秒内收到心跳即认为设备响应正常。相机预览过期和串口在线是两个独立状态。
- 如果编码失败，设备会发送 `{"type":"camera_error","message":"..."}`，但不会伪造串口掉线状态。

`SCIMG/1` 原始帧解析仍保留在主机端，但只有确认当前固件支持原始 USB 写入时才应启用；本板当前使用 `json-base64`，避免再次触发 `raw USB serial output is unavailable`。

不能只看到低于 `1 FPS` 就直接改分辨率或放大 YOLO 输入。必须先分别记录 JPEG 压缩耗时和 USB 写入耗时：前者过高才说明编码是瓶颈，后者持续过高才说明串口吞吐是瓶颈。

## 支持的 32 个商品标签

当前购物目录与设备端 `SHOPPING_LABELS`、主机端 `DEFAULT_PRODUCTS` 一一对应，完整 32 个 COCO 标签如下：

| COCO 标签 | 页面商品名 |
| --- | --- |
| `apple` | 苹果 |
| `banana` | 香蕉 |
| `orange` | 橙子 |
| `bottle` | 矿泉水/瓶装饮料 |
| `cup` | 杯装饮料 |
| `sandwich` | 三明治 |
| `pizza` | 披萨 |
| `donut` | 甜甜圈 |
| `cake` | 蛋糕 |
| `wine glass` | 红酒杯 |
| `bowl` | 碗 |
| `broccoli` | 西兰花 |
| `carrot` | 胡萝卜 |
| `hot dog` | 热狗 |
| `toothbrush` | 牙刷 |
| `book` | 书本 |
| `cell phone` | 手机 |
| `laptop` | 笔记本电脑 |
| `mouse` | 鼠标 |
| `keyboard` | 键盘 |
| `remote` | 遥控器 |
| `backpack` | 双肩包 |
| `handbag` | 手提包 |
| `umbrella` | 雨伞 |
| `suitcase` | 行李箱 |
| `fork` | 叉子 |
| `knife` | 餐刀 |
| `spoon` | 勺子 |
| `scissors` | 剪刀 |
| `clock` | 时钟 |
| `sports ball` | 运动球 |
| `teddy bear` | 玩具熊 |

`tablet` 不是当前模型标签表中的有效购物标签，`water` 也不是已配置商品标签；需要识别瓶装水、矿泉水或其他瓶装饮料时，统一使用 `bottle`。K230 会先用 `SHOPPING_LABELS` 过滤检测结果，未列在上表中的 COCO 类别不会从真实开发板快照发出，也不会进入计价。只有模拟器或其他外部发送者把目录之外的标签放进已接收快照时，主机才会把它记录到 `unknown_labels` 并提示，但仍不会计价。

## 已退役二维码兼容层

当前产品方案不使用二维码，K230 只输出 YOLO 视觉识别产生的 `scan_event`。现实零售商品通常使用 EAN、UPC 等一维条形码，旧版自定义 `SCART:9001` 二维码不再作为比赛功能，也不会出现在商家后台的识别模式中。

主机端暂时保留旧 `qr_event` 解析器、数据库 `qr_quantity` 字段和旧商品数据兼容，目的是避免已有数据库或旧客户端升级时损坏数据。这些兼容代码不是当前设备能力；后续若接入零售条形码，应设计独立的条形码 SKU 流程，不复用旧二维码协议。

## 前端设备与相机状态

页面把串口状态和相机状态分开显示：

- 设备状态只看串口链路：`在线`、`离线` 或 `模拟模式`。
- 相机状态只看最近一帧与相机错误：`等待画面`、`实时画面`、`画面异常`，以及图片标签加载失败时的 `画面加载失败`。
- `camera_error`、JPEG 校验失败、预览解码失败，只会改变相机面板，不会把串口设备错误地标成离线。
- 即使暂时没有相机帧，只要 Flask 已成功打开 COM3，页面仍应显示设备 `在线 / COM3`。

## 智能查询

购物车中间栏默认使用文字查询，适合比赛答辩时展示自然语言交互能力。它不会给 K230 增加音频采集或语音合成负担，开发板仍然只负责摄像头识别和 USB/WiFi 数据发送；输入内容由 Flask 本地规则解析，不依赖付费服务。

浏览器和微信小程序的麦克风按钮已隐藏，正常演示只需在输入框里输入后按回车或点击“发送”。后端会离线识别常见同义说法，不要求整句话完全一致。稳定演示指令包括：

- 现在购物车里有什么
- 总价多少
- 清空购物车
- 帮我结算
- 当前设备状态

也可以自然地说：

- 帮我看看购物车现在有啥呀
- 我都买了哪些东西
- 这些东西总共要付多少钱
- 开发板现在连上了吗
- 可以帮我买单吗

读取购物车、总价和设备状态时，规则会宽松匹配常见说法。清空和结算属于会改变数据的操作，因此使用更保守的完整命令规则：清空必须同时包含明确动作和商品/购物车目标，结算必须是完整的付款命令；“我不买了”“请勿结算”“不要清空购物车”“查看支付密码”等表达只返回帮助提示，不会清空购物车或创建订单。

正常文字查询只调用 `/api/voice/command`，页面显示文字回复，不调用付费 TTS。项目仍保留 `/api/voice/transcribe` 和 `/api/voice/speak` 后端接口及前端兼容代码，后续配置语音服务或需要兼容旧客户端时可以继续使用；它们不参与默认演示路径。

## 无硬件模拟模式

没有 CanMV 或 USB 串口时，启动 Flask 后直接使用浏览器右侧的商品模拟器。调整苹果、香蕉等数量即可向 `POST /api/snapshot` 发送权威商品快照，用它验证识别结果、价格合计、下单和清空流程。

也可以完全关闭串口线程运行主机端：

```powershell
New-Item -ItemType Directory -Force work | Out-Null
.venv\Scripts\python.exe -c "from app import create_app; create_app(database_path=r'work\camera-visual.db', start_serial=False).run(host='127.0.0.1', port=5001, debug=False, threaded=True)"
```

此模式不改变业务逻辑，只是不打开任何设备串口，适合演示和自动化测试。

做浏览器截图、Playwright 回归或任何无硬件可视化验证时，不要复用默认 `smart_cart.db`。这些流程会执行加购、删减和结算，必须显式指定一个工作区内的临时数据库，例如 `work\camera-visual.db`，避免污染历史订单。`smart_cart.db` 只留给真实操作员演示或需要保留订单历史的串口环境。

## 扫描事件与购物车

当前设备脚本使用 `CART_MESSAGE_MODE = "scan-event"`。同一商品稳定出现时只发送一次带唯一 `event_id` 的加购事件；持续停留不会重复加购。商品完全移出画面后会重新解锁，因此下次再放入同类商品时可以再次加入。移开商品本身不会减少总价，减一和整项移除只能由网页或微信小程序的按钮触发。

主机仍保留旧 `snapshot` 接口供模拟器和兼容测试使用，但比赛真机流程以 `scan_event` 为准。相同 `event_id` 即使因为串口重发到达多次，也只会计价一次。

## 修改默认商品

在 `database.py` 的 `DEFAULT_PRODUCTS` 中添加或修改元组：

```python
("banana", "香蕉", 250)
```

`recognition_label` 必须与 `device/main.py` 的 COCO `labels` 中的英文标签完全一致，大小写、空格都不能改；否则设备识别结果会进入未知标签而不会计入价格。价格使用整数分，例如 250 表示 2.50 元，不能写浮点数。默认值只会在新建数据库时插入；已有数据库需要用 SQLite 管理工具做明确的数据迁移，开发演示也可以在停止 Flask 后删除被忽略的 `smart_cart.db`，让程序重新初始化。不要在保留订单的正式演示环境中直接删除数据库。

## 比赛演示流程

1. 先用 IDE 临时 Run 确认模型、摄像头和 LCD 检测正常；停止后不假设脚本仍在运行。
2. 把设备脚本部署为 `/sdcard/main.py`，重启或重新上电开发板。
3. 不点击 IDE Run，确认 LCD 检测画面自动出现；若没有自动出现，先修复独立启动配置。
4. 关闭 CanMV IDE 和串口监视器，释放 COM 端口。
5. 准备主机环境，确认 `SERIAL_PORT` 和 `SERIAL_BAUDRATE`，启动 Flask 并打开 `http://127.0.0.1:5000`。
6. 把一个苹果放入视野，等待连续 5 帧稳定识别；浏览器和小程序应只加入一次。移开苹果，购物车仍保留该商品。
7. 在“智能查询”输入框输入“帮我看看购物车现在有啥呀”和“这些东西总共要付多少钱”，确认页面能理解同义表达并显示当前商品和金额。
8. 点击“结算”或在“智能查询”输入“帮我结算”，确认订单号出现、购物车清空且服务器立即回到购物状态。随后移走已结算商品，让 K230 解除本地识别锁。
9. 将刚才已移走的苹果再次放入镜头并稳定识别，确认数量增加一次；点击商品旁的减号，确认数量和总价立即减少。
10. 放入一个香蕉，等待稳定识别，确认香蕉加入但移开后不会自动删除。
11. 没有硬件时使用浏览器模拟器完成接口演示；比赛现场应优先使用真实设备串口链路。

## 真机验收清单

当前状态：**等待真实 K230 验收**。桌面自动化测试不能代替下面的硬件结果，未填写测量值前不得标记为通过。

预览阶段只有同时满足以下条件才算通过：连续 3 次冷启动都能显示 LCD 和 YOLO；USB 拔出再插入后 COM 能自动重连；`480 x 360` 预览连续运行 10 分钟没有不断增加的延迟；加购、移除和结算保持响应。现场需要记录：实测 FPS、平均 JPEG 字节数、平均压缩耗时、平均 USB 写入耗时，以及完整的 CanMV traceback（如果出现）。

基础联机还必须确认下面 5 项：

1. Python 打开 COM3 后、还没有任何商品入镜前，页面先显示 `在线 / COM3`。
2. 真正的 K230 画面出现在页面上，并且只有当 `camera.sequence` 增加时才更新。
3. JPEG 预览传输过程中，商品 JSON 快照、购物车和结算接口仍保持响应。
4. 相机编码失败或校验失败时，只改变相机状态，不把串口设备误报为离线。
5. 拔掉 USB 后页面转为离线；重新连接后能自动恢复在线。

如果上述预览验收失败，先保留 `CAMERA_TRANSPORT = "json-base64"` 和 `CAMERA_FRAME_INTERVAL_MS = 1000`，检查 `/sdcard/main.py` 是否确实更新、COM 是否被 CanMV IDE 占用，以及 `camera.error` 是否出现；不要未经证据就切换到原始二进制协议。

## 故障排查

- **页面能打开但状态字段没有 `last_snapshot_source` 或 `server`**：这说明 5000 端口仍由旧 Flask 进程提供服务，当前目录里的新代码没有被访问。先在运行 Flask 的终端按 `Ctrl+C`，再用下面的命令检查 5000 端口是否还有旧进程：

```powershell
netstat -ano | findstr :5000
Get-CimInstance Win32_Process -Filter "ProcessId = <PID>" | Select-Object ProcessId, CommandLine
```

确认是旧的 `python app.py` 后，结束对应终端中的程序，重新启动当前项目。重新查询时，`/api/state` 应包含 `server.build_id`、`server.app_path`、`server.process_id` 和 `device.last_snapshot_source`；`server.app_path` 必须指向当前项目的 `app.py`。

- **COM3 忙或 Access is denied**：先确认开发板已通过 `/sdcard/main.py` 独立启动，再关闭 CanMV IDE、串口监视器、串口终端和其他可能打开 COM3 的程序，并确认当前 PowerShell 使用的就是：

```powershell
cd "C:\Users\Administrator\Documents\Codex\2026-07-21\j-k"
.\.venv\Scripts\Activate.ps1
$env:SERIAL_PORT = "COM3"
$env:SERIAL_BAUDRATE = "115200"
python app.py
```

如果仍然失败，用下面的命令确认是谁占用了 COM3：

```powershell
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match "COM3|python app.py|CanMV" } | Select-Object ProcessId, Name, CommandLine
```

确认占用者后，关闭对应 IDE、串口监视器或旧 Flask 终端，再重新启动当前项目。
- **设备在线但没有数据**：重启开发板后不要点击 IDE Run，先确认 LCD 检测自动启动；再检查 USB 线是否支持数据传输、波特率是否为 115200，以及设备标准输出中是否出现心跳 JSON、商品快照 JSON 或 `camera_frame` 预览 JSON。商品快照只有在相同识别结果连续 5 帧稳定后才发送。
- **重启后没有自动检测**：确认完整脚本确实保存为 `/sdcard/main.py`，模型和 `libs` 路径正确，并核对当前 CanMV 固件是否按 `/sdcard/main.py` 启动。IDE Run 成功只证明临时运行正常，不能代替独立启动验收。
- **识别标签错误或商品不计价**：检查模型输出对应的 COCO 标签、`labels` 顺序和 `DEFAULT_PRODUCTS.recognition_label`；标签必须英文精确匹配，`tablet`、`water` 等未支持标签不会计价，瓶装水要使用 `bottle`。
- **模型路径错误**：确认 `/sdcard/examples/kmodel/yolov8n_224.kmodel` 存在，或修改 `kmodel_path` 为实际路径，并确认模型与 `[224, 224]` 输入配置匹配。
- **一直显示 awaiting_clear**：这只应出现在旧 `snapshot`/浏览器模拟器兼容流程。该模式下需发送稳定空快照才能恢复。当前 K230 的 `scan_event` 比赛流程结算后会立即回到 `shopping`；若真机流程仍卡在 `awaiting_clear`，请检查开发板是否仍在运行旧版快照脚本。
- **网页仍显示 `160 x 120` 或 `224 x 224`，或者画面依然模糊**：说明开发板运行的还是旧版 `/sdcard/main.py`。新版状态中的相机分辨率应为 `480 x 360`，而 YOLO 输入仍是 `224 x 224`。请确认保存位置严格为 `/sdcard/main.py`，不是电脑端的 `main.py`、`main[1]` 或开发板上的其他目录。

## 硬件验证声明

当前开发环境没有用户的 CanMV 实物、摄像头和 USB 串口，因此无法在这里完成真实 USB 串口硬件联调。测试、编译和主机模拟可以在本机验证；真实设备上的模型加载、LCD 显示、串口占用释放、JSON Lines、Base64 JPEG 预览帧和 `/sdcard/main.py` 启动必须由用户在目标 CanMV 设备上完成。

## Task 7: Current WiFi Video Architecture And Deployment Authority

This section is the current operator authority for the K230 WiFi video path. The framed TCP path
below is the recommended K230 deployment; `VIDEO_STREAM_URL` remains an optional compatibility
fallback for a separately verified HTTP MJPEG source.

### Current architecture

- USB serial remains the authority for K230 heartbeat, scan events, QR events, cart state, and the
  low-rate USB JPEG fallback. A WiFi or TCP video failure must never mark the USB device offline.
- WiFi is video-only. The K230 opens a framed TCP video connection to the Windows PC on port
  `8765`; it does not replace USB scan or heartbeat transport.
- Flask starts on `0.0.0.0:5000`. The browser may use `http://127.0.0.1:5000` on the PC, but a
  phone or WeChat DevTools must use the PC's private LAN IPv4 address.
- Keep the private device-only file at `/sdcard/wifi_config.py`. It contains the WiFi credentials
  and the PC endpoint. Use placeholders in documentation and never commit a real SSID or password:

```python
WIFI_SSID = "your-ssid"
WIFI_PASSWORD = "your-password"
VIDEO_HOST = "<PC-private-LAN-IPv4>"
VIDEO_PORT = 8765
```

- The USB fallback remains available through the host's existing `/api/camera/frame` path when
  WiFi video is disabled, offline, stale, or reconnecting.
- The current video ladder is adaptive: begin at `10 FPS` and promote to the default `11 FPS`
  target after sustained healthy delivery. `12 FPS` is a high-load option; `15 FPS` and `20 FPS`
  are compatibility/test targets. The measured value in `/api/video/status` is authoritative;
  no desktop test proves a real-board FPS.

### Host installation and startup

Install all host dependencies, including Pillow, from the repository requirements file:

```powershell
cd "C:\Users\Administrator\Documents\Codex\2026-07-21\j-k"
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

For a real device session, use the actual COM port in place of `COM3`:

```powershell
cd "C:\Users\Administrator\Documents\Codex\2026-07-21\j-k"
.\.venv\Scripts\Activate.ps1
$env:SERIAL_PORT = "COM3"
$env:SERIAL_BAUDRATE = "115200"
python app.py
```

The production entry point starts Flask on `0.0.0.0:5000` and the WiFi video receiver on
`0.0.0.0:8765`. Do not start a second Flask process on the same ports. If port `5000` or `8765`
is occupied, stop the old process or use the troubleshooting commands in
[`docs/k230-wifi-video-deployment.md`](docs/k230-wifi-video-deployment.md).

On Windows, allow Python on the Private network profile. The video receiver also needs inbound
TCP `8765`; Flask needs inbound TCP `5000` for LAN clients. A documented private-profile rule
set is:

```powershell
New-NetFirewallRule -DisplayName "Smart Cart Flask 5000" -Direction Inbound -Protocol TCP -LocalPort 5000 -Action Allow -Profile Private
New-NetFirewallRule -DisplayName "Smart Cart K230 WiFi Video 8765" -Direction Inbound -Protocol TCP -LocalPort 8765 -Action Allow -Profile Private
```

Run those commands only in an elevated PowerShell when a rule is needed. Do not open these ports
on the Public profile for this demo.

### Video API contract

The current Flask video endpoints are:

| Method | Endpoint | Operation |
| --- | --- | --- |
| `GET` | `/api/video/status` | Non-blocking receiver state, `enabled` switch, connection stage, sequence, stale flag, target/measured FPS, and counters |
| `GET` | `/api/video/latest` | Latest validated JPEG; returns `204` when the requested sequence is already current |
| `GET` | `/api/video/stream` | Multipart MJPEG-style stream of newer validated frames |
| `POST` | `/api/video/control` | Sends `START`, `STOP`, or `TARGET_FPS` control to the active K230 video socket |

`TARGET_FPS` accepts only `10`, `11`, `12`, `15`, or `20`. The sender starts at an active `10 FPS`
with a default target of `11 FPS`, promotes only after healthy deliveries, and may demote to the
internal `8 FPS` floor under pressure. `12 FPS` is a high-load option; `15 FPS` and `20 FPS` remain
compatibility/test targets.
The WeChat Mini Program uses serialized latest-frame requests paced from the selected target;
`/api/video/stream` remains available for browser or diagnostic clients.

Example control requests:

```powershell
Invoke-RestMethod http://127.0.0.1:5000/api/video/status
Invoke-RestMethod http://127.0.0.1:5000/api/video/latest -OutFile work\latest.jpg
Invoke-RestMethod http://127.0.0.1:5000/api/video/control -Method Post -ContentType "application/json" -Body '{"command":"START"}'
Invoke-RestMethod http://127.0.0.1:5000/api/video/control -Method Post -ContentType "application/json" -Body '{"command":"TARGET_FPS","target_fps":11}'
```

SQLite keeps order timestamps in UTC. Checkout responses, history lists, and order details expose
them as China Standard Time (UTC+8) in `YYYY-MM-DD HH:MM:SS` format, including existing orders.

### WeChat DevTools setup

Import `wxapp/` into WeChat DevTools. For this local demo, disable domain and TLS validation in
the DevTools local settings: disable validation of the legal request domain, web-view business
domain, TLS version, and HTTPS certificate. This setting is for local development only.

Set the Mini Program base URL to:

```text
http://<PC-IP>:5000
```

Here `<PC-IP>` is the Windows private LAN IPv4 address from `ipconfig`. Do not use
`127.0.0.1` in the Mini Program: inside DevTools or on a phone it points to that client, not the
Windows host. Keep the PC, K230, and DevTools client on the same private network.

The full network and Mini Program procedure is in
[`docs/wechat-mini-program-setup.md`](docs/wechat-mini-program-setup.md). The physical K230
deployment gate is in [`docs/k230-wifi-video-deployment.md`](docs/k230-wifi-video-deployment.md).

### Safe K230 deployment gate

Do not replace the stable startup script as the first step. Keep the known-good device script as:

```text
/sdcard/main_backup.py
```

Then:

1. Run the candidate script temporarily from CanMV IDE.
2. Verify camera capture, LCD output, YOLO inference, USB heartbeat, USB scan-to-cart behavior,
   WiFi association, and TCP video before changing the boot file.
3. Perform three cold boots. Each boot must start from `/sdcard/main.py` without clicking IDE Run.
4. Run the complete path for at least 10 minutes. Record measured FPS, latency, frame/sequence
   gaps, CRC or JPEG errors, reconnect behavior, and weak-network behavior.
5. Exercise foreground/background transitions in WeChat DevTools and confirm polling stops in the
   background and resumes in the foreground without overlapping requests.
6. Only after all gates pass, copy the tested complete script to `/sdcard/main.py`.
7. On a black screen, traceback, restart loop, missing LCD/YOLO, USB regression, or unstable video,
   stop and restore `/sdcard/main_backup.py` immediately. Do not claim hardware success from tests
   or source inspection alone.
## WeChat Mini Program Acceptance Notes

The native client is in `wxapp/` and uses the same Flask business APIs as the browser dashboard.
Set its server address to `http://<PC-private-LAN-IP>:5000`; `127.0.0.1` is only correct in a
browser running on the Windows host. Disable local-domain and HTTPS validation only in WeChat
DevTools for this local demo.

K230 source FPS is independent from the client: verify `/api/video/status` fields `actual_fps`,
`sequence`, `stale`, `crc_errors`, and `jpeg_content_errors`. The Mini Program fetches only newer
JPEG frames with serialized `setTimeout` requests and pauses polling when hidden, so changing the
client does not lower the device sender FPS. Measure client-painted FPS separately on DevTools or
the phone.

The normal demo uses typed natural-language queries; microphone controls are hidden and no speech
credentials are required. The retained compatibility path can use Flask's Baidu ASR/TTS adapter
when explicitly enabled. Configure `BAIDU_ASR_API_KEY`, `BAIDU_ASR_SECRET_KEY`,
`BAIDU_TTS_API_KEY`, and `BAIDU_TTS_SECRET_KEY` only in the Windows process environment. Do not
place credentials or WiFi passwords in `wxapp/` or `/sdcard/main.py`. Full setup and hardware
acceptance gates are in `docs/wechat-mini-program-setup.md`.

The browser's text query also has an optional DeepSeek fallback. Existing local rules are
evaluated first; DeepSeek is called only when the wording is not recognized locally. Query
responses can use the current cart and device state, while cart deletion, clearing, and checkout
always require an explicit confirmation in the browser. Configure the provider only in the
Windows process environment:

```powershell
$env:DEEPSEEK_API_KEY = "your-deepseek-api-key"
$env:DEEPSEEK_MODEL = "deepseek-chat"
$env:DEEPSEEK_TIMEOUT_SECONDS = "8"
python app.py
```

The key must not be placed in `static/`, `templates/`, `wxapp/`, or `/sdcard/main.py`. If the
provider is not configured or temporarily unavailable, the original local query behavior remains
available.
