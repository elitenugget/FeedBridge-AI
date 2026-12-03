"""챗봇의 질문 분류, 데이터 조회, 분석, 답변 생성을 순서대로 처리한다."""

import re
from uuid import uuid4

from app import analysis
from app import nlp
from app import ollama_api
from app import prompts
from app import spring_api


NLP_MODEL = None
CONVERSATIONS = {}


def initialize_chatbot(csv_path):
    """의도 분류 CSV를 읽고 TF-IDF 모델을 한 번 준비한다."""
    global NLP_MODEL

    intent_data = nlp.load_intent_data(csv_path)
    NLP_MODEL = nlp.create_intent_model(intent_data)

    return {
        "success": True,
        "example_count": len(intent_data),
    }


def validate_settings(settings):
    """임의의 기본값을 사용하지 않도록 필수 설정을 확인한다."""
    required_settings = [
        "spring_base_url",
        "spring_timeout",
        "ollama_timeout",
        "minimum_similarity",
        "minimum_difference",
        "data_source",
        "conversation_history_limit",
    ]

    missing_settings = []
    for name in required_settings:
        if name not in settings or settings[name] is None:
            missing_settings.append(name)

    if missing_settings:
        return {
            "success": False,
            "error": "필수 설정이 없습니다.",
            "missing_settings": missing_settings,
        }

    if settings["data_source"] not in {"ACTUAL", "SIMULATED"}:
        return {
            "success": False,
            "error": "data_source는 ACTUAL 또는 SIMULATED여야 합니다.",
            "missing_settings": [],
        }

    if settings["conversation_history_limit"] <= 0:
        return {
            "success": False,
            "error": "conversation_history_limit는 0보다 커야 합니다.",
            "missing_settings": [],
        }

    return {"success": True, "error": None, "missing_settings": []}


def make_response(
    status,
    conversation_id,
    intent=None,
    confidence=0.0,
    answer=None,
    evidence=None,
    clarification=None,
    warnings=None,
    error=None,
):
    """React에 반환할 최종 응답 딕셔너리를 만든다."""
    return {
        "request_id": str(uuid4()),
        "conversation_id": conversation_id,
        "status": status,
        "intent": {
            "code": intent,
            "confidence": confidence,
        },
        "answer": answer,
        "evidence": evidence,
        "clarification": clarification,
        "warnings": warnings or [],
        "error": error,
    }


def get_conversation_context(conversation_id):
    """메모리에 저장된 마지막 대화 문맥을 가져온다."""
    conversation = CONVERSATIONS.get(conversation_id)

    if not conversation:
        return None

    return {
        "last_intent": conversation.get("last_intent"),
        "last_conditions": conversation.get("last_conditions", {}),
    }


def save_conversation(
    conversation_id,
    question,
    answer,
    intent,
    conditions,
    history_limit,
):
    """현재 프로세스 메모리에 최근 대화와 조회 조건을 저장한다."""
    conversation = CONVERSATIONS.get(
        conversation_id,
        {
            "messages": [],
            "last_intent": None,
            "last_conditions": {},
        },
    )

    conversation["messages"].append(
        {
            "role": "user",
            "content": question,
        }
    )
    conversation["messages"].append(
        {
            "role": "assistant",
            "content": answer,
        }
    )

    conversation["messages"] = conversation["messages"][-history_limit:]
    conversation["last_intent"] = intent
    conversation["last_conditions"] = conditions
    CONVERSATIONS[conversation_id] = conversation


def can_use_previous_conditions(previous_intent, current_intent):
    """현재 질문에 이전 조회 대상을 사용할 수 있는지 확인한다."""
    if previous_intent == current_intent:
        return True

    related_intents = {
        "order_inquiry": {"inventory_shortage_analysis", "shipment_risk_analysis"},
        "inventory_shortage_analysis": {"order_inquiry", "shipment_risk_analysis"},
        "shipment_risk_analysis": {"order_inquiry", "inventory_shortage_analysis"},
        "product_inquiry": {"inventory_inquiry", "inventory_shortage_analysis"},
        "inventory_inquiry": {"product_inquiry", "inventory_shortage_analysis"},
    }

    return current_intent in related_intents.get(previous_intent, set())


def merge_previous_conditions(conditions, conversation_context, current_intent):
    """후속 질문에 명시되지 않은 조회 조건만 이전 문맥으로 보완한다."""
    if not conversation_context:
        return conditions

    previous_intent = conversation_context.get("last_intent")
    if not can_use_previous_conditions(previous_intent, current_intent):
        return conditions

    previous_conditions = conversation_context.get("last_conditions", {})
    merged_conditions = dict(conditions)

    for name, value in previous_conditions.items():
        if merged_conditions.get(name) is None and value is not None:
            merged_conditions[name] = value

    return merged_conditions


def read_api_result(result):
    """spring_api.py 결과에서 데이터 또는 오류를 꺼낸다."""
    if result.get("success"):
        return result.get("data"), None

    # 404는 통신 실패가 아니라 조회 조건에 맞는 데이터가 없는 경우이다.
    if result.get("result_type") == "no_data":
        return None, None

    return None, result.get("error") or "Spring Boot 데이터 조회에 실패했습니다."


def get_unsupported_conditions(intent, conditions):
    """현재 Spring API로 처리할 수 없는 검색 조건 이름을 반환한다."""
    supported_by_intent = {
        "product_inquiry": {
            "product_id", "product_code", "product_name", "status",
        },
        "lot_inquiry": {
            "lot_id", "lot_number", "product_id", "status",
            "start_date", "end_date", "relative_period",
        },
        "order_inquiry": {
            "order_id", "order_item_id", "product_id", "farm_id", "status",
            "start_date", "end_date", "relative_period",
        },
        "shipment_inquiry": {
            "shipment_id", "order_item_id", "lot_id", "status", "latest",
        },
    }

    ignored_names = {"latest"}
    unsupported = []
    supported = supported_by_intent.get(intent, set())

    for name, value in conditions.items():
        has_value = value is not None and value is not False and value != ""
        if has_value and name not in supported and name not in ignored_names:
            unsupported.append(name)

    return unsupported


def query_product_data(conditions, base_url, timeout):
    """상품 조회 조건에 맞는 Spring API를 호출한다."""
    if conditions.get("product_id") is not None:
        return read_api_result(
            spring_api.get_product(base_url, timeout, conditions["product_id"])
        )

    keyword = conditions.get("product_code") or conditions.get("product_name")
    if keyword:
        data, error = read_api_result(
            spring_api.search_products(base_url, timeout, keyword)
        )
    elif conditions.get("status") in {"AVAILABLE", "BLOCKED"}:
        data, error = read_api_result(
            spring_api.get_products_by_supply_status(
                base_url,
                timeout,
                conditions["status"],
            )
        )
    elif conditions.get("status") in {"Y", "N"}:
        data, error = read_api_result(
            spring_api.get_products_by_active_status(
                base_url,
                timeout,
                conditions["status"],
            )
        )
    else:
        data, error = read_api_result(
            spring_api.get_all_products(base_url, timeout)
        )

    if error is not None or not isinstance(data, list):
        return data, error

    # 검색 API가 한 번에 받지 못하는 보조 조건은 조회 결과에서 확인한다.
    status = conditions.get("status")
    if status in {"AVAILABLE", "BLOCKED"}:
        data = [item for item in data if item.get("supply_status") == status]
    elif status in {"Y", "N"}:
        data = [item for item in data if item.get("is_active") == status]

    if conditions.get("product_code"):
        data = [
            item
            for item in data
            if item.get("product_code") == conditions["product_code"]
        ]

    return data, None


def query_lot_data(conditions, base_url, timeout):
    """로트 조회 조건에 맞는 Spring API를 호출한다."""
    if conditions.get("lot_id") is not None:
        return read_api_result(
            spring_api.get_lot(base_url, timeout, conditions["lot_id"])
        )

    if conditions.get("product_id") is not None:
        data, error = read_api_result(
            spring_api.get_lots_by_product(base_url, timeout, conditions["product_id"])
        )
    elif conditions.get("start_date") and conditions.get("end_date"):
        data, error = read_api_result(
            spring_api.get_expiring_lots(
                base_url,
                timeout,
                conditions["start_date"],
                conditions["end_date"],
            )
        )
    elif conditions.get("status") in {"AVAILABLE", "BLOCKED"}:
        data, error = read_api_result(
            spring_api.get_lots_by_quality_status(
                base_url,
                timeout,
                conditions["status"],
            )
        )
    else:
        data, error = read_api_result(
            spring_api.get_all_lots(base_url, timeout)
        )

    if error is not None or not isinstance(data, list):
        return data, error

    # 기존 Spring API에는 로트 번호 검색이 없어 조회 결과에서 일치 항목을 찾는다.
    if conditions.get("lot_number"):
        lot_number = conditions["lot_number"]
        data = [item for item in data if item.get("lot_number") == lot_number]

    if conditions.get("status") in {"AVAILABLE", "BLOCKED"}:
        status = conditions["status"]
        data = [item for item in data if item.get("quality_status") == status]

    return data, None


def query_order_data(conditions, base_url, timeout):
    """주문 조회 조건에 맞는 Spring API를 호출한다."""
    if conditions.get("order_id") is not None:
        order_id = conditions["order_id"]
        order, error = read_api_result(
            spring_api.get_order(base_url, timeout, order_id)
        )
        if error:
            return None, error
        if order is None:
            return None, None

        items, error = read_api_result(
            spring_api.get_order_items_by_order(base_url, timeout, order_id)
        )
        if error:
            return None, error

        return {"order": order, "order_items": items}, None

    if conditions.get("farm_id") is not None:
        data, error = read_api_result(
            spring_api.get_orders_by_farm(base_url, timeout, conditions["farm_id"])
        )
        if error is None and conditions.get("status") and isinstance(data, list):
            data = [
                item
                for item in data
                if item.get("order_status") == conditions["status"]
            ]
        return data, error

    if conditions.get("order_item_id") is not None:
        return read_api_result(
            spring_api.get_order_item(
                base_url,
                timeout,
                conditions["order_item_id"],
            )
        )

    if conditions.get("product_id") is not None:
        return read_api_result(
            spring_api.get_order_items_by_product(
                base_url,
                timeout,
                conditions["product_id"],
            )
        )

    if conditions.get("start_date") and conditions.get("end_date"):
        start_at = conditions["start_date"] + "T00:00:00"
        end_at = conditions["end_date"] + "T23:59:59"
        data, error = read_api_result(
            spring_api.get_orders_by_period(base_url, timeout, start_at, end_at)
        )
        if error is None and conditions.get("status") and isinstance(data, list):
            data = [
                item
                for item in data
                if item.get("order_status") == conditions["status"]
            ]
        return data, error

    if conditions.get("status"):
        return read_api_result(
            spring_api.get_orders_by_status(base_url, timeout, conditions["status"])
        )

    return read_api_result(spring_api.get_all_orders(base_url, timeout))


def query_shipment_data(conditions, base_url, timeout):
    """출하 조회 조건에 맞는 Spring API를 호출한다."""
    if conditions.get("shipment_id") is not None:
        shipment_id = conditions["shipment_id"]
        shipment, error = read_api_result(
            spring_api.get_shipment(base_url, timeout, shipment_id)
        )
        if error:
            return None, error
        if shipment is None:
            return None, None

        items, error = read_api_result(
            spring_api.get_shipment_items_by_shipment(base_url, timeout, shipment_id)
        )
        if error:
            return None, error

        return {"shipment": shipment, "shipment_items": items}, None

    if conditions.get("order_item_id") is not None:
        return read_api_result(
            spring_api.get_shipment_items_by_order_item(
                base_url,
                timeout,
                conditions["order_item_id"],
            )
        )

    if conditions.get("lot_id") is not None:
        return read_api_result(
            spring_api.get_shipment_items_by_lot(
                base_url,
                timeout,
                conditions["lot_id"],
            )
        )

    if conditions.get("latest"):
        data, error = read_api_result(
            spring_api.get_newest_shipments(base_url, timeout)
        )
        if error is None and conditions.get("status") and isinstance(data, list):
            data = [
                item
                for item in data
                if item.get("shipment_status") == conditions["status"]
            ]
        return data, error

    if conditions.get("status"):
        return read_api_result(
            spring_api.get_shipments_by_status(base_url, timeout, conditions["status"])
        )

    return read_api_result(spring_api.get_all_shipments(base_url, timeout))


def query_basic_data(intent, conditions, base_url, timeout):
    """일반 상품·로트·주문·출하 조회를 처리한다."""
    if intent == "product_inquiry":
        return query_product_data(conditions, base_url, timeout)

    if intent == "lot_inquiry":
        return query_lot_data(conditions, base_url, timeout)

    if intent == "order_inquiry":
        return query_order_data(conditions, base_url, timeout)

    if intent == "shipment_inquiry":
        return query_shipment_data(conditions, base_url, timeout)

    return None, "지원하지 않는 일반 조회 의도입니다."


def get_all_analysis_data(base_url, timeout, data_source, intent):
    """재고 및 출하 분석에 필요한 기존 API 데이터를 조회한다."""
    api_calls = {
        "products": spring_api.get_all_products(base_url, timeout),
        "lots": spring_api.get_all_lots(base_url, timeout),
        "stock_movements": spring_api.get_all_stock_movements(base_url, timeout),
    }

    if intent in {"inventory_shortage_analysis", "shipment_risk_analysis"}:
        api_calls["orders"] = spring_api.get_all_orders(base_url, timeout)
        api_calls["order_items"] = spring_api.get_all_order_items(base_url, timeout)
        api_calls["shipments"] = spring_api.get_all_shipments(base_url, timeout)
        api_calls["shipment_items"] = spring_api.get_all_shipment_items(
            base_url,
            timeout,
        )

    result = {
        "products": [],
        "lots": [],
        "stock_movements": [],
        "orders": [],
        "order_items": [],
        "shipments": [],
        "shipment_items": [],
    }

    for name, api_result in api_calls.items():
        data, error = read_api_result(api_result)
        if error:
            return None, error
        result[name] = data if isinstance(data, list) else []

    # ACTUAL과 SIMULATED 주문을 섞지 않는다.
    result["orders"] = [
        item
        for item in result["orders"]
        if item.get("data_source") == data_source
    ]

    order_ids = {item.get("order_id") for item in result["orders"]}
    result["order_items"] = [
        item
        for item in result["order_items"]
        if item.get("order_id") in order_ids
    ]

    order_item_ids = {
        item.get("order_item_id") for item in result["order_items"]
    }
    result["shipment_items"] = [
        item
        for item in result["shipment_items"]
        if item.get("order_item_id") in order_item_ids
    ]

    shipment_ids = {
        item.get("shipment_id") for item in result["shipment_items"]
    }
    result["shipments"] = [
        item
        for item in result["shipments"]
        if item.get("shipment_id") in shipment_ids
    ]

    return result, None


def filter_analysis_scope(data, conditions):
    """질문에 상품 또는 주문 ID가 있으면 분석 범위를 줄인다."""
    filtered = {name: list(rows) for name, rows in data.items()}

    # 로트 ID가 있으면 해당 로트와 그 로트의 상품만 남긴다.
    if conditions.get("lot_id") is not None:
        lot_id = conditions["lot_id"]
        filtered["lots"] = [
            item for item in filtered["lots"] if item.get("lot_id") == lot_id
        ]

        lot_product_ids = {
            item.get("product_id") for item in filtered["lots"]
        }
        filtered["products"] = [
            item
            for item in filtered["products"]
            if item.get("product_id") in lot_product_ids
        ]

        filtered["stock_movements"] = [
            item
            for item in filtered["stock_movements"]
            if item.get("lot_id") == lot_id
        ]

    if conditions.get("order_id") is not None:
        order_id = conditions["order_id"]
        filtered["orders"] = [
            item for item in filtered["orders"] if item.get("order_id") == order_id
        ]

        order_ids = {item.get("order_id") for item in filtered["orders"]}
        filtered["order_items"] = [
            item
            for item in filtered["order_items"]
            if item.get("order_id") in order_ids
        ]

    product_rows = filtered["products"]
    product_condition_names = [
        "product_id",
        "product_code",
        "product_name",
        "livestock_type",
        "feeding_stage",
    ]
    explicit_product_condition = any(
        conditions.get(name) is not None
        for name in product_condition_names
    )

    if conditions.get("product_id") is not None:
        product_rows = [
            item
            for item in product_rows
            if item.get("product_id") == conditions["product_id"]
        ]

    if conditions.get("product_code"):
        product_rows = [
            item
            for item in product_rows
            if item.get("product_code") == conditions["product_code"]
        ]

    if conditions.get("product_name"):
        keyword = conditions["product_name"].lower()
        product_rows = [
            item
            for item in product_rows
            if keyword in str(item.get("product_name") or "").lower()
        ]

    if conditions.get("livestock_type"):
        product_rows = [
            item
            for item in product_rows
            if item.get("livestock_type") == conditions["livestock_type"]
        ]

    if conditions.get("feeding_stage"):
        product_rows = [
            item
            for item in product_rows
            if item.get("feeding_stage") == conditions["feeding_stage"]
        ]

    product_ids = {item.get("product_id") for item in product_rows}

    if explicit_product_condition:
        filtered["order_items"] = [
            item
            for item in filtered["order_items"]
            if item.get("product_id") in product_ids
        ]
    else:
        for item in filtered["order_items"]:
            product_ids.add(item.get("product_id"))

    if product_ids or explicit_product_condition:
        filtered["products"] = [
            item
            for item in filtered["products"]
            if item.get("product_id") in product_ids
        ]
        filtered["lots"] = [
            item
            for item in filtered["lots"]
            if item.get("product_id") in product_ids
        ]

        lot_ids = {item.get("lot_id") for item in filtered["lots"]}
        filtered["stock_movements"] = [
            item
            for item in filtered["stock_movements"]
            if item.get("lot_id") in lot_ids
        ]

    order_item_ids = {
        item.get("order_item_id") for item in filtered["order_items"]
    }
    filtered["shipment_items"] = [
        item
        for item in filtered["shipment_items"]
        if item.get("order_item_id") in order_item_ids
    ]

    shipment_ids = {
        item.get("shipment_id") for item in filtered["shipment_items"]
    }
    filtered["shipments"] = [
        item
        for item in filtered["shipments"]
        if item.get("shipment_id") in shipment_ids
    ]

    return filtered


def summarize_analysis_data(data):
    """Ollama에 원본 전체 대신 필요한 조회 요약만 전달한다."""
    product_summary = []
    for item in data["products"]:
        product_summary.append(
            {
                "product_id": item.get("product_id"),
                "product_code": item.get("product_code"),
                "product_name": item.get("product_name"),
                "safety_stock_kg": item.get("safety_stock_kg"),
                "supply_status": item.get("supply_status"),
                "supply_block_reason": item.get("supply_block_reason"),
            }
        )

    order_summary = []
    for item in data["orders"]:
        order_summary.append(
            {
                "order_id": item.get("order_id"),
                "expected_delivery_date": item.get("expected_delivery_date"),
                "order_status": item.get("order_status"),
                "data_source": item.get("data_source"),
            }
        )

    return {
        "counts": {
            "products": len(data["products"]),
            "lots": len(data["lots"]),
            "orders": len(data["orders"]),
            "order_items": len(data["order_items"]),
            "shipments": len(data["shipments"]),
            "shipment_items": len(data["shipment_items"]),
        },
        "products": product_summary,
        "orders": order_summary,
    }


def summarize_query_data_for_prompt(query_data):
    """분석 질문은 전체 원본 대신 건수만 Ollama에 전달한다."""
    if not isinstance(query_data, dict):
        return query_data

    counts = query_data.get("counts")
    products = query_data.get("products") or []
    orders = query_data.get("orders") or []

    # 단건 또는 소량 조회는 식별 정보를 함께 전달한다.
    if len(products) <= 10 and len(orders) <= 10:
        return query_data

    return {"counts": counts}


def summarize_analysis_result_for_prompt(analysis_result):
    """Ollama 컨텍스트를 넘지 않도록 분석 결과를 요약한다."""
    if not isinstance(analysis_result, dict):
        return analysis_result

    rows = analysis_result.get("data") or []
    allowed_fields = {
        "lot_id", "lot_number", "current_qty_kg",
        "product_id", "product_code", "product_name",
        "available_qty_kg", "safety_stock_kg", "safety_stock_gap_kg",
        "remaining_demand_qty_kg", "order_shortage_qty_kg",
        "projected_qty_after_orders_kg", "projected_safety_gap_kg",
        "shortage_status", "order_id", "order_item_id",
        "expected_delivery_date", "remaining_qty_kg", "risk",
        "risk_reasons",
    }

    def select_fields(item):
        return {
            key: value
            for key, value in item.items()
            if key in allowed_fields and value is not None
        }

    if len(rows) <= 10:
        summary = dict(analysis_result)
        summary["data"] = [select_fields(item) for item in rows]
        summary.pop("limitations", None)
        return summary

    summary = {
        "analysis_type": analysis_result.get("analysis_type"),
        "status": analysis_result.get("status"),
        "total_result_count": len(rows),
        "shown_result_count": 10,
        "omitted_result_count": len(rows) - 10,
        "data": [select_fields(item) for item in rows[:10]],
        "data_issues": analysis_result.get("data_issues") or [],
    }
    if analysis_result.get("analysis_type") == "SHIPMENT_RISK":
        order_ids = {item.get("order_id") for item in rows if item.get("order_id") is not None}
        shown_order_ids = {
            item.get("order_id") for item in rows[:10] if item.get("order_id") is not None
        }
        summary["total_order_count"] = len(order_ids)
        summary["shown_order_count"] = len(shown_order_ids)
    return summary


def select_relevant_analysis_rows(intent, analysis_result):
    """질문 결론과 직접 관련된 부족 또는 위험 결과만 남긴다."""
    if not isinstance(analysis_result, dict):
        return analysis_result

    rows = analysis_result.get("data") or []

    if intent == "inventory_shortage_analysis":
        rows = [
            item
            for item in rows
            if item.get("shortage_status") != "SUFFICIENT_ABOVE_SAFETY"
        ]
    elif intent == "shipment_risk_analysis":
        rows = [item for item in rows if item.get("risk") is True]
    else:
        return analysis_result

    selected = dict(analysis_result)
    selected["data"] = rows
    return selected


def summarize_basic_query_data(intent, query_data):
    """일반 조회 결과에서 답변 생성에 필요한 필드만 선택한다."""
    field_map = {
        "product_inquiry": [
            "product_id",
            "product_code",
            "product_name",
            "livestock_type",
            "feeding_stage",
            "safety_stock_kg",
            "supply_status",
            "supply_block_reason",
            "is_active",
        ],
        "lot_inquiry": [
            "lot_id",
            "product_id",
            "lot_number",
            "manufactured_on",
            "expires_on",
            "quality_status",
            "block_reason",
        ],
        "order_inquiry": [
            "order_id",
            "farm_id",
            "ordered_at",
            "expected_delivery_date",
            "order_status",
            "data_source",
            "order_item_id",
            "product_id",
            "ordered_qty_kg",
        ],
        "shipment_inquiry": [
            "shipment_id",
            "shipment_status",
            "shipped_at",
            "shipment_item_id",
            "order_item_id",
            "lot_id",
            "shipped_qty_kg",
        ],
    }

    fields = field_map.get(intent, [])

    def select_fields(item):
        if not isinstance(item, dict):
            return item

        selected = {}
        for field in fields:
            if field in item:
                selected[field] = item[field]
        return selected

    if isinstance(query_data, list):
        return {
            "count": len(query_data),
            "records": [select_fields(item) for item in query_data],
        }

    if isinstance(query_data, dict):
        if any(field in query_data for field in fields):
            return {
                "count": 1,
                "records": [select_fields(query_data)],
            }

        summary = {}
        for name, value in query_data.items():
            if isinstance(value, list):
                summary[name] = {
                    "count": len(value),
                    "records": [select_fields(item) for item in value],
                }
            else:
                summary[name] = select_fields(value)
        return summary

    return query_data


def run_data_analysis(intent, conditions, settings, analysis_date):
    """재고 조회, 재고 부족, 출하 위험 의도에 필요한 분석을 실행한다."""
    data, error = get_all_analysis_data(
        settings["spring_base_url"],
        settings["spring_timeout"],
        settings["data_source"],
        intent,
    )
    if error:
        return None, None, error

    data = filter_analysis_scope(data, conditions)
    query_summary = summarize_analysis_data(data)

    lot_stock_result = analysis.calculate_lot_stock(
        data["lots"],
        data["stock_movements"],
    )
    if lot_stock_result["status"] == "INSUFFICIENT_DATA":
        return query_summary, lot_stock_result, None

    available_result = analysis.calculate_product_available_stock(
        data["products"],
        lot_stock_result["data"],
        analysis_date,
    )
    if available_result["status"] == "INSUFFICIENT_DATA":
        return query_summary, available_result, None

    if intent == "inventory_inquiry":
        # 로트 ID 질문은 상품별 가용재고가 아니라 해당 로트의 현재고를 반환한다.
        if conditions.get("lot_id") is not None:
            return query_summary, lot_stock_result, None
        return query_summary, available_result, None

    order_result = analysis.calculate_order_remaining(
        data["orders"],
        data["order_items"],
        data["shipments"],
        data["shipment_items"],
    )
    if order_result["status"] == "INSUFFICIENT_DATA":
        return query_summary, order_result, None

    if intent == "inventory_shortage_analysis":
        shortage_result = analysis.analyze_inventory_shortage(
            data["products"],
            available_result["data"],
            order_result["data"],
            order_result["data_issues"],
        )
        shortage_result = select_relevant_analysis_rows(
            intent,
            shortage_result,
        )
        return query_summary, shortage_result, None

    if intent == "shipment_risk_analysis":
        risk_result = analysis.analyze_shipment_risk(
            order_result["data"],
            available_result["data"],
            data["products"],
            analysis_date,
        )
        risk_result = select_relevant_analysis_rows(intent, risk_result)
        return query_summary, risk_result, None

    return query_summary, None, "지원하지 않는 분석 의도입니다."


def has_no_data(data):
    """조회 결과가 비어 있는지 확인한다."""
    if data is None:
        return True

    if isinstance(data, list):
        return len(data) == 0

    if isinstance(data, dict):
        if not data:
            return True

        values = list(data.values())
        return all(value is None or value == [] or value == {} for value in values)

    return False


def make_fallback_answer(response_type, query_data, analysis_result):
    """Ollama 호출 실패 시 실제 결과만 이용해 기본 답변을 만든다."""
    if response_type == "no_data":
        return "조건에 해당하는 데이터를 찾을 수 없습니다."

    if response_type == "insufficient_data":
        return "현재 제공된 데이터만으로는 분석할 수 없습니다. 데이터 이상 및 제한 사항을 확인해 주세요."

    if response_type == "inventory" and analysis_result:
        rows = analysis_result.get("data") or []
        lines = [f"재고 조회 결과는 {len(rows)}건입니다."]
        for item in rows:
            if "current_qty_kg" in item:
                lines.append(
                    f"로트 ID {item.get('lot_id')}, "
                    f"로트 번호 {item.get('lot_number')}: "
                    f"현재고 {item.get('current_qty_kg')}kg입니다."
                )
            else:
                lines.append(
                    f"상품 ID {item.get('product_id')}, "
                    f"상품 코드 {item.get('product_code')}, "
                    f"상품명 {item.get('product_name')}: "
                    f"가용재고 {item.get('available_qty_kg')}kg입니다."
                )
        return "\n".join(lines)

    if response_type == "inventory_shortage" and analysis_result:
        rows = analysis_result.get("data") or []
        if len(rows) > 20:
            status_counts = {}
            identifiers = []
            for item in rows:
                status = item.get("shortage_status")
                status_counts[status] = status_counts.get(status, 0) + 1
                identifiers.append(
                    f"{item.get('product_id')}({item.get('product_code')})"
                )

            status_names = {
                "INSUFFICIENT_FOR_ORDER": "주문 수량 대비 부족",
                "FULFILLABLE_BELOW_SAFETY": "출하 가능·안전재고 미달",
                "BELOW_SAFETY_STOCK": "현재 안전재고 미달",
            }
            count_text = ", ".join(
                f"{status_names.get(status, status)} {count}건"
                for status, count in status_counts.items()
            )
            shown_identifiers = identifiers[:20]
            omitted_count = len(identifiers) - len(shown_identifiers)
            return (
                f"재고 부족 상품은 총 {len(rows)}개입니다. "
                f"상태별로 {count_text}입니다.\n"
                f"대상 상품 예시 {len(shown_identifiers)}건의 ID(상품 코드): "
                f"{', '.join(shown_identifiers)}\n"
                f"나머지 {omitted_count}건은 생략했습니다."
            )

        lines = []
        for item in rows:
            status = item.get("shortage_status")
            if status == "INSUFFICIENT_FOR_ORDER":
                conclusion = "주문 수량을 충족하기 위한 재고가 부족합니다."
            elif status == "FULFILLABLE_BELOW_SAFETY":
                conclusion = "주문 출하는 가능하지만 출하 후 안전재고가 부족합니다."
            elif status == "BELOW_SAFETY_STOCK":
                conclusion = "현재 가용재고가 안전재고보다 부족합니다."
            else:
                conclusion = "주문 반영 후에도 안전재고를 충족합니다."

            name = item.get("product_name") or item.get("product_code")
            product_id = item.get("product_id")
            product_code = item.get("product_code")
            lines.append(
                f"상품 ID {product_id}, 상품 코드 {product_code}, "
                f"상품명 {name}: {conclusion} "
                f"가용재고 {item.get('available_qty_kg')}kg, "
                f"안전재고 {item.get('safety_stock_kg')}kg, "
                f"현재 안전재고 부족량 {item.get('safety_stock_gap_kg')}kg, "
                f"전체 주문 잔량 {item.get('remaining_demand_qty_kg')}kg, "
                f"주문 부족량 {item.get('order_shortage_qty_kg')}kg, "
                f"주문 반영 후 예상재고 "
                f"{item.get('projected_qty_after_orders_kg')}kg, "
                f"주문 반영 후 안전재고 부족량 "
                f"{item.get('projected_safety_gap_kg')}kg입니다."
            )
        return "\n".join(lines)

    if response_type == "shipment_risk" and analysis_result:
        rows = analysis_result.get("data") or []
        if len(rows) > 20:
            order_ids = []
            reason_counts = {}
            for item in rows:
                order_id = item.get("order_id")
                if order_id not in order_ids:
                    order_ids.append(order_id)
                for reason in item.get("risk_reasons") or []:
                    message = reason.get("message")
                    if message:
                        reason_counts[message] = reason_counts.get(message, 0) + 1

            reason_text = "; ".join(
                f"{message} {count}건"
                for message, count in reason_counts.items()
            )
            shown_order_ids = order_ids[:20]
            omitted_count = len(order_ids) - len(shown_order_ids)
            return (
                f"출하 위험 주문은 {len(order_ids)}건이며, "
                f"위험 주문 품목은 {len(rows)}건입니다. "
                f"근거별 품목 수는 {reason_text}입니다.\n"
                f"위험 주문 ID 예시 {len(shown_order_ids)}건: "
                f"{', '.join(str(value) for value in shown_order_ids)}\n"
                f"나머지 위험 주문 {omitted_count}건은 생략했습니다."
            )

        lines = []
        for item in rows:
            risk_text = "출하 위험이 있습니다" if item.get("risk") else "출하 위험이 없습니다"
            reasons = []
            for reason in item.get("risk_reasons") or []:
                if reason.get("message"):
                    reasons.append(reason["message"])
            reason_text = f" 근거: {'; '.join(reasons)}" if reasons else ""
            lines.append(
                f"주문 {item.get('order_id')}번, {item.get('product_name')}: "
                f"{risk_text}. 미출하 수량 {item.get('remaining_qty_kg')}kg, "
                f"가용재고 {item.get('available_qty_kg')}kg, "
                f"배송 예정일 {item.get('expected_delivery_date')}.{reason_text}"
            )
        return "\n".join(lines)

    records = get_query_records(query_data)
    if records:
        field_names = {
            "product_id": "상품 ID",
            "product_code": "상품 코드",
            "product_name": "상품명",
            "livestock_type": "축종",
            "feeding_stage": "급여 단계",
            "safety_stock_kg": "안전재고",
            "supply_status": "공급 상태",
            "supply_block_reason": "공급 차단 사유",
            "is_active": "사용 여부",
            "lot_id": "로트 ID",
            "lot_number": "로트 번호",
            "manufactured_on": "제조일",
            "expires_on": "유통기한",
            "quality_status": "품질 상태",
            "order_id": "주문 ID",
            "farm_id": "농장 ID",
            "expected_delivery_date": "배송 예정일",
            "order_status": "주문 상태",
            "data_source": "데이터 출처",
            "order_item_id": "주문 품목 ID",
            "ordered_qty_kg": "주문 수량",
            "shipment_id": "출하 ID",
            "shipment_item_id": "출하 품목 ID",
            "shipped_qty_kg": "출하 수량",
            "shipment_status": "출하 상태",
            "shipped_at": "출하일시",
        }
        status_names = {
            "AVAILABLE": "가능",
            "BLOCKED": "차단",
            "CONFIRMED": "확정",
            "DRAFT": "작성 중",
            "CANCELLED": "취소",
            "Y": "사용",
            "N": "미사용",
            "ACTUAL": "실제 데이터",
            "SIMULATED": "시뮬레이션 데이터",
        }
        lines = [f"조회 결과는 {len(records)}건입니다."]
        for index, record in enumerate(records, start=1):
            values = []
            for key, value in record.items():
                if value is not None and key in field_names:
                    values.append(
                        f"{field_names[key]}: {status_names.get(value, value)}"
                    )
            lines.append(f"{index}. " + ", ".join(values))
        return "\n".join(lines)

    if isinstance(query_data, list):
        return f"조회된 데이터는 {len(query_data)}건입니다. 상세 결과를 확인해 주세요."

    return "조회가 완료되었습니다. 상세 결과를 확인해 주세요."


def get_query_records(query_data):
    """조회 결과에서 실제 레코드 목록을 꺼낸다."""
    if isinstance(query_data, list):
        return query_data

    if not isinstance(query_data, dict):
        return []

    if isinstance(query_data.get("records"), list):
        return query_data["records"]

    id_fields = {"product_id", "lot_id", "order_id", "shipment_id"}
    if id_fields.intersection(query_data.keys()):
        return [query_data]

    records = []
    for value in query_data.values():
        if isinstance(value, dict) and isinstance(value.get("records"), list):
            records.extend(value["records"])
        elif isinstance(value, dict):
            records.append(value)
    return records


def answer_contains_number(answer, value):
    """답변에 분석 수량이 같은 숫자로 포함됐는지 확인한다."""
    if value is None:
        return True
    number = f"{float(value):g}"
    pattern = rf"(?<!\d){re.escape(number)}(?:\.0+)?(?!\d)"
    return re.search(pattern, answer) is not None


def answer_contains_labeled_number(answer, labels, value, distance=20):
    """항목명 가까이에 실제 수량이 표시됐는지 확인한다."""
    if value is None:
        return True

    number = f"{float(value):g}"
    number_pattern = rf"(?<!\d){re.escape(number)}(?:\.0+)?(?!\d)"
    label_pattern = "(?:" + "|".join(re.escape(label) for label in labels) + ")"
    gap = rf"[^\n]{{0,{distance}}}"
    pattern = rf"(?:{label_pattern}{gap}{number_pattern}|{number_pattern}{gap}{label_pattern})"
    return re.search(pattern, answer) is not None


def answer_contains_risk_count(answer, value, item_count=False):
    """위험 주문 건수와 위험 주문 품목 건수를 구분해서 확인한다."""
    number = f"{float(value):g}"
    number_pattern = rf"(?<!\d){re.escape(number)}(?:\.0+)?(?!\d)"
    if item_count:
        label_pattern = r"(?:출하\s*)?위험 주문 품목"
    else:
        label_pattern = r"(?:출하\s*)?위험 주문(?!\s*품목)"
    pattern = rf"{label_pattern}[^\n\d]{{0,12}}{number_pattern}"
    return re.search(pattern, answer) is not None


def get_record_answer_section(answer, record):
    """한 상품이나 주문에 해당하는 답변 부분만 찾는다."""
    identity_fields = [
        ("출하 품목 ID", "shipment_item_id"),
        ("주문 품목 ID", "order_item_id"),
        ("상품 ID", "product_id"),
        ("로트 ID", "lot_id"),
        ("주문 ID", "order_id"),
        ("출하 ID", "shipment_id"),
    ]
    for label, field in identity_fields:
        value = record.get(field)
        if value is None:
            continue

        pattern = rf"{re.escape(label)}\s*[:：]?\s*{re.escape(str(value))}(?!\d)"
        match = re.search(pattern, answer)
        if match is None:
            return None

        next_record = re.search(
            rf"{re.escape(label)}\s*[:：]?\s*(?!{re.escape(str(value))}(?!\d))\d+",
            answer[match.end():],
        )
        end = match.end() + next_record.start() if next_record else len(answer)
        return answer[match.start():end]

    return answer


def validate_generated_answer(answer, response_type, query_data, analysis_result):
    """Ollama 답변이 실제 데이터와 명백히 모순되는지 확인한다."""
    if not isinstance(answer, str) or not answer.strip():
        return False, "빈 답변입니다."

    if re.search(r"\b(?:null|none)\b", answer, re.IGNORECASE):
        return False, "존재하지 않는 값이 답변에 포함됐습니다."

    normalized_answer = answer.replace("\\_", "_")
    if "정보 없음" in answer or re.search(
        r"\b[a-z]+(?:_[a-z]+)+\b",
        normalized_answer,
    ):
        return False, "제공되지 않은 항목이 답변에 포함됐습니다."

    if answer.count("**") % 2 != 0:
        return False, "답변이 중간에 종료됐습니다."

    if re.search(r"(?:상품|주문|출하|로트|품목)\s*ID\s*[:：]?\s*$", answer.strip()):
        return False, "답변이 식별자 표시 중에 종료됐습니다."

    english_tokens = [
        "AVAILABLE", "BLOCKED", "CONFIRMED", "CANCELLED",
        "product_code", "product_name", "supply_status", "is_active",
    ]
    if any(token in answer for token in english_tokens):
        return False, "영문 컬럼명 또는 상태값이 포함됐습니다."

    if response_type == "general":
        unrelated_phrases = ["제한 사항", "제공되지 않아", "추가 정보", "확인 필요"]
        if any(phrase in answer for phrase in unrelated_phrases):
            return False, "단순 조회와 관련 없는 제한 사항이 포함됐습니다."

        if any(label in answer for label in ["품질 상태 변경일", "생성일"]):
            return False, "조회 데이터에 없는 날짜 항목이 포함됐습니다."

        for record in get_query_records(query_data):
            record_answer = get_record_answer_section(answer, record)
            if record_answer is None:
                return False, "조회 결과의 레코드 식별자가 누락됐습니다."

            product_code = record.get("product_code")
            if product_code:
                wrong_patterns = [
                    f"상품 ID는 {product_code}",
                    f"상품 ID: {product_code}",
                ]
                if any(pattern in answer for pattern in wrong_patterns):
                    return False, "상품 ID와 상품 코드가 바뀌었습니다."

            required_text_values = [
                record.get("product_code"),
                record.get("product_name"),
                record.get("lot_number"),
            ]
            for value in required_text_values:
                if value and str(value) not in record_answer:
                    return False, "조회 결과의 주요 식별 정보가 누락됐습니다."

            quantity_labels = {
                "safety_stock_kg": ["안전재고"],
                "ordered_qty_kg": ["주문 수량"],
                "shipped_qty_kg": ["출하 수량"],
            }
            for field, labels in quantity_labels.items():
                if field in record and not answer_contains_labeled_number(
                    record_answer, labels, record.get(field)
                ):
                    return False, f"조회 결과의 주요 수량 {field}이 누락됐습니다."

            required_id_labels = {
                "order_item_id": "주문 품목 ID",
                "shipment_item_id": "출하 품목 ID",
            }
            for field, label in required_id_labels.items():
                value = record.get(field)
                if value is not None:
                    pattern = rf"{re.escape(label)}\s*[:：]?\s*{re.escape(str(value))}(?!\d)"
                    if re.search(pattern, record_answer) is None:
                        return False, f"조회 결과의 주요 식별자 {field}이 누락됐습니다."

            if "data_source" in record:
                source_names = {"ACTUAL": "실제", "SIMULATED": "시뮬레이션"}
                expected_source = source_names.get(record.get("data_source"))
                if "데이터 출처" not in record_answer or (
                    expected_source and expected_source not in record_answer
                ):
                    return False, "주문 데이터 출처가 누락됐습니다."

            required_status_labels = {
                "supply_status": "공급 상태",
                "is_active": "사용 여부",
                "quality_status": "품질 상태",
                "order_status": "주문 상태",
                "shipment_status": "출하 상태",
            }
            status_value_names = {
                "AVAILABLE": "가능",
                "BLOCKED": "차단",
                "Y": "사용",
                "N": "미사용",
                "CONFIRMED": "확정",
                "DRAFT": "작성 중",
                "CANCELLED": "취소",
            }
            for field, label in required_status_labels.items():
                if field in record:
                    expected_value = status_value_names.get(record.get(field))
                    if label not in record_answer or (
                        expected_value and expected_value not in record_answer
                    ):
                        return False, f"조회 결과의 주요 상태 {field}이 누락됐습니다."

    if response_type == "inventory_shortage" and analysis_result:
        rows = analysis_result.get("data") or []
        rows_to_validate = rows
        if len(rows) > 10:
            shown_count = 10
            omitted_count = len(rows) - shown_count
            if not answer_contains_labeled_number(
                answer, ["전체", "총", "재고 부족 상품"], len(rows), 30
            ):
                return False, "재고 부족 전체 건수가 누락되거나 다릅니다."
            sample_pattern = rf"(?:예시|일부).{{0,20}}{shown_count}(?!\d)|{shown_count}(?!\d).{{0,20}}(?:예시|일부)"
            if re.search(sample_pattern, answer) is None:
                return False, "재고 부족 예시 건수가 표시되지 않았습니다."
            if not answer_contains_labeled_number(
                answer, ["생략", "나머지"], omitted_count, 25
            ):
                return False, "재고 부족 생략 건수가 표시되지 않았습니다."
            rows_to_validate = rows[:shown_count]

        required_fields = [
            "available_qty_kg",
            "safety_stock_kg",
            "safety_stock_gap_kg",
            "remaining_demand_qty_kg",
            "order_shortage_qty_kg",
            "projected_qty_after_orders_kg",
            "projected_safety_gap_kg",
        ]
        for item in rows_to_validate:
            item_answer = get_record_answer_section(answer, item)
            if item_answer is None:
                return False, "재고 부족 상품의 식별자가 누락됐습니다."

            field_labels = {
                "available_qty_kg": ["가용재고"],
                "safety_stock_kg": ["안전재고"],
                "safety_stock_gap_kg": ["현재 안전재고 부족량"],
                "remaining_demand_qty_kg": ["주문 잔량", "전체 주문 잔량"],
                "order_shortage_qty_kg": ["주문 부족량"],
                "projected_qty_after_orders_kg": ["주문 반영 후 예상재고"],
                "projected_safety_gap_kg": ["주문 반영 후 안전재고 부족량"],
            }
            for field in required_fields:
                if not answer_contains_labeled_number(
                    item_answer, field_labels[field], item.get(field), 25
                ):
                    return False, f"필수 분석값 {field}이 누락됐습니다."

            if item.get("shortage_status") == "FULFILLABLE_BELOW_SAFETY":
                wrong_phrases = [
                    "현재 재고로는 부족",
                    "출하 불가능",
                    "재고 부족이 발생",
                ]
                if any(phrase in item_answer for phrase in wrong_phrases):
                    return False, "주문 출하 가능 여부를 잘못 설명했습니다."

                has_fulfillable = "주문 출하는 가능" in item_answer
                has_safety_shortage = re.search(
                    r"안전재고.{0,15}(부족|미달)",
                    item_answer,
                )
                if not has_fulfillable or not has_safety_shortage:
                    return False, "주문 가능과 안전재고 부족을 명확히 구분하지 않았습니다."

    if response_type == "inventory" and analysis_result:
        if any(phrase in answer for phrase in ["제한 사항", "추가 정보", "확인 필요"]):
            return False, "재고 조회와 관련 없는 제한 문구가 포함됐습니다."
        for item in analysis_result.get("data") or []:
            required_value = item.get("current_qty_kg")
            if required_value is None:
                required_value = item.get("available_qty_kg")
            labels = ["현재고"] if item.get("current_qty_kg") is not None else ["가용재고"]
            if not answer_contains_labeled_number(answer, labels, required_value):
                return False, "재고 조회의 필수 수량이 누락됐습니다."

    if response_type == "shipment_risk" and analysis_result:
        rows = analysis_result.get("data") or []
        order_ids = {item.get("order_id") for item in rows if item.get("order_id") is not None}
        if not answer_contains_risk_count(answer, len(rows), item_count=True):
            return False, "출하 위험 품목 전체 건수가 누락되거나 다릅니다."
        if not answer_contains_risk_count(answer, len(order_ids)):
            return False, "출하 위험 주문 전체 건수가 누락되거나 다릅니다."
        if len(rows) > 10:
            shown_count = 10
            omitted_count = len(rows) - shown_count
            sample_pattern = rf"(?:예시|일부).{{0,20}}{shown_count}(?!\d)|{shown_count}(?!\d).{{0,20}}(?:예시|일부)"
            if re.search(sample_pattern, answer) is None:
                return False, "출하 위험 예시 건수가 표시되지 않았습니다."
            if "생략" not in answer or not answer_contains_number(answer, omitted_count):
                return False, "출하 위험 생략 건수가 표시되지 않았습니다."

    return True, None


def determine_response_type(intent, query_data, analysis_result):
    """의도와 처리 결과에 맞는 프롬프트 답변 유형을 결정한다."""
    if has_no_data(query_data):
        return "no_data"

    if analysis_result and has_no_data(analysis_result.get("data")):
        return "no_data"

    if analysis_result and analysis_result.get("status") == "INSUFFICIENT_DATA":
        return "insufficient_data"

    if intent == "inventory_shortage_analysis":
        return "inventory_shortage"

    if intent == "shipment_risk_analysis":
        return "shipment_risk"

    if intent == "inventory_inquiry":
        return "inventory"

    return "general"


def process_question(
    question,
    settings,
    analysis_date,
    analysis_time,
    conversation_id=None,
):
    """사용자 질문을 처리하고 React에 반환할 최종 결과를 만든다."""
    if not isinstance(question, str) or not question.strip():
        return make_response(
            status="error",
            conversation_id=conversation_id,
            answer="질문을 입력해 주세요.",
            error={"code": "EMPTY_MESSAGE", "message": "질문이 비어 있습니다."},
        )

    if NLP_MODEL is None:
        return make_response(
            status="error",
            conversation_id=conversation_id,
            answer="의도 분류 데이터가 준비되지 않았습니다.",
            error={"code": "NLP_NOT_INITIALIZED", "message": "챗봇 초기화가 필요합니다."},
        )

    setting_result = validate_settings(settings)
    if not setting_result["success"]:
        return make_response(
            status="error",
            conversation_id=conversation_id,
            answer="챗봇 설정을 확인해 주세요.",
            error={
                "code": "INVALID_SETTINGS",
                "message": setting_result["error"],
                "missing_settings": setting_result["missing_settings"],
            },
        )

    if conversation_id is None:
        conversation_id = str(uuid4())

    conversation_context = get_conversation_context(conversation_id)

    question_result = nlp.analyze_question(
        question,
        NLP_MODEL,
        settings["minimum_similarity"],
        settings["minimum_difference"],
        analysis_date,
    )

    classification = question_result["classification"]
    intent = classification.get("intent")
    confidence = classification.get("confidence", 0.0)

    if classification["status"] == "unsupported":
        answer = (
            "현재는 상품, 로트, 주문, 출하, 재고 조회와 "
            "재고 부족 및 출하 위험 질문을 지원합니다."
        )
        return make_response(
            status="unsupported",
            conversation_id=conversation_id,
            intent=None,
            confidence=confidence,
            answer=answer,
        )

    if classification["status"] == "clarification_required":
        return make_response(
            status="clarification_required",
            conversation_id=conversation_id,
            intent=intent,
            confidence=confidence,
            answer="질문의 의미를 확인해야 합니다.",
            clarification={
                "question": "어떤 업무 정보를 확인할까요?",
                "options": [
                    intent,
                    classification.get("second_intent"),
                ],
                "missing_fields": [],
            },
        )

    conditions = merge_previous_conditions(
        question_result["conditions"],
        conversation_context,
        intent,
    )

    analysis_intents = {
        "inventory_inquiry",
        "inventory_shortage_analysis",
        "shipment_risk_analysis",
    }

    if intent not in analysis_intents:
        unsupported_conditions = get_unsupported_conditions(intent, conditions)
        if unsupported_conditions:
            condition_names = {
                "product_name": "상품명",
                "livestock_type": "축종",
                "feeding_stage": "급여 단계",
                "product_code": "상품 코드",
                "lot_number": "로트 번호",
                "farm_id": "농장 ID",
                "start_date": "시작 날짜",
                "end_date": "종료 날짜",
                "relative_period": "상대 날짜",
            }
            labels = [
                condition_names.get(name, name)
                for name in unsupported_conditions
            ]
            labels = list(dict.fromkeys(labels))
            label_text = ", ".join(labels)

            return make_response(
                status="unsupported",
                conversation_id=conversation_id,
                intent=intent,
                confidence=confidence,
                answer=(
                    f"현재 Spring Boot API는 이 조회에서 "
                    f"다음 검색 조건을 지원하지 않습니다: {label_text}."
                ),
                error={
                    "code": "UNSUPPORTED_SEARCH_CONDITION",
                    "message": "기존 API에서 지원하지 않는 검색 조건입니다.",
                    "conditions": unsupported_conditions,
                },
            )

    if intent in analysis_intents:
        query_data, analysis_result, query_error = run_data_analysis(
            intent,
            conditions,
            settings,
            analysis_date,
        )
    else:
        query_data, query_error = query_basic_data(
            intent,
            conditions,
            settings["spring_base_url"],
            settings["spring_timeout"],
        )
        analysis_result = None

    if query_error:
        return make_response(
            status="error",
            conversation_id=conversation_id,
            intent=intent,
            confidence=confidence,
            answer="운영 데이터를 조회할 수 없습니다.",
            error={"code": "SPRING_API_ERROR", "message": query_error},
        )

    response_type = determine_response_type(intent, query_data, analysis_result)

    if intent in analysis_intents:
        prompt_query_data = summarize_query_data_for_prompt(query_data)
        prompt_analysis_result = summarize_analysis_result_for_prompt(
            analysis_result
        )
    else:
        prompt_query_data = summarize_basic_query_data(intent, query_data)
        prompt_analysis_result = analysis_result

    messages = prompts.build_messages(
        question=question,
        intent=intent,
        response_type=response_type,
        query_conditions=conditions,
        query_data=prompt_query_data,
        analysis_result=prompt_analysis_result,
        analysis_time=analysis_time,
        conversation_context=conversation_context,
    )

    ollama_result = ollama_api.ask_ollama(
        messages=messages,
        timeout=settings["ollama_timeout"],
        base_url=settings.get(
            "ollama_base_url",
            ollama_api.DEFAULT_OLLAMA_BASE_URL,
        ),
        model=settings.get(
            "ollama_model",
            ollama_api.DEFAULT_OLLAMA_MODEL,
        ),
    )

    warnings = [
        {
            "code": "IN_MEMORY_CONVERSATION",
            "message": "대화 기록은 현재 실행 중인 프로세스 메모리에만 저장됩니다.",
        }
    ]

    if ollama_result["success"]:
        answer = ollama_result["answer"]
        answer_is_valid, validation_error = validate_generated_answer(
            answer,
            response_type,
            prompt_query_data,
            analysis_result,
        )
        if not answer_is_valid:
            answer = make_fallback_answer(
                response_type,
                prompt_query_data,
                analysis_result,
            )
            warnings.append(
                {
                    "code": "LLM_ANSWER_REJECTED",
                    "message": validation_error,
                }
            )
    else:
        answer = make_fallback_answer(
            response_type,
            prompt_query_data,
            analysis_result,
        )
        warnings.append(
            {
                "code": "LLM_FALLBACK_USED",
                "message": ollama_result["error"],
                "details": ollama_result.get("details", {}),
            }
        )

    save_conversation(
        conversation_id=conversation_id,
        question=question,
        answer=answer,
        intent=intent,
        conditions=conditions,
        history_limit=settings["conversation_history_limit"],
    )

    if response_type == "no_data":
        status = "no_data"
    elif response_type == "insufficient_data":
        status = "insufficient_data"
    else:
        status = "success"

    return make_response(
        status=status,
        conversation_id=conversation_id,
        intent=intent,
        confidence=confidence,
        answer=answer,
        evidence={
            "as_of": analysis_time,
            "query_data": query_data,
            "analysis_result": analysis_result,
        },
        warnings=warnings,
    )
