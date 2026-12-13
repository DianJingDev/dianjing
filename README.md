# 点景 DianJing

自托管 VR 全景作品管理与观看平台。早期服务器版（v0.1）公开源码：多场景作品、分组、热点、背景音乐、观看密码、分享链接与对外主页。

## 组成

- `vr_app.py` — Python 后端（标准库 HTTP 服务，图片处理可选 Pillow / numpy）
- `index.html` — 管理门户
- `view.html` — 全景观看页
- `home.html` — 对外主页

## 运行

```bash
export DIANJING_PASSWORD_HASH=$(python3 -c "import hashlib;print(hashlib.sha256(b'your-password').hexdigest())")
export DIANJING_DATA_DIR=./data
export DIANJING_ROOT=./public
python3 vr_app.py 10001
```

可选环境变量：`DIANJING_LLM_URL`（OpenAI 兼容的 chat completions 地址，AI 助手功能用；令牌放数据目录 `ai-token.txt`，不要提交到仓库）。

分享链接域名在代码中为 `https://example.com` 占位，部署时替换为自己的域名。

## 说明

本仓库只含代码，不含任何作品、用户数据或密钥。运行产生的数据目录、上传文件与令牌文件已在 `.gitignore` 中排除。
