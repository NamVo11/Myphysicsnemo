"""Radioss Starter adapter; header IDs and blank cards are significant."""
import re
from parser_core import KeywordParser, Location


class Parser(KeywordParser):
    def records(self, keyword, spec):
        keys = [keyword]+[x.upper() for x in spec.get("aliases",[])]
        headers = [i for i,s in enumerate(self.lines) if s.lstrip().startswith("/")]
        out = []
        for j,start in enumerate(headers):
            s = self.body(start)
            h = s.strip().upper()
            key = next((k for k in sorted(keys,key=len,reverse=True)
                        if h==k or h.startswith(k+"/")),None)
            if key is None:
                continue
            offset = len(s)-len(s.lstrip())+len(key)
            tail = s[offset:].rstrip()
            parts = list(re.finditer(r"/([^/]+)",tail))
            if "".join(m.group(0) for m in parts)!=tail:
                raise ValueError(f"Malformed header at line {start+1}")
            hs = spec.get("header",[])
            if len(parts)>len(hs) or any(not x.get("optional") for x in hs[len(parts):]):
                raise ValueError(f"{keyword}: unsupported header layout")
            header = {}
            for m,field in zip(parts,hs):
                if not re.fullmatch(r"\d+",m.group(1)):
                    raise ValueError(f"Invalid header ID at line {start+1}")
                header[field["name"].upper()] = Location(start,offset+m.start(1),offset+m.end(1),"header")
            end = headers[j+1] if j+1<len(headers) else len(self.lines)
            rows = [i for i in range(start+1,end) if not self.body(i).lstrip().startswith("#")]
            n = len(spec["cards"])
            if spec["type"] == "table":
                # Blank separators are not records in the registered table layouts.
                rows = [i for i in rows if self.body(i).strip()]
                if not n or len(rows)%n:
                    raise ValueError(f"{keyword}: incomplete table record")
                out.extend(self.record(rows[k:k+n],spec,header=header) for k in range(0,len(rows),n))
            else:
                # Keep positional blank cards, but tolerate trailing empty separators.
                while len(rows)>n and not self.body(rows[-1]).strip():
                    rows.pop()
                out.append(self.record(rows,spec,header=header))
        return out


def companion_files(template):
    """Copy the matching Engine deck if it is present; never edit it."""
    if template.name.lower().endswith("_0000.rad"):
        engine = template.with_name(template.name[:-8]+"0001"+template.name[-4:])
        if engine.is_file():
            return [engine]
        print(f"Warning: matching Engine input not found: {engine.name}")
    return []


# Default main input discovery in the working directory's template folder.
TEMPLATE_SUFFIX = "_0000.rad"
