<div align="center">

<img src="banner.png" alt="点景 DianJing · 一点即景" width="100%">

### 自托管 VR 全景作品管理与观看平台

**把全景图变成可分享的沉浸式作品 —— 一个 Python 文件，跑起整套全景平台。**

多场景漫游 · 交互热点 · 背景音乐 · 分享链接 · 观看密码 · 访问统计 · AI 助手

[![Python](https://img.shields.io/badge/Python-3.x-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Three.js](https://img.shields.io/badge/Three.js-WebGL-000000?style=flat-square&logo=threedotjs&logoColor=white)](https://threejs.org/)
[![Photo Sphere Viewer](https://img.shields.io/badge/Photo%20Sphere%20Viewer-360%C2%B0-7C3AED?style=flat-square&logo=webgl&logoColor=white)](https://photo-sphere-viewer.js.org/)
[![Self-Hosted](https://img.shields.io/badge/Self--Hosted-Single%20File-16A34A?style=flat-square&logo=serverfault&logoColor=white)](#-快速开始)
[![Zero Database](https://img.shields.io/badge/Database-Zero%20DB-F59E0B?style=flat-square&logo=json&logoColor=white)](#-技术栈)
[![License](https://img.shields.io/badge/License-Custom-DC2626?style=flat-square&logo=opensourceinitiative&logoColor=white)](#-安全与隐私)
[![GitHub Stars](https://img.shields.io/github/stars/xiao2940589693-dotcom/dianjing?style=flat-square&logo=github&logoColor=white&color=111827&label=Stars)](https://github.com/xiao2940589693-dotcom/dianjing/stargazers)
[![GitHub Forks](https://img.shields.io/github/forks/xiao2940589693-dotcom/dianjing?style=flat-square&logo=github&logoColor=white&color=374151&label=Forks)](https://github.com/xiao2940589693-dotcom/dianjing/forks)

`Python 3 标准库` · `Three.js` · `Photo Sphere Viewer` · `零数据库` · `单机自托管`

</div>

---

## 这是什么

点景是一个**自托管的 VR 全景平台**：上传 360° 全景图，组装成多场景作品，加上热点跳转、背景音乐和作品信息，生成一条分享链接发给客户——对方在手机或电脑浏览器里就能拖拽漫游、点热点穿行于场景之间，无需安装任何 App。

它为**个人创作者与小型工作室**而生：数据在自己服务器上，不依赖第三方平台、不被抽成、不限作品数。早期服务器版（v0.1）公开源码，核心后端只有一个 Python 文件，前端是三个 HTML 页面，部署简单到一条命令。

> 对标成熟全景平台（720 云一类）的核心体验，但把全部控制权留给部署者自己。

## 📸 界面预览

<div align="center">

<img src="screenshot.png" alt="点景 DianJing 主页 —— 一点即景，无限上传图片合成 VR 全景" width="420">

**点景主页 · 一点即景 —— 无限上传图片，合成 VR 全景**

</div>

## ✨ 功能一览

### 作品与场景
- **多场景作品**：一个作品包含多个全景场景，场景可新增、替换、排序、删除
- **交互热点**：在全景中打点，热点可跳转场景或弹出图文说明，支持热点配图
- **分组管理**：作品按项目/客户分组，回收站支持恢复与彻底删除
- **作品信息**：标题、封面、作者信息、Logo 水印（自动缩放处理）

### 观看体验
- **沉浸式观看页**：基于 Three.js + Photo Sphere Viewer，拖拽/缩放流畅，支持自动旋转
- **背景音乐**：作品级与场景级音乐，内置音乐库统一管理、批量应用
- **点赞与互动**：观看者可点赞，数据实时回流后台
- **对外主页**：独立的作品展示主页（`home.html`），把精选作品摆给客户看

### 分享与权限
- **分享链接**：每个作品生成专属分享链接（xlink），可随时撤销、重新生成
- **观看密码**：作品可设密码，解锁后才能观看，适合交付未公开项目
- **管理登录**：后台密码以 SHA-256 哈希存环境变量，会话持久化，重启不掉线

### 数据与智能
- **访问统计**：近 7 天访问趋势、单作品访问明细、设备类型识别、停留时长埋点
- **图片流水线**：上传自动归一化、生成预览图与静帧（Pillow / numpy 可选加速）
- **AI 助手**：接入任意 OpenAI 兼容接口，用自然语言查作品、生成分享链接、整理分组
- **文件通道**：带令牌的上传/下载通道，大文件分片上传，方便与本地工具互传素材

## 🧱 技术栈

| 层 | 技术 | 说明 |
|---|---|---|
| 后端 | Python 3 标准库 `ThreadingHTTPServer` | 零第三方依赖即可运行，单文件 `vr_app.py` |
| 数据 | JSON 文件（`state.json`）+ JSONL 事件日志 | 无需数据库，备份就是拷目录 |
| 图片处理 | Pillow / numpy（可选） | 预览图、静帧、Logo 缩放；缺失时自动降级 |
| 全景渲染 | Three.js + Photo Sphere Viewer | WebGL 渲染，自动旋转插件 |
| 前端 | 原生 HTML / CSS / JavaScript | 无构建步骤，改完刷新即生效 |
| AI | OpenAI 兼容 Chat Completions 接口 | 地址与令牌均由部署者自备 |

## 🏗️ 架构

```mermaid
flowchart LR
    subgraph 访客
        V[观看页 view.html]
        H[对外主页 home.html]
    end
    subgraph 管理者
        I[管理门户 index.html]
    end
    subgraph 服务器
        A[vr_app.py<br/>HTTP 服务 + REST API]
        S[(state.json<br/>作品 / 分组 / 音乐库)]
        E[(events.jsonl<br/>访问事件)]
        P[图片目录<br/>全景图 / 预览 / 静帧]
    end
    V -->|/vr/api/work/*| A
    H -->|/vr/api/showcase| A
    I -->|/vr/api/* 登录后| A
    A --> S
    A --> E
    A --> P
    A -.->|可选| LLM[OpenAI 兼容<br/>AI 接口]
```

**设计取舍**：单机、单文件、文件存储——为个人自托管优化到极致。没有数据库要维护，没有构建流水线要跑，一台小服务器（甚至家里的旧电脑）就能长期稳定运行；数据目录整体打包即完成备份与迁移。

## 🚀 快速开始

### 环境要求
- Python 3.8+
- （可选）`pip install Pillow numpy` —— 启用预览图/静帧生成

### 启动

```bash
git clone https://github.com/xiao2940589693-dotcom/dianjing.git
cd dianjing

# 设置管理密码（存哈希，不存明文）
export DIANJING_PASSWORD_HASH=$(python3 -c "import hashlib;print(hashlib.sha256(b'your-password').hexdigest())")

# 数据与静态文件目录（可省略，默认 ./data 与 ./public）
export DIANJING_DATA_DIR=./data
export DIANJING_ROOT=./public

python3 vr_app.py 10001
```

启动后访问 `http://localhost:10001` 进入管理门户，登录后即可创建第一个作品。

> 全景渲染依赖 Three.js 与 Photo Sphere Viewer 的静态库文件，部署时将它们放入静态目录的 `vr/lib/` 下（`three.module.js`、`psv-core.module.js`、`psv-autorotate.module.js`、`psv-core.css`）。

### 环境变量

| 变量 | 必填 | 说明 |
|---|---|---|
| `DIANJING_PASSWORD_HASH` | ✅ | 管理密码的 SHA-256 十六进制哈希 |
| `DIANJING_DATA_DIR` | | 数据目录（状态、事件、令牌），默认 `./data` |
| `DIANJING_ROOT` | | 静态文件根目录，默认 `./public` |
| `DIANJING_LLM_URL` | | AI 助手的 OpenAI 兼容接口地址；令牌放数据目录 `ai-token.txt` |

分享链接域名在代码中为 `https://example.com` 占位，部署时替换为自己的域名；生产环境建议置于反向代理（Nginx / Caddy / Cloudflare Tunnel）之后启用 HTTPS。

## 📡 API 速览

全部接口位于 `/vr/api/` 下，JSON 通信；管理类接口需登录会话，观看类接口公开或凭观看密码解锁。

| 接口 | 方法 | 用途 |
|---|---|---|
| `/vr/api/login` · `/vr/api/logout` | POST | 管理登录 / 退出 |
| `/vr/api/state` | GET | 后台全量状态（作品、分组、音乐库） |
| `/vr/api/showcase` | GET | 对外主页精选作品 |
| `/vr/api/work/<id>` | GET | 作品观看数据 |
| `/vr/api/work/create` · `update` · `delete` | POST | 作品增删改 |
| `/vr/api/scene/add` · `update` · `reorder` | POST | 场景管理 |
| `/vr/api/scene/hotspots` | POST | 热点编辑 |
| `/vr/api/work/xlink` | POST | 生成 / 撤销分享链接 |
| `/vr/api/work/<id>/unlock` | POST | 观看密码解锁 |
| `/vr/api/stats/7d` · `/vr/api/visits` | GET | 访问统计与明细 |
| `/vr/api/ai/chat` | POST | AI 助手对话 |

## 🗺️ 路线图

- [x] 多场景作品、分组与回收站
- [x] 热点跳转与图文热点
- [x] 背景音乐库与场景级音乐
- [x] 分享链接、观看密码、访问统计
- [x] AI 助手（OpenAI 兼容接口）
- [ ] 陀螺仪 / VR 眼镜模式
- [ ] 小行星开场动画
- [ ] 一键发布到静态托管（Cloudflare Pages 等）
- [ ] 作品导出为离线单文件包
- [ ] 多语言界面

## 🔒 安全与隐私

- 本仓库**只含代码**，不含任何作品、用户数据、密码或密钥
- 管理密码只以哈希形式经环境变量注入，绝不写入仓库
- 运行产生的数据目录、上传文件、令牌文件已在 `.gitignore` 中排除
- AI 接口令牌存放在数据目录的 `ai-token.txt`，请勿提交到版本库

## 📄 说明

点景 DianJing v0.1 —— 早期服务器版公开源码，由个人开发者持续迭代中。欢迎 Issue 与 PR；如需商用授权请先联系作者。

## 🙏 致谢

点景的全景观看体验站在开源社区的肩膀上，特别感谢：

- [**Photo Sphere Viewer**](https://photo-sphere-viewer.js.org/) —— 优秀的 360° 全景查看器，点景的沉浸式观看、自动旋转与热点交互均构建于其上
- [**Three.js**](https://threejs.org/) —— 强大的 WebGL 3D 引擎，为全景渲染提供底层支撑

也感谢每一位使用、反馈与 Star 点景的朋友，你们的支持是它持续迭代的动力。

## 💖 赞助与商用授权

如果点景对你有帮助，欢迎点一个 ⭐ Star 支持作者继续开发。

如需将点景用于商业用途（出售、付费交付、商业部署等），请先联系作者获取商用授权，未经授权不得商用。

<div align="center">

**点景 DianJing · 一点即景**

</div>
