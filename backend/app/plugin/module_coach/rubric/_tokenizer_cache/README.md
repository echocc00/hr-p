# tiktoken 编码表（vendored）

本目录里的文件是 **tiktoken 的 BPE 编码表**（OpenAI 公开编码表，非 PII，可入 Git）。

- 文件名 = `sha1(编码表下载 URL)` 的十六进制 —— 这是 tiktoken 自己的缓存命名规则
  （`tiktoken.load.read_file_cached` 用 `sha1(blobpath)` 当缓存文件名）。
  **不能改名**：改了名 tiktoken 就找不到它，转而去联网下载，测试与容器首次启动都要出网。
- 当前 vendored 的是 `cl100k_base`（配置项 `LLM_TOKENIZER_ENCODING` 的默认值）。

**为什么要 vendored**：方法论的装载预算（单次装载多少 token）依赖**真实**计数，
而 `tiktoken.get_encoding` 第一次调用就会去下载这张表（与文本长短无关）。
表随包走 → 计数完全离线，不受网络抖动影响，也不必在容器里额外挂载。

**怎么更新**（需要联网）：

```bash
TIKTOKEN_CACHE_DIR=<本目录> python -c "import tiktoken; tiktoken.get_encoding('cl100k_base')"
```

tiktoken 会把表按自己的命名规则落进本目录；确认内容无误后一并提交。
