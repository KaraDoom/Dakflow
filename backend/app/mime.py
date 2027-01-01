"""How our emails are written out."""
from email.policy import SMTP, EmailPolicy


class _Mail(EmailPolicy):
    """Two things that strict mail servers care about:
    - Only plain ASCII bytes leave, because we never ask the next server if it takes anything else (8BITMIME).
    - Long links and ids stay as they are. Python would write them as encoded words, which are not allowed there."""
    WHOLE = ("list-unsubscribe", "message-id")

    def fold(self, name, value):
        return f"{name}: {value}{self.linesep}" if name.lower() in self.WHOLE else super().fold(name, value)

    def fold_binary(self, name, value):
        return self.fold(name, value).encode("ascii") if name.lower() in self.WHOLE else super().fold_binary(name, value)


MAIL = _Mail(linesep=SMTP.linesep, cte_type="7bit")
