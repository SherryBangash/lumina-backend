from app.api.ai_enterprise import router as ai_router
from app.api.wishlist import router as wishlist_router


def _route_paths(router) -> set[str]:
    return {route.path for route in router.routes}


def test_wishlist_supports_primary_and_compat_add_routes():
    paths = _route_paths(wishlist_router)
    assert "/api/v1/wishlist/add" in paths
    assert "/api/v1/wishlist" in paths


def test_group_buy_routes_include_active_list_and_create():
    paths = _route_paths(ai_router)
    assert "/api/v1/ai/group-buy/create" in paths
    assert "/api/v1/ai/group-buy/active" in paths
