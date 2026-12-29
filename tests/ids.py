"""시험 자료의 번호 — 모델은 번호를 스스로 만들지 않는다(ADR 0139)."""

from rra.adapters.system import new_token
from rra.domain.models import feedback, notification, shares


def new_share_id() -> str:
    return shares.share_id(new_token(shares.ID_BYTES))


def new_comment_id() -> str:
    return shares.comment_id(new_token(shares.ID_BYTES))


def new_feedback_id() -> str:
    return feedback.feedback_id(new_token(feedback.ID_BYTES))


def new_notification_id() -> str:
    return notification.notification_id(new_token(notification.ID_BYTES))
