"""Date and number helpers shared by every module."""
import datetime as dt


def today():
    return dt.date.today().isoformat()


def iso(date, message="Enter a valid date"):
    """`date` as YYYY-MM-DD, or ValueError with `message`."""
    try:
        return dt.date.fromisoformat(date).isoformat()
    except (TypeError, ValueError):
        raise ValueError(message) from None


def money(x):
    return f"{x:,.2f}"


def drcr(x):
    return f"{abs(x):,.2f} {'Dr' if x >= 0 else 'Cr'}"
