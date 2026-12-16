"""Shared field locations and lossless, template-relative editing."""
from dataclasses import dataclass
import math
import re


@dataclass(frozen=True)
class Location:
    line: int
    start: int
    stop: int
    mode: str = "fixed"


def value_text(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError(f"Unsupported field value: {value!r}")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("Non-finite value")
    s = str(value)
    if not s or any(x in s for x in "\r\n,"):
        raise ValueError(f"Invalid field value: {s!r}")
    return s


class KeywordParser:
    """Adapters only locate fields; the original deck remains immutable."""

    def __init__(self, source, schema):
        self.lines = source.splitlines(keepends=True)
        self.schema = {k.upper(): v for k, v in schema["keywords"].items()}
        self.cache = {}

    def body(self, i):
        return self.lines[i].rstrip("\r\n")

    def read(self, loc):
        return self.body(loc.line)[loc.start:loc.stop].strip()

    def card(self, i, spec, mode="fixed", skip=0):
        s = self.body(i)
        fields = spec["fields"]
        if spec.get("type") == "text":
            return {fields[0].upper(): Location(i, 0, len(s), "text")}
        if mode == "comma":
            spans = []
            start = 0
            for j, ch in enumerate(s):
                if ch == ",":
                    spans.append((start, j))
                    start = j + 1
            spans.append((start, len(s)))
            spans = spans[skip:]
            if len(spans) > len(fields) and any(s[a:b].strip() for a,b in spans[len(fields):]):
                raise ValueError(f"Unexpected additional fields at line {i+1}")
            return {f.upper(): Location(i,a,b,"comma")
                    for f,(a,b) in zip(fields,spans) if f is not None}
        widths = spec.get("widths", [spec.get("width")] * len(fields))
        if len(widths) != len(fields) or any(not isinstance(w,int) or w < 1 for w in widths):
            raise ValueError("Invalid fixed-width schema")
        if s[sum(widths):].strip():
            raise ValueError(f"Unexpected additional fields at line {i+1}")
        if not s.strip() and not spec.get("allow_blank"):
            raise ValueError(f"Unexpected blank card at line {i+1}")
        out = {}
        start = 0
        for f,w in zip(fields,widths):
            if f is not None:
                out[f.upper()] = Location(i,start,start+w)
            start += w
        return out

    def record(self, rows, spec, mode="fixed", skip=0, header=None):
        cards = spec["cards"]
        if len(rows) > len(cards) or any(not c.get("optional") for c in cards[len(rows):]):
            raise ValueError(f"Unsupported card count: {len(rows)}, expected layout of {len(cards)}")
        out = dict(header or {})
        for i,c in zip(rows,cards):
            fmt = mode(i) if callable(mode) else mode
            for name,loc in self.card(i,c,fmt,skip).items():
                if name in out:
                    raise ValueError(f"Ambiguous field {name}")
                out[name] = loc
        for name,allowed in spec.get("requires_original",{}).items():
            raw = self.read(out[name.upper()])
            if not any(self.matches(raw,v) for v in allowed):
                raise ValueError(f"Unsupported layout condition {name}={raw}")
        return out

    @staticmethod
    def matches(raw, selector):
        if selector is None:
            return raw == ""
        if isinstance(selector, int) and not isinstance(selector,bool):
            return bool(re.fullmatch(r"[+-]?\d+", raw)) and int(raw) == selector
        return raw == str(selector)

    def records(self, keyword, spec):
        raise NotImplementedError
    
# return a list of instance of class Location needed to be modified. 
# Each Location contains the line and column information of a component in fields of a keyword. ex: field T1 of "keyword": "*SECTION_SHELL", 
# each time of calling this function coresponds to one design variable.
    def resolve(self, keyword, selector, fields):
        
        key = keyword.upper()
        if key not in self.schema:
            raise ValueError(f"Unsupported keyword: {keyword}")
        spec = self.schema[key]
        if key not in self.cache:
            self.cache[key] = self.records(key,spec)
        records = self.cache[key]
        rule = spec["selector"]
        kind = rule["type"]
        if kind == "row_index":
            if type(selector) is not int or not 1 <= selector <= len(records):
                raise ValueError(f"Invalid row index {selector} for {keyword}")
            chosen = [records[selector-1]]
        elif kind == "id":
            f = rule["field"].upper()
            chosen = [r for r in records if f in r and self.matches(self.read(r[f]),selector)]
        elif kind == "none":
            if selector is not None:
                raise ValueError(f"{keyword} requires null selector")
            chosen = records
        else:
            raise ValueError(f"Unknown selector type: {kind}")
        if len(chosen) != 1:
            raise ValueError(f"{keyword}: selector {selector!r} matched {len(chosen)} records")
        result = []
        for f in fields:
            if f.upper() in {x.upper() for x in spec.get("layout_changing_fields",[])}:
                raise ValueError(f"Layout-changing field unsupported: {f}")
            if f.upper() not in chosen[0]:
                raise ValueError(f"{keyword}: field {f} missing from selected record")
            result.append(chosen[0][f.upper()])
        return result

    def formatted(self, loc, value):
        s = value_text(value)
        if loc.mode == "fixed":
            width = loc.stop-loc.start
            if len(s) > width:
                raise ValueError(f"Value {s!r} exceeds field width {width}")
            if any(ch.isspace() for ch in s):
                raise ValueError("Whitespace within fixed numeric/token field")
            return s.rjust(width)
        if loc.mode == "header" and not re.fullmatch(r"\d+",s):
            raise ValueError("Header ID must be a non-negative integer")
        if loc.mode == "comma" and "$" in s:
            raise ValueError("Comment delimiter in field")
        return s

# input a  list tuple of (Location, value), set the value to the location. (Location is an instance of class Location)
# each time of call coresponds to a sample.
# patch() không sửa file gốc và không tạo file mới trên ổ đĩa.
    def patch(self, edits):
        """Return a new deck from original locations; never mutate the template."""
        by_line = {}
        for loc,value in edits:
            by_line.setdefault(loc.line,[]).append((loc,self.formatted(loc,value)))
        lines = self.lines.copy()
        for i,items in by_line.items():
            original = self.body(i)
            eol = lines[i][len(original):]
            fixed_end = max((loc.stop for loc,_ in items if loc.mode=="fixed"),default=0)
            body = original.ljust(fixed_end)
            end = len(body)+1
            for loc,value in sorted(items,key=lambda x:x[0].start,reverse=True):
                if loc.stop > end:
                    raise ValueError(f"Overlapping edits at line {i+1}")
                body = body[:loc.start]+value+body[loc.stop:]
                end = loc.start
            lines[i] = body+eol
        return "".join(lines)
