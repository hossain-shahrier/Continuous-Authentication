"""Current Windows user identity (username + SID)."""

import os
import socket

import win32api
import win32security


def get_username() -> str:
    return win32api.GetUserName()


def get_sid_string() -> str:
    token = win32security.OpenProcessToken(
        win32api.GetCurrentProcess(), win32security.TOKEN_QUERY
    )
    user_sid, _ = win32security.GetTokenInformation(
        token, win32security.TokenUser
    )
    win32api.CloseHandle(token)
    return win32security.ConvertSidToStringSid(user_sid)


def get_machine_name() -> str:
    return socket.gethostname()
