"""Translated labels for the recurring terms shown on the upgrade page.

Three and six take different grammatical forms in several languages, so each
use has an extractable disambiguation key rather than assembling buyer-facing
copy from fragments.
"""

from PySide6.QtWidgets import QApplication


def _tr(text: str) -> str:
    return QApplication.translate("Upgrade", text)


def _term(text: str, months: int) -> str:
    """Substitute the server-defined duration into its translated form."""
    return text.replace("{months}", str(months))


def period_label(period: str) -> str:
    return {
        "month": lambda: _tr("Monthly"),
        "quarter": lambda: _term(
            QApplication.translate(
                "Upgrade", "Every {months} months", "three-month term"
            ),
            3,
        ),
        "half": lambda: _term(
            QApplication.translate(
                "Upgrade", "Every {months} months", "six-month term"
            ),
            6,
        ),
        "year": lambda: _tr("Yearly"),
        "pass_1": lambda: _tr("1-month pass"),
        "pass_3": lambda: _tr("3-month pass"),
        "pass_6": lambda: _tr("6-month pass"),
        "pass_12": lambda: _tr("12-month pass"),
    }[period]()


def cadence(period: str | None) -> str:
    return {
        "month": _tr("monthly"),
        "quarter": _term(
            QApplication.translate(
                "Upgrade", "every {months} months", "three-month term"
            ),
            3,
        ),
        "half": _term(
            QApplication.translate(
                "Upgrade", "every {months} months", "six-month term"
            ),
            6,
        ),
        "year": _tr("yearly"),
    }.get(period or "", "")


def recurring_rate(period: str, price: str) -> str:
    template = {
        "month": _tr("{price} a month"),
        "quarter": _term(
            QApplication.translate(
                "Upgrade", "{price} every {months} months", "three-month term"
            ),
            3,
        ),
        "half": _term(
            QApplication.translate(
                "Upgrade", "{price} every {months} months", "six-month term"
            ),
            6,
        ),
        "year": _tr("{price} a year"),
    }[period]
    return template.format(price=price)


def introductory_price(period: str, price: str) -> str:
    template = {
        "month": _tr("{price} for the first month"),
        "quarter": _term(
            QApplication.translate(
                "Upgrade",
                "{price} for the first {months} months",
                "three-month term",
            ),
            3,
        ),
        "half": _term(
            QApplication.translate(
                "Upgrade",
                "{price} for the first {months} months",
                "six-month term",
            ),
            6,
        ),
        "year": _tr("{price} for the first year"),
    }[period]
    return template.format(price=price)
