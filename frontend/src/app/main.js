import { createApp } from "vue";
import App from "@/app/App.vue";
import router from "@/app/router";
import { bindConfirmationRouter } from "@/shared/confirmation";
import "@/app/style.css";
bindConfirmationRouter(router);
createApp(App).use(router).mount("#app");
