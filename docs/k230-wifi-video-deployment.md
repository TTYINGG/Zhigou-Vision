# K230 识别与 WiFi 视频部署

K230 的源码维护在 `device/main.py`。先在 CanMV IDE 中临时运行它，确认模型加载、摄像头检测、LCD 显示和串口输出正常；通过后再将同一脚本保存为开发板 `/sdcard/main.py`，重启并确认无需 IDE 即可自行运行。模型默认路径是 `/sdcard/examples/kmodel/yolov8n_224.kmodel`，设备需具备相应运行库。

关闭 CanMV IDE 和串口监视器，释放实际 COM 端口，再运行：

```powershell
.\launcher\start-hardware-com5.bat
```

启动器运行 Vue 网页 5173 端口和 FastAPI 8000 端口，数据库为 `smart_cart.db`，串口固定 COM5，默认波特率 115200。硬件模式监听局域网地址，方便微信小程序连接。识别事件通过 USB 串口传递。网页购物车须先绑定识别设备。后端仅应有一个硬件进程，避免 COM 端口或视频端口争用。

WiFi 视频是可选链路。未配置 WiFi 时，K230 会经 USB 串口传 JPEG 备用画面、识别事件和心跳；后端自动重连 COM5，Web 购物车和小程序在当前账号绑定设备后显示 USB 画面。若需更高帧率，将 `device/wifi_config.example.py` 的配置复制到设备私有的 `/sdcard/wifi_config.py`，填入真实 WiFi 凭据和电脑的局域网 IPv4；`VIDEO_PORT` 默认 8765。不要把私有配置文件提交到仓库。K230 主动连接电脑 TCP 8765 发送 JPEG 帧；视频状态由 `GET /api/video/status` 查看，最新帧可由 `GET /api/video/latest` 获取。WiFi 断开时自动回退 USB，识别事件始终以 USB 为准。

“连接识别购物车”只绑定当前登录会话与购物车，不负责打开 COM5。Web 和小程序即使登录同一账号，也是两个会话：一端占用后另一端显示“设备正由其他登录会话使用”，先释放才能切换。后台设备监控在被占用时也不显示其他会话的画面。服务重启后占用状态清空，需要重新绑定。

验收时分别检查：设备重启后 LCD 自动显示、串口心跳、网页设备绑定后的首次稳定识别加购、相同物体持续在镜头内不重复加购、移出再放入可再次加购，以及 WiFi 视频断开时 USB 识别继续工作。真机成功需要在实际硬件上观察；代码测试只能验证协议和后端处理逻辑。
