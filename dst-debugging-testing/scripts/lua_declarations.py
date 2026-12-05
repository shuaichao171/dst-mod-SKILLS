"""Conservative declaration facts for a small Lua 5.1 source subset; never executes Lua.

The parser only supplies structure. Unknown expressions/calls do not prove a function;
unsupported syntax invalidates the file's declaration facts instead of scanning a prefix.
"""
import copy
import re


class UnsupportedLua(ValueError):
    pass


UNKNOWN = ("unknown",)
NO_RETURN = ("no_return",)
CALLABLE = ("function", None)
OPERATORS = {
    "or": 1, "and": 2, "<": 3, ">": 3, "<=": 3, ">=": 3, "~=": 3, "==": 3,
    "..": 4, "+": 5, "-": 5, "*": 6, "/": 6, "%": 6, "^": 8,
}


def tokens(text):
    """Tokenize comments and all Lua long-bracket levels before parsing structure."""
    result, pos = [], 0
    while pos < len(text):
        if text[pos].isspace() or text[pos] == "\ufeff":
            pos += 1
            continue
        comment = text.startswith("--", pos)
        start = pos + 2 if comment else pos
        long = re.match(r"\[(=*)\[", text[start:])
        if long:
            end_mark = "]" + long[1] + "]"
            end = text.find(end_mark, start + len(long[0]))
            if end < 0:
                raise UnsupportedLua("unclosed long bracket")
            if not comment:
                result.append(("string", text[start + len(long[0]):end]))
            pos = end + len(end_mark)
        elif comment:
            end = text.find("\n", pos)
            pos = len(text) if end < 0 else end
        elif text[pos] in "\"'":
            quote, end = text[pos], pos + 1
            while end < len(text) and text[end] != quote:
                end += 2 if text[end] == "\\" else 1
            if end >= len(text):
                raise UnsupportedLua("unclosed string")
            value = text[pos + 1:end]
            # Escaped imports/keys are outside this subset, never guessed or executed.
            result.append(("string", value if "\\" not in value else None))
            pos = end + 1
        else:
            match = re.match(r"[A-Za-z_]\w*|(?:0[xX][0-9a-fA-F]+|(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)|\.\.\.|\.\.|==|~=|<=|>=|.", text[pos:])
            value = match[0]
            kind = "name" if re.fullmatch(r"[A-Za-z_]\w*", value) else "symbol"
            result.append((kind, value))
            pos += len(value)
    return result + [("eof", "<eof>")]


class Parser:
    def __init__(self, text):
        self.items = tokens(text)
        self.pos = 0

    def peek(self):
        return self.items[self.pos][1]

    def take(self, expected=None):
        item = self.items[self.pos]
        if expected is not None and item[1] != expected:
            raise UnsupportedLua(f"expected {expected}")
        self.pos += 1
        return item

    def accept(self, value):
        if self.peek() == value:
            self.take()
            return True
        return False

    def name(self):
        kind, value = self.take()
        if kind != "name" or value in {"end", "function", "local", "return", "then", "else", "nil", "true", "false"}:
            raise UnsupportedLua("expected identifier")
        return value

    def block(self, stops=("<eof>",)):
        body = []
        while self.peek() not in stops:
            if self.peek() == "<eof>":
                raise UnsupportedLua("unclosed block")
            if not self.accept(";"):
                body.append(self.statement())
        return body

    def function(self, method=False):
        self.take("(")
        params = ["self"] if method else []
        if not self.accept(")"):
            while True:
                params.append("..." if self.accept("...") else self.name())
                if not self.accept(","):
                    break
            self.take(")")
        body = self.block(("end",))
        self.take("end")
        return ("function", params, body)

    def expression_list(self):
        result = [self.expression()]
        while self.accept(","):
            result.append(self.expression())
        return result

    def statement(self):
        if self.accept("local"):
            if self.accept("function"):
                name = self.name()
                return ("local", [name], [self.function()])
            names = [self.name()]
            while self.accept(","):
                names.append(self.name())
            return ("local", names, self.expression_list() if self.accept("=") else [])
        if self.accept("function"):
            target = ("name", self.name())
            while self.accept("."):
                target = ("index", target, ("string", self.name()))
            method = self.accept(":")
            if method:
                target = ("index", target, ("string", self.name()))
            return ("assign", [target], [self.function(method)])
        if self.accept("do"):
            body = self.block(("end",))
            self.take("end")
            return ("do", body)
        if self.accept("if"):
            branches = []
            while True:
                condition = self.expression()
                self.take("then")
                branches.append((condition, self.block(("elseif", "else", "end"))))
                if not self.accept("elseif"):
                    break
            otherwise = self.block(("end",)) if self.accept("else") else []
            self.take("end")
            return ("if", branches, otherwise)
        if self.accept("while"):
            condition = self.expression()
            self.take("do")
            body = self.block(("end",))
            self.take("end")
            return ("loop", [], [condition], body)
        if self.accept("for"):
            names = [self.name()]
            while self.accept(","):
                names.append(self.name())
            if not self.accept("="):
                self.take("in")
            expressions = self.expression_list()
            self.take("do")
            body = self.block(("end",))
            self.take("end")
            return ("loop", names, expressions, body)
        if self.accept("repeat"):
            body = self.block(("until",))
            self.take("until")
            return ("loop", [], [self.expression()], body)
        if self.accept("return"):
            empty = self.peek() in {"end", "else", "elseif", "until", ";", "<eof>"}
            return ("return", [] if empty else self.expression_list())
        if self.accept("break"):
            return ("break",)
        first = self.expression()
        if self.peek() in {",", "="}:
            targets = [first]
            while self.accept(","):
                targets.append(self.expression())
            self.take("=")
            if any(target[0] not in {"name", "index"} for target in targets):
                raise UnsupportedLua("assignment target")
            return ("assign", targets, self.expression_list())
        if first[0] != "call":
            raise UnsupportedLua("statement outside declaration subset")
        return ("expression", first)

    def expression(self, minimum=0):
        if self.peek() in {"not", "-", "#"}:
            left = ("unknown_expr", [self.take()[1], self.expression(7)])
        elif self.accept("function"):
            left = self.function()
        elif self.accept("("):
            left = self.expression()
            self.take(")")
        elif self.accept("{"):
            fields = []
            while self.peek() != "}":
                if self.accept("["):
                    key = self.expression()
                    self.take("]")
                    self.take("=")
                    value = self.expression()
                elif self.items[self.pos][0] == "name" and self.items[self.pos + 1][1] == "=":
                    key = ("string", self.name())
                    self.take("=")
                    value = self.expression()
                else:
                    key, value = ("array",), self.expression()
                fields.append((key, value))
                if not (self.accept(",") or self.accept(";")):
                    break
            self.take("}")
            left = ("table", fields)
        else:
            kind, value = self.take()
            if kind == "string":
                left = ("string", value)
            elif kind == "name" and value not in {"nil", "true", "false"}:
                left = ("name", value)
            elif value in {"nil", "true", "false", "..."} or re.match(r"^(?:\d|\.\d)", value):
                left = ("unknown",)
            else:
                raise UnsupportedLua("expression outside declaration subset")
        while True:
            if self.accept("."):
                left = ("index", left, ("string", self.name()))
            elif self.accept("["):
                key = self.expression()
                self.take("]")
                left = ("index", left, key)
            elif self.accept(":"):
                receiver = left
                left = ("index", left, ("string", self.name()))
                left = ("call", left, [receiver] + self.arguments())
            elif self.peek() in {"(", "{"} or self.items[self.pos][0] == "string":
                left = ("call", left, self.arguments())
            else:
                break
        while self.peek() in OPERATORS and OPERATORS[self.peek()] >= minimum:
            operator = self.take()[1]
            right = self.expression(OPERATORS[operator] + (operator not in {"..", "^"}))
            left = ("unknown_expr", [left, right])
        return left

    def arguments(self):
        if self.accept("("):
            args = [] if self.peek() == ")" else self.expression_list()
            self.take(")")
            return args
        if self.peek() == "{" or self.items[self.pos][0] == "string":
            return [self.expression(9)]
        raise UnsupportedLua("call arguments")


def join_values(values):
    if all(value[0] == "function" for value in values):
        return values[0] if all(value == values[0] for value in values) else CALLABLE
    return values[0] if all(value == values[0] for value in values) else UNKNOWN


class Facts:
    def __init__(self, resolve_module=None):
        self.scopes = [{}]
        self.bindings = [{}]
        self.globals = {"Class": ("builtin", "Class"), "require": ("builtin", "require"), "_G": ("environment",)}
        self.imports = {}
        self.tables = {}
        self.returned = NO_RETURN
        self.resolve_module = resolve_module
        self.constructor = False
        self.external_depth = 0
        self.captured_bindings = set()
        self.captured_tables = set()

    def get(self, name):
        for index in range(len(self.scopes) - 1, -1, -1):
            scope = self.scopes[index]
            if name in scope:
                if self.constructor and index < self.external_depth:
                    self.capture(self.bindings[index][name], scope[name])
                return scope[name]
        value = self.globals.get(name, UNKNOWN)
        if self.constructor:
            self.capture(("global", name), value)
        return value

    def capture(self, binding, value):
        self.captured_bindings.add(binding)
        if value[0] == "table":
            self.captured_tables.add(value[1])

    def invalidate_capture(self, binding=None, table_key=None):
        for table in self.tables.values():
            if ((binding is not None and binding in table["captures"]) or
                    (table_key is not None and table_key in table["captured_tables"])):
                table["instance_fields"] = {name: UNKNOWN for name in table["instance_fields"]}

    def put(self, name, value, local=False, binding=None):
        if local:
            self.scopes[-1][name] = value
            self.bindings[-1][name] = binding
            return
        for index in range(len(self.scopes) - 1, -1, -1):
            scope = self.scopes[index]
            if name in scope:
                self.invalidate_capture(binding=self.bindings[index][name])
                scope[name] = value
                return
        self.invalidate_capture(binding=("global", name))
        self.globals[name] = value

    def table(self, node, fields=None, base_name=None, base_mod=None, is_class=False):
        key = id(node)
        self.tables[key] = {"fields": fields or {}, "base_name": base_name,
                            "base_mod": base_mod, "is_class": is_class, "instance_fields": {},
                            "wildcard": False, "instance_wildcard": False,
                            "captures": set(), "captured_tables": set()}
        return ("table", key)

    def invalidate_calls(self):
        # No function execution or closure/side-effect analysis is claimed.
        for table in self.tables.values():
            for category in ("fields", "instance_fields"):
                table[category] = {name: UNKNOWN for name in table[category]}
        for scope in [self.globals, *self.scopes]:
            for name, value in scope.items():
                if value[0] in {"function", "table", "builtin", "environment"}:
                    scope[name] = UNKNOWN
        self.imports = {name: UNKNOWN for name in self.imports}

    def evaluate(self, node):
        kind = node[0]
        if kind == "name":
            return self.get(node[1])
        if kind == "function":
            return ("function", node)
        if kind == "string":
            return node
        if kind == "index":
            owner, key = self.evaluate(node[1]), self.evaluate(node[2])
            if owner[0] == "table" and key[0] == "string":
                return self.tables[owner[1]]["fields"].get(key[1], UNKNOWN)
            if owner[0] == "environment" and key[0] == "string":
                return self.globals.get(key[1], UNKNOWN)
        elif kind == "table":
            fields = {}
            for key_node, value_node in node[1]:
                key, value = self.evaluate(key_node), self.evaluate(value_node)
                if key[0] == "string" and key[1] is not None:
                    fields[key[1]] = value
                elif key_node[0] != "array":
                    fields = {name: UNKNOWN for name in fields}
            return self.table(node, fields)
        elif kind == "unknown_expr":
            for child in node[1]:
                if isinstance(child, tuple):
                    self.evaluate(child)
        elif kind == "call":
            function = self.evaluate(node[1])
            args = [self.evaluate(arg) for arg in node[2]]
            if function == ("builtin", "require") and len(args) == 1 and args[0][0] == "string":
                module = re.fullmatch(r"components/(\w+)", args[0][1] or "")
                if module:
                    if module[1] in self.imports:
                        return self.imports[module[1]]
                    names = self.resolve_module(module[1]) if self.resolve_module else set()
                    value = self.table(node, {name: CALLABLE for name in names}, base_mod=module[1])
                    self.imports[module[1]] = value
                    return value
                return UNKNOWN
            if function == ("builtin", "Class") and args:
                base_name = base_mod = None
                inherited = {}
                constructor = args[0]
                if len(args) >= 2:
                    constructor = args[1]
                    base_node = node[2][0]
                    base_name = base_node[1] if base_node[0] == "name" else "<dynamic base>"
                    if args[0][0] == "table":
                        base_table = self.tables[args[0][1]]
                        base_mod = base_table["base_mod"]
                        inherited = dict(base_table["fields"])
                value = self.table(node, inherited, base_name, base_mod, True)
                if constructor[0] == "function" and constructor[1] is not None:
                    fn = constructor[1]
                    # Constructor-local self assignments are instance declarations,
                    # not chunk execution; do not leak its locals/global writes.
                    instance = copy.deepcopy(self)
                    receiver = instance.table(fn)
                    instance.constructor = True
                    instance.external_depth = len(instance.scopes)
                    instance.captured_bindings = set()
                    instance.captured_tables = set()
                    instance.scopes.append({name: UNKNOWN for name in fn[1]})
                    instance.bindings.append({name: (id(fn), index) for index, name in enumerate(fn[1])})
                    if fn[1]:
                        instance.scopes[-1][fn[1][0]] = receiver
                    instance.returned = NO_RETURN
                    instance.block(fn[2])
                    table = self.tables[value[1]]
                    table["instance_fields"] = instance.tables[receiver[1]]["fields"]
                    table["instance_wildcard"] = instance.tables[receiver[1]]["wildcard"]
                    table["captures"] = instance.captured_bindings
                    table["captured_tables"] = instance.captured_tables
                else:
                    self.tables[value[1]]["instance_wildcard"] = True
                return value
            if self.constructor:
                # Passing a known receiver into an unanalysed mutator may replace
                # any instance field, including methods declared on the class later.
                for arg in args:
                    if arg[0] == "table":
                        table = self.tables[arg[1]]
                        table["fields"] = {name: UNKNOWN for name in table["fields"]}
                        table["wildcard"] = True
            else:
                self.invalidate_calls()
        return UNKNOWN

    def address(self, target):
        if target[0] == "name":
            return target
        owner = self.evaluate(target[1])
        key = self.evaluate(target[2])
        # An otherwise unbound global in a declaration-only file is an external receiver.
        # Explicit local/scalar bindings never acquire this assumption.
        if owner == UNKNOWN and target[1][0] == "name":
            name = target[1][1]
            if name not in self.globals and all(name not in scope for scope in self.scopes):
                owner = self.table(target[1])
                self.globals[name] = owner
        if owner[0] == "table":
            return ("field", owner[1], key)
        if owner[0] == "environment":
            return ("global", key)
        return UNKNOWN

    def assign(self, address, value):
        if address[0] == "name":
            self.put(address[1], value)
        elif address[0] == "global":
            key = address[1]
            if key[0] == "string" and key[1] is not None:
                self.invalidate_capture(binding=("global", key[1]))
                self.globals[key[1]] = value
            else:
                self.invalidate_calls()
        elif address[0] == "field":
            self.invalidate_capture(table_key=address[1])
            fields = self.tables[address[1]]["fields"]
            key = address[2]
            if key[0] == "string" and key[1] is not None:
                fields[key[1]] = value
            else:
                self.tables[address[1]]["fields"] = {name: UNKNOWN for name in fields}
                self.tables[address[1]]["wildcard"] = True

    def merge(self, branches):
        self.captured_bindings.update(set().union(*(branch.captured_bindings for branch in branches)))
        self.captured_tables.update(set().union(*(branch.captured_tables for branch in branches)))
        self.imports = {name: join_values([branch.imports.get(name, UNKNOWN) for branch in branches])
                        for name in set().union(*(branch.imports.keys() for branch in branches))}
        for index, scope in enumerate([self.globals, *self.scopes]):
            other_scopes = [[branch.globals, *branch.scopes][index] for branch in branches]
            for name in set().union(*(other.keys() for other in other_scopes)):
                scope[name] = join_values([other.get(name, UNKNOWN) for other in other_scopes])
        keys = set().union(*(branch.tables.keys() for branch in branches))
        self.tables = {}
        for key in keys:
            entries = [branch.tables.get(key) for branch in branches]
            example = next(entry for entry in entries if entry is not None)
            self.tables[key] = dict(example)
            for category in ("wildcard", "instance_wildcard"):
                self.tables[key][category] = any(entry and entry[category] for entry in entries)
            for category in ("captures", "captured_tables"):
                self.tables[key][category] = set().union(*(entry[category] for entry in entries if entry))
            for category in ("fields", "instance_fields"):
                names = set().union(*(entry[category].keys() for entry in entries if entry is not None))
                self.tables[key][category] = {name: join_values([
                    entry[category].get(name, UNKNOWN) if entry else UNKNOWN for entry in entries
                ]) for name in names}
        self.returned = join_values([branch.returned for branch in branches])

    def nested(self, body, bindings=None):
        self.scopes.append(bindings or {})
        self.bindings.append({name: (id(body), name) for name in bindings or {}})
        self.block(body)
        self.scopes.pop()
        self.bindings.pop()

    def block(self, body):
        for statement in body:
            if self.returned != NO_RETURN:
                break
            kind = statement[0]
            if kind in {"local", "assign"}:
                targets = statement[1] if kind == "local" else [self.address(target) for target in statement[1]]
                values = [self.evaluate(node) for node in statement[2]]
                values += [UNKNOWN] * (len(statement[1]) - len(values))
                for index, (target, value) in enumerate(zip(targets, values)):
                    if kind == "local":
                        self.put(target, value, local=True, binding=(id(statement), index))
                    else:
                        self.assign(target, value)
            elif kind == "expression":
                self.evaluate(statement[1])
            elif kind == "do":
                self.nested(statement[1])
            elif kind == "if":
                for condition, _ in statement[1]:
                    self.evaluate(condition)
                branches = []
                for body in [branch[1] for branch in statement[1]] + [statement[2]]:
                    branch = copy.deepcopy(self)
                    branch.nested(body)
                    branches.append(branch)
                self.merge(branches)
            elif kind == "loop":
                for expression in statement[2]:
                    self.evaluate(expression)
                before, after = copy.deepcopy(self), copy.deepcopy(self)
                after.nested(statement[3], {name: UNKNOWN for name in statement[1]})
                self.merge([before, after])  # Do not assume a loop executes or terminates.
            elif kind == "return":
                values = [self.evaluate(node) for node in statement[1]]
                self.returned = values[0] if len(values) == 1 else UNKNOWN
            elif kind == "break":
                # A later assignment after break is not a guaranteed declaration.
                self.returned = UNKNOWN


def declared_methods(text, resolve_module=None):
    """Return (callable method names, base variable, components module), conservatively.

    A module return identifies its receiver. For legacy declaration-only snippets,
    accept one visible Class object (or one visible receiver if there is no Class).
    """
    try:
        parser = Parser(text)
        body = parser.block()
        facts = Facts(resolve_module)
        facts.block(body)
        value = facts.returned
        if value == NO_RETURN:
            visible = {value for value in [*facts.globals.values(), *facts.scopes[0].values()]
                       if value[0] == "table"}
            classes = {value for value in visible if facts.tables[value[1]]["is_class"]}
            candidates = classes or visible
            value = next(iter(candidates)) if len(candidates) == 1 else UNKNOWN
        if value[0] != "table":
            return set(), None, None
        table = facts.tables[value[1]]
        fields = {name: UNKNOWN for name in table["fields"]} if table["instance_wildcard"] else dict(table["fields"])
        fields.update(table["instance_fields"])
        names = {name for name, value in fields.items() if value[0] == "function"}
        return names, table["base_name"], table["base_mod"]
    except (UnsupportedLua, RecursionError, IndexError):
        return set(), None, None
