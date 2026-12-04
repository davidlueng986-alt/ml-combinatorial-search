from itertools import product

from .cnf import CNF


class Encoder:
    def __init__(self):
        self.clauses = []
        self.terms = []
        self.definitions = []

    def new(self, term):
        self.terms.append(term)
        return len(self.terms)

    @staticmethod
    def neg(v):
        return not v if isinstance(v, bool) else -v

    def clause(self, relation):
        if any(x is True for x in relation):
            return
        c = tuple(dict.fromkeys(x for x in relation if x is not False))
        if any(-x in c for x in c):
            return
        self.clauses.append(c)

    def gate(self, args, fn):
        vs = tuple(dict.fromkeys(abs(x) for x in args if type(x) is int))
        pos = {v: i for i, v in enumerate(vs)}
        table = []
        for row in product((False, True), repeat=len(vs)):
            actual = [
                x if type(x) is bool else row[pos[abs(x)]] == (x > 0) for x in args
            ]
            table.append((row, bool(fn(*actual))))
        if all(table[0][1] == v for _, v in table):
            return table[0][1]
        if len(vs) == 1:
            return vs[0] if table[-1][1] else -vs[0]
        output = self.new(None)
        definition = (output, vs, dict(table))
        self.definitions.append(definition)
        for clause in self.definition_clauses(*definition):
            self.clause(clause)
        return output

    @staticmethod
    def definition_clauses(output, inputs, table):
        for row, value in table.items():
            yield [
                *[-v if b else v for b, v in zip(row, inputs, strict=True)],
                output if value else -output,
            ]

    def conjunction(self, terms):
        result = True
        for v in terms:
            result = self.gate((result, v), lambda a, b: a and b)
        return result

    def disjunction(self, terms):
        return self.neg(self.conjunction(self.neg(v) for v in terms))

    def require(self, v):
        self.clause([v])

    def cnf(self):
        return CNF(len(self.terms), tuple(self.clauses))

    def from_model(self, getter):
        result = [False if t is None else bool(getter(t)) for t in self.terms]
        for output, vs, table in self.definitions:
            result[output - 1] = table[tuple(result[v - 1] for v in vs)]
        if not self.cnf().accepts(result):
            raise ValueError("native assignment does not satisfy the encoded model")
        return result

    def native_terms(self, getter, logic):
        """Build terms for source bits and exact truth-table definitions for auxiliary bits."""
        result = [None if t is None else getter(t) for t in self.terms]
        for output, vs, table in self.definitions:
            result[output - 1] = logic.Or(
                *[
                    logic.And(
                        *[
                            result[v - 1] if b else logic.Not(result[v - 1])
                            for b, v in zip(row, vs, strict=True)
                        ]
                    )
                    for row, yes in table.items()
                    if yes
                ]
            )
        return result
