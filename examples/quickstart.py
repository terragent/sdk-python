"""Terragent quick start: check the connection and register your first agent.

Before you run it, in the Terragent app (https://terragent.tech/app/):
  1. sign in and link your wallet (Wallets);
  2. create a project and an API key (Developer) with the scopes
     agents:read, agents:write, actions:read, actions:write;
  3. copy your wallet id from the code sample under Developer, Get started.

Run it in an empty folder, on Python 3.10 or later:
  pip install terragent
  TERRAGENT_API_KEY=... TERRAGENT_WALLET_ID=... python quickstart.py

It never asks for a private key or a seed phrase, and it cannot approve or
sign anything: that stays with you, in the app and in your wallet.
"""

import os
import sys

from terragent import Terragent, TerragentError

api_key = os.environ.get("TERRAGENT_API_KEY")
wallet_id = os.environ.get("TERRAGENT_WALLET_ID")
if not api_key or not wallet_id:
    sys.exit("Set TERRAGENT_API_KEY and TERRAGENT_WALLET_ID first (see the top of this file).")

try:
    with Terragent(api_key) as client:
        # 1. What this deployment supports. A wrong or revoked key fails here.
        meta = client.meta()
        networks = [chain["name"] for chain in meta["chains"] if chain["executable"]]
        print(f"Connected. Networks you can propose on: {', '.join(networks)}")

        # 2. Register the agent once. Keep its id: you need it to propose actions.
        agent = client.agents.register(
            name=os.environ.get("TERRAGENT_AGENT_NAME", "My first agent"),
            description="Registered by the Terragent quick start",
            wallet_id=wallet_id,
        )
        print(f"Agent registered. Its id: {agent['id']}")

        # 3. What happens next is yours to do, in the app.
        print(
            "\n".join(
                [
                    "",
                    "Next steps:",
                    "  1. In the app, open Agents, choose this agent and confirm a mandate for it",
                    "     (the assets, amounts and addresses it may use).",
                    "  2. Propose an action from your code: see the Quick start in the README.",
                    "  3. Approve it under Approvals and sign it in your own wallet.",
                ]
            )
        )
except TerragentError as error:
    # Every SDK error says what went wrong in plain words, for example a key
    # without the right scope, or a plan that allows no further agent.
    sys.exit(f"Stopped: {error}")
