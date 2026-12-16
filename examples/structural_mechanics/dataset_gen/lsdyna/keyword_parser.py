"""LS-DYNA block adapter for registered card layouts."""
from parser_core import KeywordParser


class Parser(KeywordParser):
    def records(self, keyword, spec):
        headers = [(i,s.strip().upper()) for i,s in enumerate(self.lines)
                   if s.lstrip().startswith("*")]
        out = []
        for j,(start,key) in enumerate(headers):
            if key != keyword:
                continue
            end = headers[j+1][0] if j+1 < len(headers) else len(self.lines)
            rows = [i for i in range(start+1,end)
                    if self.body(i).strip() and not self.body(i).lstrip().startswith("$")]
            n = len(spec["cards"])
            mode = lambda i: "comma" if "," in self.body(i) else "fixed"
            if spec["type"] == "table":
                if not n or len(rows)%n:
                    raise ValueError(f"{keyword}: incomplete table record")
                out.extend(self.record(rows[k:k+n],spec,mode) for k in range(0,len(rows),n))
            else:
                out.append(self.record(rows,spec,mode))
        return out


# Default main input discovery in the working directory's template folder.
TEMPLATE_SUFFIX = ".k"
