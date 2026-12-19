"""Optional, synthetic-only model trial boundary. No production transport is registered."""

import asyncio
import logging
from dataclasses import dataclass, field
from decimal import Decimal

log = logging.getLogger(__name__)


@dataclass
class TrialGate:
    """One shared gate per offline run. Reserve full request cost even on timeout."""

    provider: str = ""
    budget: Decimal = Decimal(0)
    timeout: float = 12
    retries: int = 1
    spent: Decimal = field(default=Decimal(0), init=False)

    async def ask(self, transport, fixture, fallback):
        # Peak uncached RMB per million. Bound input by UTF-8 bytes + wrapper allowance.
        prices = {
            "qwen-flash": (Decimal("0.15"), Decimal("1.5")),
            "deepseek-flash": (2, 8),
        }
        if (
            self.provider not in prices
            or not fixture.startswith("SYNTHETIC:")
            or len(fixture.encode()) > 4096
        ):
            return fallback
        a, b = prices[self.provider]
        reserve = Decimal(4608 * a + 256 * b) / 1000000
        for _ in range(min(2, self.retries + 1)):
            if self.spent + reserve > self.budget:
                break
            self.spent += reserve
            try:
                response = await asyncio.wait_for(
                    transport(self.provider, fixture, max_tokens=256),
                    timeout=self.timeout,
                )
                if (
                    isinstance(response, dict)
                    and set(response) == {"answer"}
                    and isinstance(response["answer"], str)
                ):
                    return response["answer"]
            except (TimeoutError, OSError, ValueError):
                log.warning("Synthetic model trial failed for %s", self.provider)
        return fallback
