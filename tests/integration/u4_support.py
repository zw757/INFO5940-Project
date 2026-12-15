"""Test app for U4's routes and pages: the real app, the solving fake AI, U4's network fake."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
from starlette.testclient import TestClient

from closetcast.container import Overrides
from closetcast.main import create_app
from tests.integration.support import LOCAL, PORT
from tests.support.app import FAKE_KEY
from tests.support.fixed import FixedClock, FixedRandom
from tests.support.settings import make_settings
from tests.support.u3_app import seed_u3
from tests.support.u4_app import SolvingLLM, U4Network, capture_engine, sample_closet


async def _no_sleep(_: float) -> None:
    return None


def build_u4_client(
    tmp_path: Path,
    *,
    llm: SolvingLLM | None = None,
    network: U4Network | None = None,
    clock: FixedClock | None = None,
    seed: bool = True,
    accept_notice: bool = True,
    **settings: Any,
) -> TestClient:
    """With ``seed``, the 40-item sample closet, a profile and (optionally) the notice."""
    llm = llm or SolvingLLM()
    app = create_app(
        make_settings(tmp_path, port=PORT, **({"openai_api_key": FAKE_KEY} | settings)),
        overrides=Overrides(
            clock=clock or FixedClock(),
            rng=FixedRandom(),
            llm=llm,
            http_transport=httpx.MockTransport(network or U4Network()),
            sleep=_no_sleep,
        ),
    )
    container = app.state.container
    if seed:
        seed_u3(container, closet=sample_closet(), accept_notice=accept_notice)
    capture_engine(container, llm)
    return TestClient(app, base_url=LOCAL)
