"""One parser per email sender. PARSERS maps the sender name used in config.json ("email" -> "senders") to a module with

    parse(msg) -> list of {"title", "company", "location", "url"}   (msg: email.message.EmailMessage)

Each parser must be written against REAL sample emails saved in tests/fixtures/emails/ (personal data removed).
Phase 6 Part A ships with NO parsers on purpose: a sender without a parser is never contacted (see custom.json)."""
PARSERS = {}
