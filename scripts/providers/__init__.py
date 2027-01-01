"""One module per provider. Each exposes:
NAME        provider id
request(ref) -> (url, post_body_or_None)   ref = slug (dict for workday, None for amazon)
rows(data)  -> [{"title", "location", "url"}]  from the parsed JSON response
board_name(data) -> company name the board says it belongs to, or None (used to confirm a guess)
"""
