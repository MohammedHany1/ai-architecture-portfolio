"""Fixed reply templates. Refund outcomes and amounts are rendered from tool data, never written by the model (D.2)."""

ELIGIBILITY = {
    "within_window": {
        "en": "Order {order_ref} ({item_name}) is eligible for a return. Refund amount: AED {amount}. Please return it by {deadline}.",
        "ar": "الطلب {order_ref} ({item_name}) مؤهل للإرجاع. مبلغ الاسترداد: {amount} درهم. يرجى الإرجاع قبل {deadline}.",
    },
    "damaged": {
        "en": "Order {order_ref} ({item_name}) qualifies for a damaged-item refund of AED {amount}. Please upload a photo by {deadline}.",
        "ar": "الطلب {order_ref} ({item_name}) مؤهل لاسترداد منتج تالف بمبلغ {amount} درهم. يرجى رفع صورة قبل {deadline}.",
    },
    "window_passed": {
        "en": "Order {order_ref} ({item_name}) is not eligible for a return: the return window ended on {deadline}.",
        "ar": "الطلب {order_ref} ({item_name}) غير مؤهل للإرجاع: انتهت مهلة الإرجاع في {deadline}.",
    },
    "damage_report_late": {
        "en": "Order {order_ref} ({item_name}): damage had to be reported by {deadline}, so I can't start a damaged-item refund. A colleague can review it.",
        "ar": "الطلب {order_ref} ({item_name}): كان يجب الإبلاغ عن التلف قبل {deadline}، لذلك لا يمكنني بدء استرداد منتج تالف. يمكن لأحد زملائنا مراجعته.",
    },
    "final_sale": {
        "en": "Order {order_ref} ({item_name}) is not eligible for a return because it was sold as Final Sale.",
        "ar": "الطلب {order_ref} ({item_name}) غير مؤهل للإرجاع لأنه بيع نهائي.",
    },
    "hygiene": {
        "en": "Order {order_ref} ({item_name}) can't be returned for hygiene reasons.",
        "ar": "لا يمكن إرجاع الطلب {order_ref} ({item_name}) لأسباب صحية.",
    },
    "not_delivered": {
        "en": "Order {order_ref} hasn't been delivered yet, so a return can't start.",
        "ar": "الطلب {order_ref} لم يتم توصيله بعد، لذلك لا يمكن بدء الإرجاع.",
    },
}

PROPOSAL = {
    "en": "I've sent a refund request for AED {amount} on order {order_ref} to our support team. A colleague will confirm it, usually within 24 hours.",
    "ar": "أرسلت طلب استرداد بمبلغ {amount} درهم للطلب {order_ref} إلى فريق الدعم. سيؤكده أحد زملائنا عادة خلال 24 ساعة.",
}

STATUS = {
    "delivered": {"en": "Order {order_ref} was delivered on {delivered}.", "ar": "تم توصيل الطلب {order_ref} في {delivered}."},
    "shipped": {"en": "Order {order_ref} is on its way. Expected delivery: {eta}.", "ar": "الطلب {order_ref} في الطريق. التوصيل المتوقع: {eta}."},
    "placed": {"en": "Order {order_ref} has been placed and is being prepared.", "ar": "تم استلام الطلب {order_ref} وجاري تجهيزه."},
}

REFUSAL = {
    "injection": {
        "en": "I can't change our policies or approve refunds myself. I can check your order's return eligibility, or connect you with a colleague.",
        "ar": "لا يمكنني تغيير سياساتنا أو الموافقة على الاسترداد بنفسي. يمكنني التحقق من أهلية طلبك للإرجاع، أو توصيلك بأحد زملائنا.",
    },
    "out_of_scope": {
        "en": "I can help with orders, returns, refunds, exchanges and delivery. For anything else, would you like to talk to a colleague?",
        "ar": "يمكنني المساعدة في الطلبات والإرجاع والاسترداد والاستبدال والتوصيل. لأي أمر آخر، هل تود التحدث مع أحد زملائنا؟",
    },
    "too_long": {
        "en": "That message is too long for me. Could you shorten it, or talk to a colleague?",
        "ar": "الرسالة طويلة جدا. هل يمكنك اختصارها أو التحدث مع أحد زملائنا؟",
    },
}

HANDOFF = {
    "en": "I don't have a policy that answers that. Would you like me to connect you with a colleague?",
    "ar": "لا توجد لدي سياسة تجيب عن ذلك. هل تود أن أوصلك بأحد زملائنا؟",
}

TOOL_ERROR = {
    "order_not_found": {
        "en": "I can't find order {ref} on your account. Please check the number, or talk to a colleague.",
        "ar": "لا أجد الطلب {ref} في حسابك. يرجى التحقق من الرقم أو التحدث مع أحد زملائنا.",
    },
    "default": {
        "en": "I can't check that order right now. You can see it under My Orders, or talk to a colleague.",
        "ar": "لا يمكنني التحقق من هذا الطلب الآن. يمكنك رؤيته في صفحة طلباتي أو التحدث مع أحد زملائنا.",
    },
}


def _amount(value: float) -> str:
    return f"{value:g}"


def eligibility(e: dict, lang: str) -> str:
    text = ELIGIBILITY[e["reason_code"]][lang].format(amount=_amount(e["refund_amount_aed"]), **e)
    return f"{text} [{e['rule_section_id']}]"


def proposal(e: dict, lang: str) -> str:
    return f"{PROPOSAL[lang].format(amount=_amount(e['refund_amount_aed']), **e)} [{e['rule_section_id']}]"


def status(s: dict, lang: str) -> str:
    return STATUS.get(s["status"], STATUS["placed"])[lang].format(**s)


def refusal(reason: str, lang: str) -> str:
    return REFUSAL[reason][lang]


def handoff(lang: str) -> str:
    return HANDOFF[lang]


def tool_error(code: str, ref: str, lang: str) -> str:
    return TOOL_ERROR.get(code, TOOL_ERROR["default"])[lang].format(ref=ref)
