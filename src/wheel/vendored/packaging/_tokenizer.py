import contextlib
import re
from dataclasses import dataclass
from typing import Dict, Iterator, NoReturn, Optional, Tuple, Union

from .specifiers import Specifier


@dataclass
class Token:
    name: str
    text: str
    position: int


class ParserSyntaxError(Exception):
    """The provided source text could not be parsed correctly."""

    def __init__(
        self,
        message: str,
        *,
        source: str,
        span: Tuple[int, int],
    ) -> None:
        self.span = span
        self.message = message
        self.source = source

        super().__init__()

    def __str__(self) -> str:
        marker = " " * self.span[0] + "~" * (self.span[1] - self.span[0]) + "^"
        return "\n    ".join([self.message, self.source, marker])


DEFAULT_RULES: "Dict[str, Union[str, re.Pattern[str]]]" = {
    "LEFT_PARENTHESIS": r"\(",
    "RIGHT_PARENTHESIS": r"\)",
    "LEFT_BRACKET": r"\[",
    "RIGHT_BRACKET": r"\]",
    "SEMICOLON": r";",
    "COMMA": r",",
    "QUOTED_STRING": re.compile(
        r"""
            (
                ('[^']*')
                |
                ("[^"]*")
            )
        """,
        re.VERBOSE,
    ),
    "OP": r"(===|==|~=|!=|<=|>=|<|>)",
    "BOOLOP": r"\b(or|and)\b",
    "IN": r"\bin\b",
    "NOT": r"\bnot\b",
    "VARIABLE": re.compile(
        r"""
            \b(
                python_version
                |python_full_version
                |os[._]name
                |sys[._]platform
                |platform_(release|system)
                |platform[._](version|machine|python_implementation)
                |python_implementation
                |implementation_(name|version)
                |extra
            )\b
        """,
        re.VERBOSE,
    ),
    "SPECIFIER": re.compile(
        Specifier._operator_regex_str + Specifier._version_regex_str,
        re.VERBOSE | re.IGNORECASE,
    ),
    "AT": r"\@",
    "URL": r"[^ \t]+",
    "IDENTIFIER": r"\b[a-zA-Z0-9][a-zA-Z0-9._-]*\b",
    "VERSION_PREFIX_TRAIL": r"\.\*",
    "VERSION_LOCAL_LABEL_TRAIL": r"\+[a-z0-9]+(?:[-_\.][a-z0-9]+)*",
    "WS": r"[ \t]+",
    "END": r"$",
}


class Tokenizer:
    """Context-sensitive token parsing.

    Provides methods to examine the input stream to check whether the next token
    matches.
    """

    def __init__(self, source: str, *, rules: 'Dict[str, Union[str, re.Pattern[str]]]') -> None:
        self.source = source
        self.rules = rules
        self.position = 0
        self._current_token: Optional[Token] = None
        self._next_token: Optional[Token] = None

    def consume(self, name: str) -> None:
        if self.check(name):
            self.read()

    def check(self, name: str, *, peek: bool = False) -> bool:
        if name not in self.rules:
            raise ValueError(f"Unknown token name: {name}")

        if self._next_token is None:
            self._next_token = self._read_next_token()

        if self._next_token.name == name:
            if not peek:
                self._current_token = self._next_token
                self._next_token = None
            return True
        return False

    def expect(self, name: str, *, expected: str) -> Token:
        if not self.check(name, peek=True):
            token = self._next_token or self._current_token
            pos = token.position if token else self.position
            self.raise_syntax_error(
                f"Expected {expected}",
                span_start=pos,
                span_end=pos + len(token.text) if token else pos + 1,
            )
        return self.read()

    def read(self) -> Token:
        if self._next_token is not None:
            token = self._next_token
            self._current_token = token
            self._next_token = None
            return token

        token = self._read_next_token()
        self._current_token = token
        return token

    def raise_syntax_error(self, message: str, *, span_start: Optional[int] = None, span_end: Optional[int] = None) -> NoReturn:
        if span_start is None:
            span_start = self.position
        if span_end is None:
            span_end = span_start + 1
        raise ParserSyntaxError(message, source=self.source, span=(span_start, span_end))

    @contextlib.contextmanager
    def enclosing_tokens(self, open_token: str, close_token: str, *, around: str) -> Iterator[None]:
        self.expect(open_token, expected=around)
        yield
        self.expect(close_token, expected=around)

    def _read_next_token(self) -> Token:
        if self.position >= len(self.source):
            return Token("END", "", self.position)

        for name, pattern in self.rules.items():
            if isinstance(pattern, str):
                regex = re.compile(pattern)
            else:
                regex = pattern

            match = regex.match(self.source, self.position)
            if match:
                text = match.group(0)
                token = Token(name, text, self.position)
                self.position = match.end()
                return token

        self.raise_syntax_error("Invalid token")
