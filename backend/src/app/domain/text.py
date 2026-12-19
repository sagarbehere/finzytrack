"""Text whose handling is part of its type (ARCHITECTURE.md §2.6, §6A.3; EP-21, EP-26).

`UntrustedText` is text from outside the app's own code (payees, narrations, metadata values, email bodies, model
output, a ledger engine's stderr). `Secret` is a credential. Both are wrappers, not `str` subclasses, so neither is
used as plain text by accident: the content is reached only through `.text` or `reveal()`, and `repr` never shows it.
The log redacts both by type (`<untrusted len=N>`, `<secret>`).

**A secret never shows its value by accident** (A-email-import B.2 "Typing", T23; S1506): `repr`, `str` and `format`
give `<secret>`; JSON encoding and pickling refuse it; it cannot be changed after it is made, nor used as a dict key.
The value is reached only by `reveal()`, which only the modules `tests/architecture/test_secret_reveal.py` lists call
(the secrets file's encoder; later the IMAP sign-in and the AI provider's client). Stated limit: Python keeps no secret
from code that means to read it (`getattr`, the mangled slot), and the string's memory is not wiped.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import NoReturn, override


@dataclass(frozen=True, slots=True)
class UntrustedText:
    text: str = field(repr=False)

    def __len__(self) -> int:
        return len(self.text)


class Secret:
    """A credential (the module's docstring)."""

    __slots__ = ("__value",)
    __value: str
    __hash__ = None  # type: ignore[assignment]  # never a dict key or a set member

    def __init__(self, value: str) -> None:
        if not isinstance(value, str):  # pyright: ignore[reportUnnecessaryIsInstance] (a caller outside pyright's view)
            msg = "a secret is text"
            raise TypeError(msg)
        object.__setattr__(self, "_Secret__value", value)

    def reveal(self) -> str:
        """The value: only the modules `tests/architecture/test_secret_reveal.py` lists call this."""
        return self.__value

    @override
    def __repr__(self) -> str:
        return "<secret>"

    __str__ = __repr__

    @override
    def __format__(self, spec: str) -> str:
        return "<secret>".__format__(spec)

    @override
    def __eq__(self, other: object) -> bool:
        return isinstance(other, Secret) and other.__value == self.__value

    @override
    def __setattr__(self, name: str, value: object) -> None:
        msg = "a secret cannot be changed"
        raise AttributeError(msg)

    @override
    def __delattr__(self, name: str) -> None:
        msg = "a secret cannot be changed"
        raise AttributeError(msg)

    @override
    def __reduce__(self) -> NoReturn:
        msg = "a secret is never pickled"
        raise TypeError(msg)

    def __copy__(self) -> Secret:
        return self

    def __deepcopy__(self, memo: object) -> Secret:
        return self
