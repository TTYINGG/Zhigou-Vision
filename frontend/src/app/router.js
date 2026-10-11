import { createRouter, createWebHistory } from "vue-router";
import { pages, homeFor, safeNext } from "@/app/navigation";
import { restoreSession, session } from "@/shared/api";
import Shell from "@/app/Shell.vue";
const views = Object.fromEntries(
  Object.entries(import.meta.glob("../features/**/*.vue")).map(([path, component]) => [
    path.split("/").at(-1),
    component,
  ]),
);
const routes = pages.map((page) => ({
  path: page.path,
  component: views[`${page.view}.vue`],
  meta: page,
}));
for (const base of ["shop", "manage"]) {
  const parent = pages.find((p) => p.path === `/${base}/orders`);
  routes.push({
    path: `/${base}/orders/:number`,
    component: views["OrderDetail.vue"],
    meta: {
      ...parent,
      title: "订单详情",
      parent: parent.path,
      parentTitle: parent.title,
    },
  });
}
const router = createRouter({
  history: createWebHistory(),
  scrollBehavior: () => ({ top: 0 }),
  routes: [
    { path: "/shop/task-demo", redirect: "/shop/task" },
    { path: "/guide", redirect: "/shop/guide" },
    { path: "/map", redirect: "/shop/map" },
    { path: "/map/edit", redirect: "/manage/map" },
    { path: "/knowledge", redirect: "/manage/knowledge" },
    { path: "/demo/rag", redirect: "/manage/rag" },
    { path: "/admin", redirect: "/manage/home" },
    { path: "/demo", redirect: "/" },
    {
      path: "/login",
      component: views["Login.vue"],
      meta: { public: true },
    },
    {
      path: "/",
      component: Shell,
      children: [
        ...routes,
        {
          path: "",
          component: views["NotFound.vue"],
          meta: { entry: true },
        },
        {
          path: ":pathMatch(.*)*",
          component: views["NotFound.vue"],
          meta: { title: "页面未找到" },
        },
      ],
    },
  ],
});
router.beforeEach(async (to) => {
  if (!session.ready) {
    try {
      await restoreSession();
    } catch {
      if (!to.meta.public) return "/login";
      return true;
    }
  }
  if (to.meta.public)
    return session.user ? safeNext(to.query.next, session.user.role) : true;
  if (!session.user) return { path: "/login", query: { next: to.fullPath } };
  if (to.meta.entry) return homeFor(session.user.role);
  if (to.meta.roles && !to.meta.roles.includes(session.user.role))
    return homeFor(session.user.role);
});
router.afterEach((to) => {
  document.title = `${to.query.operation ? "操作确认" : to.meta.title || "登录"} · 智购视界`;
});
window.addEventListener("session-expired", () =>
  router.replace({
    path: "/login",
    query: { next: router.currentRoute.value.fullPath },
  }),
);
export default router;
