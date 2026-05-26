def code_to_flag(code: str) -> str:
    return "".join(chr(0x1F1E0 + ord(c) - ord("A")) for c in code.upper())


def format_country(code: str, name: str) -> str:
    return f"{code_to_flag(code)} {name}"


UNKNOWN_LABEL = "❓ Unknown"
UNKNOWN_CODE = "UNKNOWN"
