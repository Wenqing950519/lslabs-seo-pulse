"""Public preview of the bundled sample, independent of the hosted caller and Google."""
from functools import cache

from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse, PlainTextResponse

from .checkup import QUESTIONS, build_checkup
from .connectors.fixture import FixtureGA4Connector, FixtureGSCConnector
from .settings import load_settings


@cache
def sample_report(question):
    return build_checkup(question, FixtureGSCConnector(), FixtureGA4Connector(), load_settings({}))


async def demo_download(request):
    question = request.query_params.get("question", "traffic")
    if question not in QUESTIONS:
        return PlainTextResponse("查無此健檢項目。", status_code=404)
    report = await run_in_threadpool(sample_report, question)
    return JSONResponse(report, headers={"Cache-Control": "public, max-age=300",
                        "Content-Disposition": f'attachment; filename="seo-pulse-{question}-sample.json"'})
