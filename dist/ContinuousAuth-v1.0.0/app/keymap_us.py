"""US QWERTY: character ↔ virtual-key helpers for practice matching."""

import ctypes
import string

VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_CAPITAL = 0x14

# Ignore standalone modifier / system keys (not part of passage text)
IGNORE_VKS = {
    VK_SHIFT,
    VK_CONTROL,
    VK_MENU,
    VK_CAPITAL,
    0x15,
    0x5B,
    0x5C,
    0x5D,
    0xA0,
    0xA1,
    0xA2,
    0xA3,
    0xA4,
    0xA5,
    0x2A,
    0x36,
}

_VK_TO_BASE = {
    **{ord(c.upper()): c for c in string.ascii_lowercase},
    **{ord(c): c for c in string.digits},
    0x20: " ",
    0xBA: ";",
    0xBB: "=",
    0xBC: ",",
    0xBD: "-",
    0xBE: ".",
    0xBF: "/",
    0xC0: "`",
    0xDB: "[",
    0xDC: "\\",
    0xDD: "]",
    0xDE: "'",
}

_SHIFTED = {
    "~": "`",
    "!": "1",
    "@": "2",
    "#": "3",
    "$": "4",
    "%": "5",
    "^": "6",
    "&": "7",
    "*": "8",
    "(": "9",
    ")": "0",
    "_": "-",
    "+": "=",
    "{": "[",
    "}": "]",
    "|": "\\",
    ":": ";",
    '"': "'",
    "<": ",",
    ">": ".",
    "?": "/",
}
_BASE_TO_SHIFTED = {v: k for k, v in _SHIFTED.items()}


def _shift_pressed() -> bool:
    return bool(ctypes.windll.user32.GetAsyncKeyState(VK_SHIFT) & 0x8000)


def vk_to_char(vk: int) -> str | None:
    if vk in IGNORE_VKS:
        return None
    base = _VK_TO_BASE.get(vk)
    if not base:
        return None
    if len(base) == 1 and base.isalpha():
        return base.upper() if _shift_pressed() else base
    if _shift_pressed() and base in _BASE_TO_SHIFTED:
        return _BASE_TO_SHIFTED[base]
    return base


def chars_match(typed: str, expected: str) -> bool:
    if typed == expected:
        return True
    if len(typed) == 1 and len(expected) == 1 and typed.isalpha() and expected.isalpha():
        return typed.lower() == expected.lower()
    return False


def is_ignorable_vk(vk: int) -> bool:
    return vk in IGNORE_VKS
