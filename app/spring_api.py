"""기존 Spring Boot의 조회용 REST API를 호출한다."""

import requests


def make_result(
    success,
    status_code=None,
    data=None,
    error=None,
    result_type=None,
):
    """모든 API 함수가 같은 형식의 결과를 반환하도록 딕셔너리를 만든다."""
    if result_type is None:
        result_type = "success" if success else "api_error"

    return {
        "success": success,
        "status_code": status_code,
        "data": data,
        "error": error,
        "result_type": result_type,
    }


def get_json(base_url, path, timeout, params=None):
    """Spring Boot에 GET 요청을 보내고 JSON 응답을 반환한다."""
    if not base_url:
        return make_result(False, error="Spring Boot 기본 URL이 없습니다.")

    if not path.startswith("/api/"):
        return make_result(False, error="허용되지 않은 API 경로입니다.")

    if timeout is None or timeout <= 0:
        return make_result(False, error="응답 대기 시간은 0보다 커야 합니다.")

    url = base_url.rstrip("/") + path

    try:
        response = requests.get(url, params=params, timeout=timeout)
    except requests.exceptions.Timeout:
        return make_result(False, error="Spring Boot API 응답 시간이 초과되었습니다.")
    except requests.exceptions.ConnectionError:
        return make_result(False, error="Spring Boot API에 연결할 수 없습니다.")
    except requests.exceptions.RequestException as error:
        return make_result(False, error=f"Spring Boot API 요청에 실패했습니다: {error}")

    if response.status_code == 404:
        return make_result(
            False,
            status_code=404,
            error="조건에 해당하는 데이터를 찾을 수 없습니다.",
            result_type="no_data",
        )

    if not response.ok:
        return make_result(
            False,
            status_code=response.status_code,
            error=f"Spring Boot API가 오류를 반환했습니다: {response.status_code}",
            result_type="api_error",
        )

    try:
        data = response.json()
    except ValueError:
        return make_result(
            False,
            status_code=response.status_code,
            error="Spring Boot API 응답이 JSON 형식이 아닙니다.",
            result_type="api_error",
        )

    return make_result(
        True,
        status_code=response.status_code,
        data=data,
        result_type="success",
    )


# 상품 조회 함수


def get_all_products(base_url, timeout):
    """전체 상품을 조회한다."""
    return get_json(base_url, "/api/products", timeout)


def get_product(base_url, timeout, product_id):
    """상품 ID로 상품 한 건을 조회한다."""
    return get_json(base_url, f"/api/products/{product_id}", timeout)


def search_products(base_url, timeout, keyword):
    """상품명 또는 상품 코드로 검색한다."""
    return get_json(
        base_url,
        "/api/products/search",
        timeout,
        {"keyword": keyword},
    )


def get_products_by_active_status(base_url, timeout, is_active):
    """활성 여부가 같은 상품을 조회한다."""
    return get_json(
        base_url,
        "/api/products/active",
        timeout,
        {"isActive": is_active},
    )


def get_products_by_supply_status(base_url, timeout, status):
    """공급 상태가 같은 상품을 조회한다."""
    return get_json(
        base_url,
        "/api/products/supply-status",
        timeout,
        {"status": status},
    )


# 농장 조회 함수


def get_all_farms(base_url, timeout):
    """전체 농장을 조회한다."""
    return get_json(base_url, "/api/farms", timeout)


def get_farm(base_url, timeout, farm_id):
    """농장 ID로 농장 한 건을 조회한다."""
    return get_json(base_url, f"/api/farms/{farm_id}", timeout)


def search_farms(base_url, timeout, keyword):
    """농장명으로 농장을 검색한다."""
    return get_json(
        base_url,
        "/api/farms/search",
        timeout,
        {"keyword": keyword},
    )


def get_farms_by_business(base_url, timeout, business_id):
    """사업자 ID에 속한 농장을 조회한다."""
    return get_json(
        base_url,
        "/api/farms/by-business",
        timeout,
        {"businessId": business_id},
    )


def get_active_farms(base_url, timeout):
    """활성 상태인 농장을 조회한다."""
    return get_json(base_url, "/api/farms/active", timeout)


# 로트 조회 함수


def get_all_lots(base_url, timeout):
    """전체 로트를 조회한다."""
    return get_json(base_url, "/api/lots", timeout)


def get_lot(base_url, timeout, lot_id):
    """로트 ID로 로트 한 건을 조회한다."""
    return get_json(base_url, f"/api/lots/{lot_id}", timeout)


def get_lots_by_product(base_url, timeout, product_id):
    """상품에 속한 로트를 조회한다."""
    return get_json(
        base_url,
        "/api/lots/by-product",
        timeout,
        {"productId": product_id},
    )


def get_lots_by_quality_status(base_url, timeout, status):
    """품질 상태가 같은 로트를 조회한다."""
    return get_json(
        base_url,
        "/api/lots/by-quality-status",
        timeout,
        {"status": status},
    )


def get_expiring_lots(base_url, timeout, start_date, end_date):
    """지정한 기간에 만료되는 로트를 조회한다."""
    params = {
        "startDate": start_date,
        "endDate": end_date,
    }
    return get_json(base_url, "/api/lots/expiring", timeout, params)


# 주문 조회 함수


def get_all_orders(base_url, timeout):
    """전체 주문을 조회한다."""
    return get_json(base_url, "/api/orders", timeout)


def get_order(base_url, timeout, order_id):
    """주문 ID로 주문 한 건을 조회한다."""
    return get_json(base_url, f"/api/orders/{order_id}", timeout)


def get_orders_by_farm(base_url, timeout, farm_id):
    """농장에 속한 주문을 조회한다."""
    return get_json(
        base_url,
        "/api/orders/by-farm",
        timeout,
        {"farmId": farm_id},
    )


def get_orders_by_status(base_url, timeout, status):
    """주문 상태가 같은 주문을 조회한다."""
    return get_json(
        base_url,
        "/api/orders/by-status",
        timeout,
        {"status": status},
    )


def get_orders_by_period(base_url, timeout, start_at, end_at):
    """주문 일시가 지정한 범위에 포함된 주문을 조회한다."""
    params = {
        "startAt": start_at,
        "endAt": end_at,
    }
    return get_json(base_url, "/api/orders/by-period", timeout, params)


# 주문 품목 조회 함수


def get_all_order_items(base_url, timeout):
    """전체 주문 품목을 조회한다."""
    return get_json(base_url, "/api/order-items", timeout)


def get_order_item(base_url, timeout, order_item_id):
    """주문 품목 ID로 품목 한 건을 조회한다."""
    return get_json(base_url, f"/api/order-items/{order_item_id}", timeout)


def get_order_items_by_order(base_url, timeout, order_id):
    """주문에 속한 주문 품목을 조회한다."""
    return get_json(
        base_url,
        "/api/order-items/by-order",
        timeout,
        {"orderId": order_id},
    )


def get_order_items_by_product(base_url, timeout, product_id):
    """상품이 포함된 주문 품목을 조회한다."""
    return get_json(
        base_url,
        "/api/order-items/by-product",
        timeout,
        {"productId": product_id},
    )


# 출하 조회 함수


def get_all_shipments(base_url, timeout):
    """전체 출하를 조회한다."""
    return get_json(base_url, "/api/shipments", timeout)


def get_shipment(base_url, timeout, shipment_id):
    """출하 ID로 출하 한 건을 조회한다."""
    return get_json(base_url, f"/api/shipments/{shipment_id}", timeout)


def get_shipments_by_status(base_url, timeout, status):
    """출하 상태가 같은 출하를 조회한다."""
    return get_json(
        base_url,
        "/api/shipments/by-status",
        timeout,
        {"status": status},
    )


def get_newest_shipments(base_url, timeout):
    """최근 출하 순으로 조회한다."""
    return get_json(base_url, "/api/shipments/newest", timeout)


# 출하 품목 조회 함수


def get_all_shipment_items(base_url, timeout):
    """전체 출하 품목을 조회한다."""
    return get_json(base_url, "/api/shipment-items", timeout)


def get_shipment_item(base_url, timeout, shipment_item_id):
    """출하 품목 ID로 품목 한 건을 조회한다."""
    return get_json(
        base_url,
        f"/api/shipment-items/{shipment_item_id}",
        timeout,
    )


def get_shipment_items_by_shipment(base_url, timeout, shipment_id):
    """출하에 속한 출하 품목을 조회한다."""
    return get_json(
        base_url,
        "/api/shipment-items/by-shipment",
        timeout,
        {"shipmentId": shipment_id},
    )


def get_shipment_items_by_order_item(base_url, timeout, order_item_id):
    """주문 품목의 출하 이력을 조회한다."""
    return get_json(
        base_url,
        "/api/shipment-items/by-order-item",
        timeout,
        {"orderItemId": order_item_id},
    )


def get_shipment_items_by_lot(base_url, timeout, lot_id):
    """로트의 출하 이력을 조회한다."""
    return get_json(
        base_url,
        "/api/shipment-items/by-lot",
        timeout,
        {"lotId": lot_id},
    )


# 재고 이동 조회 함수


def get_all_stock_movements(base_url, timeout):
    """전체 재고 이동 내역을 조회한다."""
    return get_json(base_url, "/api/stock-movements", timeout)


def get_stock_movement(base_url, timeout, movement_id):
    """재고 이동 ID로 이동 내역 한 건을 조회한다."""
    return get_json(base_url, f"/api/stock-movements/{movement_id}", timeout)


def get_stock_movements_by_lot(base_url, timeout, lot_id):
    """로트의 재고 이동 내역을 조회한다."""
    return get_json(
        base_url,
        "/api/stock-movements/by-lot",
        timeout,
        {"lotId": lot_id},
    )


def get_current_stock(base_url, timeout, lot_id):
    """로트의 현재 재고 합계를 조회한다."""
    return get_json(
        base_url,
        "/api/stock-movements/current-stock",
        timeout,
        {"lotId": lot_id},
    )


def get_newest_stock_movements(base_url, timeout):
    """최근 재고 이동 순으로 조회한다."""
    return get_json(base_url, "/api/stock-movements/newest", timeout)
