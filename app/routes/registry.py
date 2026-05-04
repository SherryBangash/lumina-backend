"""Central route registration list.

Keeping route module wiring in one place makes startup wiring easier to audit
without changing endpoint behavior.
"""

ROUTER_MODULES = [
    "app.api.auth",
    "app.api.ai",
    "app.api.products",
    "app.api.orders_secure",
    "app.api.invoice",
    "app.api.webhooks",
    "app.api.webhook_handlers",
    "app.api.admin",
    "app.api.recommendations",
    "app.api.reviews",
    "app.api.wishlist",
    "app.api.chatbot",
    "app.api.bundles",
    "app.api.affiliate",
    "app.api.inventory",
    "app.api.seller_advanced",
    "app.api.analytics",
    "app.api.notifications",
    "app.api.seo",
    "app.api.websocket",
    "app.api.concierge",
    "app.api.ai_enterprise",
    "app.api.growth",
    "app.api.fulfillment",
    "app.api.treasury",
    "app.api.replenishment",
    "app.api.monitoring",
    "app.api.tracking",
    "app.api.order_journey",
    "app.api.returns",
    "app.api.health",
]

