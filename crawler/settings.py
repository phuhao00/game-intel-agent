import os
from pathlib import Path

BOT_NAME = "game_intel_agent"

SPIDER_MODULES = ["crawler.spiders"]
NEWSPIDER_MODULE = "crawler.spiders"

_ROOT = Path(__file__).resolve().parent.parent
_default_db = _ROOT / "data" / "game_intel.db"
# Align with API: GAME_INTEL_DB overrides; always absolute so cwd 不影响入库路径
DATABASE_PATH = str(Path(os.environ.get("GAME_INTEL_DB", str(_default_db))).resolve())

ROBOTSTXT_OBEY = True

# Global defaults — spiders may override via custom_settings / env
DOWNLOAD_DELAY = float(os.environ.get("DOWNLOAD_DELAY", "2"))
CONCURRENT_REQUESTS = int(os.environ.get("CONCURRENT_REQUESTS", "8"))
CONCURRENT_REQUESTS_PER_DOMAIN = int(os.environ.get("CONCURRENT_REQUESTS_PER_DOMAIN", "1"))
AUTOTHROTTLE_ENABLED = True
AUTOTHROTTLE_START_DELAY = 2
AUTOTHROTTLE_MAX_DELAY = 30

# Quality filter (empty title / short / non-game / blacklist)
CRAWL_MIN_TITLE_LEN = int(os.environ.get("CRAWL_MIN_TITLE_LEN", "2"))
CRAWL_TITLE_BLACKLIST = os.environ.get(
    "CRAWL_TITLE_BLACKLIST",
    "test,untitled,unknown,n/a,null,placeholder",
)

DEFAULT_REQUEST_HEADERS = {
    "Accept": "application/json, text/html, */*",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

ITEM_PIPELINES = {
    "crawler.pipelines.NormalizePipeline": 100,
    "crawler.pipelines.QualityFilterPipeline": 200,
    "crawler.pipelines.SqlitePipeline": 300,
}

# Playwright — required for TapTap WAF warm-up fallback
DOWNLOAD_HANDLERS = {
    "http": "scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler",
    "https": "scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler",
}
TWISTED_REACTOR = "twisted.internet.asyncioreactor.AsyncioSelectorReactor"
PLAYWRIGHT_BROWSER_TYPE = "chromium"
PLAYWRIGHT_LAUNCH_OPTIONS = {"headless": True}

# Project defaults
STEAM_CC = "cn"
STEAM_LANG = "schinese"
EPIC_COUNTRY = "CN"
EPIC_LOCALE = "zh-CN"
TAPTAP_XUA = (
    "V=1&PN=WebApp&LANG=zh_CN&VN_CODE=100&VN=0.1.0&LOC=CN&PLT=PC"
    "&DS=Android&UID=game-intel-agent&DT=PC&OS=Windows&OSV=15.0.0"
)

FEED_EXPORT_ENCODING = "utf-8"
LOG_LEVEL = "INFO"
