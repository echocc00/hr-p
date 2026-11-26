/**
 * 角色化菜单 —— 员工与管理员的分岔（前端行为守护）
 *
 * 覆盖三件事：
 *
 * 1. **员工角色的菜单不含管理后台壳层**：`mergeShellRoutesIntoMenu(list, { isEmployee: true })`
 *    不再注入 `/home` 与 `/dashboard`（普通员工只看见「辅导工作台」）。
 * 2. **员工落地路径**：菜单里有「我的工作台」页 → 落在 `/coach/workbench`；
 *    没有（管理员没把该页分给这个员工）→ 回退到**首个可用菜单**，
 *    绝不指向未注册路由（那会是一片空白页）。
 * 3. **管理员对照（防止改坏管理员）**：管理员角色的菜单**仍含** `/home` 与 `/dashboard`，
 *    落地路径**仍是** `/home`。
 *
 * 员工 / 管理员的判据**必须与已上线的发布闸门同口径**：
 * 超管，或持启用中（status=0）的 ADMIN / SUPER_ADMIN 角色 → 管理员；其余 → 员工。
 *
 * （工作台**页面**的守护在同目录的 `module-coach-workbench-view.spec.ts` ——
 *  单独成文件是因为页面视图文件在实现之前不存在，字面量动态导入会在**转换期**
 *  让整个文件收集失败，把上面三条的断言级红信号一起吃掉。）
 */
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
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
//（与 route-invariants.spec.ts 同款做法）。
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

import { mergeShellRoutesIntoMenu } from "@/router/MenuProcessor";
import * as routerIndex from "@/router";
import { useMenuStore } from "@/store/modules/menu.store";
import { useUserStore } from "@/store/modules/user.store";

/**
 * 员工落地路径（与 `router/index.ts` 的 `EMPLOYEE_HOME_PATH` 逐字一致）
 *
 * 这里写字面量而不是直接 import 常量：红态下该常量还不存在，
 * 直接 import 会让整个测试文件在**加载期**就抛「没有该导出」——
 * 那样看不到「哪一条断言红了」，红态就失去了诊断价值。
 * 末尾另有一条断言把底座常量与这个字面量钉在一起。
 */
const EMPLOYEE_HOME_PATH = "/coach/workbench";

/** 管理员落地路径（底座既有常量，逐字不变） */
const HOME_PAGE_PATH = "/home";

/** 员工菜单：只有「辅导工作台」目录 + 「我的工作台」页（后端菜单树驱动） */
const EMPLOYEE_MENU: AppRouteRecord[] = [
  {
    path: "/coach",
    name: "Coach",
    meta: { title: "辅导工作台" },
    children: [
      { path: "/coach/workbench", name: "CoachWorkbench", meta: { title: "我的工作台" } },
    ],
  },
];

/** 员工菜单（管理员没把「我的工作台」分给他）→ 落地路径必须回退到首个可用菜单 */
const EMPLOYEE_MENU_WITHOUT_WORKBENCH: AppRouteRecord[] = [
  {
    path: "/coach",
    name: "Coach",
    meta: { title: "辅导工作台" },
    children: [
      { path: "/coach/case", name: "CoachCase", meta: { title: "案件列表" } },
    ],
  },
];

/** 管理员菜单：业务菜单 + 管理后台入口 */
const ADMIN_MENU: AppRouteRecord[] = [
  {
    path: "/coach",
    name: "Coach",
    meta: { title: "辅导工作台" },
    children: [
      { path: "/coach/workbench", name: "CoachWorkbench", meta: { title: "我的工作台" } },
      { path: "/coach/case", name: "CoachCase", meta: { title: "案件列表" } },
    ],
  },
  { path: "/system/user", name: "SystemUser", meta: { title: "用户管理" } },
];

/**
 * `mergeShellRoutesIntoMenu` 的**新**签名（红态下底座还是单参版本）
 *
 * 用一次类型断言把「底座签名」与「本用例期望的签名」隔开：
 * 这样红态与绿态下 `pnpm ts:check` 都能过，红的信号只来自断言本身。
 */
type MergeShell = (list: AppRouteRecord[], options?: { isEmployee?: boolean }) => AppRouteRecord[];
const merge = mergeShellRoutesIntoMenu as unknown as MergeShell;

/** 递归收集菜单树里的全部路径 */
function collectPaths(menuList: AppRouteRecord[]): string[] {
  const out: string[] = [];
  const walk = (items: AppRouteRecord[]): void => {
    for (const item of items) {
      if (item.path) out.push(item.path);
      if (item.children?.length) walk(item.children);
    }
  };
  walk(menuList);
  return out;
}

/** 把当前登录人设成「员工」（非超管 + 没有启用中的管理员角色） */
function actAsEmployee(): void {
  const userStore = useUserStore();
  userStore.info = {
    is_superuser: false,
    roles: [{ id: 9, name: "普通员工", code: "USER", status: 0 }],
  };
}

/** 把当前登录人设成「管理员」（超管） */
function actAsAdmin(): void {
  const userStore = useUserStore();
  userStore.info = {
    is_superuser: true,
    roles: [{ id: 1, name: "超级管理员", code: "SUPER_ADMIN", status: 0 }],
  };
}

describe("角色化菜单 —— 员工与管理员的分岔", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.clearAllMocks();
  });

  it("员工角色的菜单不含 /home 与 /dashboard", () => {
    const merged = merge(EMPLOYEE_MENU, { isEmployee: true });

    expect(merged.map((m) => m.path)).not.toContain("/home");
    expect(merged.map((m) => m.path)).not.toContain("/dashboard");
  });

  it("员工落地路径：菜单里有工作台页时是 /coach/workbench", () => {
    actAsEmployee();

    const menuStore = useMenuStore();
    menuStore.setMenuList(EMPLOYEE_MENU);

    expect(menuStore.getHomePath()).toBe(EMPLOYEE_HOME_PATH);
  });

  it("员工落地路径：菜单里没有工作台页时回退到首个可用菜单（不得指向未注册路由）", () => {
    actAsEmployee();

    const menuStore = useMenuStore();
    menuStore.setMenuList(EMPLOYEE_MENU_WITHOUT_WORKBENCH);

    const home = menuStore.getHomePath();
    expect(home).toBe("/coach/case");
    // 回退值必须是**已注册**的路由 → 不得是空白页
    expect(collectPaths(menuStore.menuList)).toContain(home);
    expect(home).not.toBe(EMPLOYEE_HOME_PATH);
  });

  it("管理员角色的菜单与落地路径不变（防止改坏管理员）", () => {
    actAsAdmin();

    const merged = merge(ADMIN_MENU, { isEmployee: false });
    expect(merged.map((m) => m.path)).toContain("/home");
    expect(merged.map((m) => m.path)).toContain("/dashboard");

    const menuStore = useMenuStore();
    menuStore.setMenuList(ADMIN_MENU);
    expect(menuStore.getHomePath()).toBe(HOME_PAGE_PATH);
  });

  /**
   * F1 的「启用中（status === 0）」子句 —— 与后端发布闸门逐字同口径。
   *
   * 后端 `rubric/service.py:120` 判 `RoleModel.status == 0`：
   * **停用**的 ADMIN 角色不算管理员（不能发布方法论）。
   * 前端若漏掉这个子句 → 后端判「你不是管理员」、前端判「你是管理员」
   * → 出现 F1 要防的那种互相矛盾身份（一边给管理后台壳层，一边被拒发布）。
   */
  it("持停用(status=1)的 ADMIN 角色 → 员工（与发布闸门同口径）", () => {
    const userStore = useUserStore();
    userStore.info = {
      is_superuser: false,
      roles: [{ id: 2, name: "停用管理员", code: "ADMIN", status: 1 }],
    };

    const merged = merge(EMPLOYEE_MENU, { isEmployee: true });
    expect(merged.map((m) => m.path)).not.toContain("/home");

    const menuStore = useMenuStore();
    menuStore.setMenuList(EMPLOYEE_MENU);
    expect(menuStore.getHomePath()).toBe(EMPLOYEE_HOME_PATH);
  });

  /** F1 的「超管」子句 —— 超管不看角色列表（后端 `ensure_admin` 先判 `user.is_superuser`）。 */
  it("is_superuser=true 但 roles 为空 → 管理员（超管不看角色列表）", () => {
    const userStore = useUserStore();
    userStore.info = { is_superuser: true, roles: [] };

    const menuStore = useMenuStore();
    menuStore.setMenuList(ADMIN_MENU);
    expect(menuStore.getHomePath()).toBe(HOME_PAGE_PATH);
    expect(menuStore.menuList.map((m) => m.path)).toContain("/home");
    expect(menuStore.menuList.map((m) => m.path)).toContain("/dashboard");
  });

  it("底座导出的员工落地路径常量与用例一致（/coach/workbench，不是 /module_coach/workbench）", () => {
    expect((routerIndex as Record<string, unknown>).EMPLOYEE_HOME_PATH).toBe(EMPLOYEE_HOME_PATH);
  });
});
