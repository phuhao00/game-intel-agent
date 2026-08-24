# 游戏平台爬虫调研报告（2026-08 验证）

## 平台总览

| 平台 | platform 字段 | 主要数据源 | 状态 | 可采字段 |
|------|---------------|------------|------|----------|
| **Steam** | `steam` | Store API + appreviews + players | ✅ 已实现 | 游戏/价格/评分/在线/新闻(RSS) |
| **Epic** | `epic` | freeGamesPromotions + GraphQL | ✅ 已实现 | 游戏/价格 |
| **TapTap** | `taptap` | webapiv2 排行 + ld+json | ✅ 已实现 | 游戏/评分/排行/价格(可选) |
| **GOG** | `gog` | catalog.gog.com JSON | ✅ 已实现 | 游戏/价格/评分/标签 |
| **Xbox** | `xbox` | Game Pass SIGLS + displaycatalog | ✅ 已实现 | 游戏/价格/评分(若有) |
| **PlayStation** | `psn` | chihiro container JSON | ✅ 精简版 | 游戏/价格/评分（详情补拉） |
| **itch.io** | `itch` | 官方 RSS | ✅ 已实现 | 游戏元数据 + news（无公开目录价） |
| Nintendo eShop | — | — | ❌ 未做 | 反爬/地区令牌复杂 |
| WeGame / 好游快爆 | — | — | ❌ 未做 | 无稳定公开目录 API |

---

## Steam / Epic / TapTap

详见历史章节（端点仍有效）。要点：

- Steam：`appdetails` / `storesearch` / `appreviews` / players；robots 较宽松
- Epic：免费 REST + GraphQL `searchStore`；无 Key
- TapTap：`webapiv2` 被 robots 禁止，生产宜优先 `/app/{id}` + ld+json

---

## GOG（优先新增）

### 已验证端点（2026-08-24）

| 用途 | URL | 方法 |
|------|-----|------|
| 目录分页 | `https://catalog.gog.com/v1/catalog?limit=48&productType=in:game&countryCode=CN&locale=zh-Hans&currencyCode=CNY&order=desc:trending&page=1` | GET |
| 商品详情（备用） | `https://api.gog.com/products/{id}?expand=...` | GET |
| 旧版列表（备用） | `https://embed.gog.com/games/ajax/filtered?mediaType=game&page=` | GET |

**实测**：catalog 返回 200，含 title / price / genres / tags / reviewsRating / cover。

### robots / 合规

- 公开 JSON 目录为社区长期使用方式（GOG DB 等同款）
- **勿爬** `www.gog.com` HTML（Cloudflare）
- 建议 `DOWNLOAD_DELAY≥0.8`，勿全库狂扫

### Spider

`scrapy crawl gog -a limit=48 -a pages=1 -a country=CN -a currency=CNY`

---

## Xbox / Microsoft Store

### 已验证端点

| 用途 | URL | 方法 |
|------|-----|------|
| Game Pass ID 列表 | `https://catalog.gamepass.com/sigls/v2?id=29a81209-df6f-41fd-a528-2ae6b91f719c&language=zh-cn&market=CN` | GET |
| 商品详情+价格 | `https://displaycatalog.mp.microsoft.com/v7.0/products?bigIds=ID1,ID2&market=CN&languages=zh-CN&fieldsTemplate=Details` | GET |

**注意**：`reco-public.rec.mp.microsoft.com` 在部分网络 DNS 失败，故不以 reco 为入口。

### 合规

- Display Catalog / Game Pass SIGLS 为公开商店后端，无需登录
- 批量 `bigIds` 建议每批 ≤10，控制频率

### Spider

`scrapy crawl xbox -a limit=40 -a market=CN -a language=zh-CN`

---

## PlayStation Store（精简版）

### 已验证端点

| 用途 | URL | 方法 |
|------|-----|------|
| 本月上新 | `https://store.playstation.com/store/api/chihiro/00_09_000/container/us/en/999/STORE-MSF77008-NEWTHISMONTH?size=24&start=0` | GET |
| 全目录 | `.../STORE-MSF77008-ALLGAMES?size=&start=` | GET |
| 单品详情 | `.../container/{country}/{lang}/999/{productId}` | GET |

**实测**：chihiro 仍返回 JSON（含 links、default_sku.display_price、star_rating）。

### 限制（明确降级）

- 现代 GraphQL（`web.np.playstation.com`）需 `sha256Hash`，**本项目不逆向签名**
- `ALLGAMES` 排序偏旧款；默认用 `NEWTHISMONTH`
- 列表常无价格 → 默认 `fetch_details=1` 补拉

### Spider

`scrapy crawl psn -a mode=new -a limit=24 -a fetch_details=1`

---

## itch.io

### 官方文档支持的 RSS

| Feed | URL |
|------|-----|
| 首页精选 | `https://itch.io/feed/featured.xml` |
| 最新上传 | `https://itch.io/feed/new.xml` |
| 浏览页 RSS | 任意 browse URL 加 `.xml`，如 `https://itch.io/games/top-rated.xml` |

Server-side API 仅限开发者自有游戏，**无公开目录 JSON**。

### 合规 / 网络

- RSS 为官方推荐订阅方式
- 部分地区/网络访问 itch.io **超时**（本机 2026-08 验证失败）；spider 仍保留，超时不造假

### Spider

`scrapy crawl itch -a mode=featured -a limit=40`

---

## 未实现 / 跳过

| 平台 | 原因 |
|------|------|
| **Nintendo eShop** | 地区令牌、端点多变、合规与稳定性差 → 跳过 |
| **WeGame** | 开放能力面向开发者 SDK，无公开商店目录 API |
| **好游快爆** | 无公开文档 API；历史仅为 HTML 爬虫，合规风险高 → 不做 |
| **Humble Bundle** | 本机测 store API 403 |

---

## 如何触发更新

### Scrapy 直接跑

```bash
scrapy crawl gog -a limit=48 -a pages=1
scrapy crawl xbox -a limit=40
scrapy crawl psn -a mode=top -a limit=24 -a fetch_details=1
scrapy crawl itch -a mode=featured -a limit=40
```

> 本机验证（2026-08-24）：GOG / Xbox / PSN 已成功入库；itch.io RSS 在部分网络下 TCP 超时，spider 保留但不造假。

### HTTP API

```bash
# 单平台（同步等待）
curl -X POST "http://127.0.0.1:8787/api/crawl/gog?wait=true"
curl -X POST "http://127.0.0.1:8787/api/crawl/xbox?wait=true"
curl -X POST "http://127.0.0.1:8787/api/crawl/psn?wait=true"

# 多平台 / 全部（与定时任务同一白名单）
curl -X POST "http://127.0.0.1:8787/api/crawl?platforms=gog,xbox,psn&wait=true"
curl -X POST "http://127.0.0.1:8787/api/crawl"   # 异步全平台
```

定时任务：`crawl_service` 读 `data/crawl_config.json`，`platforms=None` 时跑全部 `PLATFORMS`（含 gog/xbox/psn/itch）。

### Dashboard

- 顶栏平台 chip：Steam / Epic / TapTap / GOG / Xbox / PSN / itch
- 总览「平台快览」、投资看板份额与散点、数据管理筛选/表单均识别新平台色与徽章

---

## 实施优先级（更新）

1. P0 — Steam + Epic + TapTap（已有）
2. P0 — GOG catalog + Xbox displaycatalog（已落地并真爬入库）
3. P1 — PSN chihiro 精简版（已落地并真爬入库）
4. P1 — itch.io RSS（已落地；网络受限时跳过）
5. P2 — Nintendo / 国内商店：仅在出现稳定公开 API 后再评估
