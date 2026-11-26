/**
 * 员工首次落地页（I-3）—— 路由守卫级行为守护
 *
 * 需求书 Review Focus 第 3 条：「员工角色的落地路径是 `/coach/workbench`」。
 *
 * 修复前的事实链（审查者实测）：登录后跳 `"/"` → 静态根 layout 的
 * `redirect: "/home"` → vue-router **先**应用 redirect、**再**跑 `beforeEach`
 * → 守卫收到的 `to.path` 是 `"/home"`；而 `/home` 是静态注册的演示仪表盘
 * （`views/dashboard/home/index.vue` 的占位数据）且属壳层路径（恒放行）
 * → 员工登录后第一眼看到的是演示仪表盘。
 *
 * 本文件**直接驱动真实的 `setupBeforeEachGuard`**（不是复制一份判定逻辑），
 * 用最小 vue-router 复现「根路径 → /home → 角色落地路径」的收敛过程。
 *
 * 覆盖四条必须成立的行为：
 * 1. 员工（有「我的工作台」页）→ 最终落 `/coach/workbench`；
 * 2. 员工（无该页）→ 落 F3 回退值（首个可用菜单），不得指向未注册路由；
 * 3. 员工（**完全无菜单**）→ `homePath` 为空 → **不改判**（保持 `/home`，不白屏）；
 * 4. 管理员 → 落 `/home`（逐字不变）；
 *    外加：**无死循环**（连续多次导航后落点稳定）。
 */
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import type { AppRouteRecord } from "@/types/router";

// jsdom 没有 matchMedia —— 应用配置（src/config/setting.ts）在**模块加载期**就读它，
// 故补桩必须早于任何 import（vi.hoisted 在 import 之前执行）。
vi.hoisted(() => {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: (query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }),
  });
});

// ────────────── 隔离应用模块图 ──────────────
// 静态路由（router/routes.ts）会 import 各视图与 Layout，这些 .vue 依赖构建期的
// 自动导入（unplugin-vue-components），单测环境无法求值 → 全部替换为桩
// （与 route-invariants.spec.ts 同款做法）。
vi.mock("@/layouts/index.vue", () => ({ default: { name: "AppLayout" } }));
vi.mock("@views/dashboard/workplace/index.vue", () => ({ default: { name: "DashboardWorkplace" } }));
vi.mock("@views/dashboard/analysis/index.vue", () => ({ default: { name: "DashboardAnalysis" } }));
vi.mock("@views/dashboard/home/index.vue", () => ({ default: { name: "DashboardHome" } }));
vi.mock("@views/redirect/index.vue", () => ({ default: { name: "RedirectView" } }));
vi.mock("@views/module_system/auth/login/index.vue", () => ({ default: { name: "LoginView" } }));
vi.mock("@views/exception/401/index.vue", () => ({ default: { name: "Exception401" } }));
vi.mock("@views/exception/403/index.vue", () => ({ default: { name: "Exception403" } }));
vi.mock("@views/exception/404/index.vue", () => ({ default: { name: "Exception404" } }));
vi.mock("@views/exception/500/index.vue", () => ({ default: { name: "Exception500" } }));
vi.mock("@views/fastlink/current/profile.vue", () => ({ default: { name: "FastlinkProfile" } }));
vi.mock("@views/fastlink/changelog/index.vue", () => ({ default: { name: "FastlinkChangelog" } }));
vi.mock("@views/fastlink/pricing/index.vue", () => ({ default: { name: "FastlinkPricing" } }));
vi.mock("@views/fastlink/tutorial/index.vue", () => ({ default: { name: "FastlinkTutorial" } }));
vi.mock("@views/fastlink/fachat/index.vue", () => ({ default: { name: "FastlinkFachat" } }));

import { setupBeforeEachGuard } from "@/router/guards";
import { refreshState } from "@/router/refresh";
import { useMenuStore } from "@/store/modules/menu.store";
import { useUserStore } from "@/store/modules/user.store";

/** 员工菜单：有「我的工作台」页 */
const EMPLOYEE_MENU: AppRouteRecord[] = [
  {
    path: "/coach",
    name: "Coach",
    meta: { title: "辅导工作台" },
    children: [{ path: "/coach/workbench", name: "CoachWorkbench", meta: { title: "我的工作台" } }],
  },
];

/** 员工菜单：管理员没把「我的工作台」分给他 → F3 回退到首个可用菜单 */
const EMPLOYEE_MENU_WITHOUT_WORKBENCH: AppRouteRecord[] = [
  {
    path: "/coach",
    name: "Coach",
    meta: { title: "辅导工作台" },
    children: [{ path: "/coach/case", name: "CoachCase", meta: { title: "案件列表" } }],
  },
];

/** 管理员菜单：业务菜单 + 管理后台入口 */
const ADMIN_MENU: AppRouteRecord[] = [
  {
    path: "/coach",
    name: "Coach",
    meta: { title: "辅导工作台" },
    children: [{ path: "/coach/workbench", name: "CoachWorkbench", meta: { title: "我的工作台" } }],
  },
  { path: "/system/user", name: "SystemUser", meta: { title: "用户管理" } },
];

/**
 * 最小路由表 —— 与底座静态路由同款：根路径 `redirect: "/home"`
 * （vue-router 先应用 record.redirect、再跑 beforeEach → 守卫看到的是 `/home`）
 */
function buildRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/", redirect: "/home" },
      { path: "/home", component: { template: "<div />" } },
      { path: "/coach/workbench", component: { template: "<div />" } },
      { path: "/coach/case", component: { template: "<div />" } },
    ],
  });
}

/** 员工身份（非超管 + 无启用中的管理员角色） */
function actAsEmployee(): void {
  useUserStore().info = {
    is_superuser: false,
    roles: [{ id: 9, name: "普通员工", code: "USER", status: 0 }],
  };
}

/** 管理员身份（超管） */
function actAsAdmin(): void {
  useUserStore().info = {
    is_superuser: true,
    roles: [{ id: 1, name: "超级管理员", code: "SUPER_ADMIN", status: 0 }],
  };
}

/**
 * 走一次真实的守卫导航，返回最终落点
 *
 * 前置状态 = 菜单**已合并**后的稳态（`guards.ts` 里 `handleDynamicRoutes`
 * 调 `setMenuList` 之后的状态）：`menuStore.homePath` 已知、
 * `refreshState.dynamicRoutesRegistered` 为真（动态路由已注册）。
 */
async function landOn(path = "/"): Promise<string> {
  const router = buildRouter();
  setupBeforeEachGuard(router);
  await router.push(path);
  await router.isReady();
  return router.currentRoute.value.path;
}

describe("员工首次落地页（守卫级）", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.clearAllMocks();
    // 登录态：Auth.isLoggedIn() 读 localStorage 的 access_token
    localStorage.setItem("remember_me", "true");
    localStorage.setItem("access_token", "it-role-home-token");
    // 模拟「动态路由已注册 + 菜单已合并」的稳态
    refreshState.dynamicRoutesRegistered = true;
    refreshState.pendingLoading = false;
    refreshState.routeInitFailed = false;
  });

  it("员工（有「我的工作台」页）→ 最终落 /coach/workbench，而不是演示仪表盘 /home", async () => {
    actAsEmployee();
    useMenuStore().setMenuList(EMPLOYEE_MENU);
    expect(useMenuStore().getHomePath()).toBe("/coach/workbench");

    expect(await landOn("/")).toBe("/coach/workbench");
  });

  it("员工（无该页）→ 落 F3 回退值（首个可用菜单），不得指向未注册路由", async () => {
    actAsEmployee();
    useMenuStore().setMenuList(EMPLOYEE_MENU_WITHOUT_WORKBENCH);
    expect(useMenuStore().getHomePath()).toBe("/coach/case");

    const landed = await landOn("/");
    expect(landed).toBe("/coach/case");
    // 回退值必须是**已注册**的路由 → 不得是空白页
    expect(["/coach/workbench", "/coach/case", "/home"]).toContain(landed);
    expect(landed).not.toBe("/home");
  });

  it("员工（完全无菜单）→ homePath 为空 → 不改判（保持 /home，不白屏）", async () => {
    actAsEmployee();
    useMenuStore().setMenuList([]);
    expect(useMenuStore().getHomePath()).toBe("");

    expect(await landOn("/")).toBe("/home");
  });

  it("管理员 → 落 /home（逐字不变），且菜单仍含 /home 与 /dashboard", async () => {
    actAsAdmin();
    useMenuStore().setMenuList(ADMIN_MENU);
    expect(useMenuStore().getHomePath()).toBe("/home");

    expect(await landOn("/")).toBe("/home");

    const paths = useMenuStore().menuList.map((m) => m.path);
    expect(paths).toContain("/home");
    expect(paths).toContain("/dashboard");
  });

  it("无死循环：连续多次导航后落点稳定（改判后 to.path === roleHome → 不再触发）", async () => {
    actAsEmployee();
    useMenuStore().setMenuList(EMPLOYEE_MENU);

    const router = buildRouter();
    setupBeforeEachGuard(router);

    await router.push("/");
    await router.isReady();
    const first = router.currentRoute.value.path;
    expect(first).toBe("/coach/workbench");

    // 再导航几次：落点必须稳定（不回到 /home，也不无限重定向）
    await router.push("/");
    await router.push("/home");
    await router.push("/");
    await router.isReady();

    expect(router.currentRoute.value.path).toBe("/coach/workbench");
  });
});
