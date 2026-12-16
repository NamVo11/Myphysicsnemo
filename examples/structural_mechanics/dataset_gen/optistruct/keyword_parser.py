"""OptiStruct free-field Bulk Data adapter; continuations belong to an entry."""
from parser_core import KeywordParser


class Parser(KeywordParser):
    def records(self, keyword, spec):
        inside = False
        entries = []
        current = None
        for i,line in enumerate(self.lines):
            s = line.strip()
            if not s or s.startswith("$"):
                continue
            if s.upper().startswith("BEGIN BULK"):
                inside = True
                continue
            if not inside:
                continue
            if s.upper().startswith("ENDDATA"):
                break
            token = s.split(",",1)[0].strip().upper()
            if not token or token.startswith(("+","*")):
                if current is not None:
                    current.append(i)
                continue
            current = None
            if token == keyword or s[:8].strip().upper() in (keyword,keyword+"*"):
                if "," not in s:
                    raise ValueError(f"{keyword}: only free-field entries supported")
                current = [i]
                entries.append(current)
        if not inside:
            raise ValueError("BEGIN BULK not found")
        return [self.record(rows,spec,"comma",skip=1) for rows in entries]


# Default main input discovery in the working directory's template folder.
TEMPLATE_SUFFIX = ".fem"
