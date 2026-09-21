import json
from pathlib import Path


ROOT = Path(__file__).parents[1]
WXAPP = ROOT / "wxapp"


def read(relative_path):
    return WXAPP.joinpath(relative_path).read_text(encoding="utf-8")


def test_mini_program_declares_complete_page_tree():
    config = json.loads(read("app.json"))
    assert config["pages"] == [
        "pages/home/index",
        "pages/catalog/index",
        "pages/cart/index",
        "pages/orders/index",
        "pages/order-detail/index",
        "pages/payment/index",
        "pages/member/index",
        "pages/member-edit/index",
        "pages/points-mall/index",
        "pages/settings/index",
        "pages/demo/index",
        "pages/payment-success/index",
        "pages/guide/index",
        "pages/store-map/index",
        "pages/merchant/index",
        "pages/merchant-products/index",
        "pages/knowledge/index",
        "pages/rag-demo/index",
        "pages/store-editor/index",
        "pages/merchant-gifts/index",
    ]
    for page in config["pages"]:
        for suffix in ("js", "json", "wxml", "wxss"):
            assert WXAPP.joinpath(f"{page}.{suffix}").is_file()


def test_consumer_home_payment_success_and_value_loop_are_exposed():
    config = json.loads(read("app.json"))
    home_source = read("pages/home/index.js")
    home_template = read("pages/home/index.wxml")
    success_source = read("pages/payment-success/index.js")
    success_template = read("pages/payment-success/index.wxml")
    member_template = read("pages/member/index.wxml")
    orders_template = read("pages/orders/index.wxml")
    payment_source = read("pages/payment/index.js")
    payment_template = read("pages/payment/index.wxml")
    mall_template = read("pages/points-mall/index.wxml")

    assert config["tabBar"]["list"][0]["pagePath"] == "pages/home/index"
    assert [item["text"] for item in config["tabBar"]["list"]] == ["首页", "智能购物", "订单", "我的"]
    for text in ("/api/state", "/api/products", "/api/member/summary", "startShopping", "cartPoints"):
        assert text in home_source
    for text in ("AI 视觉识别", "智能购物", "今日推荐", "当前积分", "积分商城", "deviceText"):
        assert text in home_template
    for text in ("points", "viewOrder", "continueShopping"):
        assert text in success_source
    for text in ("购物完成", "本次获得", "当前积分", "查看订单", "继续购物"):
        assert text in success_template
    for text in ("会员权益", "消费积分", "会员专享", "积分兑换"):
        assert text in member_template
    for text in ("order-items-preview", "order-points", "获得"):
        assert text in orders_template
    for text in ("getAmountBreakdown", "amountBreakdown", "payment-success/index"):
        assert text in payment_source
    for text in ("确认订单", "商品金额", "会员优惠", "积分抵扣", "实付金额", "checkout-items"):
        assert text in payment_template
    for text in ("redemption-success", "image_url", "剩余积分"):
        assert text in mall_template


def test_product_catalog_reuses_products_and_shared_cart_mutations():
    source = read("pages/catalog/index.js")
    template = read("pages/catalog/index.wxml")
    styles = read("pages/catalog/index.wxss")
    assert "pages/catalog/index" in json.loads(read("app.json"))["pages"]
    for text in (
        "/api/products",
        "/api/state",
        "/api/scan-event",
        "/api/cart/items/${productId}/decrement",
        "categoryFor",
        "updateSearch",
        "selectCategory",
        "applyFilter",
        "quantity",
    ):
        assert text in source
    for text in (
        "商品目录",
        "搜索商品名称",
        "现有智能购物车",
        "bindtap=\"adjustQuantity\"",
        "bindtap=\"openCart\"",
    ):
        assert text in template
    for text in ("全部", "数码", "食品", "饮料", "其他"):
        assert text in source
    for text in ("catalog-grid", "catalog-image", "category-tab", "quantity-control"):
        assert text in styles


def test_smart_cart_exposes_catalog_entry_and_recognition_recovery_actions():
    source = read("pages/cart/index.js")
    template = read("pages/cart/index.wxml")
    assert "openCatalog" in source
    assert "retryRecognition" in source
    assert 'bindtap="openCatalog"' in template
    assert 'bindtap="retryRecognition"' in template
    assert "从商品目录添加" in template
    assert "重新识别" in template


def test_mini_program_exposes_member_center_and_authentication():
    config = json.loads(read("app.json"))
    api_source = read("utils/api.js")
    member_source = read("pages/member/index.js")
    member_template = read("pages/member/index.wxml")
    editor_source = read("pages/member-edit/index.js")
    editor_template = read("pages/member-edit/index.wxml")

    assert "pages/member/index" in config["pages"]
    assert any(item["pagePath"] == "pages/member/index" for item in config["tabBar"]["list"])
    for text in (
        "AUTH_TOKEN_KEY",
        "getAuthToken",
        "setAuthToken",
        "clearAuthToken",
        "getAuthHeaders",
        '"X-User-Token"',
    ):
        assert text in api_source
    for text in (
        "/api/auth/me",
        "/api/auth/login",
        "/api/member/summary",
        "登录会员账号",
        "账号名或手机号",
        "注册并登录",
        "当前积分",
        "连接设置",
        "积分商城",
    ):
        assert text in member_source or text in member_template
    for text in (
        "/api/auth/me",
        "/api/auth/profile",
        "/api/auth/password",
        "/api/auth/account",
        "保存资料",
        "更新密码",
        "注销账号",
    ):
        assert text in editor_source or text in editor_template
    assert 'wx.navigateTo({ url: "/pages/member-edit/index" })' in member_source
    assert "profile-edit" not in member_template
    assert "password-edit" not in member_template
    assert "danger-outline-button" not in member_template


def test_points_mall_has_catalog_and_reuses_member_redemption_api():
    config = json.loads(read("app.json"))
    source = read("pages/points-mall/index.js")
    template = read("pages/points-mall/index.wxml")
    styles = read("pages/points-mall/index.wxss")
    assert "pages/points-mall/index" in config["pages"]
    for suffix in ("js", "json", "wxml", "wxss"):
        assert WXAPP.joinpath(f"pages/points-mall/index.{suffix}").is_file()
    for text in (
        "/api/member/summary",
        "/api/member/redeem",
        "精选礼品",
        "积分商城",
        "兑换记录",
        "确认兑换",
        "gift-grid",
        "pointsRule",
    ):
        assert text in source or text in template or text in styles
    assert 'wx.navigateTo({ url: "/pages/points-mall/index" })' in read("pages/member/index.js")
    assert "points_ledger" in source
    assert "积分明细" in template


def test_consumer_payment_and_order_detail_explain_points_benefit():
    payment_source = read("pages/payment/index.js")
    payment_template = read("pages/payment/index.wxml")
    payment_styles = read("pages/payment/index.wxss")
    detail_source = read("pages/order-detail/index.js")
    detail_template = read("pages/order-detail/index.wxml")
    assert "getPointsText" in payment_source
    assert "points_awarded" in payment_source
    assert "pointsText" in payment_template
    assert "points-benefit" in payment_styles
    assert "积分收益" in detail_template
    assert "pointsText" in detail_source


def test_member_action_buttons_center_their_labels_in_both_directions():
    styles = read("pages/member/index.wxss")
    assert ".full-button" in styles
    assert "display: flex" in styles
    assert "align-items: center" in styles
    assert "justify-content: center" in styles
    assert "text-align: center" in styles


def test_member_edit_page_is_registered_and_keeps_account_controls_out_of_home():
    config = json.loads(read("app.json"))
    editor = WXAPP / "pages/member-edit"
    assert "pages/member-edit/index" in config["pages"]
    for suffix in ("js", "json", "wxml", "wxss"):
        assert editor.joinpath(f"index.{suffix}").is_file()
    home_template = read("pages/member/index.wxml")
    editor_template = read("pages/member-edit/index.wxml")
    assert "修改个人信息" in home_template
    assert "/pages/member-edit/index" in read("pages/member/index.js")
    assert "昵称、手机号和登录密码" in home_template
    assert "保存资料" not in home_template
    assert "更新密码" not in home_template
    assert "注销账号" not in home_template
    for text in ("基本资料", "登录安全", "账号管理", "保存资料", "更新密码", "注销账号"):
        assert text in editor_template


def test_mini_program_has_a_nonempty_app_id_for_import():
    project = json.loads(read("project.config.json"))
    assert isinstance(project.get("appid"), str)
    assert project["appid"].strip()
    assert project["miniprogramRoot"] == "./"


def test_api_base_is_configurable_and_persisted():
    api_source = read("utils/api.js")
    settings_source = read("pages/settings/index.js")
    assert "apiBaseUrl" in api_source
    assert "wx.getStorageSync" in api_source
    assert "wx.setStorageSync" in api_source
    assert "http://127.0.0.1:5000" not in api_source
    assert "testConnection" in settings_source
    assert "/api/state" in settings_source


def test_mini_program_uses_server_backed_demo_payment_flow():
    cart_source = read("pages/cart/index.js")
    payment_source = read("pages/payment/index.js")
    payment_template = read("pages/payment/index.wxml")
    detail_source = read("pages/order-detail/index.js")
    detail_template = read("pages/order-detail/index.wxml")
    orders_template = read("pages/orders/index.wxml")

    assert "createCheckoutToken" in cart_source
    assert 'data: { checkout_token: checkoutToken }' in cart_source
    assert "pages/payment/index?orderNumber=" in cart_source

    assert "/api/orders/" in payment_source
    assert "/pay" in payment_source
    assert "payment_method" in payment_source
    assert "orderCache.putOrder" in payment_source
    assert "支付演示，不会产生真实扣款" in payment_template
    assert 'data-method="wechat_demo"' in payment_template
    assert 'data-method="alipay_demo"' in payment_template
    assert "paymentStage" in payment_source
    assert "正在确认支付结果" in payment_source
    assert "payment-progress" in payment_template
    assert "支付流水" in payment_template

    assert "continuePayment" in detail_source
    assert "pages/payment/index?orderNumber=" in detail_source
    assert "payment_status_display" in detail_template
    assert "payment_number" in detail_template
    assert "继续支付" in detail_template

    assert "payment_status_display" in orders_template
    assert "cancelOrder" in read("pages/orders/index.js")
    assert "/cancel" in read("pages/orders/index.js")
    assert "取消订单" in orders_template
    assert "cancelOrder" in payment_source
    assert "/cancel" in payment_source
    assert "取消订单" in payment_template
    assert "cancelOrder" in detail_source
    assert "/cancel" in detail_source
    assert "取消订单" in detail_template


def test_voice_checkout_navigates_directly_to_payment_page():
    cart_source = read("pages/cart/index.js")

    confirmation_start = cart_source.index("  sendVoiceConfirmation(confirmed) {")
    confirmation_end = cart_source.index("  confirmVoiceAction() {", confirmation_start)
    confirmation_source = cart_source[confirmation_start:confirmation_end]

    assert "reply.order" in confirmation_source
    assert "orderCache.putOrder(order)" in confirmation_source
    assert "pages/payment/index?orderNumber=" in confirmation_source
    assert "wx.navigateTo" in confirmation_source


def test_cart_page_polls_only_while_visible_and_exposes_mutations():
    source = read("pages/cart/index.js")
    template = read("pages/cart/index.wxml")
    for text in (
        "onShow",
        "onHide",
        "onUnload",
        "/api/state",
        "/api/video/status",
        "/api/video/latest?sequence=",
        "setTimeout",
        "/decrement",
        "/remove",
        "/api/checkout",
    ):
        assert text in source
    assert "setInterval" not in source
    assert "stateTimer" in source
    assert "videoTimer" in source
    assert "stateLoopInFlight" in source
    assert "videoStatusInFlight" in source
    assert "videoRequestPending" in source
    assert "videoGeneration" in source
    assert "stopPollingLoops" in source
    assert "stopVideoLoop" in source
    assert "handleVideoLoad" in source
    assert "mutationBusy" in source
    assert "disabled=\"{{mutationBusy}}\"" in template
    assert "bindtap=\"decrementItem\"" in template
    assert "bindtap=\"removeItem\"" in template
    assert "bindload=\"handleVideoLoad\"" in template
    assert "binderror=\"handleVideoError\"" in template


def test_cart_page_uses_serialized_timeout_loops_and_visibility_cleanup():
    source = read("pages/cart/index.js")
    template = read("pages/cart/index.wxml")

    assert "scheduleStateLoop" in source
    assert "scheduleVideoLoop" in source
    assert "clearTimeout(this.stateTimer)" in source
    assert "clearTimeout(this.videoTimer)" in source
    assert "this.visibilityToken += 1" in source
    assert "this.videoGeneration += 1" in source
    assert "this.loadVideoStatus({ immediate: true })" in source
    assert "this.refreshState({ immediate: true })" in source
    assert "delay = Math.min(Math.max(delay, 0), 4000)" in source
    assert "[250, 500, 1000, 2000, 4000]" in source
    assert "Promise.resolve(task())" in source
    assert "finally(() => {" in source
    assert "this.videoRequestPending = false" in source
    assert "this.loadedVideoSequence" in source
    assert "this.pendingVideoSequence" in source
    assert "this.pendingVideoGeneration" in source
    assert "api.requestBinary(" in source
    assert "`/api/video/latest?sequence=${requestedAfterSequence}&t=${Date.now()}`" in source
    assert "sequence=${videoStatus.sequence}" not in source
    assert 'data-generation="{{videoGenerationA}}"' in template
    assert 'data-generation="{{videoGenerationB}}"' in template
    assert source.count("generation !== this.pendingVideoGeneration") >= 2
    assert source.count("generation !== this.videoGeneration") >= 2
    assert "this.data.videoMode !== \"wifi\"" in source or "this.data.videoMode !== 'wifi'" in source
    assert "const VIDEO_DEFAULT_TARGET_FPS = 11;" in source
    assert "const VIDEO_MIN_FRAME_INTERVAL_MS = 50;" in source
    assert "pendingVideoCycleStartedAt" in source
    assert "getVideoFrameIntervalMs(targetFps)" in source
    assert "Math.round(1000 / fps)" in source
    assert "getVideoLoopDelay(cycleStartedAt, targetFps" in source
    assert "Math.max(0, frameIntervalMs - elapsed)" in source
    assert "getVideoLoopDelay(cycleStartedAt, videoStatus.targetFps)" in source
    assert (
        "getVideoLoopDelay(cycleStartedAt, this.latestVideoStatus.targetFps)"
        in source
    )
    assert "this.pendingVideoCycleStartedAt = 0" in source
    assert "connectionGeneration" in source
    assert "this.videoConnectionGeneration" in source
    assert "videoStatus.connectionGeneration !== this.videoConnectionGeneration" in source
    assert "this.loadedVideoSequence = 0" in source

    delay_function = source[
        source.index("function getVideoFrameIntervalMs"):
        source.index("function normalizeVideoStatus")
    ]
    assert "actualFps" not in delay_function
    assert "targetFps" in delay_function


def test_cart_video_double_buffers_frames_without_replacing_the_visible_image():
    source = read("pages/cart/index.js")
    template = read("pages/cart/index.wxml")
    styles = read("pages/cart/index.wxss")

    for field in (
        "videoUrlA",
        "videoUrlB",
        "videoSequenceA",
        "videoSequenceB",
        "videoGenerationA",
        "videoGenerationB",
        "activeVideoSlot",
    ):
        assert field in source
        assert field in template

    assert "pendingVideoSlot" in source

    assert 'data-slot="a"' in template
    assert 'data-slot="b"' in template
    assert template.count('class="video-frame video-buffer') == 2
    assert "video-buffer" in styles
    assert "position: absolute" in styles
    assert "top: 0" in styles
    assert "right: 0" in styles
    assert "bottom: 0" in styles
    assert "left: 0" in styles
    assert "inset: 0" not in styles
    assert "opacity: 0" in styles
    assert ".video-buffer.is-visible" in styles
    assert "opacity: 1" in styles

    wifi_request = source[
        source.index("  requestVideoFrame(videoStatus"):
        source.index("  applyVideoFailure(error) {")
    ]
    assert "videoUrl: nextUrl" not in wifi_request
    assert "pendingVideoSlot" in wifi_request

    load_handler = source[
        source.index("handleVideoLoad(event)"):
        source.index("handleVideoError(event)")
    ]
    assert "slot !== this.pendingVideoSlot" in load_handler
    assert "activeVideoSlot: slot" in load_handler


def test_orders_and_video_have_visible_states():
    orders_source = read("pages/orders/index.js")
    orders_template = read("pages/orders/index.wxml")
    orders_styles = read("pages/orders/index.wxss")
    cart_template = read("pages/cart/index.wxml")
    cart_styles = read("pages/cart/index.wxss")
    assert "/api/orders" in orders_source
    assert "loadOrders({ forceRefresh: true })" in orders_source
    assert "orderCache.getOrders()" in orders_source
    assert "orderCache.putOrders" in orders_source
    assert "bindtap=\"openOrderDetail\"" in orders_template
    assert "data-order-number=\"{{item.order_number}}\"" in orders_template
    assert 'class="order-tab {{activeFilter === \'all\' ? \'is-active\' : \'\'}}"' in orders_template
    assert "role=\"tab\"" in orders_template
    assert "bindtap=\"setOrderFilter\"" in orders_template
    assert "order-link" in orders_styles
    assert "grid-template-columns: minmax(0, 1fr) max-content" in orders_styles
    assert "width: 100%;" in orders_styles
    assert "box-sizing: border-box;" in orders_styles
    assert "white-space: nowrap" in orders_styles
    assert "text-overflow: ellipsis" in orders_styles
    inline_error_expr = '<text wx:if="{{error && orders.length}}" class="error-text error-line">{{error}}</text>'
    empty_error_expr = '<view wx:elif="{{error && !orders.length}}" class="empty-orders error-state">'
    empty_normal_expr = '<view wx:elif="{{!loading && !error && !orders.length}}" class="empty-orders">'
    assert inline_error_expr in orders_template
    assert empty_error_expr in orders_template
    assert empty_normal_expr in orders_template
    assert orders_template.index('wx:if="{{orders.length}}"') < orders_template.index('wx:elif="{{error && !orders.length}}"')
    assert orders_template.index('wx:elif="{{error && !orders.length}}"') < orders_template.index('wx:elif="{{!loading && !error && !orders.length}}"')
    assert "wx.showToast" in orders_source
    assert "videoUrl" in cart_template
    assert "videoError" in cart_template
    assert "videoStatusText" in cart_template
    assert "videoFpsText" in cart_template
    assert "empty-cart" in cart_template
    for text in (
        "智能购物车",
        "实时画面",
        "当前商品",
        "smart-flow-banner",
        "shopping-flow",
        "识别商品",
        "确认购物车",
        "完成结算",
        "flowStage",
        "flowHint",
        "商品进入画面后，系统会自动识别并加入购物车",
        "商品移出识别画面不会自动删除",
        "estimatedPointsText",
        "购物车还是空的",
        "立即结算",
        "智能查询",
        'class="system-status-line"',
        'class="video-summary',
        'class="checkout-bar"',
        "checkoutPointsText",
        "video-placeholder-title",
        "video-placeholder-note",
        "video-reconnect-button",
        "重新连接",
    ):
        assert text in cart_template
    assert "演示工具" not in cart_template
    assert "simulator-section" not in cart_template
    for text in (
        "SMART CART",
        "Vision Cart Console",
        "health-strip",
        "video-stage-meta",
        "video-stage-badge",
        "Current cart",
        "The cart is empty",
    ):
        assert text not in cart_template
    for text in (
        "system-status-line",
        "status-dot",
        "video-summary",
        "cart-section",
        "checkout-bar",
        "item-actions",
        "shopping-flow-step",
        "shopping-flow-line",
        "checkout-points",
    ):
        assert text in cart_styles
    assert "text-transform: uppercase" not in cart_styles


def test_cart_voice_confirmation_uses_full_width_message_and_centered_actions():
    styles = read("pages/cart/index.wxss")
    template = read("pages/cart/index.wxml")

    assert 'class="voice-confirmation"' in template
    assert ".voice-confirmation > .section-note" in styles
    assert "flex-direction: column" in styles
    assert "grid-template-columns: minmax(0, 1fr) minmax(0, 1fr)" in styles
    assert ".voice-confirmation-actions button" in styles
    assert "align-items: center" in styles
    assert "justify-content: center" in styles
    assert "height: 68rpx" in styles


def test_order_cache_limits_checkout_navigation_and_detail_fetch():
    cache_source = read("utils/order-cache.js")
    cart_source = read("pages/cart/index.js")
    detail_source = read("pages/order-detail/index.js")
    detail_template = read("pages/order-detail/index.wxml")
    detail_styles = read("pages/order-detail/index.wxss")
    detail_config = json.loads(read("pages/order-detail/index.json"))

    assert "20" in cache_source
    assert "5 * 60 * 1000" in cache_source or "300000" in cache_source
    for text in ("getOrders", "putOrders", "getOrder", "putOrder", "clearOrders"):
        assert text in cache_source

    assert 'require("../../utils/order-cache")' in cart_source
    assert "orderCache.putOrder" in cart_source
    assert "state.order" in cart_source
    assert "encodeURIComponent" in cart_source
    assert "pages/payment/index?orderNumber=" in cart_source
    assert "wx.navigateTo" in cart_source

    for text in (
        'require("../../utils/order-cache")',
        "orderCache.getOrder",
        "orderCache.putOrder",
        "orderCache.removeOrder",
        "api.request(`/api/orders/${encodeURIComponent(orderNumber)}`)",
        "/api/orders/",
        "encodeURIComponent",
        "ORDER_NOT_FOUND",
        "missing: true",
        "wx.navigateBack",
    ):
        assert text in detail_source
    assert "wx.request({" not in detail_source

    assert "order: cachedOrder || this.data.order" in detail_source
    assert 'if (error && error.code === "ORDER_NOT_FOUND")' in detail_source
    assert "orderCache.removeOrder(orderNumber);" in detail_source
    assert """this.setData({
            order: null,
            loading: false,
            error: "",
            missing: true,
          });""" in detail_source
    assert 'error: api.toUserMessage(error, "order")' in detail_source

    for text in (
        "loading",
        "error",
        "missing",
        "unit_price_display",
        "subtotal_display",
        "quantity",
        "total_display",
        "bindtap=\"goBack\"",
    ):
        assert text in detail_template

    inline_detail_error_expr = '<text wx:if="{{error}}" class="error-text detail-error">{{error}}</text>'
    full_page_error_expr = '<view wx:elif="{{error && !order}}" class="section empty-state">'
    order_branch_expr = '<block wx:elif="{{order}}">'
    assert inline_detail_error_expr in detail_template
    assert full_page_error_expr in detail_template
    assert order_branch_expr in detail_template
    assert detail_template.index(order_branch_expr) < detail_template.index(full_page_error_expr)
    assert 'wx:if="{{loading && !order}}"' in detail_template
    assert 'wx:elif="{{missing}}"' in detail_template

    assert "detail-section" in detail_styles
    assert "detail-error" in detail_styles
    assert "empty-state" in detail_styles
    assert detail_config["navigationBarTitleText"]
    assert detail_config["enablePullDownRefresh"] is True


def test_mini_program_does_not_store_hotspot_credentials():
    text_extensions = {".js", ".json", ".wxml", ".wxss", ".md", ".txt"}
    source = "\n".join(
        path.read_text(encoding="utf-8")
        for path in WXAPP.rglob("*")
        if path.is_file() and path.suffix.lower() in text_extensions
    )
    assert "PASSWORD" not in source
    assert "SSID" not in source


def test_api_request_preserves_error_metadata():
    source = read("utils/api.js")

    assert "error.code" in source
    assert "error.statusCode" in source
    assert "response.statusCode" in source
    assert "response.data.error_code" in source
    assert "requestError.code" in source


def test_api_request_maps_technical_errors_to_consumer_messages():
    source = read("utils/api.js")
    for text in (
        "toUserMessage",
        "USER_ERROR_FALLBACKS",
        "网络连接超时，请稍后重试",
        "服务暂时不可用，请稍后重试",
        "请先登录会员账号",
    ):
        assert text in source
    for page in ("home", "cart", "orders", "order-detail", "payment", "member", "member-edit", "points-mall", "settings", "demo"):
        assert "toUserMessage" in read(f"pages/{page}/index.js")


def test_real_device_binary_frame_request_uses_wx_request_arraybuffer():
    api_source = read("utils/api.js")
    cart_source = read("pages/cart/index.js")

    assert "function requestBinary(path, options = {})" in api_source
    assert 'responseType: "arraybuffer"' in api_source
    assert "statusCode: response.statusCode" in api_source
    assert "const headers = response.header || response.headers || {}" in api_source
    assert "headers," in api_source
    assert "requestBinary," in api_source

    assert "api.requestBinary(" in cart_source
    assert "`/api/video/latest?sequence=${requestedAfterSequence}" in cart_source
    assert "wx.arrayBufferToBase64" in cart_source
    assert "data:image/jpeg;base64," in cart_source
    assert "binaryResponse.statusCode === 204" in cart_source
    assert "binaryResponse.data.byteLength" in cart_source
    assert "api.buildUrl(`/api/video/latest?sequence=" not in cart_source


def test_real_device_frame_uses_response_sequence_and_decode_watchdog():
    source = read("pages/cart/index.js")

    assert 'const VIDEO_DECODE_TIMEOUT_MS = 1500;' in source
    assert 'getResponseHeader(binaryResponse.headers, "x-video-sequence")' in source
    assert "const frameSequence = normalizeFrameSequence(" in source
    assert "videoSequenceA: frameSequence" in source
    assert "videoSequenceB: frameSequence" in source
    assert "this.pendingVideoSequence = frameSequence" in source
    assert "startVideoDecodeWatchdog" in source
    assert "clearVideoDecodeWatchdog" in source
    assert "this.videoDecodeTimer = setTimeout" in source
    assert "VIDEO_DECODE_TIMEOUT_MS" in source
    assert 'message: "手机画面解码超时"' in source
    assert source.count("this.clearVideoDecodeWatchdog()") >= 4


def test_settings_page_exposes_video_controls_and_measured_status():
    source = read("pages/settings/index.js")
    template = read("pages/settings/index.wxml")
    styles = read("pages/settings/index.wxss")

    for text in (
        "/api/state",
        "/api/video/status",
        "/api/video/control",
        "videoEnabled",
        "targetFps",
        "measuredFps",
        "toggleVideoEnabled",
        "changeTargetFps",
    ):
        assert text in source
    assert "const DEFAULT_TARGET_FPS = 11;" in source

    for text in (
        "连接设置",
        "服务器地址",
        "保存地址",
        "测试连接",
        "WiFi 实时画面",
        "目标帧率",
        "10 FPS（稳定）",
        "11 FPS（推荐）",
        "12 FPS（高负载）",
        "设备详情",
        "USB 连接",
        "COM 端口",
        "WiFi 地址",
        "视频状态",
        "画面分辨率",
        "JPEG 大小",
        "丢帧统计",
        "协议错误",
        "bindchange=\"toggleVideoEnabled\"",
        "bindchange=\"changeTargetFps\"",
        "measuredFps",
        "videoStatusText",
    ):
        assert text in template
    assert 'value="11"' in template
    assert 'checked="{{targetFps === 11}}"' in template
    assert 'value="15"' not in template

    for field in (
        "wifiIpText",
        "resolutionText",
        "frameSizeText",
        "droppedFramesText",
        "protocolErrorsText",
    ):
        assert field in source
        assert field in template

    for text in ("control-row", "segmented-fps", "status-chip", "status-grid"):
        assert text in styles

    assert "payload.target_fps = value" in source
    assert "payload.value" not in source


def test_wxapp_has_no_setinterval_anywhere():
    source = "\n".join(
        path.read_text(encoding="utf-8")
        for path in WXAPP.rglob("*")
        if path.is_file() and path.suffix in {".js", ".wxml", ".wxss"}
    )
    assert "setInterval" not in source


def test_cart_page_keeps_consumer_controls_without_demo_simulator():
    source = read("pages/cart/index.js")
    template = read("pages/cart/index.wxml")
    api_source = read("utils/api.js")

    for text in (
        "/api/cart/clear",
        "getRecorderManager",
        "voiceReply",
        "voiceConfirmationToken",
        "confirmVoiceAction",
        "cancelVoiceAction",
    ):
        assert text in source
    assert "wx.uploadFile" in api_source
    for text in (
        'bindtap="clearCart"',
        'bindtap="startVoiceRecording"',
        'bindtap="submitVoiceText"',
    ):
        assert text in template
    assert 'wx:if="{{voiceConfirmationRequired}}"' in template
    assert 'wx.showModal({' in source
    assert 'title: "清空购物车"' in source
    assert 'content: "确定要清空当前购物车吗？清空后无法恢复。"' in source
    assert 'confirmText: "确定清空"' in source
    for text in (
        "/api/products",
        "/api/snapshot",
        "loadProducts",
        "sendEmptySnapshot",
        "simulator",
    ):
        assert text not in source
        assert text not in template


def test_consumer_empty_states_offer_recovery_actions():
    cart_template = read("pages/cart/index.wxml")
    cart_styles = read("pages/cart/index.wxss")
    orders_template = read("pages/orders/index.wxml")
    orders_source = read("pages/orders/index.js")
    mall_template = read("pages/points-mall/index.wxml")
    mall_styles = read("pages/points-mall/index.wxss")
    for text in ("购物车还是空的", "empty-cart-icon"):
        assert text in cart_template or text in cart_styles
    assert "empty-cart-button" not in cart_template
    for text in ("重新加载", "完成一次智能购物后", "empty-state-button"):
        assert text in orders_template or text in orders_source
    assert "reloadOrders" in orders_source
    for text in ("暂时没有可兑换礼品", "新的礼品上架后", "mall-empty", "mall-empty-icon"):
        assert text in mall_template or text in mall_styles


def test_order_detail_and_points_summary_make_real_value_visible():
    detail_source = read("pages/order-detail/index.js")
    detail_template = read("pages/order-detail/index.wxml")
    detail_styles = read("pages/order-detail/index.wxss")
    mall_source = read("pages/points-mall/index.js")
    mall_template = read("pages/points-mall/index.wxml")
    mall_styles = read("pages/points-mall/index.wxss")
    for text in ("getAmountBreakdown", "amountBreakdown"):
        assert text in detail_source
    for text in ("订单完成", "商品金额", "优惠", "积分抵扣", "实付", "detail-amounts"):
        assert text in detail_template or text in detail_styles
    for text in ("getMonthlyPoints", "monthlyEarned", "monthlySpent", "change_points"):
        assert text in mall_source
    for text in ("本月获得", "本月使用", "monthly-points", "monthly-value"):
        assert text in mall_template or text in mall_styles


def test_demo_tools_are_gated_in_settings_and_use_snapshot_api():
    settings_source = read("pages/settings/index.js")
    settings_template = read("pages/settings/index.wxml")
    demo_source = read("pages/demo/index.js")
    demo_template = read("pages/demo/index.wxml")

    for text in (
        "smartCartDemoModeEnabled",
        "demoModeEnabled",
        "toggleDemoMode",
        "openDemoTools",
        'wx.navigateTo({ url: "/pages/demo/index" })',
    ):
        assert text in settings_source
    for text in (
        "演示与调试",
        "启用演示模式",
        'bindchange="toggleDemoMode"',
        'bindtap="openDemoTools"',
        'disabled="{{!demoModeEnabled}}"',
    ):
        assert text in settings_template

    for text in (
        'wx.getStorageSync("smartCartDemoModeEnabled")',
        "wx.navigateBack()",
        "/api/products",
        "/api/state",
        "/api/snapshot",
        "recognition_mode === \"vision\"",
        "buildSnapshotItems",
        "addProducts",
        "clearSnapshot",
    ):
        assert text in demo_source
    for text in (
        "模拟数据不会调用 CanMV",
        "快捷添加",
        "搜索商品名称、识别标签或 SKU",
        'bindtap="addProducts"',
        'bindtap="clearSnapshot"',
        "添加商品",
    ):
        assert text in demo_template


def test_demo_page_controls_fit_narrow_mini_program_viewports():
    styles = read("pages/demo/index.wxss")
    template = read("pages/demo/index.wxml")

    assert "grid-template-columns: minmax(0, 1fr) minmax(0, 1fr)" in styles
    assert ".quick-product" in styles
    assert "box-sizing: border-box" in styles
    assert "grid-template-columns: minmax(0, 1fr) 54rpx 44rpx 54rpx" in styles
    assert ".product-copy" in styles
    assert "padding-right: 12rpx" in styles
    assert ".action-bar" in styles
    assert ".clear-button" in styles
    assert "flex: 0 0 176rpx" in styles
    assert ".send-button" in styles
    assert "flex: 0 0 190rpx" in styles
    assert "white-space: nowrap" in styles
    assert '<view\n        class="quantity-button' in template
    assert '<button\n        class="quantity-button' not in template
    assert 'role="button"' in template
    assert ".quantity-button.is-disabled" in styles


def test_text_query_hides_microphone_controls_without_removing_voice_backend():
    browser_template = (ROOT / "templates/index.html").read_text(encoding="utf-8")
    browser_source = (ROOT / "static/app.js").read_text(encoding="utf-8")
    mini_template = read("pages/cart/index.wxml")
    mini_source = read("pages/cart/index.js")

    assert "智能查询" in browser_template
    assert "语音交互" not in browser_template
    assert 'id="voice-toggle"' in browser_template
    assert 'hidden aria-hidden="true" tabindex="-1"' in browser_template
    assert "语音助手" not in mini_template
    assert "智能查询" in mini_template
    assert mini_template.count('hidden="true"\n        aria-hidden="true"') == 2
    assert "可输入文字查询或操作指令" in mini_source

    send_text_start = mini_source.index("  sendVoiceText(text, options = {}) {")
    send_text_end = mini_source.index("  playVoiceReply(text", send_text_start)
    send_text_source = mini_source[send_text_start:send_text_end]
    assert "/api/voice/speak" in mini_source
    assert "playVoiceReply" not in send_text_source
    assert "/api/voice/speak" not in browser_source


def test_cart_page_exposes_device_and_video_health_details():
    source = read("pages/cart/index.js")
    template = read("pages/cart/index.wxml")

    for text in (
        "responsive",
        "inference_ok",
        "wifi_ip",
        "video_metrics",
        "state.mode",
        "state.message",
        "USB 备用画面",
        "isSystemOnline",
    ):
        assert text in source or text in template
    for text in (
        "inferenceText",
        "wifiIpText",
        "videoFpsText",
    ):
        assert text in template


def test_cart_video_failure_invalidates_stale_streaming_state():
    source = read("pages/cart/index.js")
    failure_handler = source[
        source.index("  applyVideoFailure(error) {"):
        source.index("handleVideoLoad(event)")
    ]

    assert "this.latestVideoStatus =" in failure_handler
    assert 'uiStage: "reconnecting"' in failure_handler
    assert "isSystemOnline(this.lastDeviceState, this.latestVideoStatus)" in failure_handler


def test_cart_video_empty_state_is_status_driven_and_retryable():
    source = read("pages/cart/index.js")
    styles = read("pages/cart/index.wxss")
    for text in ("getVideoPlaceholderCopy", "reconnectVideo", "videoPlaceholderTitle", "videoPlaceholderNote", "toUserMessage(error, \"video\")"):
        assert text in source
    for text in (".video-stage.is-empty", "aspect-ratio: auto", ".video-placeholder-icon", ".video-reconnect-button"):
        assert text in styles


def test_cart_page_invalidates_video_and_voice_work_after_lifecycle_changes():
    source = read("pages/cart/index.js")
    api_source = read("utils/api.js")

    for text in (
        "clearPendingVideoRequest",
        "voiceGeneration",
        "isVoiceActive",
        "generation === this.voiceGeneration",
        "x-voice-error-code",
        "response.header",
    ):
        assert text in source or text in api_source


def test_cart_page_restarts_inflight_loops_after_quick_hide_show():
    source = read("pages/cart/index.js")

    assert "this.stateLoopRestartPending = false" in source
    assert "this.videoLoopRestartPending = false" in source
    assert "if (this.stateLoopInFlight) {" in source
    assert "this.stateLoopRestartPending = true" in source
    assert "if (this.videoStatusInFlight) {" in source
    assert "this.videoLoopRestartPending = true" in source

    state_finally = source[
        source.index("this.stateLoopInFlight = false", source.index("refreshState(options")):
        source.index("loadVideoStatus(options")
    ]
    assert "if (this.stateLoopRestartPending)" in state_finally
    assert "this.scheduleStateLoop(0, this.visibilityToken)" in state_finally

    video_start = source.index("loadVideoStatus(options")
    video_finally = source[
        source.index("this.videoStatusInFlight = false", video_start):
        source.index("  applyState(state) {", video_start)
    ]
    assert "if (this.videoLoopRestartPending)" in video_finally
    assert (
        "this.scheduleVideoLoop(0, this.visibilityToken, this.videoGeneration)"
        in video_finally
    )
