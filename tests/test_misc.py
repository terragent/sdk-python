from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

import terragent
from terragent import Terragent, TerragentInputError, transfer_proposal

from .conftest import AGENT_ID, DEST, MANDATE_ID, WALLET_ID


def test_version_matches_pyproject():
    text = (Path(__file__).parents[1] / "pyproject.toml").read_text()
    match = re.search(r'^version = "([^"]+)"', text, re.MULTILINE)
    assert match is not None
    assert match.group(1) == terragent.SDK_VERSION == terragent.__version__


def test_transfer_proposal_shape_and_refusals():
    p = transfer_proposal(
        agent_id=AGENT_ID, wallet_id=WALLET_ID, mandate_id=MANDATE_ID, chain_id=84532,
        asset_id="a", amount_base_units="5", destination=DEST,
    )  # fmt: skip
    assert p["actionType"] == "TRANSFER" and p["intent"] == {"assetId": "a", "amountBaseUnits": "5", "destination": DEST}
    base = dict(agent_id=AGENT_ID, wallet_id=WALLET_ID, mandate_id=MANDATE_ID, chain_id=84532, asset_id="a", destination=DEST)
    for amount in (1.5, 0, "0", "01", "1.5", -1, True, None):
        with pytest.raises(TerragentInputError):
            transfer_proposal(amount_base_units=amount, **base)  # type: ignore[arg-type]
    with pytest.raises(TerragentInputError):
        transfer_proposal(amount_base_units=1, **{**base, "destination": "0x123"})  # type: ignore[arg-type]
    with pytest.raises(TerragentInputError):
        transfer_proposal(amount_base_units=1, **{**base, "chain_id": 0})  # type: ignore[arg-type]


def test_sdk_cannot_approve_or_sign():
    names = dir(Terragent) + dir(terragent.ActionsResource) + dir(terragent.AgentsResource)
    assert not [n for n in names if any(w in n for w in ("approve", "sign", "mandate", "submit"))]


@pytest.mark.live
@pytest.mark.skipif(os.environ.get("TERRAGENT_LIVE") != "1", reason="set TERRAGENT_LIVE=1")
def test_live_meta():
    # The public endpoint needs no key; any well-formed key works.
    client = Terragent("tg_test_AbCdEfGhIj_" + "A" * 43)
    meta = client.meta()
    assert meta["apiVersion"] == "v1" and meta["chains"] and meta["assets"]
    print("live meta:", len(meta["chains"]), "chains,", len(meta["assets"]), "assets")
