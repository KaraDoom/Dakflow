"""How our emails are written out."""
from email.header import Header
from email.policy import SMTP, EmailPolicy


class _Mail(EmailPolicy):
    """Three things that Python or a strict mail server gets wrong otherwise:
    - Only plain ASCII bytes leave, because we never ask the next server if it takes anything else (8BITMIME).
    - Long links and ids stay as they are. Python would write them as encoded words, which are not allowed there.
    - Subjects and names with accents are encoded by the older `Header` class. The Python of Ubuntu 24.04 (3.12.3)
      loses spaces where it breaks such a line."""
    WHOLE = ("list-unsubscribe", "message-id")

    def _ours(self, name, value) -> str | None:
        key = name.lower()
        if key in self.WHOLE:
            return str(value)
        if str(value).isascii():
            return None
        if key == "subject":
            return self._encoded(str(value), len(name) + 2)
        people = getattr(value, "addresses", ())
        if people and all(a.addr_spec.isascii() for a in people):
            return f",{self.linesep} ".join(
                f"{self._encoded(a.display_name, len(name) + 2)}{self.linesep} <{a.addr_spec}>" if a.display_name else a.addr_spec for a in people)
        return None

    def _encoded(self, text: str, used: int) -> str:
        return Header(text, "utf-8", maxlinelen=75 - used).encode(linesep=self.linesep)

    def fold(self, name, value):
        ours = self._ours(name, value)
        return super().fold(name, value) if ours is None else f"{name}: {ours}{self.linesep}"

    def fold_binary(self, name, value):
        ours = self._ours(name, value)
        return super().fold_binary(name, value) if ours is None else f"{name}: {ours}{self.linesep}".encode("ascii")


MAIL = _Mail(linesep=SMTP.linesep, cte_type="7bit")
