"""Conservative, English scientific numeric tokens; source quotes stay verbatim.
No unit conversions, rounding, inferred statistics or arbitrary arithmetic.
The semantic relationship of numbers to endpoints is still an AI-review task.
"""
import re
from decimal import Decimal, InvalidOperation

# Consume malformed comma/dot runs as one token rather than accidentally matching fragments.
# A hyphen immediately after a digit is a range separator, not a negative sign.
TOKEN = re.compile(r'(?<![\w.,·])(?P<num>[+\-−]?(?:\d+(?:[.,·]\d+)*|[.·]\d+)(?:[eE][+\-−]?\d+)?)(?P<pct>\s*(?:%|percent\b|per cent\b))?', re.I)
ENGLISH = re.compile(r'(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:[.·]\d+)?|[.·]\d+)(?:[eE][+-]?\d+)?\Z')

def tokens(text):
    values=set();invalid=[]
    for m in TOKEN.finditer(text):
        raw=m['num'].replace('−','-');body=raw.lstrip('+-')
        if not ENGLISH.fullmatch(body) or len(raw)>100:
            invalid.append(raw);continue
        # A sign between two numbers is range punctuation, not a signed value.
        if raw.startswith('-') and m.start()>0 and text[m.start()-1].isdigit():raw=raw[1:]
        try:v=Decimal(raw.replace(',','').replace('·','.'))
        except InvalidOperation:invalid.append(raw);continue
        values.add((v,'PERCENT' if m['pct'] else 'NUMBER'))
    return values,invalid

def supported(claim,quote):
    want,bad=tokens(claim);have,_=tokens(quote)
    return not bad and want<=have
