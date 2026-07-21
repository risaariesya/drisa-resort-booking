from abc import ABC, abstractmethod


class PaymentProvider(ABC):
    """Contract for a future online payment gateway.

    Booking and Payment models do not depend on a specific vendor. A future
    adapter only needs to implement checkout creation and verified webhook
    handling behind this boundary.
    """

    provider_name = "UNCONFIGURED"
    supports_online_payment = False

    @abstractmethod
    def create_checkout(self, booking):
        raise NotImplementedError

    @abstractmethod
    def verify_webhook(self, request):
        raise NotImplementedError


class ManualPaymentProvider(PaymentProvider):
    provider_name = "MANUAL"
    supports_online_payment = False

    def create_checkout(self, booking):
        return {
            "provider": self.provider_name,
            "status": "MANUAL_ACTION_REQUIRED",
            "booking_reference": booking.reference,
        }

    def verify_webhook(self, request):
        raise RuntimeError("Provider manual tidak menerima webhook.")

