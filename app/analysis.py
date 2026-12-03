"""Spring Boot에서 조회한 데이터를 Pandas로 분석한다."""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import pandas as pd


KG_UNIT = Decimal("0.01")


def make_result(analysis_type, status, data=None, data_issues=None, limitations=None):
    """분석 결과를 공통 딕셔너리 형식으로 만든다."""
    return {
        "analysis_type": analysis_type,
        "status": status,
        "data": data,
        "data_issues": data_issues or [],
        "limitations": limitations or [],
    }


def check_columns(dataframe, required_columns, data_name):
    """DataFrame에 분석에 필요한 컬럼이 있는지 확인한다."""
    missing_columns = []

    for column in required_columns:
        if column not in dataframe.columns:
            missing_columns.append(column)

    if not missing_columns:
        return None

    return {
        "code": "MISSING_COLUMNS",
        "data_name": data_name,
        "columns": missing_columns,
        "message": f"{data_name} 데이터에 필요한 컬럼이 없습니다.",
    }


def parse_date(value):
    """날짜 객체 또는 ISO 날짜 문자열을 date 객체로 변환한다."""
    if isinstance(value, datetime):
        return value.date()

    if isinstance(value, date):
        return value

    if isinstance(value, str):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None

    return None


def to_number(value):
    """수량을 DB와 같은 소수 둘째 자리 숫자로 변환한다."""
    decimal_value = to_decimal(value)
    if decimal_value is None:
        return None
    return float(decimal_value)


def to_decimal(value):
    """수량을 소수 둘째 자리 Decimal로 변환한다."""
    try:
        if pd.isna(value):
            return None
        return Decimal(str(value)).quantize(KG_UNIT, rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError):
        return None


def calculate_lot_stock(lots, stock_movements):
    """v_stock_balances와 같은 방식으로 로트별 현재 재고를 계산한다."""
    analysis_type = "lot_stock"

    if not isinstance(lots, list) or not isinstance(stock_movements, list):
        return make_result(
            analysis_type,
            "INSUFFICIENT_DATA",
            data_issues=[{"code": "INVALID_INPUT", "message": "로트와 재고 이동은 리스트여야 합니다."}],
        )

    if not lots:
        return make_result(analysis_type, "COMPLETED", data=[])

    lots_df = pd.DataFrame(lots)
    movements_df = pd.DataFrame(stock_movements)

    lot_error = check_columns(lots_df, ["lot_id", "product_id"], "lots")
    if lot_error:
        return make_result(analysis_type, "INSUFFICIENT_DATA", data_issues=[lot_error])

    # 재고 이동이 하나도 없으면 모든 로트의 현재고는 0이다.
    if movements_df.empty:
        result_rows = []
        for lot in lots:
            row = dict(lot)
            row["current_qty_kg"] = 0.0
            result_rows.append(row)

        return make_result(analysis_type, "COMPLETED", data=result_rows)

    movement_error = check_columns(
        movements_df,
        ["movement_id", "lot_id", "quantity_delta_kg"],
        "stock_movements",
    )
    if movement_error:
        return make_result(analysis_type, "INSUFFICIENT_DATA", data_issues=[movement_error])

    data_issues = []

    if movements_df["movement_id"].duplicated().any():
        return make_result(
            analysis_type,
            "INSUFFICIENT_DATA",
            data_issues=[{
                "code": "DUPLICATE_MOVEMENT_ID",
                "message": "중복 재고 이동은 합산할 수 없습니다.",
            }],
        )

    stock_sum_map = {}
    invalid_quantity_count = 0

    # DB의 DECIMAL 합계처럼 재고 이동을 처음부터 Decimal로 더한다.
    for movement in stock_movements:
        lot_id = movement.get("lot_id")
        quantity = to_decimal(movement.get("quantity_delta_kg"))

        if quantity is None:
            invalid_quantity_count += 1
            continue

        previous = stock_sum_map.get(lot_id, Decimal("0.00"))
        stock_sum_map[lot_id] = previous + quantity

    if invalid_quantity_count > 0:
        return make_result(
            analysis_type,
            "INSUFFICIENT_DATA",
            data_issues=[{
                "code": "INVALID_STOCK_QUANTITY",
                "count": invalid_quantity_count,
                "message": "숫자로 변환할 수 없는 재고 이동 수량이 있습니다.",
            }],
        )

    result_rows = []
    for lot in lots:
        row = dict(lot)
        current_qty = stock_sum_map.get(
            lot.get("lot_id"),
            Decimal("0.00"),
        )
        row["current_qty_kg"] = float(current_qty)
        result_rows.append(row)

        if current_qty < Decimal("0.00"):
            data_issues.append(
                {
                    "code": "NEGATIVE_STOCK_BALANCE",
                    "lot_id": lot.get("lot_id"),
                    "current_qty_kg": float(current_qty),
                    "message": "로트 현재고가 음수입니다.",
                }
            )

    status = "COMPLETED_WITH_DATA_ISSUES" if data_issues else "COMPLETED"
    return make_result(
        analysis_type,
        status,
        data=result_rows,
        data_issues=data_issues,
    )


def get_lot_exclusion_reasons(product, lot, current_qty, analysis_date):
    """기존 v_available_stock 조건에 따라 로트 제외 사유를 만든다."""
    reasons = []

    if product.get("is_active") != "Y":
        reasons.append("PRODUCT_INACTIVE")

    if product.get("supply_status") != "AVAILABLE":
        reasons.append("PRODUCT_SUPPLY_BLOCKED")

    if lot.get("quality_status") != "AVAILABLE":
        reasons.append("LOT_QUALITY_BLOCKED")

    expires_on = parse_date(lot.get("expires_on"))
    if expires_on is None:
        reasons.append("INVALID_EXPIRY_DATE")
    elif expires_on < analysis_date:
        reasons.append("LOT_EXPIRED")

    if current_qty is None:
        reasons.append("INVALID_STOCK_QUANTITY")
    elif current_qty < 0:
        reasons.append("NEGATIVE_STOCK_BALANCE")
    elif current_qty == 0:
        reasons.append("ZERO_STOCK")

    return reasons


def calculate_product_available_stock(products, lot_stock_rows, analysis_date):
    """기존 v_available_stock 조건을 이용해 상품별 가용재고를 계산한다."""
    analysis_type = "product_available_stock"
    parsed_analysis_date = parse_date(analysis_date)

    if parsed_analysis_date is None:
        return make_result(
            analysis_type,
            "INSUFFICIENT_DATA",
            data_issues=[{"code": "INVALID_ANALYSIS_DATE", "message": "분석 기준일이 올바르지 않습니다."}],
        )

    if not isinstance(products, list) or not isinstance(lot_stock_rows, list):
        return make_result(
            analysis_type,
            "INSUFFICIENT_DATA",
            data_issues=[{"code": "INVALID_INPUT", "message": "상품과 로트 재고는 리스트여야 합니다."}],
        )

    all_product_map = {}
    product_map = {}
    for product in products:
        product_id = product.get("product_id")
        if product_id is not None:
            all_product_map[product_id] = product
            if (
                product.get("is_active") == "Y"
                and product.get("supply_status") == "AVAILABLE"
            ):
                product_map[product_id] = product

    result_map = {}
    data_issues = []

    for product_id, product in product_map.items():
        result_map[product_id] = {
            "business_id": product.get("business_id"),
            "product_id": product_id,
            "product_code": product.get("product_code"),
            "product_name": product.get("product_name"),
            "available_qty_kg": 0.0,
            "eligible_lot_count": 0,
            "usable_lot_count": 0,
            "excluded_lots": [],
        }

    for lot in lot_stock_rows:
        product_id = lot.get("product_id")
        product = product_map.get(product_id)

        if product is None:
            # DB 가용재고 뷰도 비활성·공급 차단 상품을 제외한다.
            if product_id in all_product_map:
                continue
            data_issues.append(
                {
                    "code": "PRODUCT_NOT_FOUND",
                    "lot_id": lot.get("lot_id"),
                    "product_id": product_id,
                    "message": "로트가 참조하는 상품을 찾을 수 없습니다.",
                }
            )
            continue

        current_qty = to_number(lot.get("current_qty_kg"))
        reasons = get_lot_exclusion_reasons(
            product,
            lot,
            current_qty,
            parsed_analysis_date,
        )

        # 기존 뷰의 상품·품질·유통기한 조건만 별도로 확인한다.
        view_exclusion_reasons = []
        for reason in reasons:
            if reason not in {"ZERO_STOCK", "NEGATIVE_STOCK_BALANCE"}:
                view_exclusion_reasons.append(reason)

        if not view_exclusion_reasons and current_qty is not None:
            result_map[product_id]["eligible_lot_count"] += 1
            current_total = to_decimal(
                result_map[product_id]["available_qty_kg"]
            )
            current_value = to_decimal(current_qty)
            result_map[product_id]["available_qty_kg"] = float(
                current_total + current_value
            )

            if current_qty > 0:
                result_map[product_id]["usable_lot_count"] += 1
        else:
            result_map[product_id]["excluded_lots"].append(
                {
                    "lot_id": lot.get("lot_id"),
                    "lot_number": lot.get("lot_number"),
                    "reasons": reasons,
                }
            )

        if "NEGATIVE_STOCK_BALANCE" in reasons:
            data_issues.append(
                {
                    "code": "NEGATIVE_STOCK_BALANCE",
                    "lot_id": lot.get("lot_id"),
                    "current_qty_kg": current_qty,
                }
            )

    result_rows = list(result_map.values())
    status = "COMPLETED_WITH_DATA_ISSUES" if data_issues else "COMPLETED"

    return make_result(
        analysis_type,
        status,
        data=result_rows,
        data_issues=data_issues,
        limitations=[
            "Draft 출하 예약량은 가용재고에서 차감하지 않았습니다.",
            "입고 예정량은 가용재고에 포함하지 않았습니다.",
        ],
    )


def analyze_safety_stock(products, available_stock_rows):
    """상품별 가용재고를 안전재고와 비교한다."""
    analysis_type = "safety_stock"

    if not isinstance(products, list) or not isinstance(available_stock_rows, list):
        return make_result(
            analysis_type,
            "INSUFFICIENT_DATA",
            data_issues=[{"code": "INVALID_INPUT", "message": "상품과 가용재고는 리스트여야 합니다."}],
        )

    available_map = {}
    for row in available_stock_rows:
        available_map[row.get("product_id")] = row

    results = []
    data_issues = []

    for product in products:
        if (
            product.get("is_active") != "Y"
            or product.get("supply_status") != "AVAILABLE"
        ):
            continue

        product_id = product.get("product_id")
        safety_stock = to_decimal(product.get("safety_stock_kg"))
        available_row = available_map.get(product_id)

        if safety_stock is None or available_row is None:
            data_issues.append(
                {
                    "code": "SAFETY_STOCK_ANALYSIS_DATA_MISSING",
                    "product_id": product_id,
                }
            )
            continue

        available_qty = to_decimal(available_row.get("available_qty_kg"))
        if available_qty is None:
            data_issues.append(
                {
                    "code": "INVALID_AVAILABLE_QUANTITY",
                    "product_id": product_id,
                }
            )
            continue

        safety_gap = max(Decimal("0.00"), safety_stock - available_qty)

        if available_qty < safety_stock:
            shortage_status = "BELOW_SAFETY_STOCK"
        else:
            shortage_status = "SAFETY_STOCK_MET"

        results.append(
            {
                "product_id": product_id,
                "product_code": product.get("product_code"),
                "product_name": product.get("product_name"),
                "available_qty_kg": float(available_qty),
                "safety_stock_kg": float(safety_stock),
                "safety_stock_gap_kg": float(safety_gap),
                "stock_above_safety_kg": float(available_qty - safety_stock),
                "shortage_status": shortage_status,
            }
        )

    if not results and data_issues:
        status = "INSUFFICIENT_DATA"
    elif data_issues:
        status = "COMPLETED_WITH_DATA_ISSUES"
    else:
        status = "COMPLETED"

    return make_result(
        analysis_type,
        status,
        data=results,
        data_issues=data_issues,
    )


def calculate_order_remaining(orders, order_items, shipments, shipment_items):
    """v_order_remaining과 같은 방식으로 확정 주문의 미출하량을 계산한다."""
    analysis_type = "order_remaining"
    input_values = [orders, order_items, shipments, shipment_items]

    for value in input_values:
        if not isinstance(value, list):
            return make_result(
                analysis_type,
                "INSUFFICIENT_DATA",
                data_issues=[{"code": "INVALID_INPUT", "message": "주문과 출하 데이터는 리스트여야 합니다."}],
            )

    # 주문 또는 주문 품목이 없는 것은 오류가 아니라 미출하 주문 0건이다.
    if not orders or not order_items:
        return make_result(analysis_type, "COMPLETED", data=[])

    orders_df = pd.DataFrame(orders)
    items_df = pd.DataFrame(order_items)
    shipments_df = pd.DataFrame(shipments)
    shipment_items_df = pd.DataFrame(shipment_items)

    order_error = check_columns(
        orders_df,
        ["order_id", "farm_id", "expected_delivery_date", "order_status", "data_source"],
        "orders",
    )
    item_error = check_columns(
        items_df,
        ["order_item_id", "order_id", "product_id", "ordered_qty_kg"],
        "order_items",
    )

    errors = []
    if order_error:
        errors.append(order_error)
    if item_error:
        errors.append(item_error)
    if errors:
        return make_result(analysis_type, "INSUFFICIENT_DATA", data_issues=errors)

    confirmed_orders_df = orders_df[orders_df["order_status"] == "CONFIRMED"].copy()
    if confirmed_orders_df.empty:
        return make_result(analysis_type, "COMPLETED", data=[])

    confirmed_items_df = items_df.merge(
        confirmed_orders_df[
            ["order_id", "farm_id", "expected_delivery_date", "data_source"]
        ],
        on="order_id",
        how="inner",
    )

    confirmed_items_df["ordered_qty_kg"] = pd.to_numeric(
        confirmed_items_df["ordered_qty_kg"],
        errors="coerce",
    )

    if confirmed_items_df["ordered_qty_kg"].isna().any():
        return make_result(
            analysis_type,
            "INSUFFICIENT_DATA",
            data_issues=[{"code": "INVALID_ORDER_QUANTITY", "message": "주문 수량을 숫자로 변환할 수 없습니다."}],
        )

    shipped_quantity_map = {}

    if not shipment_items_df.empty:
        shipment_error = check_columns(
            shipments_df,
            ["shipment_id", "shipment_status"],
            "shipments",
        )
        shipment_item_error = check_columns(
            shipment_items_df,
            ["shipment_id", "order_item_id", "shipped_qty_kg"],
            "shipment_items",
        )

        errors = []
        if shipment_error:
            errors.append(shipment_error)
        if shipment_item_error:
            errors.append(shipment_item_error)
        if errors:
            return make_result(analysis_type, "INSUFFICIENT_DATA", data_issues=errors)

        confirmed_ids = set(
            shipments_df[
                shipments_df["shipment_status"] == "CONFIRMED"
            ]["shipment_id"].tolist()
        )

        for item in shipment_items:
            if item.get("shipment_id") not in confirmed_ids:
                continue

            quantity = to_decimal(item.get("shipped_qty_kg"))
            if quantity is None:
                return make_result(
                    analysis_type,
                    "INSUFFICIENT_DATA",
                    data_issues=[{
                        "code": "INVALID_SHIPMENT_QUANTITY",
                        "message": "출하 수량을 숫자로 변환할 수 없습니다.",
                    }],
                )

            order_item_id = item.get("order_item_id")
            previous = shipped_quantity_map.get(
                order_item_id,
                Decimal("0.00"),
            )
            shipped_quantity_map[order_item_id] = previous + quantity

    data_issues = []
    result_rows = []

    for _, row in confirmed_items_df.iterrows():
        ordered_qty = to_decimal(row["ordered_qty_kg"])
        confirmed_shipped_qty = shipped_quantity_map.get(
            row["order_item_id"],
            Decimal("0.00"),
        )
        remaining_qty = ordered_qty - confirmed_shipped_qty

        if remaining_qty < Decimal("0.00"):
            remaining_status = "OVER_SHIPPED"
            data_issues.append(
                {
                    "code": "OVER_SHIPPED_QUANTITY",
                    "order_item_id": row["order_item_id"],
                    "remaining_qty_kg": float(remaining_qty),
                }
            )
        elif remaining_qty == Decimal("0.00"):
            remaining_status = "FULLY_SHIPPED"
        elif confirmed_shipped_qty > Decimal("0.00"):
            remaining_status = "PARTIALLY_SHIPPED"
        else:
            remaining_status = "NOT_SHIPPED"

        result_rows.append(
            {
                "order_id": row["order_id"],
                "order_item_id": row["order_item_id"],
                "farm_id": row["farm_id"],
                "product_id": row["product_id"],
                "expected_delivery_date": row["expected_delivery_date"],
                "data_source": row["data_source"],
                "ordered_qty_kg": float(ordered_qty),
                "confirmed_shipped_qty_kg": float(confirmed_shipped_qty),
                "remaining_qty_kg": float(remaining_qty),
                "remaining_status": remaining_status,
            }
        )

    status = "COMPLETED_WITH_DATA_ISSUES" if data_issues else "COMPLETED"
    return make_result(
        analysis_type,
        status,
        data=result_rows,
        data_issues=data_issues,
    )


def analyze_inventory_shortage(
    products,
    available_stock_rows,
    order_remaining_rows=None,
    order_data_issues=None,
):
    """안전재고와 선택적인 주문 잔량을 이용해 상품별 부족량을 분석한다."""
    analysis_type = "inventory_shortage"
    if order_remaining_rows is None:
        order_remaining_rows = []
    if order_data_issues is None:
        order_data_issues = []

    if (
        not isinstance(products, list)
        or not isinstance(available_stock_rows, list)
        or not isinstance(order_remaining_rows, list)
        or not isinstance(order_data_issues, list)
    ):
        return make_result(
            analysis_type,
            "INSUFFICIENT_DATA",
            data_issues=[{"code": "INVALID_INPUT", "message": "상품과 가용재고는 리스트여야 합니다."}],
        )

    product_map = {item.get("product_id"): item for item in products}
    available_map = {item.get("product_id"): item for item in available_stock_rows}
    demand_map = {}

    for row in order_remaining_rows:
        product_id = row.get("product_id")
        remaining_qty = to_decimal(row.get("remaining_qty_kg"))

        if (
            product_id is None
            or remaining_qty is None
            or remaining_qty <= Decimal("0.00")
        ):
            continue

        previous = demand_map.get(product_id, Decimal("0.00"))
        demand_map[product_id] = previous + remaining_qty

    results = []
    # 초과 출하 등 주문 잔량 단계의 데이터 이상을 최종 결과에도 유지한다.
    data_issues = list(order_data_issues)

    for product_id, product in product_map.items():
        if (
            product.get("is_active") != "Y"
            or product.get("supply_status") != "AVAILABLE"
        ):
            continue

        available_row = available_map.get(product_id)
        safety_stock = to_decimal(product.get("safety_stock_kg"))

        if available_row is None or safety_stock is None:
            data_issues.append(
                {
                    "code": "INVENTORY_ANALYSIS_DATA_MISSING",
                    "product_id": product_id,
                }
            )
            continue

        available_qty = to_decimal(available_row.get("available_qty_kg"))
        if available_qty is None:
            data_issues.append(
                {
                    "code": "INVALID_AVAILABLE_QUANTITY",
                    "product_id": product_id,
                }
            )
            continue

        remaining_demand = demand_map.get(product_id, Decimal("0.00"))
        safety_gap = max(Decimal("0.00"), safety_stock - available_qty)

        fulfillment_stock = max(Decimal("0.00"), available_qty)
        order_shortage = max(
            Decimal("0.00"),
            remaining_demand - fulfillment_stock,
        )
        projected_qty = available_qty - remaining_demand
        projected_safety_gap = max(
            Decimal("0.00"),
            safety_stock - projected_qty,
        )

        if available_qty < Decimal("0.00"):
            data_issues.append(
                {
                    "code": "NEGATIVE_AVAILABLE_STOCK",
                    "product_id": product_id,
                    "available_qty_kg": float(available_qty),
                }
            )

        if order_shortage > 0:
            shortage_status = "INSUFFICIENT_FOR_ORDER"
        elif (
            projected_safety_gap > Decimal("0.00")
            and remaining_demand > Decimal("0.00")
        ):
            shortage_status = "FULFILLABLE_BELOW_SAFETY"
        elif safety_gap > 0:
            shortage_status = "BELOW_SAFETY_STOCK"
        else:
            shortage_status = "SUFFICIENT_ABOVE_SAFETY"

        results.append(
            {
                "product_id": product_id,
                "product_code": product.get("product_code"),
                "product_name": product.get("product_name"),
                "available_qty_kg": float(available_qty),
                "safety_stock_kg": float(safety_stock),
                "safety_stock_gap_kg": float(safety_gap),
                "remaining_demand_qty_kg": float(remaining_demand),
                "order_shortage_qty_kg": float(order_shortage),
                "projected_qty_after_orders_kg": float(projected_qty),
                "projected_safety_gap_kg": float(projected_safety_gap),
                "shortage_status": shortage_status,
            }
        )

    if not results and data_issues:
        status = "INSUFFICIENT_DATA"
    elif data_issues:
        status = "COMPLETED_WITH_DATA_ISSUES"
    else:
        status = "COMPLETED"

    return make_result(
        analysis_type,
        status,
        data=results,
        data_issues=data_issues,
        limitations=[
            "여러 주문 사이의 재고 배정 우선순위는 적용하지 않았습니다.",
            "안전재고 미달은 출하 금지가 아닌 별도 경고로 계산했습니다.",
        ],
    )


def analyze_shipment_risk(
    order_remaining_rows,
    available_stock_rows,
    products,
    analysis_date,
):
    """주문 잔량, 가용재고, 배송 예정일로 출하 위험을 분석한다."""
    analysis_type = "shipment_risk"
    parsed_analysis_date = parse_date(analysis_date)

    if parsed_analysis_date is None:
        return make_result(
            analysis_type,
            "INSUFFICIENT_DATA",
            data_issues=[{"code": "INVALID_ANALYSIS_DATE", "message": "분석 기준일이 올바르지 않습니다."}],
        )

    input_values = [order_remaining_rows, available_stock_rows, products]
    for value in input_values:
        if not isinstance(value, list):
            return make_result(
                analysis_type,
                "INSUFFICIENT_DATA",
                data_issues=[{"code": "INVALID_INPUT", "message": "출하 위험 분석 데이터는 리스트여야 합니다."}],
            )

    available_map = {item.get("product_id"): item for item in available_stock_rows}
    product_map = {item.get("product_id"): item for item in products}
    result_rows = []
    data_issues = []

    # 필수 데이터 검증을 통과한 주문만 상품별 총수요에 포함한다.
    product_demand_map = {}
    validated_rows = []

    for row in order_remaining_rows:
        remaining_qty = to_decimal(row.get("remaining_qty_kg"))
        product_id = row.get("product_id")
        product = product_map.get(product_id)
        available_row = available_map.get(product_id)
        delivery_date = parse_date(row.get("expected_delivery_date"))

        if remaining_qty is None or product is None or delivery_date is None:
            data_issues.append(
                {
                    "code": "SHIPMENT_RISK_DATA_MISSING",
                    "order_id": row.get("order_id"),
                    "order_item_id": row.get("order_item_id"),
                    "product_id": product_id,
                }
            )
            continue

        if row.get("remaining_status") == "OVER_SHIPPED":
            data_issues.append(
                {
                    "code": "OVER_SHIPPED_QUANTITY",
                    "order_id": row.get("order_id"),
                    "order_item_id": row.get("order_item_id"),
                    "remaining_qty_kg": float(remaining_qty),
                }
            )
            continue

        if available_row is None and product.get("supply_status") != "BLOCKED":
            data_issues.append(
                {
                    "code": "SHIPMENT_RISK_DATA_MISSING",
                    "order_id": row.get("order_id"),
                    "order_item_id": row.get("order_item_id"),
                    "product_id": product_id,
                }
            )
            continue

        available_qty = None
        if available_row is not None:
            available_qty = to_decimal(available_row.get("available_qty_kg"))
            if available_qty is None:
                data_issues.append(
                    {
                        "code": "INVALID_AVAILABLE_QUANTITY",
                        "order_item_id": row.get("order_item_id"),
                    }
                )
                continue

        validated_rows.append(
            {
                "row": row,
                "remaining_qty": remaining_qty,
                "product_id": product_id,
                "product": product,
                "available_row": available_row,
                "available_qty": available_qty,
                "delivery_date": delivery_date,
            }
        )

        if remaining_qty > Decimal("0.00"):
            previous = product_demand_map.get(product_id, Decimal("0.00"))
            product_demand_map[product_id] = previous + remaining_qty

    negative_stock_products = set()

    for validated in validated_rows:
        row = validated["row"]
        remaining_qty = validated["remaining_qty"]
        product_id = validated["product_id"]
        product = validated["product"]
        available_row = validated["available_row"]
        available_qty = validated["available_qty"]
        delivery_date = validated["delivery_date"]

        # 전량 출하된 주문은 공급 상태와 관계없이 남은 출하 위험이 없다.
        if remaining_qty == Decimal("0.00"):
            result_rows.append(
                {
                    "order_id": row.get("order_id"),
                    "order_item_id": row.get("order_item_id"),
                    "product_id": product_id,
                    "product_code": product.get("product_code"),
                    "product_name": product.get("product_name"),
                    "expected_delivery_date": delivery_date.isoformat(),
                    "days_until_delivery": (
                        delivery_date - parsed_analysis_date
                    ).days,
                    "remaining_qty_kg": 0.0,
                    "available_qty_kg": (
                        available_row.get("available_qty_kg")
                        if available_row else None
                    ),
                    "risk": False,
                    "risk_level": None,
                    "risk_reasons": [],
                }
            )
            continue

        risk_reasons = []

        if product.get("supply_status") == "BLOCKED":
            risk_reasons.append(
                {
                    "code": "PRODUCT_SUPPLY_BLOCKED",
                    "message": "상품의 공급 상태가 차단되었습니다.",
                    "evidence": {
                        "supply_block_reason": product.get("supply_block_reason")
                    },
                }
            )

        # 공급 차단 상품은 DB 가용재고 뷰에서 제외되므로 재고 없음과 구분한다.
        if available_row is None:
            if product.get("supply_status") == "BLOCKED":
                available_qty = None

        if available_qty is not None:
            fulfillment_stock = max(Decimal("0.00"), available_qty)
            total_demand = product_demand_map.get(
                product_id,
                Decimal("0.00"),
            )
            total_shortage = max(
                Decimal("0.00"),
                total_demand - fulfillment_stock,
            )

            if available_qty < Decimal("0.00"):
                if product_id not in negative_stock_products:
                    data_issues.append(
                        {
                            "code": "NEGATIVE_AVAILABLE_STOCK",
                            "product_id": product_id,
                            "available_qty_kg": float(available_qty),
                        }
                    )
                    negative_stock_products.add(product_id)

            if total_shortage > Decimal("0.00"):
                risk_reasons.append(
                    {
                        "code": "INSUFFICIENT_AVAILABLE_STOCK",
                        "message": "상품의 전체 주문 잔량보다 가용재고가 적습니다.",
                        "evidence": {
                            "total_remaining_qty_kg": float(total_demand),
                            "available_qty_kg": float(available_qty),
                            "shortage_qty_kg": float(total_shortage),
                            "allocation_priority_applied": False,
                        },
                    }
                )

        usable_lot_count = (
            available_row.get("usable_lot_count", 0)
            if available_row else 0
        )
        if remaining_qty > 0 and usable_lot_count == 0:
            risk_reasons.append(
                {
                    "code": "NO_ELIGIBLE_LOT",
                    "message": "출하에 사용할 수량이 있는 가용 로트가 없습니다.",
                    "evidence": {"usable_lot_count": usable_lot_count},
                }
            )

        if remaining_qty > 0 and delivery_date < parsed_analysis_date:
            risk_reasons.append(
                {
                    "code": "DELIVERY_DATE_PASSED_WITH_REMAINING_QTY",
                    "message": "배송 예정일이 지났지만 미출하 수량이 남아 있습니다.",
                    "evidence": {
                        "expected_delivery_date": delivery_date.isoformat(),
                        "remaining_qty_kg": float(remaining_qty),
                    },
                }
            )

        result_rows.append(
            {
                "order_id": row.get("order_id"),
                "order_item_id": row.get("order_item_id"),
                "product_id": product_id,
                "product_code": product.get("product_code"),
                "product_name": product.get("product_name"),
                "expected_delivery_date": delivery_date.isoformat(),
                "days_until_delivery": (delivery_date - parsed_analysis_date).days,
                "remaining_qty_kg": float(remaining_qty),
                "available_qty_kg": (
                    float(available_qty) if available_qty is not None else None
                ),
                "risk": bool(risk_reasons),
                "risk_level": None,
                "risk_reasons": risk_reasons,
            }
        )

    if not result_rows and data_issues:
        status = "INSUFFICIENT_DATA"
    elif data_issues:
        status = "COMPLETED_WITH_DATA_ISSUES"
    else:
        status = "COMPLETED"

    return make_result(
        analysis_type,
        status,
        data=result_rows,
        data_issues=data_issues,
        limitations=[
            "배송 예정일 임박 기준은 적용하지 않았습니다.",
            "농장 배송 소요일을 공식 출하 기한으로 사용하지 않았습니다.",
            "여러 주문 사이의 재고 배정 우선순위는 적용하지 않았습니다.",
            "위험 등급은 기준이 확정되지 않아 계산하지 않았습니다.",
        ],
    )
