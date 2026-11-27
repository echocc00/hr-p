-- ============================================================================
-- 顾问角色补授 coach 工作权限（幂等）
--
-- **为什么需要这个脚本**：顾问能干活的前提是「页面菜单 + 按钮权限」**两者都有**：
--   - 只授页面 → 侧边栏只有「我的工作台」，案件列表 / 诊断工作台看不见（能看不能干）；
--   - 只授按钮 → 页面进去了，但建案件 / 传简历 / 跑诊断 / 记反馈全 403（code=10403）。
--
-- 新装的环境由 `backend/app/scripts/initialize.py` 自动完成（seed 级）。
-- 本脚本用于**已存在的库**（本地开发库 / 已部署环境）：seed 只在初始化时跑过一次，
-- 老库不会自动补上后来新增的页面菜单。
--
-- 幂等：重复执行不会重复插入（主键冲突即跳过）。
-- 不含管理员专属权限（删案件 / 方法论发布 / 版本对比 / 反馈候选查询）。
--
-- 用法：
--   psql -h 127.0.0.1 -U hrp -d hrp -f scripts/grant_coach_perms.sql
-- ============================================================================

BEGIN;

-- 顾问角色（普通用户）
INSERT INTO sys_role_menus (role_id, menu_id)
SELECT r.id, m.id
FROM sys_role r
CROSS JOIN sys_menu m
WHERE r.code = 'USER'
  -- coach 模块的目录 + 页面 + 按钮（目录行 permission 为空，按 route_path 认）
  AND (
        m.permission LIKE 'module_coach:%'
     OR m.route_path = '/coach'
     OR m.component_path LIKE 'module_coach/%'
  )
  -- 管理员专属的不给
  AND (
        m.permission IS NULL
     OR m.permission NOT IN (
            'module_coach:case:delete',
            'module_coach:rubric:query',
            'module_coach:rubric:detail',
            'module_coach:rubric:publish',
            'module_coach:rubric:diff',
            'module_coach:feedback:query'
        )
  )
ON CONFLICT (role_id, menu_id) DO NOTHING;

-- **收回**管理员专属权限（幂等）：
-- 早期 seed 的口径只「补不删」，老库里顾问可能还攥着方法论读权限等管理员专属串
-- （方法论是平台级资产，一线顾问读它没必要也不该）。
COMMIT;

BEGIN;

DELETE FROM sys_role_menus rm
USING sys_role r, sys_menu m
WHERE rm.role_id = r.id
  AND rm.menu_id = m.id
  AND r.code = 'USER'
  AND m.permission IN (
        'module_coach:case:delete',
        'module_coach:rubric:query',
        'module_coach:rubric:detail',
        'module_coach:rubric:publish',
        'module_coach:rubric:diff',
        'module_coach:feedback:query'
  );

COMMIT;

-- 核对：顾问角色现在应该能看到 coach 目录下的页面与按钮
-- SELECT m.id, m.title, m.type, m.permission
-- FROM sys_role_menus rm
-- JOIN sys_menu m ON m.id = rm.menu_id
-- JOIN sys_role r ON r.id = rm.role_id
-- WHERE r.code = 'USER' AND (m.permission LIKE 'module_coach:%' OR m.route_path = '/coach')
-- ORDER BY m.id;
