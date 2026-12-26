import functools
import inspect
import os
import sys
from datetime import date, timedelta
from typing import Literal
try:
    from mcp.server.fastmcp import FastMCP
    from mcp.server.auth.middleware.auth_context import get_access_token
    from mcp.types import Icon, ToolAnnotations
    from mcp.server.transport_security import TransportSecuritySettings
except ImportError:
    # Keep tool functions usable offline; no substitute MCP protocol is invented.
    class ToolAnnotations:
        def __init__(self, **_kwargs):
            pass

    class TransportSecuritySettings:
        def __init__(self, **_kwargs):
            pass

    class Icon:
        def __init__(self, **_kwargs):
            pass

    def get_access_token():
        return None

    class _StubMCPServer:
        def __init__(self):
            self.version = None

    class FastMCP:
        def __init__(self, name, instructions=None, **_kwargs):
            self.name = name
            self.instructions = instructions
            self._mcp_server = _StubMCPServer()

        def tool(self, *_args, **_kwargs):
            return lambda function: function

        def run(self, **_kwargs):
            raise RuntimeError("Install the official mcp SDK to run stdio: pip install 'mcp>=1,<2'")
from .caller import Caller, current_caller
from .connectors import get_connectors
from .connectors.fixture import FixtureGSCConnector
from .hosts import exclude_hosts
from .anomalies import detect_anomalies as calculate_anomalies

from .branding import DISPLAY_NAME, ICON_URL, PACKAGE_VERSION, WEBSITE_URL
from .checkup import build_checkup
from .render import render_markdown
from .report import build_weekly_report, read_ga4_report
from .resources import validate_site_url, validate_property_id, resolve_production_hosts, resolve_report_settings
from .runtime import ToolRuntime
from .settings import load_settings

INSTRUCTIONS = """使用繁體中文。查搜尋先 list_sites 驗證網站，將 siteUrl 原樣傳入 site_url。查流量或重要動作先 list_ga4_properties，帶 property_id 與正式網域。依網站與資源名稱選，已指定且可讀的直接用，清單為空說明所需的讀取權限。清單項目的 fake 或結果的 fixture 為 true 時，明說是示範資料，後續明細無旗標時仍沿用清單標記。
比較相鄰兩週各管道的工作階段數，直接呼叫一次 ga4_compare_weeks，依 sessionDefaultChannelGroup 分組加總各期 sessions，核對兩期 data_quality。缺列保留未知，不先做健檢。
單題、驗算週變化、寫一句週報都先用 website_checkup。點擊選 search，來源選 traffic，事件選 actions，Google 自然流量與訂單選 google_outcomes。end_date 照抄指定截止日，缺日也不前移。

完整週報用 weekly_report(format="markdown")、只換兩段佔位、數字不改。核對頁首的本週、上週日期與 GSC 表的「前四週平均」，不用再查一次。只替換「本週摘要」與「下週建議」以「> 由 AI」開頭的引言，其餘標題、表格、資料品質與頁尾原樣保留。
只需結構化週報或基準期起訖時，直接用 weekly_report(format="json")，核對 periods.current、periods.previous、periods.baseline。

回覆前核對 periods.current.end 等於使用者指定日期，不符就以指定日重查。缺日先查缺日，勿補零、改期或另推週跌幅。用 decision 決定第一步。問訂單或詢問量先對照事件與後台，不推斷流量造成訂單變化。僅在需要明細或自訂區間時查底層資料。

指定網站與資源：GSC 工具（gsc_query、gsc_compare_weeks、weekly_report）可傳 site_url（例如 sc-domain:example.com 或 https://example.com/）；GA4 工具（ga4_report、ga4_compare_weeks、weekly_report）可傳 property_id（純數字的 GA4 資源 ID），可用 list_ga4_properties 查詢。本機版沒傳時退回伺服器環境變數；雲端版沒有預設網站，要先 list_sites 與 list_ga4_properties，再明確帶 site_url 與 property_id。

直接在對話回答站主，不要求對方開頁面、下載檔案或讀 JSON。單題參考 answer，按實際問題選取 metrics，先回答能否確認變化，再給來源、網站、兩期日期與數字，最後給一個 next_step。追問同一問題沿用原資源與期間。若問實站卻只連到示範，明說尚未取得實站資料，請先設定唯讀連線，不能用範例代答。
網站健檢依 status、scope、metrics 與 limits 判讀。limited 只列觀測值，insufficient_data 說明缺口。重要事件總數不能代替訂單、客戶或詢問量。未要求完整週報時不要貼整份表格。週報要在對話內交付，先寫最影響決策的變化或資料限制，建議指向具體頁面或查詢，缺乏證據時優先說明怎麼查證。交付前移除兩段佔位文字。
週報與健檢使用內建示範時，省略日期會選樣本最後一天。各來源依 data_scope 的 status 判讀。GSC 任一週控制日期不足時，只列全站觀測值和待查日期。兩週完整但前 28 天不齊時，仍可報週變化，不報四週平均或 A1、A2。

數據口徑以 data_scope 與 data_quality 為準。GSC 全站數字來自獨立控制查詢，不可用 query/page 明細加總取代；未回傳的日期、頁面或查詢不代表零。null、「—」與「無法計算」均不可補成 0 或 -100%。GA4 品質未知、受限制或跨期時區不同時，只能描述觀測值，不可推算週對週變化。not_evaluated 不代表已檢查無異常；週報的 A13 尚未核對跨來源口徑。GSC 日期採美國太平洋時區、GA4 採資源時區，timezone 只用來選預設日期。

撰寫完整週報時，建議只能引用週報表格裡的數字與 docs/rules.md 的規則定義；不要引用任何外部研究、產業報告或其他統計來源。向使用者提到這份週報時，說明它由 LS-Labs SEO Pulse 產生。"""

# Every registered tool call goes through this; hosted mode configures its limits.
RUNTIME = ToolRuntime()


def _annotations(title):
    return ToolAnnotations(title=title, readOnlyHint=True, destructiveHint=False,
                            idempotentHint=True, openWorldHint=False)


def _description(function):
    """Python 3.13 strips docstring indentation at compile time; older versions
    leave it intact. Normalize before the SDK exposes/hashes the description,
    preserving the published contract's trailing newline for multiline text."""
    description = inspect.cleandoc(function.__doc__ or "")
    return description + "\n" if "\n" in description else description


def _caller_from_request():
    """The hosted Caller for this request: already set, or decoded from the bearer token."""
    caller = current_caller()
    if caller is not None:
        return caller
    token = get_access_token()
    refresh_token = getattr(token, "google_refresh_token", None)
    if token is None or not refresh_token:
        return None
    return Caller(subject=token.subject, google_refresh_token=refresh_token, email=getattr(token, "email", None))


def _offloaded(function, runtime=None):
    """SDK entry point with the tool's signature; the body runs in a worker thread via the
    runtime (default: module RUNTIME) so blocking Google calls never stall the event loop."""
    @functools.wraps(function)
    async def run(**arguments):
        return await (runtime or RUNTIME).run(function.__name__, function, arguments, _caller_from_request())
    return run


_TOOLS = []


def _tool(title):
    def register(function):
        _TOOLS.append((function, title))
        return function
    return register


NEED_SITE = "雲端版沒有預設網站：請先呼叫 list_sites，再帶 site_url（例如 sc-domain:example.com）。"
NEED_PROPERTY = "雲端版沒有預設 GA4 資源：請先呼叫 list_ga4_properties，再帶 property_id。"
NEED_HOSTS = "雲端版請帶 site_url（用來判斷正式網域）或 production_hosts。"


def _require(value, message):
    """Hosted callers have no environment defaults, so missing site/property is an error."""
    if current_caller() is not None and not value and load_settings().connector != "fixture":
        raise ValueError(message)


@_tool("列出網站")
def list_sites() -> list[dict]:
    """List available GSC sites (fake fixture sites by default)."""
    return get_connectors(require_hosts=False)[0].list_sites()


@_tool("列出 GA4 資源")
def list_ga4_properties() -> list[dict]:
    """列出這個 Google 帳號可讀取的 GA4 資源（property_id、名稱、帳戶）；fake 為 true 時是假資料。"""
    return get_connectors(require_hosts=False)[1].list_properties()


@_tool("查詢 GSC 數據")
def gsc_query(start_date: str, end_date: str, dimensions: list[str],
              filters: dict | None = None, site_url: str | None = None) -> list[dict]:
    """明細或自訂期間專用。判斷搜尋點擊有無變化、覆核兩週百分比，先用 website_checkup(search)。
    Inclusive ISO dates in GSC's America/Los_Angeles timezone; exact-match filters.

    query/page rows may omit traffic and must not be summed as site totals.
    Use unfiltered dimensions=["date"] for property totals; missing rows are not confirmed zeros.

    site_url: 選填，例如 sc-domain:example.com 或 https://example.com/；
    省略時使用伺服器環境變數 SEO_PULSE_GSC_SITE_URL。
    """
    site_url = validate_site_url(site_url)
    _require(site_url, NEED_SITE)
    settings = load_settings()
    hosts = resolve_production_hosts(None, site_url, settings)
    gsc, _ = get_connectors(settings, site_url=site_url, production_hosts=hosts)
    return gsc.query(start_date, end_date, dimensions, filters)


def _ga4_request(property_id, production_hosts, site_url):
    property_id = validate_property_id(property_id)
    site_url = validate_site_url(site_url)
    _require(property_id, NEED_PROPERTY)
    _require(production_hosts or site_url, NEED_HOSTS)
    return property_id, resolve_report_settings(load_settings(), site_url, production_hosts)


@_tool("查詢 GA4 報表")
def ga4_report(start_date: str, end_date: str, property_id: str | None = None,
               production_hosts: list[str] | str | None = None, site_url: str | None = None,
               include_metadata: bool = False) -> list[dict] | dict:
    """自訂區間明細。網站流量或訂單判讀先用 website_checkup，核對 Google 自然流量與訂單選 google_outcomes。
    Return GA4 rows after excluding local and configured test hosts.

    property_id: 選填，純數字的 GA4 資源 ID；省略時使用伺服器環境變數 SEO_PULSE_GA4_PROPERTY_ID。
    production_hosts: 選填，正式網域清單（list 或逗號分隔字串）；省略時從 site_url 推導，
    再退回伺服器環境變數 SEO_PULSE_PRODUCTION_HOSTS。
    site_url: 選填，對應的 GSC 屬性，用來推導正式網域與同網域子網域。
    include_metadata: 分析時請設 true，回傳 rows 與 data_quality（取樣、門檻、時區等）；
    預設 false 保留舊版 list，該格式不包含品質資訊，不可據此認定資料完整。
    """
    property_id, settings = _ga4_request(property_id, production_hosts, site_url)
    hosts = settings.production_hosts
    _, ga4 = get_connectors(settings, property_id=property_id, production_hosts=hosts)
    if not include_metadata:
        return exclude_hosts(ga4.report(start_date, end_date), hosts, settings)
    rows, quality = read_ga4_report(ga4, start_date, end_date, settings, hosts)
    return {"rows": rows, "data_quality": quality}


def week_ranges(end_date):
    end = date.fromisoformat(end_date)
    return ((end - timedelta(days=6)).isoformat(), end.isoformat(),
            (end - timedelta(days=13)).isoformat(), (end - timedelta(days=7)).isoformat())


@_tool("比較 GSC 週對週")
def gsc_compare_weeks(end_date: str, dimensions: list[str] | None = None,
                      filters: dict | None = None, site_url: str | None = None) -> dict:
    """搜尋詞或頁面追查。全站週變動、部分週與報告措辭請先用 website_checkup(search)。
    Compare seven days ending on end_date with preceding seven days.

    site_url: 選填，用法與 gsc_query 相同。
    預設為不完整的 query/page 診斷明細，不是全站總數；查全站請傳 dimensions=["date"] 且不加 filters。
    """
    site_url = validate_site_url(site_url)
    start, end, prior_start, prior_end = week_ranges(end_date)
    dims = dimensions if dimensions is not None else ["query", "page"]
    return {"current": gsc_query(start, end, dims, filters, site_url=site_url),
            "previous": gsc_query(prior_start, prior_end, dims, filters, site_url=site_url)}


@_tool("比較 GA4 週對週")
def ga4_compare_weeks(end_date: str, property_id: str | None = None,
                      production_hosts: list[str] | str | None = None, site_url: str | None = None) -> dict:
    """逐管道列出工作階段才用。Google 流量與訂單的關係先用 website_checkup(google_outcomes)。
    Compare filtered GA4 rows for adjacent inclusive seven-day windows.

    property_id、production_hosts、site_url：選填，用法與 ga4_report 相同。
    data_quality 保留每期 Google 品質 metadata；日期依各期 GA4 資源時區。
    """
    property_id, settings = _ga4_request(property_id, production_hosts, site_url)
    hosts = settings.production_hosts
    start, end, prior_start, prior_end = week_ranges(end_date)
    _, connector = get_connectors(settings, property_id=property_id, production_hosts=hosts)
    current, current_quality = read_ga4_report(connector, start, end, settings, hosts)
    previous, previous_quality = read_ga4_report(connector, prior_start, prior_end, settings, hosts)
    return {"current": current, "previous": previous,
            "data_quality": {"current": current_quality, "previous": previous_quality}}


@_tool("偵測異常")
def detect_anomalies(current: dict, previous: dict, rules: dict | None = None) -> list[dict]:
    """Apply A1–A14; baseline is the prior four-week average.

    gsc is diagnostic detail; supply gsc_site (unfiltered date-only rows) on each snapshot and
    baseline for site rules. Missing rows are unknown. Pass per-period data_quality from GA4
    tools; A13 requires explicit cross_source_comparable=true after verifying scope/timezone.
    """
    return calculate_anomalies(current, previous, rules)


FIXTURE_IGNORED = "示範資料：已忽略 site_url／property_id／production_hosts，內容固定為 example.com 的假資料。"


@_tool("站主提問首選 · 核對變化、診斷與第一步")
def website_checkup(question: Literal["traffic", "search", "actions", "google_outcomes"], days: Literal[7, 28] = 7,
                    end_date: str | None = None, site_url: str | None = None, property_id: str | None = None,
                    production_hosts: list[str] | str | None = None) -> dict:
    """FIRST choice for site-owner questions, checking claims and one-line weekly summaries.
    單題先用此工具，附了匯出資料也一樣。判斷搜尋點擊跌幅、能否寫進週報、先查哪裡選 search（GSC site_url）。
    查流量管道選 traffic，重要動作選 actions。核對 Google 自然搜尋流量、訂單或因果說法選 google_outcomes，
    會一起回傳工作階段、關鍵事件與每百次事件數。這三項使用 GA4 property_id 及 site_url 或 production_hosts。
    end_date 必須沿用使用者指定的截止日（含當日），即使匯出檔提早結束也不可改期。比較相鄰各 7 或 28 天。
    先核對 periods.current.end，讀 decision、answer、next_step。僅限整份週報才用 weekly_report。
    """
    defaults = load_settings()
    site_url = validate_site_url(site_url)
    property_id = validate_property_id(property_id)
    if question == "search":
        _require(site_url, NEED_SITE)
    else:
        _require(property_id, NEED_PROPERTY)
        _require(production_hosts or site_url, NEED_HOSTS)
    settings = resolve_report_settings(defaults, site_url, production_hosts)
    if defaults.connector == "fixture":
        settings = load_settings({})
    gsc, ga4 = get_connectors(settings, site_url=site_url, property_id=property_id,
                              production_hosts=settings.production_hosts, require_hosts=question != "search")
    return build_checkup(question, gsc, ga4, settings, end_date, days)


@_tool("產生週報")
def weekly_report(end_date: str | None = None, top_n: int = 20,
                  format: Literal["json", "markdown"] = "json",
                  site_url: str | None = None, property_id: str | None = None,
                  production_hosts: list[str] | str | None = None) -> dict | str:
    """僅限使用者要求完整週報。驗算、撰寫週報一句話或站主單題先用 website_checkup。伺服器端一次抓取本週、上週與前四週 GSC／GA4，
    清理測試主機、計算 baseline 週平均並套用適用的 A1–A14 規則，只回傳精簡結果。
    GSC 全站用獨立 date-only 控制查詢；query/page 僅診斷明細。GA4 品質 metadata
    與來源時區另列；空資料為 null，不推定零。未核對跨來源範圍時不評估 A13。

    end_date: ISO 日期（YYYY-MM-DD），本週最後一天；省略時示範用樣本最後一日，實站用報告時區今天減 GSC 延遲天數。
    top_n: 回傳的異常筆數上限（依優先序排序），findings_total 為總數。
    site_url: 選填，GSC 網站（sc-domain: 或 http(s):// 開頭）；省略時退回環境變數
    SEO_PULSE_GSC_SITE_URL。
    property_id: 選填，純數字的 GA4 資源 ID；省略時退回環境變數 SEO_PULSE_GA4_PROPERTY_ID。
    production_hosts: 選填，GA4 正式網域清單（list 或逗號分隔字串）；省略時，若有給
    site_url 會從其網域推導（同時納入 www. 子網域），推導不出來才退回環境變數
    SEO_PULSE_PRODUCTION_HOSTS。
    回傳 periods、totals（GSC／GA4 本週、上週、變化%）、data_quality、data_scope、top_pages、
    top_queries、findings、priority_counts、not_evaluated、warnings；fixture 為 true 時是假資料。
    format="markdown" 時改回傳排好版的繁中週報，數字表格由程式產生，只需替換「本週摘要」與
    「下週建議」兩段的引言佔位文字。
    """
    site_url = validate_site_url(site_url)
    property_id = validate_property_id(property_id)
    if format not in ("json", "markdown"):
        raise ValueError("format must be json or markdown")
    _require(site_url, NEED_SITE)
    _require(property_id, NEED_PROPERTY)
    defaults = load_settings()
    settings = resolve_report_settings(defaults, site_url, production_hosts)
    hosts = settings.production_hosts
    gsc, ga4 = get_connectors(settings, site_url=site_url, property_id=property_id, production_hosts=hosts)
    # Fixture data is always example.com: labelling it with the requested site would mislead.
    ignored = isinstance(gsc, FixtureGSCConnector) and any((site_url, property_id, production_hosts))
    if isinstance(gsc, FixtureGSCConnector) and defaults.connector == "fixture":
        settings, hosts = load_settings({}), None
    report = build_weekly_report(gsc, ga4, settings, end_date=end_date, top_n=top_n, production_hosts=hosts)
    if ignored:
        report["warnings"].insert(0, FIXTURE_IGNORED)
    return render_markdown(report) if format == "markdown" else report


def build_mcp(runtime=None, **options):
    """A FastMCP server with every tool registered; hosted mode passes its own runtime and auth."""
    server = FastMCP("seo-pulse", instructions=INSTRUCTIONS, stateless_http=True, website_url=WEBSITE_URL,
                     icons=[Icon(src=ICON_URL, mimeType="image/png", sizes=["512x512"])], **options)
    # FastMCP's constructor has no `version` kwarg in mcp==1.30.0; the low-level
    # Server it wraps does, and initialize's serverInfo.version reads from there.
    server._mcp_server.version = PACKAGE_VERSION
    for function, title in _TOOLS:
        server.tool(name=function.__name__, title=title, annotations=_annotations(title),
                    description=_description(function))(_offloaded(function, runtime))
    if hasattr(server, "custom_route"):  # The offline tool-function stub has no HTTP transport.
        from .demo import demo_download
        server.custom_route("/demo/report.json", methods=["GET"])(demo_download)
    return server


mcp = build_mcp()

LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")


def resolve_runtime_config(args, env=None):
    """CLI 參數優先於環境變數；都沒有時維持 0.1.0 的 stdio 預設行為。"""
    env = os.environ if env is None else env
    transport = args.transport or env.get("SEO_PULSE_TRANSPORT") or "stdio"
    if transport not in ("stdio", "http"):
        raise ValueError(f"SEO_PULSE_TRANSPORT 必須是 stdio 或 http，目前是：{transport}")
    host = args.host or env.get("SEO_PULSE_HTTP_HOST") or "127.0.0.1"
    if args.port is not None:
        port = args.port
    else:
        # Cloud Run passes the port as PORT.
        port_env = env.get("SEO_PULSE_HTTP_PORT") or env.get("PORT")
        try:
            port = int(port_env) if port_env else 8000
        except ValueError:
            raise ValueError(f"SEO_PULSE_HTTP_PORT 必須是整數埠號，目前是：{port_env}") from None
    allow_remote = bool(args.allow_unauthenticated_remote)
    return transport, host, port, allow_remote


def _transport_security_for(host):
    """Mirror FastMCP's own DNS-rebinding default for `host`: on for loopback, off (SDK
    default) otherwise — never force it off ourselves. SEO_PULSE_ALLOWED_ORIGINS adds
    browser origins (comma-separated) for local tools that call from a web page."""
    if host in LOOPBACK_HOSTS:
        extra = [o.strip() for o in os.environ.get("SEO_PULSE_ALLOWED_ORIGINS", "").split(",") if o.strip()]
        return TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=["127.0.0.1:*", "localhost:*", "[::1]:*"],
            allowed_origins=["http://127.0.0.1:*", "http://localhost:*", "http://[::1]:*", *extra],
        )
    return None


def serve(transport, host="127.0.0.1", port=8000, allow_unauthenticated_remote=False, env=None):
    env = os.environ if env is None else env
    if transport == "stdio":
        mcp.run(transport="stdio")
        return
    if transport != "http":
        raise ValueError(f"transport 必須是 stdio 或 http，目前是：{transport}")
    if env.get("SEO_PULSE_PUBLIC_URL"):
        from .hosted_http import HostedConfig, run_hosted
        run_hosted(HostedConfig.from_env(env), host, port, build_mcp)
        return
    if host not in LOOPBACK_HOSTS and not allow_unauthenticated_remote:
        sys.stderr.write(
            f"拒絕啟動：綁定非本機位址 {host} 需要加上 --allow-unauthenticated-remote 旗標"
            "（本機 HTTP 模式沒有任何認證，任何能連上這個位址的人都能呼叫所有工具）。"
            "要對外提供服務請改用雲端模式（設定 SEO_PULSE_PUBLIC_URL，見 docs/hosting.md）。\n"
        )
        raise SystemExit(1)
    if host not in LOOPBACK_HOSTS:
        sys.stderr.write(
            f"警告：正在以未經認證的方式對外綁定 {host}:{port}。這是暫時的本機測試設定，"
            "任何能連到這個位址的人都能讀取你設定的 GSC／GA4 資料，請勿對外開放或長期執行。\n"
        )
    mcp.settings.host = host
    mcp.settings.port = port
    mcp.settings.streamable_http_path = "/mcp"
    mcp.settings.stateless_http = True
    mcp.settings.transport_security = _transport_security_for(host)
    mcp.run(transport="streamable-http")


def _build_parser():
    import argparse
    parser = argparse.ArgumentParser(description=DISPLAY_NAME)
    parser.add_argument("command", nargs="?", choices=["serve", "auth", "keygen"],
                        help="serve：啟動 MCP 伺服器（預設行為）；auth：互動式 Google 唯讀授權；"
                             "keygen：產生雲端模式 SEO_PULSE_TOKEN_KEYS 用的金鑰")
    parser.add_argument("--transport", choices=["stdio", "http"], default=None,
                        help="傳輸方式；預設 stdio，也可用 SEO_PULSE_TRANSPORT 設定")
    parser.add_argument("--host", default=None, help="HTTP 模式綁定位址；預設 127.0.0.1")
    parser.add_argument("--port", type=int, default=None, help="HTTP 模式埠號；預設 8000")
    parser.add_argument("--allow-unauthenticated-remote", action="store_true",
                        help="允許本機 HTTP 模式綁定非本機位址（無認證，僅供臨時測試）")
    return parser


def main(argv=None):
    args = _build_parser().parse_args(argv)
    if args.command == "auth":
        from .connectors.google import authenticate
        authenticate()
        sys.stdout.write("Google 唯讀授權已完成。\n")
        return
    if args.command == "keygen":
        from cryptography.fernet import Fernet
        sys.stdout.write(Fernet.generate_key().decode() + "\n")
        return
    transport, host, port, allow_remote = resolve_runtime_config(args)
    serve(transport, host, port, allow_remote)


if __name__ == "__main__":
    main()
