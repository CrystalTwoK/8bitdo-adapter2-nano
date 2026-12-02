from . import boot, xinput

NORMAL_PID = 0x3107


def adapter_mode() -> str:
    """One of: boot, normal (no controller), connected (an XInput pad is live), absent."""
    import hid

    if boot.present():
        return "boot"

    normal = hid.enumerate(boot.VID, NORMAL_PID)
    if any(d.get("usage_page") == boot.USAGE_PAGE for d in normal):
        return "normal"

    if xinput.connected_slots():
        return "connected"

    return "absent"
