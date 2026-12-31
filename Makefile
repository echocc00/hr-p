# ============================================================================
# hr-p 开发命令别名（现行 Django 栈）
#
#   make setup     准备本地依赖（cd django && uv sync）
#   make dev       起本地开发服务器（http://127.0.0.1:8000/）
#   make test      跑 Django 全量测试（pytest）
#   make check     配置检查 + 迁移漂移检查
#   make verify    跑 5 个隔离金路径验收脚本（不碰 django/db.sqlite3）
#
# 旧 FastAPI + Vue 栈已从 main 移除，冻结于 tag v0.1.0-fastapiadmin-maintenance
# 与分支 maintenance/fastapiadmin，不再提供 make 目标。
# ============================================================================

SHELL := /bin/bash
DJANGO_DIR := django
MANAGE := uv run python manage.py

.DEFAULT_GOAL := help

.PHONY: help setup dev shell migrate seed migrate-new collect test check \
        lint typecheck format verify clean

help: ## 显示可用命令
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

# ---------- 环境准备 ----------
setup: ## 准备本地依赖（uv sync）
	@cd $(DJANGO_DIR) && uv sync

# ---------- 本地运行 ----------
dev: ## 起本地开发服务器（127.0.0.1:8000）
	@cd $(DJANGO_DIR) && $(MANAGE) runserver 8000

shell: ## 进入 Django shell
	@cd $(DJANGO_DIR) && $(MANAGE) shell

# ---------- 数据库 ----------
migrate: ## 应用数据库迁移
	@cd $(DJANGO_DIR) && $(MANAGE) migrate

seed: ## 写入本地演示种子（幂等）
	@cd $(DJANGO_DIR) && $(MANAGE) seed_demo

migrate-new: ## 生成迁移（需指定 app label，如 make migrate-new app=cases）
	@cd $(DJANGO_DIR) && $(MANAGE) makemigrations $(app)

# ---------- 测试与质量 ----------
collect: ## 只收集测试用例（验证依赖是否装对，不跑全量）
	@cd $(DJANGO_DIR) && uv run pytest --collect-only -q

test: ## 跑 Django 全量测试（pytest）
	@cd $(DJANGO_DIR) && uv run pytest -q

check: ## Django check + 迁移漂移检查（test settings）
	@cd $(DJANGO_DIR) && DJANGO_SETTINGS_MODULE=config.settings.test $(MANAGE) check
	@cd $(DJANGO_DIR) && DJANGO_SETTINGS_MODULE=config.settings.test $(MANAGE) makemigrations --check --dry-run

lint: ## ruff 检查 + 格式校验（不改文件）
	@cd $(DJANGO_DIR) && uv run ruff check --no-fix .
	@cd $(DJANGO_DIR) && uv run ruff format --check .

typecheck: ## mypy 类型检查
	@cd $(DJANGO_DIR) && uv run mypy hrp config

format: ## ruff 自动修复 + 格式化
	@cd $(DJANGO_DIR) && uv run ruff check --fix .
	@cd $(DJANGO_DIR) && uv run ruff format .

verify: ## 跑 5 个隔离金路径验收脚本（在仓库根目录执行）
	@for s in verify_django_skeleton_flow.sh verify_firstcall_chain_flow.sh \
	          verify_lead_mining_flow.sh verify_outreach_flow.sh verify_outreach_lookup_flow.sh; do \
		echo "== scripts/$$s"; \
		bash scripts/$$s || exit $$?; \
	done

clean: ## 清理本地产物（缓存、覆盖率）
	@rm -rf $(DJANGO_DIR)/.pytest_cache $(DJANGO_DIR)/.ruff_cache $(DJANGO_DIR)/.coverage $(DJANGO_DIR)/htmlcov $(DJANGO_DIR)/.mypy_cache
