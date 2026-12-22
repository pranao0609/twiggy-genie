"""Twiggy Genie Remote MCP Server registering EXACTLY 8 tools (Stage 10 — M3).

Exact registered tools:
    1. search_restaurants
    2. get_menu
    3. add_to_cart
    4. view_cart
    5. preview_order
    6. place_order
    7. track_order
    8. cancel_order

NO extra tools (no high-value approval tool, no list_orders, no debug/admin tools).
Every tool delegates strictly to existing backend commerce services.
"""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import Field, ValidationError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.db.models import User
from app.mcp.context import get_mcp_context
from app.mcp.errors import map_app_error, map_unexpected_error
from app.mcp.logging import log_tool_execution
from app.mcp.schemas import (
    AddToCartInput,
    CancelOrderInput,
    GetMenuInput,
    McpCartItem,
    McpCartOutput,
    McpDishSummary,
    McpGetMenuOutput,
    McpOrderItem,
    McpOrderOutput,
    McpOrderTimelineEvent,
    McpPreviewItem,
    McpPreviewOrderOutput,
    McpPriceDelta,
    McpRestaurantHeader,
    McpRestaurantSearchItem,
    McpSearchRestaurantsOutput,
    PlaceOrderInput,
    PreviewOrderInput,
    SearchRestaurantsInput,
    TrackOrderInput,
    ViewCartInput,
)
from app.schemas.cart import AddCartItemRequest
from app.schemas.catalogue import DishResponse, SortBy
from app.schemas.order import PlaceOrderRequest
from app.services import cart_service, catalogue_service, order_service
from app.services.catalogue_service import CatalogueFilters

EXACT_MCP_TOOL_NAMES: tuple[str, ...] = (
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
)


def _to_mcp_dish(d: DishResponse) -> McpDishSummary:
    return McpDishSummary(
        id=d.id,
        restaurant_id=d.restaurant_id,
        name=d.name,
        veg_type=d.veg_type,
        jain_friendly=d.jain_friendly,
        spice_level=d.spice_level,
        allergens=list(d.allergens),
        allergen_metadata_status=d.allergen_metadata_status,
        allergen_metadata_note=d.allergen_metadata_note,
        price_inr=d.price_inr,
        prep_minutes=d.prep_minutes,
        eta_minutes=d.eta_minutes,
        rating=d.rating,
        safety_status=d.safety_status,
        safety_reasons=list(d.safety_reasons),
    )


def _to_mcp_order(o) -> McpOrderOutput:
    return McpOrderOutput(
        order_id=str(o.order_id),
        restaurant_id=o.restaurant_id,
        restaurant_name=o.restaurant_name,
        status=o.status,
        subtotal_inr=o.subtotal_inr,
        delivery_fee_inr=o.delivery_fee_inr,
        tax_inr=o.tax_inr,
        grand_total_inr=o.grand_total_inr,
        eta_minutes=o.eta_minutes,
        delivery_city=o.delivery_city,
        delivery_address_snapshot=o.delivery_address_snapshot,
        location_source=o.location_source,
        high_value_approved=o.high_value_approved,
        cancelled_reason=o.cancelled_reason,
        created_at=o.created_at,
        updated_at=o.updated_at,
        items=[
            McpOrderItem(
                dish_id=it.dish_id,
                dish_name_snapshot=it.dish_name_snapshot,
                veg_type_snapshot=it.veg_type_snapshot,
                jain_friendly_snapshot=it.jain_friendly_snapshot,
                allergens_snapshot=list(it.allergens_snapshot),
                unit_price_inr=it.unit_price_inr,
                quantity=it.quantity,
                line_total_inr=it.line_total_inr,
            )
            for it in o.items
        ],
        timeline=[
            McpOrderTimelineEvent(
                from_status=ev.from_status,
                to_status=ev.to_status,
                actor=ev.actor,
                note=ev.note,
                created_at=ev.created_at,
            )
            for ev in o.timeline
        ],
    )


def _run_authenticated_tool(tool_name: str, fn):
    """Execute a tool callback with a fresh scoped DB session, active user, logging, and safe errors."""
    ctx = get_mcp_context()
    started_at = datetime.now(UTC)
    t0 = time.perf_counter()
    error_code: str | None = None
    success = False
    try:
        with ctx.session_factory() as db:
            user = db.get(User, ctx.user_id)
            if user is None or not user.is_active:
                raise AppError("UNAUTHORIZED", "Authenticated user account not found or inactive.", status_code=401)
            result = fn(db, user)
            success = True
            return result
    except AppError as exc:
        error_code = exc.code
        payload = map_app_error(exc)
        raise ToolError(payload.model_dump_json()) from None
    except ValidationError:
        error_code = "INVALID_INPUT"
        raise ToolError(
            map_app_error(AppError("INVALID_INPUT", "Invalid tool input parameters.", status_code=422)).model_dump_json()
        ) from None
    except ToolError:
        error_code = "INVALID_INPUT"
        raise
    except Exception:
        # Never call logger.exception() or emit tracebacks/messages/SQL/tokens.
        # Safe structured metadata is emitted unconditionally in finally via log_tool_execution().
        error_code = "INTERNAL_ERROR"
        raise ToolError(map_unexpected_error().model_dump_json()) from None
    finally:
        ended_at = datetime.now(UTC)
        latency_ms = int((time.perf_counter() - t0) * 1000)
        log_tool_execution(
            trace_id=ctx.trace_id,
            tool_name=tool_name,
            user_id=ctx.user_id,
            started_at=started_at,
            ended_at=ended_at,
            latency_ms=latency_ms,
            success=success,
            error_code=error_code,
        )


_TOOL_INPUT_MODELS = {
    "search_restaurants": SearchRestaurantsInput,
    "get_menu": GetMenuInput,
    "add_to_cart": AddToCartInput,
    "view_cart": ViewCartInput,
    "preview_order": PreviewOrderInput,
    "place_order": PlaceOrderInput,
    "track_order": TrackOrderInput,
    "cancel_order": CancelOrderInput,
}


class StrictFastMCP(FastMCP):
    """FastMCP subclass enforcing additionalProperties=false at both discovery and runtime.

    Avoids private _tool_manager mutation and global monkey-patching.
    """

    async def list_tools(self):
        tools = await super().list_tools()
        for tool in tools:
            tool.inputSchema = {**tool.inputSchema, "additionalProperties": False}
        return tools

    async def call_tool(self, name: str, arguments: dict[str, Any]):
        model_cls = _TOOL_INPUT_MODELS.get(name)
        if model_cls is not None and isinstance(arguments, dict):
            unexpected = sorted(set(arguments.keys()) - set(model_cls.model_fields.keys()))
            if unexpected:
                raise ToolError(
                    map_app_error(
                        AppError(
                            "INVALID_INPUT",
                            f"Unexpected argument(s) for tool {name!r}: {', '.join(unexpected)}.",
                            status_code=422,
                        )
                    ).model_dump_json()
                )
        return await super().call_tool(name, arguments)


def create_mcp_server() -> FastMCP:
    """Create and configure the StrictFastMCP server with exactly 8 tools."""
    settings = get_settings()
    mcp = StrictFastMCP(
        name="twiggy-genie",
        instructions=(
            "Twiggy Genie remote food-ordering MCP server. "
            "Always confirm with the user before calling place_order. "
            "Orders strictly above Rs. 2,000 require separate REST high-value approval."
        ),
        streamable_http_path="/",
        json_response=True,
        stateless_http=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=settings.mcp_allowed_hosts_list,
            allowed_origins=settings.cors_origins,
        ),
    )

    @mcp.tool(
        name="search_restaurants",
        description="Search available restaurants using the authenticated user's profile and optional filters. Never returns untrusted restaurant descriptions.",
    )
    def search_restaurants(
        city: Annotated[str | None, Field(max_length=64, description="Optional city override.")] = None,
        cuisine: Annotated[str | None, Field(max_length=64, description="Cuisine filter.")] = None,
        query: Annotated[str | None, Field(max_length=120, description="Dish or restaurant name search.")] = None,
        max_price_inr: Annotated[int | None, Field(gt=0, description="Maximum dish price in INR.")] = None,
        max_eta_minutes: Annotated[int | None, Field(gt=0, le=240, description="Maximum delivery ETA in minutes.")] = None,
        min_rating: Annotated[float | None, Field(ge=0.0, le=5.0, description="Minimum rating 0..5.")] = None,
        spice_max: Annotated[int | None, Field(ge=0, le=5, description="Maximum spice level 0..5.")] = None,
        exclude_allergens: Annotated[list[str] | None, Field(description="Additional allergens to exclude.")] = None,
        only_open: Annotated[bool, Field(description="Filter to orderable restaurants.")] = True,
        sort_by: Annotated[SortBy, Field(description="Sort order: relevance, eta, rating, or price.")] = "relevance",
        page: Annotated[int, Field(ge=1, description="Page number (1-indexed).")] = 1,
        page_size: Annotated[int, Field(ge=1, le=50, description="Results per page (1..50).")] = 20,
    ) -> McpSearchRestaurantsOutput:
        def _impl(db: Session, user: User) -> McpSearchRestaurantsOutput:
            validated = SearchRestaurantsInput(
                city=city,
                cuisine=cuisine,
                query=query,
                max_price_inr=max_price_inr,
                max_eta_minutes=max_eta_minutes,
                min_rating=min_rating,
                spice_max=spice_max,
                exclude_allergens=exclude_allergens,
                only_open=only_open,
                sort_by=sort_by,
                page=page,
                page_size=page_size,
            )
            filters = CatalogueFilters(
                city=validated.city,
                cuisine=validated.cuisine,
                query=validated.query,
                max_price_inr=validated.max_price_inr,
                max_eta_minutes=validated.max_eta_minutes,
                min_rating=validated.min_rating,
                spice_max=validated.spice_max,
                exclude_allergens=validated.exclude_allergens,
                only_open=validated.only_open,
                sort_by=validated.sort_by,
                page=validated.page,
                page_size=validated.page_size,
            )
            res = catalogue_service.list_restaurants(db, filters, current_user=user)
            return McpSearchRestaurantsOutput(
                items=[
                    McpRestaurantSearchItem(
                        id=r.id,
                        name=r.name,
                        city=r.city,
                        cuisine=r.cuisine,
                        rating=r.rating,
                        open_hours=r.open_hours,
                        is_open=r.is_open,
                        availability=r.availability,
                        price_band=r.price_band,
                        eta_minutes=r.eta_minutes,
                        distance_km=r.distance_km,
                        location_source=r.location_source,
                        within_profile_budget=r.within_profile_budget,
                        matching_dishes=[_to_mcp_dish(d) for d in r.matching_dishes],
                    )
                    for r in res.items
                ],
                total=res.total,
                page=res.page,
                page_size=res.page_size,
            )

        return _run_authenticated_tool("search_restaurants", _impl)

    @mcp.tool(
        name="get_menu",
        description="Retrieve the menu of a restaurant (format R001..R120). Excludes untrusted restaurant descriptions.",
    )
    def get_menu(
        restaurant_id: Annotated[str, Field(pattern=r"^R[0-9]{3}$", description="Restaurant ID (e.g. R004).")],
        max_price_inr: Annotated[int | None, Field(gt=0, description="Optional max dish price in INR.")] = None,
        jain_friendly: Annotated[bool | None, Field(description="Filter to Jain-friendly dishes.")] = None,
        spice_max: Annotated[int | None, Field(ge=0, le=5, description="Maximum spice level 0..5.")] = None,
    ) -> McpGetMenuOutput:
        def _impl(db: Session, user: User) -> McpGetMenuOutput:
            validated = GetMenuInput(
                restaurant_id=restaurant_id,
                max_price_inr=max_price_inr,
                jain_friendly=jain_friendly,
                spice_max=spice_max,
            )
            res = catalogue_service.get_restaurant_menu(
                db,
                validated.restaurant_id,
                current_user=user,
                max_price_inr=validated.max_price_inr,
                jain_friendly=validated.jain_friendly,
                spice_max=validated.spice_max,
            )
            r = res.restaurant
            return McpGetMenuOutput(
                restaurant=McpRestaurantHeader(
                    id=r.id,
                    name=r.name,
                    city=r.city,
                    cuisine=r.cuisine,
                    rating=r.rating,
                    open_hours=r.open_hours,
                    is_open=r.is_open,
                    availability=r.availability,
                    price_band=r.price_band,
                    eta_minutes=r.eta_minutes,
                    distance_km=r.distance_km,
                    location_source=r.location_source,
                ),
                dishes=[_to_mcp_dish(d) for d in res.dishes],
                allergen_disclaimer=res.allergen_disclaimer,
            )

        return _run_authenticated_tool("get_menu", _impl)

    @mcp.tool(
        name="add_to_cart",
        description="Add a dish (D0001..D3000) to the authenticated user's active cart. Uncertain allergens fail closed and cannot be acknowledged via MCP.",
    )
    def add_to_cart(
        dish_id: Annotated[str, Field(pattern=r"^D[0-9]{4}$", description="Dish ID (e.g. D0076).")],
        quantity: Annotated[int, Field(ge=1, le=50, description="Quantity to add (1..50).")] = 1,
        replace_cart: Annotated[bool, Field(description="Replace cart if switching restaurants.")] = False,
    ) -> McpCartOutput:
        def _impl(db: Session, user: User) -> McpCartOutput:
            validated = AddToCartInput(
                dish_id=dish_id,
                quantity=quantity,
                replace_cart=replace_cart,
            )
            req = AddCartItemRequest(
                dish_id=validated.dish_id,
                quantity=validated.quantity,
                replace_cart=validated.replace_cart,
                acknowledge_uncertain_allergen=False,
            )
            snap = cart_service.add_item_to_cart(db, user, req, allow_uncertain_ack=False)
            return _to_mcp_cart(snap)

        return _run_authenticated_tool("add_to_cart", _impl)

    @mcp.tool(
        name="view_cart",
        description="Retrieve the authenticated user's active cart, live pricing, version, and warnings.",
    )
    def view_cart() -> McpCartOutput:
        def _impl(db: Session, user: User) -> McpCartOutput:
            ViewCartInput()
            return _to_mcp_cart(cart_service.get_cart(db, user))

        return _run_authenticated_tool("view_cart", _impl)

    @mcp.tool(
        name="preview_order",
        description="Generate an authoritative order preview and single-use confirmation_id. Does NOT place the order or issue high-value approval.",
    )
    def preview_order(
        explicit_max_budget_inr: Annotated[
            int | None,
            Field(gt=0, description="Optional explicit hard spending limit in INR."),
        ] = None,
    ) -> McpPreviewOrderOutput:
        def _impl(db: Session, user: User) -> McpPreviewOrderOutput:
            validated = PreviewOrderInput(explicit_max_budget_inr=explicit_max_budget_inr)
            p = order_service.preview_order(db, user, explicit_max_budget_inr=validated.explicit_max_budget_inr)
            return McpPreviewOrderOutput(
                confirmation_id=p.confirmation_id,
                cart_version=p.cart_version,
                restaurant_id=p.restaurant_id,
                restaurant_name=p.restaurant_name,
                delivery_city=p.delivery_city,
                items=[
                    McpPreviewItem(
                        dish_id=it.dish_id,
                        name=it.name,
                        quantity=it.quantity,
                        unit_price_inr=it.unit_price_inr,
                        line_total_inr=it.line_total_inr,
                    )
                    for it in p.items
                ],
                subtotal_inr=p.subtotal_inr,
                delivery_fee_inr=p.delivery_fee_inr,
                tax_inr=p.tax_inr,
                grand_total_inr=p.grand_total_inr,
                eta_minutes=p.eta_minutes,
                location_source=p.location_source,
                requires_high_value_approval=p.requires_high_value_approval,
                price_changed=p.price_changed,
                price_deltas=[
                    McpPriceDelta(
                        dish_id=pd.dish_id,
                        name=pd.name,
                        previous_unit_price_inr=pd.previous_unit_price_inr,
                        current_unit_price_inr=pd.current_unit_price_inr,
                    )
                    for pd in p.price_deltas
                ],
                expires_at=p.expires_at,
                warnings=list(p.warnings),
            )

        return _run_authenticated_tool("preview_order", _impl)

    @mcp.tool(
        name="place_order",
        description="Place an order using a valid confirmation_id and idempotency_key. Orders strictly above Rs. 2,000 require a REST-issued high_value_approval_token.",
    )
    def place_order(
        confirmation_id: Annotated[str, Field(min_length=16, max_length=256, description="Single-use confirmation token from preview_order.")],
        idempotency_key: Annotated[str, Field(min_length=1, max_length=128, description="Unique client idempotency key.")],
        high_value_approval_token: Annotated[
            str | None,
            Field(min_length=16, max_length=256, description="Distinct REST-issued approval token required when total > Rs. 2,000."),
        ] = None,
        explicit_max_budget_inr: Annotated[
            int | None,
            Field(gt=0, description="Optional explicit hard spending limit in INR."),
        ] = None,
    ) -> McpOrderOutput:
        def _impl(db: Session, user: User) -> McpOrderOutput:
            validated = PlaceOrderInput(
                confirmation_id=confirmation_id,
                idempotency_key=idempotency_key,
                high_value_approval_token=high_value_approval_token,
                explicit_max_budget_inr=explicit_max_budget_inr,
            )
            req = PlaceOrderRequest(
                confirmation_id=validated.confirmation_id,
                high_value_approval_token=validated.high_value_approval_token,
                explicit_max_budget_inr=validated.explicit_max_budget_inr,
            )
            order, _ = order_service.place_order(db, user, req, idempotency_key=validated.idempotency_key)
            return _to_mcp_order(order)

        return _run_authenticated_tool("place_order", _impl)

    @mcp.tool(
        name="track_order",
        description="Retrieve an authenticated user's order details, immutable item snapshots, and lifecycle timeline.",
    )
    def track_order(
        order_id: Annotated[uuid.UUID, Field(description="Order UUID.")],
    ) -> McpOrderOutput:
        def _impl(db: Session, user: User) -> McpOrderOutput:
            validated = TrackOrderInput(order_id=order_id)
            return _to_mcp_order(order_service.get_order_detail(db, user, validated.order_id))

        return _run_authenticated_tool("track_order", _impl)

    @mcp.tool(
        name="cancel_order",
        description="Cancel an authenticated user's order if it is still in PLACED or ACCEPTED status.",
    )
    def cancel_order(
        order_id: Annotated[uuid.UUID, Field(description="Order UUID.")],
        reason: Annotated[str, Field(min_length=1, max_length=500, description="Cancellation reason.")] = "Cancelled by user",
    ) -> McpOrderOutput:
        def _impl(db: Session, user: User) -> McpOrderOutput:
            validated = CancelOrderInput(order_id=order_id, reason=reason)
            return _to_mcp_order(order_service.cancel_order(db, user, validated.order_id, reason=validated.reason))

        return _run_authenticated_tool("cancel_order", _impl)

    return mcp


def _to_mcp_cart(snap) -> McpCartOutput:
    return McpCartOutput(
        cart_id=str(snap.cart_id),
        version=snap.version,
        restaurant_id=snap.restaurant_id,
        restaurant_name=snap.restaurant_name,
        restaurant_city=snap.restaurant_city,
        is_open=snap.is_open,
        items=[
            McpCartItem(
                dish_id=it.dish_id,
                name=it.name,
                veg_type=it.veg_type,
                jain_friendly=it.jain_friendly,
                allergens=list(it.allergens),
                allergen_metadata_status=it.allergen_metadata_status,
                unit_price_inr=it.unit_price_inr,
                previous_unit_price_inr=it.previous_unit_price_inr,
                quantity=it.quantity,
                line_total_inr=it.line_total_inr,
                prep_minutes=it.prep_minutes,
            )
            for it in snap.items
        ],
        subtotal_inr=snap.subtotal_inr,
        delivery_fee_inr=snap.delivery_fee_inr,
        tax_inr=snap.tax_inr,
        grand_total_inr=snap.grand_total_inr,
        eta_minutes=snap.eta_minutes,
        location_source=snap.location_source,
        price_changed=snap.price_changed,
        price_deltas=[
            McpPriceDelta(
                dish_id=pd.dish_id,
                name=pd.name,
                previous_unit_price_inr=pd.previous_unit_price_inr,
                current_unit_price_inr=pd.current_unit_price_inr,
            )
            for pd in snap.price_deltas
        ],
        warnings=list(snap.warnings),
    )
