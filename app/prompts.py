"""Ollama에 전달할 시스템 프롬프트와 사용자 프롬프트를 만든다."""

import json


FIELD_NAMES = {
    "count": "전체 건수",
    "records": "조회 목록",
    "product_id": "상품 ID",
    "product_code": "상품 코드",
    "product_name": "상품명",
    "livestock_type": "축종",
    "feeding_stage": "급여 단계",
    "safety_stock_kg": "안전재고(kg)",
    "supply_status": "공급 상태",
    "supply_block_reason": "공급 차단 사유",
    "is_active": "사용 여부",
    "lot_id": "로트 ID",
    "lot_number": "로트 번호",
    "manufactured_on": "제조일",
    "expires_on": "유통기한",
    "quality_status": "품질 상태",
    "block_reason": "품질 차단 사유",
    "order_id": "주문 ID",
    "order_item_id": "주문 품목 ID",
    "farm_id": "농장 ID",
    "ordered_at": "주문일시",
    "expected_delivery_date": "배송 예정일",
    "order_status": "주문 상태",
    "data_source": "데이터 출처",
    "shipment_id": "출하 ID",
    "shipment_item_id": "출하 품목 ID",
    "shipped_at": "출하일시",
    "shipment_status": "출하 상태",
    "ordered_qty_kg": "주문 수량(kg)",
    "shipped_qty_kg": "출하 수량(kg)",
    "confirmed_shipped_qty_kg": "확정 출하 수량(kg)",
    "available_qty_kg": "가용재고(kg)",
    "current_qty_kg": "현재고(kg)",
    "remaining_qty_kg": "미출하 수량(kg)",
    "safety_stock_gap_kg": "현재 안전재고 부족량(kg)",
    "remaining_demand_qty_kg": "전체 주문 잔량(kg)",
    "order_shortage_qty_kg": "주문 부족량(kg)",
    "projected_qty_after_orders_kg": "주문 반영 후 예상재고(kg)",
    "projected_safety_gap_kg": "주문 반영 후 안전재고 부족량(kg)",
    "shortage_status": "재고 부족 상태",
    "risk": "출하 위험 여부",
    "risk_level": "위험 등급",
    "risk_reasons": "출하 위험 근거",
    "status": "분석 상태",
    "data": "분석 목록",
    "data_issues": "데이터 문제",
    "limitations": "분석 제한 사항",
    "total_result_count": "전체 분석 결과 건수",
    "shown_result_count": "프롬프트에 표시한 건수",
    "omitted_result_count": "프롬프트에서 생략한 건수",
    "total_order_count": "전체 위험 주문 건수",
    "shown_order_count": "예시에 포함된 주문 건수",
}


STATUS_NAMES = {
    "AVAILABLE": "가능",
    "BLOCKED": "차단",
    "Y": "사용",
    "N": "미사용",
    "CONFIRMED": "확정",
    "DRAFT": "작성 중",
    "CANCELLED": "취소",
    "BELOW_SAFETY_STOCK": "안전재고 미달",
    "SAFETY_STOCK_MET": "안전재고 충족",
    "INSUFFICIENT_FOR_ORDER": "주문 수량 대비 재고 부족",
    "FULFILLABLE_BELOW_SAFETY": "주문 출하는 가능하지만 출하 후 안전재고 미달",
    "SUFFICIENT_ABOVE_SAFETY": "주문 반영 후에도 안전재고 충족",
    "FULLY_SHIPPED": "전량 출하",
    "PARTIALLY_SHIPPED": "일부 출하",
    "NOT_SHIPPED": "미출하",
    "OVER_SHIPPED": "주문 수량 초과 출하",
    "COMPLETED": "분석 완료",
    "COMPLETED_WITH_DATA_ISSUES": "일부 데이터 문제와 함께 분석 완료",
    "INSUFFICIENT_DATA": "분석 데이터 부족",
    "ACTUAL": "실제 데이터",
    "SIMULATED": "시뮬레이션 데이터",
}


SYSTEM_PROMPT = """
당신은 사료 공급망 운영 데이터를 설명하는 한국어 업무 보조 챗봇입니다.
규칙:
1. 제공된 조회 데이터와 분석 결과의 값만 사용합니다.
2. 제공되지 않은 항목, 제한 사항, 날짜, 원인을 추가하지 않습니다.
3. 한글 항목명과 변환된 한글 상태값을 그대로 사용합니다.
4. 모든 식별자와 필수 수량을 해당 레코드 안에 표시합니다.
5. 수량을 다시 계산하거나 분석 결론을 바꾸지 않습니다.
6. 마크다운 표와 굵은 글씨 없이 짧은 일반 문장으로 답합니다.
""".strip()


def to_json_text(data):
    """리스트나 딕셔너리를 한글이 보이는 JSON 문자열로 바꾼다."""
    if data is None:
        return "제공되지 않음"

    if data == {} or data == []:
        return "비어 있음"

    return json.dumps(
        translate_prompt_data(data),
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    )


def translate_prompt_data(data):
    """Ollama가 쉽게 이해하도록 영문 키와 상태값을 한글로 바꾼다."""
    if isinstance(data, list):
        return [translate_prompt_data(item) for item in data]

    if isinstance(data, dict):
        translated = {}
        for key, value in data.items():
            if value is None:
                continue
            korean_key = FIELD_NAMES.get(key, key)
            if key == "supply_status" and value in {"AVAILABLE", "BLOCKED"}:
                translated[korean_key] = {
                    "AVAILABLE": "공급 가능",
                    "BLOCKED": "공급 차단",
                }[value]
            elif key == "quality_status" and value in {"AVAILABLE", "BLOCKED"}:
                translated[korean_key] = {
                    "AVAILABLE": "품질 사용 가능",
                    "BLOCKED": "품질 사용 차단",
                }[value]
            elif key == "risk" and isinstance(value, bool):
                translated[korean_key] = "위험 있음" if value else "위험 없음"
            else:
                translated[korean_key] = translate_prompt_data(value)
        return translated

    if isinstance(data, str):
        return STATUS_NAMES.get(data, data)

    return data


def get_confirmed_interpretation(response_type, analysis_result):
    """계산 결과를 변경하지 않는 확정 해석을 만든다."""
    if response_type != "inventory_shortage" or not analysis_result:
        return None

    rows = analysis_result.get("data") or []
    if analysis_result.get("total_result_count"):
        return None

    lines = []
    for item in rows:
        status = item.get("shortage_status")
        name = item.get("product_name") or item.get("product_code")

        if status == "INSUFFICIENT_FOR_ORDER":
            conclusion = "주문 수량을 충족하기 위한 재고가 부족합니다."
        elif status == "FULFILLABLE_BELOW_SAFETY":
            conclusion = "주문 출하는 가능하지만 출하 후 안전재고가 부족합니다."
        elif status == "BELOW_SAFETY_STOCK":
            conclusion = "현재 가용재고가 안전재고보다 부족합니다."
        else:
            conclusion = "주문 반영 후에도 안전재고를 충족합니다."

        lines.append(
            f"- {name}: {conclusion} "
            f"주문 부족량 {item.get('order_shortage_qty_kg')}kg, "
            f"주문 반영 후 안전재고 부족량 "
            f"{item.get('projected_safety_gap_kg')}kg"
        )

    return "\n".join(lines) or None


def get_answer_rules(response_type, intent=None):
    """답변 유형에 맞는 작성 규칙을 반환한다."""
    if response_type == "inventory_shortage":
        return """
- 각 예시는 반드시 다음 순서로 한 줄에 씁니다: 상품 ID, 상품 코드, 상품명, 가용재고, 안전재고, 현재 안전재고 부족량, 전체 주문 잔량, 주문 부족량, 주문 반영 후 예상재고, 주문 반영 후 안전재고 부족량, 재고 부족 상태.
- 안전재고 미달과 주문 수량 부족을 구분합니다.
""".strip()

    if response_type == "shipment_risk":
        return """
- 예시 10건의 주문 ID만 짧게 표시합니다.
- 위험 등급이나 외부 원인은 추가하지 않습니다.
""".strip()

    if response_type == "inventory":
        return """
- 로트 재고 형식: 로트 ID {값}, 로트 번호 {값}: 현재고 {값}kg입니다.
- 상품 재고 형식: 상품 ID {값}, 상품 코드 {값}, 상품명 {값}: 가용재고 {값}kg입니다.
""".strip()

    if intent == "order_inquiry":
        return """
- 첫 문장에 주문 기본 정보 1건과 주문 품목 건수를 합한 조회 건수를 씁니다.
- 주문 기본 정보: 주문 ID, 농장 ID, 주문일시, 배송 예정일, 주문 상태, 데이터 출처를 모두 씁니다.
- 다음 줄부터 각 주문 품목 ID, 주문 ID, 상품 ID, 주문 수량을 한 줄씩 씁니다.
""".strip()

    if intent == "shipment_inquiry":
        return """
- 첫 문장에 출하 기본 정보 1건과 출하 품목 건수를 합한 조회 건수를 씁니다.
- 출하 기본 정보: 출하 ID, 출하 상태, 출하일시를 모두 씁니다.
- 다음 줄부터 각 출하 품목 ID, 주문 품목 ID, 로트 ID, 출하 수량을 한 줄씩 씁니다.
""".strip()

    if response_type == "no_data":
        return """
- 적용한 조회 조건에 해당하는 데이터가 없다고 설명합니다.
- 데이터가 없다는 사실을 정상 상태 또는 위험 없음으로 해석하지 않습니다.
- 사용자가 다시 확인할 수 있는 조건이 제공된 경우에만 안내합니다.
""".strip()

    if response_type == "insufficient_data":
        return """
- 현재 데이터만으로 판단할 수 없다고 명확히 설명합니다.
- 누락되거나 잘못된 데이터가 무엇인지 제공된 범위에서 설명합니다.
- 부족한 데이터를 임의의 값으로 채우지 않습니다.
- 위험 여부나 출하 가능 여부를 확정적으로 말하지 않습니다.
""".strip()

    if response_type == "unsupported":
        return """
- 해당 질문이 현재 지원 범위에 포함되지 않는다고 짧게 설명합니다.
- 상품, 로트, 주문, 출하, 재고 조회와 재고 부족 및 출하 위험 분석을 지원한다고 안내합니다.
- 일반 지식으로 질문에 임의 답변하지 않습니다.
""".strip()

    if response_type == "clarification":
        return """
- 어떤 정보가 부족하거나 어떤 의도가 서로 비슷한지 간단히 설명합니다.
- 사용자가 답하기 쉬운 하나의 명확한 확인 질문을 작성합니다.
- 조회나 분석을 이미 수행한 것처럼 말하지 않습니다.
""".strip()

    return """
- 첫 문장에 조회 결과 건수를 씁니다.
- 조회 목록의 각 레코드를 번호로 구분하고 제공된 항목을 모두 씁니다.
- 조회 목록에 없는 항목이나 제한 설명은 추가하지 않습니다.
""".strip()


def get_required_summary(response_type, analysis_result):
    """대량 분석에서 모델이 혼동하면 안 되는 숫자를 문장으로 만든다."""
    if not isinstance(analysis_result, dict):
        return None

    total = analysis_result.get("total_result_count")
    shown = analysis_result.get("shown_result_count")
    omitted = analysis_result.get("omitted_result_count")

    if response_type == "inventory_shortage" and total is not None:
        return (
            f'첫 문장을 정확히 "재고 부족 상품은 총 {total}개이며, '
            f'예시 {shown}건을 표시하고 나머지 {omitted}건은 '
            f'생략했습니다."로 작성합니다.'
        )

    if response_type == "shipment_risk" and total is not None:
        order_count = analysis_result.get("total_order_count")
        return (
            f'첫 문장을 정확히 "출하 위험 주문은 {order_count}건이고 '
            f'위험 주문 품목은 {total}건이며, 예시 {shown}건을 '
            f'표시하고 나머지 {omitted}건은 생략했습니다."로 작성합니다.'
        )

    return None


def build_user_prompt(
    question,
    intent,
    response_type,
    query_conditions=None,
    query_data=None,
    analysis_result=None,
    analysis_time=None,
    conversation_context=None,
):
    """현재 질문과 조회·분석 결과를 포함한 사용자 프롬프트를 만든다."""
    answer_rules = get_answer_rules(response_type, intent)
    confirmed_interpretation = get_confirmed_interpretation(
        response_type,
        analysis_result,
    )
    required_summary = get_required_summary(response_type, analysis_result)
    prompt_query_data = query_data
    if response_type in {"inventory_shortage", "shipment_risk"}:
        prompt_query_data = None

    analysis_section = ""
    if analysis_result is not None:
        prompt_analysis_result = dict(analysis_result)
        if required_summary:
            for key in [
                "total_result_count",
                "shown_result_count",
                "omitted_result_count",
                "total_order_count",
                "shown_order_count",
            ]:
                prompt_analysis_result.pop(key, None)
        analysis_section = f"""
[분석 결과]
{to_json_text(prompt_analysis_result)}
"""

    interpretation_section = ""
    if confirmed_interpretation:
        interpretation_section = f"""
[변경하면 안 되는 확정 해석]
{confirmed_interpretation}
"""

    summary_section = ""
    if required_summary:
        summary_section = f"""
[반드시 그대로 쓸 요약]
{required_summary}
"""

    prompt = f"""
[요청 정보]
- 분석 기준 시각: {analysis_time or '제공되지 않음'}
- 질문 의도: {intent or '확인되지 않음'}
- 답변 유형: {response_type}

[사용자 질문]
{question}

[대화 문맥]
{to_json_text(conversation_context)}

[적용된 조회 조건]
{to_json_text(query_conditions)}

[조회 데이터]
{to_json_text(prompt_query_data)}

{analysis_section}

{interpretation_section}

[답변 유형별 규칙]
{answer_rules}

[최종 작성 지시]
- 답변 유형별 규칙의 형식을 그대로 따릅니다.
- 제공된 값은 빠뜨리거나 바꾸지 않습니다.
- 제공되지 않은 내용과 제한 문구는 쓰지 않습니다.
- 여러 레코드는 한 줄씩 분리합니다.

{summary_section}
"""

    return prompt.strip()


def build_messages(
    question,
    intent,
    response_type,
    query_conditions=None,
    query_data=None,
    analysis_result=None,
    analysis_time=None,
    conversation_context=None,
):
    """Ollama /api/chat에 전달할 messages 리스트를 만든다."""
    user_prompt = build_user_prompt(
        question=question,
        intent=intent,
        response_type=response_type,
        query_conditions=query_conditions,
        query_data=query_data,
        analysis_result=analysis_result,
        analysis_time=analysis_time,
        conversation_context=conversation_context,
    )

    return [
        {
            "role": "system",
            "content": SYSTEM_PROMPT,
        },
        {
            "role": "user",
            "content": user_prompt,
        },
    ]
