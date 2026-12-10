"""Mock supplier messaging gateway. No real email is sent; deliveries are clearly marked
SIMULATED_DELIVERED so the UI can distinguish them from real delivery."""
import logging

logger = logging.getLogger("opsdesk.gateway")


class MockSupplierGateway:
    name = "mock-supplier-gateway"
    is_real = False

    def send(self, *, subject: str, body: str, recipients: list[str]) -> dict:
        logger.info("Simulated delivery to %d recipient(s): %s", len(recipients), subject[:80])
        return {"status": "SIMULATED_DELIVERED", "gateway": self.name, "real": False, "recipients": recipients}


def get_gateway():
    return MockSupplierGateway()
