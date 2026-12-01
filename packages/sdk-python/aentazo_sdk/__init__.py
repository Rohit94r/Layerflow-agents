"""Aentazo Python SDK (zero dependencies).

    from aentazo_sdk import Aentazo, verify_webhook

    az = Aentazo("https://app.example.com", api_key=os.environ["AENTAZO_KEY"])
    run = az.workflows.run("<pipeline id>", input={"items": [{"title": "Enquiry", "data": payload}]}, wait=True)

The import name is `aentazo_sdk` (not `aentazo`) so it never collides with the server package of the same product.
`layerflow` keeps working as the old import name."""

from layerflow import Aentazo, AentazoError, LayerFlow, LayerFlowError, verify_webhook

__all__ = ["Aentazo", "AentazoError", "LayerFlow", "LayerFlowError", "verify_webhook"]
