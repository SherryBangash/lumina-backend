"""
Policy RAG Agent — Phase 3
===========================
Answers store policy questions using Retrieval-Augmented Generation.
Knowledge base is stored in-memory (upgradeable to vector store).
Covers: Returns, Shipping, Payments, Privacy, Warranties.
"""
import logging
import re
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# ── Knowledge Base ──────────────────────────────────────────────────────────
# Each entry: (keywords, policy_name, answer_text)
POLICY_KB: List[Tuple[List[str], str, str]] = [
    (
        ["return", "refund", "money back", "send back", "exchange", "return policy"],
        "Return & Refund Policy",
        (
            "**Lumina Return Policy** 📦\n\n"
            "• **30-day returns** on all eligible items from the delivery date.\n"
            "• Items must be unused, in original packaging with tags attached.\n"
            "• **Electronics & perishables** are non-returnable unless defective.\n"
            "• Once your return is approved, refunds are processed in **3–5 business days** "
            "to your original payment method.\n"
            "• To start a return, go to **My Orders → Request Return**, or ask me to initiate it for you.\n\n"
            "_Need help starting a return? Just say: 'I want to return order #123'_"
        ),
    ),
    (
        ["ship", "shipping", "delivery time", "how long", "when will", "dispatch", "tracking"],
        "Shipping Policy",
        (
            "**Lumina Shipping Policy** 🚚\n\n"
            "| Service | Timeframe | Cost |\n"
            "|---------|-----------|------|\n"
            "| Standard | 5–7 business days | Free on orders > Rs. 2,000 |\n"
            "| Express | 2–3 business days | Rs. 300 flat |\n"
            "| Same-Day (select cities) | Today | Rs. 500 |\n\n"
            "• Orders placed before **2:00 PM PKT** are dispatched same day.\n"
            "• You'll receive a tracking link via SMS and email once dispatched.\n"
            "• Cities covered for same-day: Karachi, Lahore, Islamabad, Rawalpindi.\n\n"
            "_Track your order anytime by asking: 'Where is my order?'_"
        ),
    ),
    (
        ["payment", "pay", "jazzcash", "easypaisa", "stripe", "credit card", "cod", "cash on delivery", "how to pay"],
        "Payment Methods",
        (
            "**Lumina Accepted Payments** 💳\n\n"
            "• **JazzCash** — Mobile wallet & QR\n"
            "• **Easypaisa** — Mobile wallet\n"
            "• **Credit/Debit Card** — Visa, Mastercard (via Stripe, 3D Secure)\n"
            "• **Cash on Delivery (COD)** — Available for orders up to Rs. 50,000\n\n"
            "All online payments are **256-bit SSL encrypted**. "
            "We do not store your card details on our servers.\n\n"
            "For payment issues, contact support at support@lumina.pk"
        ),
    ),
    (
        ["warranty", "guarantee", "defective", "broken", "damaged", "not working", "faulty"],
        "Warranty & Defects Policy",
        (
            "**Lumina Warranty Policy** 🛡️\n\n"
            "• **Seller Warranty**: Each product page shows the manufacturer warranty period.\n"
            "• **Lumina Guarantee**: If an item arrives damaged or defective, we'll replace it "
            "or issue a full refund within **48 hours** of delivery — no questions asked.\n"
            "• For electronics, warranty claims go directly to the brand's service center. "
            "Lumina assists with coordination.\n"
            "• **Counterfeit Protection**: All sellers on Lumina are verified. "
            "If you suspect a counterfeit item, report it immediately.\n\n"
            "_Report a defective item: My Orders → Report Issue_"
        ),
    ),
    (
        ["privacy", "data", "personal information", "gdpr", "my data", "delete account", "data protection"],
        "Privacy Policy",
        (
            "**Lumina Privacy Policy** 🔒\n\n"
            "• We collect only the data needed to fulfil your orders and personalise your experience.\n"
            "• Your data is **never sold** to third parties.\n"
            "• We use industry-standard encryption (AES-256 at rest, TLS 1.3 in transit).\n"
            "• You can **download or delete** your account data anytime from Account Settings → Privacy.\n"
            "• AI personalisation uses anonymised behavioural signals; no personal identifiers.\n\n"
            "Full privacy policy: lumina.pk/privacy"
        ),
    ),
    (
        ["cancel", "cancellation", "cancel order", "stop order"],
        "Order Cancellation Policy",
        (
            "**Order Cancellation Policy** ❌\n\n"
            "• Orders can be cancelled **free of charge** within **1 hour** of placement.\n"
            "• After 1 hour, if the order is already packed/dispatched, cancellation may not be possible.\n"
            "• For dispatched orders, use the **Return process** after delivery.\n"
            "• Prepaid order refunds on cancellation: 3–5 business days.\n\n"
            "_Cancel an order: My Orders → Cancel Order, or tell me the order number._"
        ),
    ),
    (
        ["seller", "sell", "become a seller", "vendor", "how to sell", "list products", "marketplace commission"],
        "Seller / Vendor Policy",
        (
            "**Selling on Lumina** 🏪\n\n"
            "• **Commission**: Lumina charges 5–12% per sale depending on category.\n"
            "• **Payout**: Funds released within 48 hours of confirmed delivery.\n"
            "• **Verification**: All sellers must upload CNIC + business registration.\n"
            "• **Prohibited Items**: Counterfeit goods, weapons, adult content.\n\n"
            "Apply to become a seller: lumina.pk/sell\n"
            "For existing sellers, contact: sellers@lumina.pk"
        ),
    ),
]


class PolicyRAGAgent:
    """
    Retrieval-Augmented Generation agent for policy Q&A.
    Uses keyword matching for retrieval + structured response generation.
    Upgradeable to full vector-based retrieval.
    """

    def __init__(self):
        self._kb = POLICY_KB

    def can_handle(self, message: str) -> bool:
        """Quick check: does this message look like a policy question?"""
        score = self._score(message.lower())
        return score >= 1

    def _score(self, msg_lower: str) -> int:
        """Count keyword matches across the whole KB."""
        score = 0
        for keywords, _, _ in self._kb:
            for kw in keywords:
                if kw in msg_lower:
                    score += 1
        return score

    def answer(self, message: str) -> Optional[Dict]:
        """
        Retrieve the most relevant policy entry and return a structured answer.
        Returns None if no confident match found.
        """
        msg_lower = message.lower()
        best_score = 0
        best_entry = None

        for keywords, policy_name, answer_text in self._kb:
            score = sum(1 for kw in keywords if kw in msg_lower)
            if score > best_score:
                best_score = score
                best_entry = (policy_name, answer_text)

        if best_entry is None or best_score == 0:
            return None

        policy_name, answer_text = best_entry
        return {
            "policy": policy_name,
            "answer": answer_text,
            "confidence": min(best_score / 3.0, 1.0),
            "agent": "PolicyAgent",
        }

    def list_topics(self) -> str:
        """Return a formatted list of all policy topics."""
        topics = [f"• {name}" for _, name, _ in self._kb]
        return "\n".join(topics)


# Singleton
_policy_agent: Optional[PolicyRAGAgent] = None


def get_policy_agent() -> PolicyRAGAgent:
    global _policy_agent
    if _policy_agent is None:
        _policy_agent = PolicyRAGAgent()
    return _policy_agent
