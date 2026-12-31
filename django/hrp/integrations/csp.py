# ruff: noqa: RUF002
"""内容安全策略（CSP）中间件。

说明：
- `script-src 'self' 'unsafe-eval'`：Unfold 随包的 Alpine 构建用 `new Function`
  求值 `x-data`/`x-on` 表达式，无法去掉 `'unsafe-eval'`；但**不含 `'unsafe-inline'`**，
  因而内联脚本与 `javascript:` 链接均被浏览器拒绝，仍能防存储型 XSS。
- `style-src 'self' 'unsafe-inline'`：Alpine/Unfold 通过行内 style 属性做显隐与布局。
- 所有页面（工作台 / 管理后台 / allauth）统一下发，模板内联脚本已外置为静态文件。
"""

from __future__ import annotations

CSP_HEADER = "Content-Security-Policy"
CSP_POLICY = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-eval'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "object-src 'none'"
)


class ContentSecurityPolicyMiddleware:
    """为所有响应添加 Content-Security-Policy 响应头。"""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if CSP_HEADER not in response:
            response[CSP_HEADER] = CSP_POLICY
        return response
