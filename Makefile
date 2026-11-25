# ============================================================================
# hr-p 开发命令别名
#
#   make setup     一键准备本地环境（脚本见 scripts/setup-local.sh）
#   make dev       起整套栈（PG + Redis + 后端 + 前端）
#   make test      跑后端 + 前端测试
#
# 约定：后续任务统一用这里的别名，不要各自另起命令名。
# ============================================================================

SHELL := /bin/bash
COMPOSE := docker compose -f docker/docker-compose.dev.yaml
BACKEND_DIR := backend
FRONTEND_DIR := frontend/web

.PHONY: help setup dev dev-backend dev-frontend up down restart ps logs build \
        migrate migrate-new collect test test-backend test-frontend \
        type-check lint clean

help: ## 显示可用命令
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

# ---------- 环境准备 ----------
setup: ## 一键准备本地环境
	@bash scripts/setup-local.sh

# ---------- 起栈 ----------
dev: up ## 起整套 compose 栈并打印状态
up: ## docker compose up -d
	@$(COMPOSE) up -d
	@$(COMPOSE) ps

dev-backend: ## 本机直跑后端（需要先起 PG + Redis）
	@cd $(BACKEND_DIR) && uv run main.py run --env=dev

dev-frontend: ## 本机直跑前端
	@cd $(FRONTEND_DIR) && pnpm dev

down: ## 停栈（保留数据卷）
	@$(COMPOSE) down

restart: ## 重启栈
	@$(COMPOSE) restart

ps: ## 查看栈状态
	@$(COMPOSE) ps

logs: ## 跟踪后端日志
	@$(COMPOSE) logs -f backend

build: ## 重新构建镜像
	@$(COMPOSE) build

# ---------- 数据库 ----------
migrate: ## 应用 alembic 迁移到 head（本机直连 PG）
	@cd $(BACKEND_DIR) && uv run alembic upgrade head

migrate-new: ## 生成 alembic 迁移（需写明 message）
	@cd $(BACKEND_DIR) && uv run main.py revision --env=dev --message "$(m)"

# ---------- 测试 ----------
collect: ## 只收集后端测试用例（验证依赖是否装对，不跑全量）
	@cd $(BACKEND_DIR) && uv run pytest --collect-only -q

test: test-backend test-frontend ## 跑后端 + 前端测试

test-backend: ## 后端 pytest
	@cd $(BACKEND_DIR) && uv run pytest

test-frontend: ## 前端 vitest
	@cd $(FRONTEND_DIR) && pnpm test

type-check: ## 前端类型检查
	@cd $(FRONTEND_DIR) && pnpm type-check

lint: ## 前端 lint
	@cd $(FRONTEND_DIR) && pnpm lint

clean: ## 清理本地产物
	@cd $(BACKEND_DIR) && uv run ruff check --fix . || true
	@cd $(FRONTEND_DIR) && pnpm clean || true
