const sessionPage=require('../../utils/session-page'),api=require('../../utils/api'),assets=require('../../utils/assets'),orderCache=require('../../utils/order-cache');
const STATE_LOOP_DELAY=3000,EMPTY_CART={items:[],item_count:0,total_cents:0,total_display:'¥0.00'};
const mutationPaths={decrement:'/decrement',remove:'/remove',add:'/add'};
const getBackoffDelay=n=>Math.min(15000,1000*2**Math.min(n,4));
const createCheckoutToken=()=>`wx-${Date.now().toString(36)}-${Math.random().toString(36).slice(2,12)}`;
Page(sessionPage.withSession({
 data:{cart:EMPTY_CART,loading:false,mutationBusy:false,statusText:'从目录选购或创建采购任务',checkoutPointsText:'',voiceText:'',voiceReply:'',voiceStatusText:'支持价格、订单和购物车操作查询',voiceBusy:false,voiceExpanded:false,voiceConfirmationToken:'',voiceConfirmationRequired:false,recording:false},
 onLoad(){this.visible=false;this.visibilityToken=0;this.voiceGeneration=0;this.stateBarrier=0;this.stateFailureCount=0;this.stateLoopInFlight=false;this.stateLoopRestartPending=false;this.pendingMutation=false;this.checkoutToken='';},
 onShow(){this.visible=true;this.visibilityToken++;this.voiceGeneration++;this.stopPollingLoops({bumpToken:false});const token=this.visibilityToken,session=api.getSessionContext();this.setData({loading:true,mutationBusy:Boolean(this.pendingMutation)});return this.refreshState({immediate:true}).finally(()=>{if(api.isSessionCurrent(session)&&this.isVisibleTokenActive(token))this.setData({loading:false});});},
 onHide(){this.visible=false;this.voiceGeneration++;this.stopVoiceRecording({submit:false});this.pauseVoiceReply();this.stopPollingLoops();this.setData({voiceBusy:false,recording:false,voiceConfirmationRequired:false,voiceConfirmationToken:''});},
 onUnload(){this.onHide();this.pauseVoiceReply({destroy:true});},
 onSessionReset(){this.pendingMutation=false;this.checkoutToken='';this.stateBarrier++;this.voiceGeneration++;this.stateLoopInFlight=false;this.stateLoopRestartPending=false;this.stopPollingLoops();this.stopVoiceRecording({submit:false});this.pauseVoiceReply({destroy:true});if(this.visible)this.onShow();},
 onPullDownRefresh(){return this.refreshState({immediate:true}).finally(()=>wx.stopPullDownRefresh());},
 isVisibleTokenActive(token){return this.visible&&token===this.visibilityToken;},
 isVoiceActive(generation){return this.visible&&generation===this.voiceGeneration;},
 stopPollingLoops(options={}){clearTimeout(this.stateTimer);this.stateTimer=null;if(options.bumpToken!==false)this.visibilityToken++;},
 scheduleStateLoop(delay=STATE_LOOP_DELAY,token=this.visibilityToken){clearTimeout(this.stateTimer);if(this.isVisibleTokenActive(token))this.stateTimer=setTimeout(()=>this.refreshState({token}),delay);},
 applyState(state){const source=state.cart||EMPTY_CART,cart={...source,items:(source.items||[]).map(item=>({...item,image_url:assets.productImage(item)}))};this.setData({cart,statusText:state.message||'购物车已更新',checkoutPointsText:cart.items.length?`预计获得 ${Math.max(1,Math.floor((Number(cart.total_cents||0)+500)/1000))} 分`:'结算后获得积分'});},
 showError(error,options={}){if(api.isAuthError(error)){this.stopPollingLoops();api.openMemberCenter();return;}const message=api.toUserMessage(error,'cart');this.setData({statusText:message});if(options.toast)wx.showToast({title:message,icon:'none'});},
 openCatalog(){wx.switchTab({url:'/pages/catalog/index'});},
 openTask(){wx.navigateTo({url:'/pages/task-assistant/index'});},
 openGuide(){wx.navigateTo({url:'/pages/guide/index'});},
 goBack(){wx.switchTab({url:'/pages/home/index'});},
 toggleVoice(){this.setData({voiceExpanded:!this.data.voiceExpanded});},
 incrementItem(e){return this.mutateItem(e.currentTarget.dataset.id,'add');},
  refreshState(options = {}) {
    const session = api.getSessionContext();
    const token = options.token || this.visibilityToken;
    if (!this.isVisibleTokenActive(token)) return Promise.resolve();
    if (this.stateLoopInFlight) {
      this.stateLoopRestartPending = true;
      return Promise.resolve();
    }
    if (this.data.mutationBusy) {
      if (!options.immediate) this.scheduleStateLoop(STATE_LOOP_DELAY, token);
      return Promise.resolve();
    }

    const barrier = this.stateBarrier;
    let nextDelay = STATE_LOOP_DELAY;
    const task = () => api.request("/api/state");

    this.stateLoopInFlight = true;
    return Promise.resolve(task())
      .then((state) => {if (!api.isSessionCurrent(session)) return;
        if (!this.isVisibleTokenActive(token)) return;
        if (barrier !== this.stateBarrier || this.data.mutationBusy) return;
        this.stateFailureCount = 0;
        this.applyState(state);
        nextDelay = STATE_LOOP_DELAY;
      })
      .catch((error) => {if (!api.isSessionCurrent(session)) return;
        if (!this.isVisibleTokenActive(token)) return;
        nextDelay = getBackoffDelay(this.stateFailureCount);
        this.stateFailureCount += 1;
        this.showError(error);
      })
      .finally(() => {if (!api.isSessionCurrent(session)) return;
        this.stateLoopInFlight = false;
        if (this.stateLoopRestartPending) {
          this.stateLoopRestartPending = false;
          if (this.visible) this.scheduleStateLoop(0, this.visibilityToken);
          return;
        }
        if (!this.isVisibleTokenActive(token)) return;
        this.scheduleStateLoop(nextDelay, token);
      });
  },

  clearCart() {
    const session = api.getSessionContext();
    const token=this.visibilityToken;
    if (!this.visible || this.data.mutationBusy) return Promise.resolve();
    if (!this.data.cart || !this.data.cart.items || !this.data.cart.items.length) {
      return Promise.resolve();
    }

    return new Promise((resolve) => {
      wx.showModal({
        title: "清空购物车",
        content: "确定要清空当前购物车吗？清空后无法恢复。",
        confirmText: "确定清空",
        cancelText: "取消",
        success: (result) => {if (!api.isSessionCurrent(session) || !this.isVisibleTokenActive(token) || this.data.mutationBusy) { resolve(); return; }
          if (!result.confirm) {
            resolve();
            return;
          }

          this.beginMutation();
          api.request("/api/cart/clear", {
            method: "POST",
            data: {},
            timeout: 5000,
          })
            .then((state) => { if (!api.isSessionCurrent(session) || !this.isVisibleTokenActive(token)) return; return this.applyState(state); })
            .catch((error) => { if (!api.isSessionCurrent(session) || !this.isVisibleTokenActive(token)) return; return this.showError(error, { toast: true }); })
            .finally(() => {
              if(api.isSessionCurrent(session))this.finishMutation();
              resolve();
            });
        },
        fail: () => resolve(),
      });
    });
  },

  updateVoiceText(event) {
    this.setData({ voiceText: event.detail.value || "" });
  },

  ensureRecorderManager() {
    if (this.recorderManager) return this.recorderManager;
    const manager = wx.getRecorderManager();
    manager.onStop((result) => {
      const shouldSubmit = this.recordingSubmit;
      this.recordingActive = false;
      if (!this.visible && !shouldSubmit) return;
      this.setData({ recording: false });
      if (!shouldSubmit) return;
      this.transcribeRecording(result && result.tempFilePath, this.voiceGeneration);
    });
    manager.onError((error) => {
      this.recordingActive = false;
      this.recordingSubmit = false;
      if (!this.visible) return;
      this.setData({
        recording: false,
        voiceStatusText: api.toUserMessage(error, "voice"),
      });
    });
    this.recorderManager = manager;
    return manager;
  },

  startVoiceRecording() {
    if (this.data.voiceBusy || this.recordingActive) return;
    try {
      const manager = this.ensureRecorderManager();
      this.recordingActive = true;
      this.recordingSubmit = true;
      this.setData({
        recording: true,
        voiceStatusText: "正在聆听，说完后请点击停止",
      });
      manager.start({
        duration: 60000,
        sampleRate: 16000,
        numberOfChannels: 1,
        encodeBitRate: 96000,
        format: "wav",
        frameSize: 50,
      });
    } catch (error) {
      this.recordingActive = false;
      this.recordingSubmit = false;
      this.setData({ recording: false, voiceStatusText: api.toUserMessage(error, "voice") });
    }
  },

  stopVoiceRecording(options = {}) {
    if (!this.recordingActive || !this.recorderManager) return;
    this.recordingSubmit = options.submit !== false;
    this.recordingActive = false;
    this.setData({ recording: false });
    try {
      this.recorderManager.stop();
    } catch (error) {
      this.recordingSubmit = false;
    }
  },

  transcribeRecording(filePath, generation = this.voiceGeneration) {
    const session = api.getSessionContext();
    if (!this.isVoiceActive(generation)) return Promise.resolve();
    if (!filePath) {
      this.setData({ voiceStatusText: "没有获取到录音" });
      return Promise.resolve();
    }
    this.setData({ voiceBusy: true, voiceStatusText: "正在识别语音" });
    return api.upload("/api/voice/transcribe", filePath, "audio")
      .then((payload) => {if (!api.isSessionCurrent(session)) return;
        if (!this.isVoiceActive(generation)) return null;
        const text = String(payload.text || "").trim();
        if (!text) throw new Error("语音服务没有返回文字");
        this.setData({ voiceText: text, voiceStatusText: "已识别语音指令" });
        return this.sendVoiceText(text, { keepBusy: true, generation });
      })
      .catch((error) => {if (!api.isSessionCurrent(session)) return;
        if (!this.isVoiceActive(generation)) return null;
        const message = api.toUserMessage(error, "voice");
        this.setData({ voiceStatusText: message });
        wx.showToast({ title: message, icon: "none" });
      })
      .finally(() => {if (!api.isSessionCurrent(session)) return;
        if (this.isVoiceActive(generation)) this.setData({ voiceBusy: false });
      });
  },

  submitVoiceText() {
    const text = String(this.data.voiceText || "").trim();
    if (!text) {
      wx.showToast({ title: "请输入文字指令", icon: "none" });
      return Promise.resolve();
    }
    return this.sendVoiceText(text, { generation: this.voiceGeneration });
  },

  sendVoiceText(text, options = {}) {
    const session = api.getSessionContext();
    const keepBusy = options.keepBusy === true;
    const generation = options.generation === undefined
      ? this.voiceGeneration
      : options.generation;
    if (!this.isVoiceActive(generation)) return Promise.resolve();
    if (!keepBusy && this.data.voiceBusy) return Promise.resolve();
    if (!keepBusy) this.setData({ voiceBusy: true });
    return api.request("/api/voice/command", {
      method: "POST",
      data: { text },
      timeout: 8000,
    })
      .then((reply) => {if (!api.isSessionCurrent(session)) return;
        if (!this.isVoiceActive(generation)) return null;
        this.setData({
          voiceReply: reply.text || "",
          voiceStatusText: reply.confirmation_required ? "请确认这项操作" : "文字指令已完成",
          voiceConfirmationToken: reply.confirmation_token || "",
          voiceConfirmationRequired: Boolean(
            reply.confirmation_required && reply.confirmation_token,
          ),
        });
        if (reply.state) this.applyState(reply.state);
        return null;
      })
      .catch((error) => {if (!api.isSessionCurrent(session)) return;
        if (!this.isVoiceActive(generation)) return null;
        const message = api.toUserMessage(error, "voice");
        this.setData({ voiceStatusText: message });
        wx.showToast({ title: message, icon: "none" });
      })
      .finally(() => {if (!api.isSessionCurrent(session)) return;
        if (!keepBusy && this.isVoiceActive(generation)) this.setData({ voiceBusy: false });
      });
  },

  sendVoiceConfirmation(confirmed) {
    const generation=this.voiceGeneration;
    const session = api.getSessionContext();
    const token = this.data.voiceConfirmationToken;
    if (!token || this.data.voiceBusy) return Promise.resolve();
    this.setData({ voiceBusy: true, voiceStatusText: confirmed ? "正在执行操作" : "正在取消操作" });
    return api.request("/api/voice/command", {
      method: "POST",
      data: {
        text: confirmed ? "确认" : "取消",
        confirmation_token: token,
        confirmed,
      },
      timeout: 8000,
    })
      .then((reply) => {if (!api.isSessionCurrent(session)) return;
        if (!this.isVoiceActive(generation)) return null;
        this.setData({
          voiceReply: reply.text || "",
          voiceStatusText: confirmed ? "操作已完成" : "操作已取消",
          voiceConfirmationToken: "",
          voiceConfirmationRequired: false,
        });
        if (reply.state) this.applyState(reply.state);
        const order = reply.order || (reply.state && reply.state.order);
        if (confirmed && order && order.order_number && order.payment_status === "pending") {
          orderCache.putOrder(order);
          wx.navigateTo({
            url: `/pages/payment/index?orderNumber=${encodeURIComponent(order.order_number)}`,
          });
        }
        return null;
      })
      .catch((error) => {if (!api.isSessionCurrent(session)) return;
        if (!this.isVoiceActive(generation)) return null;
        const message = api.toUserMessage(error, "voice");
        this.setData({ voiceStatusText: message });
        wx.showToast({ title: message, icon: "none" });
      })
      .finally(() => {if (!api.isSessionCurrent(session)) return;
        if (this.isVoiceActive(generation)) this.setData({ voiceBusy: false });
      });
  },

  confirmVoiceAction() {
    return this.sendVoiceConfirmation(true);
  },

  cancelVoiceAction() {
    return this.sendVoiceConfirmation(false);
  },

  playVoiceReply(text, generation = this.voiceGeneration) {
    const session = api.getSessionContext();
    if (!this.isVoiceActive(generation)) return Promise.resolve();
    if (!text) return Promise.resolve();
    const ensureAudio = () => {
      if (this.voiceAudioContext) return this.voiceAudioContext;
      const audio = wx.createInnerAudioContext();
      audio.obeyMuteSwitch = false;
      audio.onError(() => this.setData({ voiceStatusText: "回复文字已生成，暂时无法播放语音" }));
      this.voiceAudioContext = audio;
      return audio;
    };
    return api.download(`/api/voice/speak?text=${encodeURIComponent(text)}`)
      .then((filePath) => {if (!api.isSessionCurrent(session)) return;
        if (!this.isVoiceActive(generation)) return;
        const audio = ensureAudio();
        audio.src = filePath;
        audio.play();
      });
  },

  pauseVoiceReply(options = {}) {
    if (!this.voiceAudioContext) return;
    this.voiceAudioContext.pause();
    if (options.destroy) {
      this.voiceAudioContext.destroy();
      this.voiceAudioContext = null;
    }
  },

  decrementItem(event) {
    this.mutateItem(event.currentTarget.dataset.id, "decrement");
  },

  removeItem(event) {
    const session = api.getSessionContext();
    const token = this.visibilityToken;
    const productId = event.currentTarget.dataset.id;
    wx.showModal({
      title: "移除商品",
      content: "确定从购物车中移除这件商品吗？",
      success: (result) => {if (!api.isSessionCurrent(session) || !this.isVisibleTokenActive(token)) return;
        if (result.confirm) this.mutateItem(productId, "remove");
      },
    });
  },

  beginMutation() {
    this.pendingMutation = true;
    this.stateBarrier += 1;
    this.setData({ mutationBusy: true });
  },

  finishMutation() {
    this.pendingMutation = false;
    if (this.visible) this.setData({ mutationBusy: false });
    if (this.visible) this.scheduleStateLoop(STATE_LOOP_DELAY, this.visibilityToken);
  },

  mutateItem(productId, action) {
    const session = api.getSessionContext();
    const token=this.visibilityToken;
    if (!this.visible || this.data.mutationBusy || !mutationPaths[action]) return;
    this.beginMutation();
    api.request(`/api/cart/items/${productId}${mutationPaths[action]}`, {
      method: "POST",
      data: action === "decrement" ? { quantity: 1 } : {},
    })
      .then((state) => { if (!api.isSessionCurrent(session) || !this.isVisibleTokenActive(token)) return; return this.applyState(state); })
      .catch((error) => { if (!api.isSessionCurrent(session) || !this.isVisibleTokenActive(token)) return; return this.showError(error, { toast: true }); })
      .finally(() => { if (!api.isSessionCurrent(session)) return; return this.finishMutation(); });
  },

  checkout() {
    const session = api.getSessionContext();
    const token=this.visibilityToken;
    if (!this.visible || this.data.mutationBusy || !this.data.cart.items.length) return;
    if (!this.checkoutToken) this.checkoutToken = createCheckoutToken();
    const checkoutToken = this.checkoutToken;
    this.beginMutation();
    api.request("/api/checkout", {
      method: "POST",
      data: { checkout_token: checkoutToken },
    })
      .then((state) => {if (!api.isSessionCurrent(session)) return;
        if (state.order && state.order.order_number) {
          orderCache.putOrder(state.order);
          this.checkoutToken = "";
        }
        if(!this.isVisibleTokenActive(token))return;
        this.applyState(state);
        if (state.order && state.order.order_number) {
          wx.navigateTo({
            url: `/pages/payment/index?orderNumber=${encodeURIComponent(state.order.order_number)}`,
          });
          return;
        }
        wx.showToast({ title: "结算完成", icon: "success" });
      })
      .catch((error) => { if (!api.isSessionCurrent(session) || !this.isVisibleTokenActive(token)) return; return this.showError(error, { toast: true }); })
      .finally(() => { if (!api.isSessionCurrent(session)) return; return this.finishMutation(); });
  },
}));
