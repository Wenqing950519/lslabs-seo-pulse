"""Public preview of the bundled sample, independent of the hosted caller and Google."""
from functools import cache
from html import escape
from importlib.resources import files
from string import Template

from starlette.concurrency import run_in_threadpool
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse

from .branding import WEBSITE_URL
from .checkup import METRICS, QUESTIONS, build_checkup
from .connectors.fixture import FixtureGA4Connector, FixtureGSCConnector
from .render import _change, _number, _percent
from .settings import load_settings


@cache
def sample_report(question):
    return build_checkup(question, FixtureGSCConnector(), FixtureGA4Connector(), load_settings({}))


@cache
def sample_html(question):
    report = sample_report(question)
    current, previous = (report["periods"][key] for key in ("current", "previous"))
    rows = []
    for key, values in report["metrics"].items():
        fmt = _percent if key == "ctr" else _number
        rows.append(f'<tr><th scope="row">{METRICS[key]}</th><td>{fmt(values["previous"])}</td>'
                    f'<td>{fmt(values["current"])}</td><td>{_change(values["change_pct"])}</td></tr>')
    key = next(iter(report["metrics"]))
    values = report["metrics"][key]
    observation = f'{METRICS[key]}從 {_number(values["previous"])} 變為 {_number(values["current"])}。'
    channel = report["channel_change"]
    if channel:
        name = "自然搜尋" if channel["channel"] == "Organic Search" else escape(channel["channel"])
        observation += f'兩期都有記錄的管道中，{name}的變化最大，從 {channel["previous"]} 次變為 {channel["current"]} 次。'
    links = []
    for topic, label in QUESTIONS.items():
        selected = ' aria-current="page"' if question == topic else ""
        links.append(f'<a href="?question={topic}"{selected}>{escape(label)}</a>')
    template = files(__package__).joinpath("templates", "demo.html").read_text(encoding="utf-8")
    return Template(template).substitute(
        start=current["start"], end=current["end"], previous_start=previous["start"], previous_end=previous["end"],
        links="".join(links), heading=QUESTIONS[question], observation=observation, rows="".join(rows),
        next_step=escape(report["next_step"]), source=report["source"], question=question,
        notes="".join(f"<li>{escape(note)}</li>" for note in report["limits"]),
        product=escape(WEBSITE_URL + "?via=cloud-demo#use"),
    )


async def demo_page(request):
    question = request.query_params.get("question", "traffic")
    if question not in QUESTIONS:
        return PlainTextResponse("查無此健檢項目。", status_code=404)
    html = await run_in_threadpool(sample_html, question)
    return HTMLResponse(html, headers={"Cache-Control": "public, max-age=300", "Referrer-Policy": "no-referrer"})


async def demo_download(request):
    question = request.query_params.get("question", "traffic")
    if question not in QUESTIONS:
        return PlainTextResponse("查無此健檢項目。", status_code=404)
    report = await run_in_threadpool(sample_report, question)
    return JSONResponse(report, headers={"Cache-Control": "public, max-age=300",
                        "Content-Disposition": f'attachment; filename="seo-pulse-{question}-sample.json"'})
