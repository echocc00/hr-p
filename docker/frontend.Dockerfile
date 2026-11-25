# ============================================================================
# hr-p 前端镜像（Vue 3 + Vite + Element Plus）
#
# 构建上下文 = frontend/web/，故 COPY 路径相对 frontend/web/。
#
# 两个阶段：
#   1) builder：node:22-alpine + pnpm 9.15.3（corepack 自带，零额外安装）
#   2) runtime：nginx:1.27-alpine 提供静态资源，并把 /api/ 反代到后端容器
#
# G5：镜像 tag 与包管理器版本都固定，不使用 latest / 浮动版本
# G2：容器内路径统一 POSIX 风格
# ============================================================================
FROM node:22-alpine AS builder

ARG PNPM_VERSION=9.15.3

ENV PNPM_HOME=/pnpm \
    PATH=/pnpm:$PATH \
    CI=true

WORKDIR /app

# corepack 随 Node 官方镜像分发，无需额外安装包管理器
RUN corepack enable && corepack prepare pnpm@${PNPM_VERSION} --activate \
 && pnpm --version

# ---------- 依赖层（先于源码，便于命中构建缓存）----------
COPY package.json pnpm-lock.yaml ./

# --node-linker=hoisted：生成扁平 node_modules（npm 风格）。
# 原因：pnpm 默认的「虚拟 store + 符号链接」会在镜像构建时于 overlayfs 上产生
# 数十万个小文件，实测构建耗时从数分钟劣化到 30 分钟以上；扁平布局显著更快，
# 产出的依赖版本与锁文件完全一致，不影响构建产物。
RUN pnpm install --frozen-lockfile --node-linker=hoisted

# ---------- 源码层 ----------
COPY . .

# 构建产物（vite build；类型检查由 make type-check / CI 单独执行）
RUN pnpm run build:prod \
 && test -f dist/index.html


# ============================================================================
# 运行阶段：nginx 托管静态资源 + 反向代理后端 API（同源，免 CORS）
# ============================================================================
FROM nginx:1.27-alpine AS runtime

LABEL org.opencontainers.image.title="hrp-frontend"
LABEL org.opencontainers.image.description="猎头 AI 辅导工作台前端"

# nginx 配置：
#   /     → SPA history 路由回退
#   /api/ → 反代到 compose 网络内的后端服务（backend:8001）
# 生产部署到 Linux 云主机时改为公网域名或内网地址即可，其余保持同构。
RUN cat > /etc/nginx/conf.d/default.conf <<'EOF'
server {
    listen 80;
    listen [::]:80;
    server_name _;

    root /usr/share/nginx/html;
    index index.html;

    # 静态资源长缓存
    location /assets/ {
        expires 7d;
        add_header Cache-Control "public";
    }

    # SPA history 模式回退
    location / {
        try_files $uri $uri/ /index.html;
    }

    # 后端 API 反代
    location /api/ {
        proxy_pass http://backend:8001;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_read_timeout 120s;
    }
}
EOF

COPY --from=builder /app/dist /usr/share/nginx/html

EXPOSE 80

HEALTHCHECK --interval=15s --timeout=5s --retries=5 \
  CMD wget -q --spider http://127.0.0.1/ || exit 1
