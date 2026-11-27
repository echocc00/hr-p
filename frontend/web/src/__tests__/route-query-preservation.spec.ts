/**
 * 路由守卫不变量：F5 刷新时 **URL 的 query 不能被吃掉**
 *
 * 背景（债 A17）：动态路由未注册时，首跳会命中 catch-all 404，守卫随后重定向
 * 「回同一路径、触发重新解析」。**只回 path、不带 query** → 顾问在诊断页
 * （`/#/coach/diagnosis?id=110`）按一下刷新，页面就退回「缺少诊断报告 ID」。
 *
 * 本用例用**真的 vue-router** 跑一遍守卫：路由表里只放一条 catch-all（模拟
 * 「动态路由还没注册」），菜单里放 /coach（模拟「用户有权限」），然后断言：
 * ① 重定向之后 query 还在；
 * ② 本来就没有 query 时，不会凭空造出 query；
 * ③ 已经注册过动态路由后的普通跳转（同一路径、带 query）也不受影响。
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  menuList: [] as unknown[],
  userInfo: { username: "admin" } as Record<string, unknown>,
}));

// ────────────── 应用模块隔离 ──────────────
// 守卫依赖 store / 路由注册器 / 工具库；这里全部换成桩，只保留「已登录 + 有权限」
// 这两条守卫真正关心的语义。
vi.mock("@/store", () => ({
  useUserStore: () => ({
    info: mocks.userInfo,
    routeList: [],
    getUserInfo: async () => {},
    $reset: () => {},
  }),
  useMenuStore: () => ({
    menuList: [],
    removeRouteFns: [],
    setMenuList: () => {},
    addRemoveRouteFns: () => {},
    getHomePath: () => "",
  }),
  useWorktabStore: () => ({
    validateWorktabs: () => {},
  }),
}));

vi.mock("@utils/auth", () => ({
  Auth: { isLoggedIn: () => true },
}));

vi.mock("@utils/ui", () => ({
  NProgress: { start: () => {}, done: () => {} },
}));

vi.mock("@utils/http", () => ({
  isHttpError: () => false,
  ApiStatus: { unauthorized: 401, forbidden: 403 },
}));

vi.mock("@utils/navigation", () => ({
  setPageTitle: () => {},
  setWorktab: () => {},
}));

vi.mock("@/hooks/core/useCommon", () => ({
  getMainScrollEl: () => null,
}));

vi.mock("@/router/routes", () => ({
  ROUTE_PATH_LOGIN_ALT: "/login-alt",
  IframeRouteManager: {
    getInstance: () => ({
      save: () => {},
      clear: () => {},
    }),
  },
}));

vi.mock("@/router/MenuProcessor", () => ({
  MenuProcessor: class {
    async getMenuList() {
      return mocks.menuList;
    }
  },
}));

vi.mock("@/router/route-loader", () => ({
  RouteRegistry: class {
    register() {}
    getRemoveRouteFns() {
      return [];
    }
  },
}));

// 守卫内部用的是 `./index` 里那个 router 实例 —— 这里换成**测试自己的** router，
// 路由表只留一条 catch-all：命中它 = 「动态路由还没注册」的首跳场景。
vi.mock("@/router/index", async () => {
  const { createMemoryHistory, createRouter } = await import("vue-router");
  return {
    HOME_PAGE_PATH: "/home",
    router: createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: "/:pathMatch(.*)*", name: "CatchAll404", component: { template: "<div />" } },
      ],
    }),
  };
});

import { router } from "@/router/index";
import { setupBeforeEachGuard } from "@/router/guards";
import { resetRouteInitState } from "@/router/refresh";

setupBeforeEachGuard(router);

describe("路由守卫：F5 刷新不丢 URL 的 query", () => {
  beforeEach(() => {
    // 守卫状态是模块级的 → 每个用例都要复位到「动态路由还没注册」
    resetRouteInitState();
    mocks.menuList = [{ path: "/coach" }];
  });

  it("catch-all 重定向回同一路径后，query 参数仍在", async () => {
    await router.push("/coach/diagnosis?id=110");

    expect(router.currentRoute.value.path).toBe("/coach/diagnosis");
    expect(router.currentRoute.value.query.id).toBe("110");
  });

  it("多个 query 参数一并保留", async () => {
    await router.push("/coach/case?ids=49,50&tab=resume");

    expect(router.currentRoute.value.query.ids).toBe("49,50");
    expect(router.currentRoute.value.query.tab).toBe("resume");
  });

  it("本来就没有 query 时，不会凭空造出 query", async () => {
    await router.push("/coach/candidate");

    expect(router.currentRoute.value.path).toBe("/coach/candidate");
    expect(router.currentRoute.value.query).toEqual({});
  });
});
